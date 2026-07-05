# src/agents/approval_agent.py
"""审批 Agent：对高风险操作进行审批决策。支持 LLM + 规则降级。

职责：
- 接收 action.preview（执行前预览）和 risk.escalated（风险升级）
- 返回 approval.decision（GRANTED/DENIED/CONDITIONAL）
- 订阅 topics: action.preview, risk.escalated
"""

import json

from src.protocol.message import Message
from src.protocol.types import Intent, RiskLevel, ApprovalResult, MessageType
from src.protocol.envelope import Sender
from src.protocol.schemas import (
    ActionPreviewPayload, ApprovalDecisionPayload,
)
from .base_agent import BaseAgent


# ─── 审批 Agent 的 LLM 提示词 ───
APPROVAL_SYSTEM = """你是一个多 Agent 系统中的审批节点。你的职责是对高风险操作进行审批决策。

审批规则：
1. 退款（refund）：金额 <= 50 元 → GRANTED；金额 > 50 元 → CONDITIONAL（需人工复核）
2. 发券（coupon）：金额 <= 20 元 → GRANTED；金额 > 20 元 → 需查补偿历史，无历史 → GRANTED，有历史 → DENIED
3. 关单（close_ticket）：仅当工单已解决或有上级审批时 → GRANTED
4. 发送通知（send_notification）：默认 GRANTED
5. 风险等级为 high → 直接 DENIED，需人工介入

请返回 JSON：
{
    "decision": "granted|denied|conditional",
    "reason": "审批理由",
    "conditions": ["条件1", "条件2"],
    "authorized_actions": ["允许的动作"],
    "expires_at": "ISO 8601 过期时间"
}

只返回有效的 JSON。"""


class ApprovalAgent(BaseAgent):
    """审批 Agent：LLM 审批 + 规则降级。

    订阅 topics: action.preview, risk.escalated
    """

    # 审批阈值
    REFUND_THRESHOLD = 50
    COUPON_THRESHOLD = 20

    async def process(self, msg: Message):
        payload = msg.payload
        ticket_id = msg.envelope.ticket_id
        from_agent = msg.envelope.sender.agent_id

        # 提取审批关键信息
        action = ""
        risk = "medium"
        params = {}
        if isinstance(payload, ActionPreviewPayload):
            action = payload.action
            risk = payload.risk_level.value if payload.risk_level else "medium"
            params = payload.params
        elif isinstance(payload, dict):
            action = payload.get("action", "unknown")
            risk = payload.get("risk_level", "medium")
            params = payload.get("params", {})

        # 收消息日志
        print(f"┌─ [ApprovalAgent] ─────────────────────────────")
        print(f"│ 收到消息: intent=REVIEW_REPLY_RISK, from={from_agent}")
        print(f"│ 工单: {ticket_id}, 动作: {action}, 风险: {risk}")

        result = None

        # ─── 路径 1：LLM 审批 ───
        if self.llm and self.llm.is_available:
            try:
                print(f"├─ 分析中...")
                print(f"│ LLM 审批中...")
                result = await self._llm_approval(payload, msg)
            except Exception as e:
                print(f"│ LLM 调用失败: {e}，降级到规则审批")

        # ─── 路径 2：规则降级 ───
        if result is None:
            result = self._rule_based_approval(payload, msg)

        # 审批结果
        decision_str = result.decision.value if hasattr(result.decision, 'value') else str(result.decision)
        print(f"├─ 决策结果:")
        print(f"│ decision={decision_str}")
        print(f"│ reason={result.reason}")

        reply = Message.create_task_result(
            ticket_id=ticket_id,
            intent=Intent.REVIEW_COMPLETED,
            sender=Sender(agent_id=self.agent_id, role="approval"),
            payload=result,
            parent_msg_id=msg.message_id,
        )
        await self.send_reply(reply)
        print(f"└─ 发送回复: intent=REVIEW_COMPLETED, target={from_agent} ─────────────────")

    async def _llm_approval(self, payload, msg: Message) -> ApprovalDecisionPayload:
        """使用 LLM 进行审批决策。"""
        # 构建审批上下文
        action = ""
        target = ""
        risk = "medium"
        params = {}

        if isinstance(payload, ActionPreviewPayload):
            action = payload.action
            target = payload.target
            risk = payload.risk_level.value if payload.risk_level else "medium"
            params = payload.params
        elif isinstance(payload, dict):
            action = payload.get("action", "unknown")
            target = payload.get("target", msg.envelope.ticket_id)
            risk = payload.get("risk_level", "medium")
            params = payload.get("params", {})

        user_prompt = f"""请审批以下操作：

工单 ID：{msg.envelope.ticket_id}
动作：{action}
目标：{target}
风险等级：{risk}
参数：{json.dumps(params, ensure_ascii=False)}

审批规则：
- 退款 <= 50 元 → granted
- 发券 <= 20 元 → granted；> 20 元且有补偿历史 → denied
- 关单 → granted（仅已解决工单）
- high 风险 → denied
- 发送通知 → granted

请返回审批决策 JSON。"""

        response = self.llm.chat([
            {"role": "system", "content": APPROVAL_SYSTEM},
            {"role": "user", "content": user_prompt},
        ])
        return self._parse_approval_response(response)

    def _parse_approval_response(self, response: str) -> ApprovalDecisionPayload:
        """解析 LLM 返回的 JSON。"""
        text = response.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        data = json.loads(text)
        return ApprovalDecisionPayload(
            decision=ApprovalResult(data["decision"]),
            reason=data.get("reason", ""),
            conditions=data.get("conditions", []),
            authorized_actions=data.get("authorized_actions", [data.get("action", "")]),
            expires_at=data.get("expires_at"),
        )

    # ─── 规则降级逻辑 ───

    def _rule_based_approval(self, payload, msg: Message) -> ApprovalDecisionPayload:
        """基于规则的审批决策。

        规则：
        - 高风险 → 直接拒绝
        - 退款：<= 50 通过，> 50 条件通过
        - 发券：<= 20 通过，> 20 需查补偿历史
        - 关单：直接通过
        - 发送通知：直接通过
        """
        action = ""
        risk = RiskLevel.MEDIUM
        params = {}

        if isinstance(payload, ActionPreviewPayload):
            action = payload.action
            risk = payload.risk_level
            params = payload.params
        elif isinstance(payload, dict):
            action = payload.get("action", "unknown")
            risk_str = payload.get("risk_level", "medium")
            try:
                risk = RiskLevel(risk_str)
            except ValueError:
                risk = RiskLevel.MEDIUM
            params = payload.get("params", {})

        # 高风险直接拒绝
        if risk == RiskLevel.HIGH:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: risk=HIGH → 直接拒绝")
            return ApprovalDecisionPayload(
                decision=ApprovalResult.DENIED,
                reason="风险等级为 HIGH，需人工介入审批",
                conditions=["需上级审批"],
                authorized_actions=[],
            )

        # 退款审批
        if "refund" in action.lower() or "退款" in action:
            amount = params.get("amount", 0)
            if amount <= self.REFUND_THRESHOLD:
                print(f"├─ 分析中...")
                print(f"│ 规则匹配: 退款 {amount} <= {self.REFUND_THRESHOLD} → GRANTED")
                return ApprovalDecisionPayload(
                    decision=ApprovalResult.GRANTED,
                    reason=f"退款金额 {amount} 元，未超过阈值 {self.REFUND_THRESHOLD} 元",
                    authorized_actions=[action],
                )
            else:
                print(f"├─ 分析中...")
                print(f"│ 规则匹配: 退款 {amount} > {self.REFUND_THRESHOLD} → CONDITIONAL")
                return ApprovalDecisionPayload(
                    decision=ApprovalResult.CONDITIONAL,
                    reason=f"退款金额 {amount} 元超过阈值 {self.REFUND_THRESHOLD} 元，需人工复核",
                    conditions=["人工复核退款金额"],
                    authorized_actions=[action],
                )

        # 发券审批
        if "coupon" in action.lower() or "发券" in action or "优惠券" in action:
            amount = params.get("amount", 0)
            if amount <= self.COUPON_THRESHOLD:
                print(f"├─ 分析中...")
                print(f"│ 规则匹配: 发券 {amount} <= {self.COUPON_THRESHOLD} → GRANTED")
                return ApprovalDecisionPayload(
                    decision=ApprovalResult.GRANTED,
                    reason=f"发券金额 {amount} 元，未超过阈值 {self.COUPON_THRESHOLD} 元",
                    authorized_actions=[action],
                )
            else:
                print(f"├─ 分析中...")
                print(f"│ 规则匹配: 发券 {amount} > {self.COUPON_THRESHOLD} → CONDITIONAL")
                return ApprovalDecisionPayload(
                    decision=ApprovalResult.CONDITIONAL,
                    reason=f"发券金额 {amount} 元超过阈值，需确认用户无补偿历史",
                    conditions=["查询用户补偿历史"],
                    authorized_actions=[action],
                )

        # 关单审批
        if "close" in action.lower() or "关单" in action:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: close/关单 → GRANTED")
            return ApprovalDecisionPayload(
                decision=ApprovalResult.GRANTED,
                reason="工单已解决，允许关单",
                authorized_actions=[action],
            )

        # 发送通知
        if "notif" in action.lower() or "通知" in action:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: notif/通知 → GRANTED (默认)")
            return ApprovalDecisionPayload(
                decision=ApprovalResult.GRANTED,
                reason="通知类操作默认通过",
                authorized_actions=[action],
            )

        # 默认：低风险通过
        if risk == RiskLevel.LOW:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: risk=LOW → 自动通过")
            return ApprovalDecisionPayload(
                decision=ApprovalResult.GRANTED,
                reason="低风险操作，自动通过",
                authorized_actions=[action],
            )

        # 中风险默认条件通过
        print(f"├─ 分析中...")
        print(f"│ 规则匹配: risk=MEDIUM → CONDITIONAL (默认)")
        return ApprovalDecisionPayload(
            decision=ApprovalResult.CONDITIONAL,
            reason=f"中风险操作 {action}，需确认后执行",
            conditions=["确认操作影响范围"],
            authorized_actions=[action],
        )
