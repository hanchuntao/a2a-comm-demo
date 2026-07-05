# src/protocol/types.py
"""所有枚举类型定义。放在最前面，因为后面所有模块都依赖它。"""

from enum import Enum


class MessageType(str, Enum):
    """消息类型 — 决定接收方如何处理这条消息。"""
    TASK_REQUEST    = "task.request"      # 请求另一个 Agent 执行任务
    TASK_RESULT     = "task.result"       # 返回任务执行结果
    EVENT           = "event"             # 状态变化通知
    ACTION_PREVIEW  = "action.preview"    # 副作用动作执行前的预览
    ACTION_RESULT   = "action.result"     # 副作用动作执行后的结果
    APPROVAL_DECISION = "approval.decision"  # 审批决定
    TASK_CANCELLED  = "task.cancelled"    # 任务取消


class Intent(str, Enum):
    """意图 — 说明发送方希望接收方完成什么。"""
    REVIEW_REPLY_RISK    = "review_reply_risk"
    COLLECT_MISSING_FACT = "collect_missing_fact"
    FACT_INVALIDATED     = "fact_invalidated"
    TASK_TIMED_OUT       = "task.timed_out"
    CLASSIFY_INTENT      = "intent.classified"
    TICKET_RECEIVED      = "ticket.received"
    DRAFT_CREATED        = "draft.created"
    REVIEW_COMPLETED     = "review.completed"
    ACTION_EXECUTED      = "action.executed"
    TICKET_RESOLVED      = "ticket.resolved"


class RiskLevel(str, Enum):
    LOW    = "low"
    MEDIUM = "medium"
    HIGH   = "high"


class Visibility(str, Enum):
    INTERNAL = "internal"   # 仅系统内部 Agent 可见
    EXTERNAL = "external"   # 可对外部系统暴露


class Sensitivity(str, Enum):
    NORMAL      = "normal"
    SENSITIVE   = "sensitive"
    CONFIDENTIAL = "confidential"


class RecipientMode(str, Enum):
    DIRECT    = "direct"     # 定向发送
    BROADCAST = "broadcast"  # 广播
    SUBSCRIBE = "subscribe"  # 订阅推送


class ApprovalResult(str, Enum):
    GRANTED          = "granted"
    DENIED           = "denied"
    CONDITIONAL      = "conditional"  # 附条件通过
