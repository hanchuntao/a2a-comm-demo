# src/state/state_machine.py
"""工单状态机：控制通信触发时机。

这是"什么时候说"的工程实现。
每个状态定义了：进入时触发什么消息、哪些事件导致状态跳转。
"""

from enum import Enum, auto


class TicketState(Enum):
    """工单状态枚举。"""
    RECEIVED = auto()          # ticket.received
    CLASSIFIED = auto()        # intent.classified
    COLLECTING_FACTS = auto()  # facts.collected
    DRAFTED = auto()           # draft.created
    IN_REVIEW = auto()         # 质检中
    REVIEWED = auto()          # review.completed
    PENDING_APPROVAL = auto()  # 等待审批
    EXECUTING = auto()         # action.executed
    RESOLVED = auto()          # ticket.resolved


# 状态跳转时触发的消息类型
STATE_TRIGGERS = {
    TicketState.RECEIVED:          "ticket.received",
    TicketState.CLASSIFIED:        "intent.classified",
    TicketState.COLLECTING_FACTS:  "facts.collected",
    TicketState.DRAFTED:           "draft.created",
    TicketState.REVIEWED:          "review.completed",
    TicketState.EXECUTING:         "action.executed",
    TicketState.RESOLVED:          "ticket.resolved",
}


class TicketStateMachine:
    """工单状态机。

    职责：
    - 跟踪当前状态
    - 状态跳转时自动触发通信事件
    - 记录哪些消息阻塞了当前流程

    为什么状态机要控制通信时机：
    如果由 Agent 自行决定何时发消息，会出现两个极端：
    要么消息洪水（每个想法都通知），要么关键节点沉默（忘记通知）。
    """

    def __init__(self, ticket_id: str):
        self.ticket_id = ticket_id
        self.state = TicketState.RECEIVED
        self.blocked_by: list[str] = []      # 阻塞原因列表
        self.invalidated_messages: set[str] = set()  # 已失效的消息 ID

    def transition(self, new_state: TicketState) -> bool:
        """执行状态跳转，返回是否需要发送通信消息。"""
        self.state = new_state
        return new_state in STATE_TRIGGERS

    def get_required_message_type(self) -> str | None:
        """获取当前状态应发送的消息类型。"""
        return STATE_TRIGGERS.get(self.state)

    def block(self, reason: str):
        """阻塞当前流程。"""
        self.blocked_by.append(reason)

    def invalidate_message(self, message_id: str):
        """标记一条旧消息为失效（事实已过期）。"""
        self.invalidated_messages.add(message_id)

    def is_blocked(self) -> bool:
        return len(self.blocked_by) > 0
