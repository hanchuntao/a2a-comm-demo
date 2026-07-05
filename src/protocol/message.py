# src/protocol/message.py
"""完整消息：信封 + 负载。Agent 收发消息的唯一入口。"""

from datetime import datetime, timezone
from pydantic import BaseModel, Field, ValidationError
from .envelope import Envelope, Sender, Recipient, generate_message_id, generate_trace_id
from .types import MessageType, Intent, RecipientMode
from .schemas import (
    ReviewRequestPayload, ReviewResultPayload,
    MissingFactRequestPayload, FactInvalidatedPayload,
    ApprovalDecisionPayload, ActionPreviewPayload, TimeoutPayload,
)


# ─── Payload 联合类型 ───
Payload = (
    ReviewRequestPayload | ReviewResultPayload
    | MissingFactRequestPayload | FactInvalidatedPayload
    | ApprovalDecisionPayload | ActionPreviewPayload
    | TimeoutPayload | dict | None
)


class Message(BaseModel):
    """完整的 Agent 间消息。

    调用示例（客服请求质检）：
        msg = Message.create_task_request(
            ticket_id="T4821",
            intent=Intent.REVIEW_REPLY_RISK,
            sender=Sender(agent_id="support_agent", role="support"),
            target_agent="quality_agent",
            payload=ReviewRequestPayload(
                draft_reply="...",
                proposed_actions=[...],
                confirmed_facts=[...],
                evidence_refs=[...],
                missing_facts=[...],
            ),
        )
        router.send(msg)
    """
    envelope: Envelope
    payload: Payload = None

    @classmethod
    def create_task_request(
        cls,
        ticket_id: str,
        intent: Intent,
        sender: Sender,
        target_agent: str,
        payload: Payload = None,
        parent_msg_id: str = "",
        step_id: str = "",
        deadline_ms: int = 30000,
    ) -> "Message":
        """创建定向任务请求。

        这是最常用的工厂方法。约 80% 的 Agent 通信走这个方法。
        """
        env = Envelope.create(
            msg_type=MessageType.TASK_REQUEST,
            intent=intent,
            sender=sender,
            recipient=Recipient(mode=RecipientMode.DIRECT, agent_id=target_agent),
            ticket_id=ticket_id,
            parent_msg_id=parent_msg_id,
            step_id=step_id,
            deadline_ms=deadline_ms,
        )
        return cls(envelope=env, payload=payload)

    @classmethod
    def create_task_result(
        cls,
        ticket_id: str,
        intent: Intent,
        sender: Sender,
        payload: Payload,
        parent_msg_id: str,
    ) -> "Message":
        """创建任务结果回复。"""
        env = Envelope.create(
            msg_type=MessageType.TASK_RESULT,
            intent=intent,
            sender=sender,
            recipient=Recipient(mode=RecipientMode.DIRECT, agent_id="orchestrator"),
            ticket_id=ticket_id,
            parent_msg_id=parent_msg_id,
        )
        return cls(envelope=env, payload=payload)

    @classmethod
    def create_event(
        cls,
        ticket_id: str,
        intent: Intent,
        payload: Payload = None,
    ) -> "Message":
        """创建事件通知（广播用）。"""
        env = Envelope.create(
            msg_type=MessageType.EVENT,
            intent=intent,
            sender=Sender(agent_id="system", role="system"),
            recipient=Recipient(mode=RecipientMode.BROADCAST),
            ticket_id=ticket_id,
            requires_response=False,
        )
        return cls(envelope=env, payload=payload)

    def to_json(self) -> str:
        """序列化为 JSON 字符串（用于日志/持久化）。"""
        return self.model_dump_json(indent=2)

    @classmethod
    def from_json(cls, json_str: str) -> "Message":
        """从 JSON 字符串反序列化。"""
        return cls.model_validate_json(json_str)

    @property
    def message_id(self) -> str:
        return self.envelope.message_id

    @property
    def trace_id(self) -> str:
        return self.envelope.trace_id
