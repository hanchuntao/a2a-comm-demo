# src/state/fact_store.py
"""事实存储：管理 confirmed_facts 的增删改与失效通知。"""

from src.protocol.schemas import ConfirmedFact, FactInvalidatedPayload
from src.protocol.message import Message


class FactStore:
    """事实存储。

    为什么需要它：
    - 状态变化（订单从 "not_shipped" 变为 "shipped"）时，
      不能只改数据库，必须通知所有依赖旧事实的 Agent。
    - 这是"过期事实必须让相关任务失效"的工程落地。
    """

    def __init__(self):
        self._facts: dict[str, ConfirmedFact] = {}

    def set(self, key: str, value: str | int | float, source: str, observed_at: str):
        """设置/更新一个事实。"""
        old = self._facts.get(key)
        fact = ConfirmedFact(
            key=key, value=value, source=source, observed_at=observed_at
        )
        self._facts[key] = fact
        return old

    def get(self, key: str) -> ConfirmedFact | None:
        return self._facts.get(key)

    def is_stale(self, key: str, observed_at: str) -> bool:
        """检查事实是否可能已过期。"""
        fact = self._facts.get(key)
        if not fact:
            return True
        return fact.observed_at < observed_at

    def build_invalidation_message(
        self,
        fact_key: str,
        old_value: str,
        new_value: str,
        invalidated_msg_ids: list[str],
        ticket_id: str,
    ) -> Message:
        """构建事实失效通知消息。"""
        payload = FactInvalidatedPayload(
            fact_key=fact_key,
            old_value=old_value,
            new_value=new_value,
            invalidates_messages=invalidated_msg_ids,
            required_action="re_review_plan",
        )
        return Message.create_event(
            ticket_id=ticket_id,
            intent="fact_invalidated",
            payload=payload,
        )
