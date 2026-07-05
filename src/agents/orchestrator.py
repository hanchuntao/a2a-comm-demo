# src/agents/orchestrator.py
"""调度器（Orchestrator）：编排多 Agent 协作流程。

职责：
- 接收 ticket.received 事件，启动完整工单处理链路
- 串联流程：SupportAgent(内部调用QualityAgent) → [补充事实] → [ApprovalAgent] → ExecutionAgent
- 管理工单状态机，控制通信时机
- 处理超时、降级和异常路径

工作流：
  ticket.received
    → SupportAgent 生成草案 → 内部调用 QualityAgent 质检
      ├── risk=LOW    → ExecutionAgent 直接执行
      ├── risk=MEDIUM → ExecutionAgent 补充缺失事实 → 重新质检
      └── risk=HIGH   → ApprovalAgent 审批 → ExecutionAgent 执行
"""

import asyncio

from src.protocol.message import Message
from src.protocol.types import Intent, RiskLevel, MessageType
from src.protocol.envelope import Sender
from src.protocol.schemas import (
    ReviewResultPayload, MissingFactRequestPayload, ReviewRequestPayload,
)
from src.state.state_machine import TicketStateMachine, TicketState
from .base_agent import BaseAgent


class Orchestrator(BaseAgent):
    """调度器 Agent。

    配置方式：
        orchestrator = Orchestrator("orchestrator")
        orchestrator.set_router(router)
        router.register("orchestrator", orchestrator.receive)

    通过 router.send() 调度子 Agent，自动等待响应并串联流程。
    """

    def __init__(self, agent_id: str = "orchestrator", llm_config: dict = None):
        super().__init__(agent_id, llm_config)
        self._state_machines: dict[str, TicketStateMachine] = {}
        self._fact_cache: dict[str, list] = {}  # ticket_id → confirmed_facts

    async def process(self, msg: Message):
        """处理消息入口。根据 Intent 分发到不同处理器。"""
        intent = msg.envelope.intent
        msg_type = msg.envelope.type
        ticket_id = msg.envelope.ticket_id

        sm = self._get_or_create_sm(ticket_id)

        if msg_type == MessageType.EVENT and intent == Intent.TICKET_RECEIVED:
            await self._start_workflow(ticket_id, msg)
        elif msg_type == MessageType.EVENT and intent == Intent.FACT_INVALIDATED:
            sm.invalidate_message(msg.message_id)
            print(f"┌─ [Orchestrator] ─────────────────────────────")
            print(f"│ 事实已失效，需重新评估: {msg.message_id}")
            print(f"└─────────────────────────────────")
        elif msg_type == MessageType.TASK_RESULT:
            await self._handle_task_result(msg, sm)

    def _get_or_create_sm(self, ticket_id: str) -> TicketStateMachine:
        """获取或创建工单状态机。"""
        if ticket_id not in self._state_machines:
            self._state_machines[ticket_id] = TicketStateMachine(ticket_id)
        return self._state_machines[ticket_id]

    # ─── 工作流主入口 ───

    async def _start_workflow(self, ticket_id: str, msg: Message):
        """启动完整工单处理工作流。"""
        sm = self._get_or_create_sm(ticket_id)
        print(f"\n┌─ [Orchestrator] ─────────────────────────────")
        print(f"│ 启动工单处理: {ticket_id}")

        # 阶段 1: 分类
        sm.transition(TicketState.CLASSIFIED)
        print(f"│ 阶段1: 意图分类完成 → CLASSIFIED")

        # 阶段 2: 客服生成草案 + 质检
        sm.transition(TicketState.DRAFTED)
        print(f"│ 阶段2: 请求客服生成回复草案（含质检）→ DRAFTED")
        draft_msg = Message.create_task_request(
            ticket_id=ticket_id,
            intent=Intent.DRAFT_CREATED,
            sender=Sender(agent_id=self.agent_id, role="orchestrator"),
            target_agent="support_agent",
            payload=msg.payload if msg.payload else {},
            step_id="draft_creation",
            deadline_ms=30000,
        )
        draft_result = await self._router.send(draft_msg)

        if not draft_result.success:
            print(f"│ 客服生成超时/失败: {draft_result.error}")
            self._notify_timeout(ticket_id, "support_agent")
            print(f"└─────────────────────────────────")
            return

        review_payload = draft_result.response.payload
        sm.transition(TicketState.REVIEWED)

        risk = None
        if isinstance(review_payload, ReviewResultPayload):
            risk = review_payload.risk_level
        elif isinstance(review_payload, dict):
            risk_str = review_payload.get("risk_level", "medium")
            try:
                risk = RiskLevel(risk_str)
            except ValueError:
                risk = RiskLevel.MEDIUM

        risk_str = risk.value if hasattr(risk, 'value') else str(risk)
        print(f"│ 质检完成 → REVIEWED, risk={risk_str}")

        # 分叉处理
        if risk == RiskLevel.LOW:
            print(f"│ 分叉决策: risk=LOW → 直接执行允许动作")
            print(f"└─────────────────────────────────")
            await self._handle_low_risk(ticket_id, review_payload)
        elif risk == RiskLevel.MEDIUM:
            print(f"│ 分叉决策: risk=MEDIUM → 补充缺失事实后执行")
            print(f"└─────────────────────────────────")
            await self._handle_medium_risk(ticket_id, review_payload)
        elif risk == RiskLevel.HIGH:
            print(f"│ 分叉决策: risk=HIGH → 需审批")
            print(f"└─────────────────────────────────")
            await self._handle_high_risk(ticket_id, review_payload)
        else:
            print(f"│ 未知风险等级: {risk}")
            print(f"└─────────────────────────────────")

        sm.transition(TicketState.RESOLVED)
        print(f"\n┌─ [Orchestrator] ─────────────────────────────")
        print(f"│ 工单 {ticket_id} 处理完成 → RESOLVED")
        print(f"└─────────────────────────────────\n")

    # ─── 分叉处理 ───

    async def _handle_low_risk(self, ticket_id: str, review):
        """低风险：直接执行允许的动作。"""
        sm = self._get_or_create_sm(ticket_id)
        sm.transition(TicketState.EXECUTING)
        allowed = self._get_allowed_actions(review)
        print(f"  [Orchestrator] low_risk: 执行 {allowed}")

        for action in allowed:
            await self._dispatch_execution(ticket_id, action)

    async def _handle_medium_risk(self, ticket_id: str, review):
        """中等风险：补充缺失事实，然后执行允许的动作。"""
        sm = self._get_or_create_sm(ticket_id)
        blocking = self._get_blocking_codes(review)
        forbidden = self._get_forbidden_actions(review)
        allowed = self._get_allowed_actions(review)
        print(f"  [Orchestrator] med_risk: 阻塞 {blocking}")

        sm.transition(TicketState.COLLECTING_FACTS)

        # 尝试补充缺失事实
        for code in blocking:
            if "MISSING" in code.upper():
                fact_msg = Message.create_task_request(
                    ticket_id=ticket_id,
                    intent=Intent.COLLECT_MISSING_FACT,
                    sender=Sender(agent_id=self.agent_id, role="orchestrator"),
                    target_agent="execution_agent",
                    payload={"action": code, "ticket_id": ticket_id},
                    step_id=f"collect_{code}",
                    deadline_ms=30000,
                )
                fact_result = await self._router.send(fact_msg)
                if fact_result.success:
                    print(f"  [Orchestrator] med_risk: 补充事实成功 {code}")
                    payload = fact_result.response.payload
                    if isinstance(payload, dict):
                        for f in payload.get("new_facts", []):
                            if ticket_id not in self._fact_cache:
                                self._fact_cache[ticket_id] = []
                            self._fact_cache[ticket_id].append(f)
                else:
                    print(f"  [Orchestrator] med_risk: 补充失败 {code}")

        sm.transition(TicketState.EXECUTING)

        # 执行允许的非禁止动作
        for action in allowed:
            if action not in forbidden:
                await self._dispatch_execution(ticket_id, action)
            else:
                print(f"  [Orchestrator] med_risk: 禁止动作跳过 {action}")

    async def _handle_high_risk(self, ticket_id: str, review):
        """高风险：必须走审批流程。"""
        sm = self._get_or_create_sm(ticket_id)
        blocking = self._get_blocking_codes(review)
        allowed = self._get_allowed_actions(review)
        forbidden = self._get_forbidden_actions(review)
        sm.transition(TicketState.PENDING_APPROVAL)
        print(f"  [Orchestrator] hi_risk: 需审批, 阻塞 {blocking}")

        for action in allowed:
            if action in forbidden:
                print(f"  [Orchestrator] hi_risk: 禁止动作跳过 {action}")
                continue

            approval_msg = Message.create_task_request(
                ticket_id=ticket_id,
                intent=Intent.REVIEW_REPLY_RISK,
                sender=Sender(agent_id=self.agent_id, role="orchestrator"),
                target_agent="approval_agent",
                payload={
                    "action": action,
                    "target": ticket_id,
                    "risk_level": "high",
                    "params": {"blocking_issues": blocking},
                },
                step_id=f"approval_{action}",
                deadline_ms=30000,
            )
            approval_result = await self._router.send(approval_msg)

            if approval_result.success:
                decision = approval_result.response.payload
                decision_str = (
                    decision.decision.value
                    if hasattr(decision, 'decision')
                    else str(decision)
                )
                print(f"  [Orchestrator] hi_risk: 审批 {decision_str}")
                if "grant" in decision_str.lower() or "condition" in decision_str.lower():
                    sm.transition(TicketState.EXECUTING)
                    await self._dispatch_execution(ticket_id, action)
                else:
                    print(f"  [Orchestrator] hi_risk: 审批拒绝 {action}")
            else:
                print(f"  [Orchestrator] hi_risk: 审批超时 {approval_result.error}")

    async def _dispatch_execution(self, ticket_id: str, action: str):
        """向执行 Agent 派发任务。"""
        exec_msg = Message.create_task_request(
            ticket_id=ticket_id,
            intent=Intent.REVIEW_REPLY_RISK,
            sender=Sender(agent_id=self.agent_id, role="orchestrator"),
            target_agent="execution_agent",
            payload={"action": action, "ticket_id": ticket_id},
            step_id=f"execute_{action}",
            deadline_ms=30000,
        )
        exec_result = await self._router.send(exec_msg)
        if exec_result.success:
            payload = exec_result.response.payload
            summary = action
            if isinstance(payload, dict):
                summary = payload.get("summary", action)
            print(f"  [Orchestrator] 执行完成: {summary}")
        else:
            print(f"  [Orchestrator] 执行失败: {action} -> {exec_result.error}")

    # ─── 从 review payload 中提取字段的辅助方法 ───

    def _get_allowed_actions(self, review) -> list[str]:
        if isinstance(review, ReviewResultPayload):
            return review.allowed_next_actions
        if isinstance(review, dict):
            return review.get("allowed_next_actions", [])
        return []

    def _get_forbidden_actions(self, review) -> list[str]:
        if isinstance(review, ReviewResultPayload):
            return review.forbidden_next_actions
        if isinstance(review, dict):
            return review.get("forbidden_next_actions", [])
        return []

    def _get_blocking_codes(self, review) -> list[str]:
        if isinstance(review, ReviewResultPayload):
            return [b.code for b in review.blocking_issues]
        if isinstance(review, dict):
            return [b.get("code", b) if isinstance(b, dict) else str(b)
                    for b in review.get("blocking_issues", [])]
        return []

    # ─── 超时 / 结果处理 ───

    def _notify_timeout(self, ticket_id: str, agent: str):
        sm = self._get_or_create_sm(ticket_id)
        sm.block(f"TIMEOUT_{agent}")
        print(f"│ {agent} 超时，建议转人工")

    async def _handle_task_result(self, msg: Message, sm: TicketStateMachine):
        intent = msg.envelope.intent
        ticket_id = msg.envelope.ticket_id
        if intent == Intent.ACTION_EXECUTED:
            print(f"  [Orchestrator] 收到执行结果: {ticket_id}")
        elif intent == Intent.REVIEW_COMPLETED:
            print(f"  [Orchestrator] 收到质检/审批结果: {ticket_id}")
