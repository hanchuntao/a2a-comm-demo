# src/agents/quality_agent.py
"""质检 Agent：复核回复草案的风险，返回结构化结果。支持 LLM + 规则降级。"""

import json

from src.protocol.message import Message
from src.protocol.types import Intent, RiskLevel
from src.protocol.envelope import Sender
from src.protocol.schemas import ReviewResultPayload, BlockingIssue
from src.llm.prompts import QUALITY_REVIEW_SYSTEM
from .base_agent import BaseAgent


class QualityAgent(BaseAgent):
    """质检 Agent：LLM 质检 + 规则降级。"""

    async def process(self, msg: Message):
        payload = msg.payload
        ticket_id = msg.envelope.ticket_id
        from_agent = msg.envelope.sender.agent_id

        # 提取回复摘要
        draft_text = ""
        missing_facts = []
        if hasattr(payload, 'draft_reply'):
            draft_text = payload.draft_reply
            missing_facts = payload.missing_facts if hasattr(payload, 'missing_facts') else []
        elif isinstance(payload, dict):
            draft_text = payload.get("draft_reply", "")
            missing_facts = payload.get("missing_facts", [])

        draft_summary = draft_text[:50] + ("..." if len(draft_text) > 50 else "")

        # 收消息日志
        print(f"┌─ [QualityAgent] ─────────────────────────────")
        print(f"│ 收到消息: intent=REVIEW_REPLY_RISK, from={from_agent}")
        print(f"│ 工单: {ticket_id}")
        print(f"│ 回复草案: {draft_summary}")
        if missing_facts:
            print(f"│ 缺失信息: {', '.join(missing_facts)}")

        result = None

        # ─── 路径 1：LLM 质检 ───
        if self.llm and self.llm.is_available:
            try:
                print(f"├─ 分析中...")
                print(f"│ LLM 质检中...")
                result = await self._llm_quality_check(payload)
            except Exception as e:
                print(f"│ LLM 调用失败: {e}，降级到规则质检")

        # ─── 路径 2：规则降级 ───
        if result is None:
            print(f"├─ 分析中...")
            print(f"│ 规则质检...")
            result = self._rule_based_quality_check(payload)
            risk_str = result.risk_level.value if hasattr(result.risk_level, 'value') else str(result.risk_level)
            if risk_str == "medium":
                print(f"│ → 含「补偿」且缺失补偿历史 → MEDIUM")
            else:
                print(f"│ → 无阻塞风险（缺失信息已覆盖或无需阻塞） → LOW")

        # 决策结果
        print(f"├─ 决策结果:")
        risk_str = result.risk_level.value if hasattr(result.risk_level, 'value') else str(result.risk_level)
        print(f"│ risk_level={risk_str}")
        blocking = result.blocking_issues if result.blocking_issues else []
        if blocking:
            for b in blocking:
                print(f"│ blocking: [{b.code}] {b.message}")
        print(f"│ allowed_next_actions={result.allowed_next_actions}")

        reply = Message.create_task_result(
            ticket_id=ticket_id,
            intent=Intent.REVIEW_COMPLETED,
            sender=Sender(agent_id=self.agent_id, role="quality"),
            payload=result,
            parent_msg_id=msg.message_id,
        )
        await self.send_reply(reply)
        print(f"└─ 发送回复: intent=REVIEW_COMPLETED, target={from_agent} ─────────────────")

    async def _llm_quality_check(self, payload) -> ReviewResultPayload:
        """使用 LLM 进行质检。"""
        # 构建用户提示：将 Payload 字段展开为结构化描述
        facts_text = "\n".join(
            f"  - {f.key}: {f.value}（来源: {f.source}，时间: {f.observed_at}）"
            for f in payload.confirmed_facts
        )
        missing_text = "\n".join(f"  - {m}" for m in payload.missing_facts)
        evidence_text = "\n".join(f"  - {e}" for e in payload.evidence_refs)
        actions_text = "\n".join(
            f"  - {a.action}（风险: {a.risk_level}）"
            for a in payload.proposed_actions
        )

        user_prompt = f"""请审查以下客服回复草案：

【回复草案】
{payload.draft_reply}

【拟执行动作】
{actions_text}

【已确认事实】
{facts_text}

【缺失信息】
{missing_text}

【证据引用】
{evidence_text}

请返回质检结果 JSON。"""

        response = self.llm.chat([
            {"role": "system", "content": QUALITY_REVIEW_SYSTEM},
            {"role": "user", "content": user_prompt},
        ])

        return self._parse_quality_response(response)

    def _parse_quality_response(self, response: str) -> ReviewResultPayload:
        """解析 LLM 返回的 JSON 为 ReviewResultPayload。"""
        # 清理可能的 Markdown 代码块包裹
        text = response.strip()
        if text.startswith("```"):
            # 去掉 ```json ... ``` 包裹
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        data = json.loads(text)

        # 转换 blocking_issues 列表
        blocking_issues = [
            BlockingIssue(code=bi["code"], message=bi["message"])
            for bi in data.get("blocking_issues", [])
        ]

        return ReviewResultPayload(
            risk_level=RiskLevel(data["risk_level"]),
            confidence=data.get("confidence", 1.0),
            blocking_issues=blocking_issues,
            allowed_next_actions=data.get("allowed_next_actions", []),
            forbidden_next_actions=data.get("forbidden_next_actions", []),
            review_summary=data.get("review_summary", ""),
        )

    # ─── 规则降级逻辑（原硬编码逻辑，保持完全一致）───

    def _rule_based_quality_check(self, payload) -> ReviewResultPayload:
        """基于规则的质检（LLM 不可用时的降级路径）。"""
        if "补偿" in payload.draft_reply and not any(
            "已发放过补偿" in f for f in payload.missing_facts
        ):
            return ReviewResultPayload(
                risk_level=RiskLevel.MEDIUM,
                confidence=0.82,
                blocking_issues=[
                    BlockingIssue(
                        code="MISSING_COMPENSATION_HISTORY",
                        message="无法确认用户是否已经获得过补偿。",
                    )
                ],
                allowed_next_actions=["query_compensation_history"],
                forbidden_next_actions=["promise_coupon", "close_ticket"],
                review_summary="可先安抚并说明正在核实，但不能承诺补偿。",
            )
        else:
            return ReviewResultPayload(
                risk_level=RiskLevel.LOW,
                allowed_next_actions=["send_safe_reply"],
                review_summary="无风险，可直接发送。",
            )
