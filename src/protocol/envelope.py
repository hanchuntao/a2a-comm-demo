# src/protocol/envelope.py
"""消息信封：路由、审计、安全、生命周期。"""

import uuid
import time
from datetime import datetime, timezone
from pydantic import BaseModel, Field, field_validator
from .types import (
    MessageType, Intent, Visibility, Sensitivity, RecipientMode
)


def generate_message_id() -> str:
    """生成消息 ID，格式 msg_XXXXXXXXXXXX（12 位随机字符）。

    为什么不用 uuid4：太长了（36 字符），日志里难看。
    为什么 12 位：碰撞概率在百万级消息中可忽略，同时足够紧凑。
    """
    return "msg_" + uuid.uuid4().hex[:12]


def generate_trace_id(prefix: str = "trace") -> str:
    """生成 trace ID，一次工单处理中所有消息共享同一个 trace_id。

    调用方式：trace_id = generate_trace_id(f"ticket_{ticket_id}")
    """
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


class Sender(BaseModel):
    """发送方身份。"""
    agent_id: str               # 例如 "support_agent"
    role: str                   # 例如 "support"（角色名，用于权限判断）


class Recipient(BaseModel):
    """接收方定义。"""
    mode: RecipientMode         # direct / broadcast / subscribe
    agent_id: str | None = None # 定向模式时必须指定目标 Agent ID
    topic: str | None = None    # 广播/订阅模式时的 Topic


class Causality(BaseModel):
    """因果关系链 — 保留消息来源，便于回溯。"""
    parent_message_id: str      # 触发本条消息的上一条消息 ID
    step_id: str                # 当前协作步骤名，如 "quality_review"


class Policy(BaseModel):
    """消息安全策略 — 由系统控制器注入，不由 Agent 填充。"""
    visibility: Visibility = Visibility.INTERNAL
    sensitivity: Sensitivity = Sensitivity.NORMAL
    ttl_seconds: int = Field(default=900, ge=1, le=86400)
    # 为什么默认 900 秒（15 分钟）：足够覆盖一次复核/审批，
    # 超时后消息自动失效，防止旧上下文被新 Agent 读取。


class Envelope(BaseModel):
    """消息信封。

    使用方式（由系统控制器调用，Agent 不直接构造）：
        env = Envelope.create(
            msg_type=MessageType.TASK_REQUEST,
            intent=Intent.REVIEW_REPLY_RISK,
            sender=Sender(agent_id="support_agent", role="support"),
            recipient=Recipient(mode=RecipientMode.DIRECT, agent_id="quality_agent"),
            parent_msg_id="msg_xxx",
            step_id="quality_review",
        )
    """
    message_id: str = Field(default_factory=generate_message_id)
    trace_id: str = ""
    ticket_id: str = ""
    type: MessageType
    intent: Intent
    sender: Sender
    recipient: Recipient
    causality: Causality | None = None
    policy: Policy = Field(default_factory=Policy)
    requires_response: bool = True
    deadline_ms: int = Field(default=30000, ge=1000, le=300000)
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    schema_version: str = "1.0"

    @classmethod
    def create(
        cls,
        msg_type: MessageType,
        intent: Intent,
        sender: Sender,
        recipient: Recipient,
        ticket_id: str = "",
        parent_msg_id: str = "",
        step_id: str = "",
        requires_response: bool = True,
        deadline_ms: int = 30000,
    ) -> "Envelope":
        """工厂方法：由系统控制器调用，自动注入 message_id/trace_id/时间戳。

        Agent 不能直接 new Envelope()，必须走这个方法，确保协议字段由系统生成。
        """
        causality = None
        if parent_msg_id:
            causality = Causality(
                parent_message_id=parent_msg_id,
                step_id=step_id or "unknown",
            )
        trace = generate_trace_id(f"ticket_{ticket_id}" if ticket_id else "trace")
        return cls(
            trace_id=trace,
            ticket_id=ticket_id,
            type=msg_type,
            intent=intent,
            sender=sender,
            recipient=recipient,
            causality=causality,
            requires_response=requires_response,
            deadline_ms=deadline_ms,
        )

    def is_expired(self) -> bool:
        """检查消息是否过期（基于 TTL）。"""
        if not self.created_at:
            return False
        created = datetime.fromisoformat(self.created_at)
        elapsed = (datetime.now(timezone.utc) - created).total_seconds()
        return elapsed > self.policy.ttl_seconds
