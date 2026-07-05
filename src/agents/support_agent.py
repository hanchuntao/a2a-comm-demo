# src/agents/support_agent.py
"""客服 Agent：生成回复草案，请求质检复核。支持 LLM + 规则降级。"""

import json
from datetime import datetime, timezone

from src.protocol.message import Message
from src.protocol.types import Intent, RiskLevel
from src.protocol.envelope import Sender
from src.protocol.schemas import (
    ConfirmedFact, ProposedAction, ReviewRequestPayload,
)
from src.llm.prompts import SUPPORT_REPLY_SYSTEM
from .base_agent import BaseAgent


class SupportAgent(BaseAgent):
    """客服 Agent：LLM 生成回复 + 规则降级。"""

    async def process(self, msg: Message):
        ticket_id = msg.envelope.ticket_id
        from_agent = msg.envelope.sender.agent_id

        print(f"┌─ [SupportAgent] ─────────────────────────────")
        print(f"│ 收到消息: intent=DRAFT_CREATED, from={from_agent}")
        print(f"│ 工单: {ticket_id}")

        payload = None

        # ─── 路径 1：LLM 生成回复 ───
        if self.llm and self.llm.is_available:
            try:
                print(f"├─ 分析中...")
                print(f"│ LLM 生成回复草案...")
                payload = await self._llm_generate_reply(msg)
            except Exception as e:
                print(f"│ LLM 调用失败: {e}，降级到规则生成")

        # ─── 路径 2：规则降级 ───
        if payload is None:
            print(f"├─ 分析中...")
            print(f"│ 规则生成回复草案...")
            payload = self._rule_based_generate_reply()

        # 展示生成结果
        draft_summary = payload.draft_reply[:50] + ("..." if len(payload.draft_reply) > 50 else "")
        print(f"├─ 决策结果:")
        print(f"│ draft_reply: {draft_summary}")
        fact_keys = [f.key for f in payload.confirmed_facts]
        print(f"│ confirmed_facts: {fact_keys}")

        review_msg = Message.create_task_request(
            ticket_id=ticket_id,
            intent=Intent.REVIEW_REPLY_RISK,
            sender=Sender(agent_id=self.agent_id, role="support"),
            target_agent="quality_agent",
            payload=payload,
        )

        if self._router:
            print(f"│ 发起质检请求 → quality_agent")
            result = await self._router.send(review_msg)
            if result.success:
                risk_str = result.response.payload.risk_level
                blocking = result.response.payload.blocking_issues
                allowed = result.response.payload.allowed_next_actions
                forbidden = getattr(result.response.payload, 'forbidden_next_actions', [])
                print(f"│ 质检结果接收:")
                print(f"│   risk={risk_str}")
                if blocking:
                    print(f"│   阻塞: {[b.code for b in blocking]}")
                print(f"│   允许: {allowed}")
                if forbidden:
                    print(f"│   禁止: {forbidden}")

                # 将质检结果回复给调用方（Orchestrator 或直调方）
                reply = Message.create_task_result(
                    ticket_id=ticket_id,
                    intent=Intent.REVIEW_COMPLETED,
                    sender=Sender(agent_id=self.agent_id, role="support"),
                    payload=result.response.payload,
                    parent_msg_id=msg.message_id,
                )
                await self.send_reply(reply)
                print(f"└─ 发送回复: intent=REVIEW_COMPLETED, target={from_agent} ─────────────────")
            else:
                print(f"│ 质检失败: {result.error}")
                print(f"└─ 质检失败 ─────────────────")
        else:
            print(f"└─ 无路由器，无法发起质检 ─────────────────")

    async def _llm_generate_reply(self, msg: Message) -> ReviewRequestPayload:
        """使用 LLM 生成回复草案。"""
        user_prompt = f"""请根据以下工单信息生成客服回复：

工单 ID：T4821
订单延迟 4 天，用户已联系过客服，客服曾承诺查询补偿资格但未确认发放。
当前需要确认：是否已发放过补偿、订单是否属于大促顺延规则。

请生成回复草案 JSON。"""

        response = self.llm.chat([
            {"role": "system", "content": SUPPORT_REPLY_SYSTEM},
            {"role": "user", "content": user_prompt},
        ])

        return self._parse_support_response(response)

    def _parse_support_response(self, response: str) -> ReviewRequestPayload:
        """解析 LLM 返回的 JSON 为 ReviewRequestPayload。"""
        text = response.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        data = json.loads(text)

        # 转换 confirmed_facts
        confirmed_facts = [
            ConfirmedFact(
                key=cf["key"],
                value=cf["value"],
                source=cf["source"],
                observed_at=cf.get("observed_at", datetime.now(timezone.utc).isoformat()),
            )
            for cf in data.get("confirmed_facts", [])
        ]

        # 转换 proposed_actions
        proposed_actions = [
            ProposedAction(
                action=pa["action"],
                risk_level=RiskLevel(pa.get("risk_level", "medium")),
                params=pa.get("params", {}),
            )
            for pa in data.get("proposed_actions", [])
        ]

        return ReviewRequestPayload(
            draft_reply=data["draft_reply"],
            proposed_actions=proposed_actions,
            confirmed_facts=confirmed_facts,
            evidence_refs=data.get("evidence_refs", []),
            missing_facts=data.get("missing_facts", []),
            required_output_schema="quality_review_result.v1",
        )

    # ─── 规则降级逻辑（原硬编码逻辑，保持完全一致）───

    def _rule_based_generate_reply(self) -> ReviewRequestPayload:
        """基于规则生成回复（LLM 不可用时的降级路径）。"""
        return ReviewRequestPayload(
            draft_reply="我们已经看到订单延迟，会尽快为您核实补偿资格。",
            proposed_actions=[
                ProposedAction(
                    action="check_compensation_eligibility",
                    risk_level=RiskLevel.MEDIUM,
                )
            ],
            confirmed_facts=[
                ConfirmedFact(
                    key="delay_days",
                    value=4,
                    source="order_api",
                    observed_at="2026-06-24T10:21:00+08:00",
                ),
                ConfirmedFact(
                    key="previous_contact",
                    value="客服曾承诺查询补偿资格，未确认发放",
                    source="ticket_history",
                    observed_at="2026-06-22T09:15:00+08:00",
                ),
            ],
            evidence_refs=[
                "policy:shipping_delay:v18",
                "ticket_note:T4821:2026-06-22",
            ],
            missing_facts=[
                "是否已发放过补偿",
                "订单是否属于大促顺延规则",
            ],
            required_output_schema="quality_review_result.v1",
        )
