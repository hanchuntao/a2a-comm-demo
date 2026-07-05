# src/routing/subscriber.py
"""订阅管理 + 字段投影：按条件过滤 + 按权限裁剪。"""

from dataclasses import dataclass, field
from src.protocol.message import Message
from src.security.projection import project_fields


@dataclass
class Subscription:
    """一个订阅规则。

    来自原始文档的 JSON 结构，这里用 dataclass 承载：
    {
      "subscriber": "approval_agent",
      "topics": ["action.proposed", "risk.escalated"],
      "filters": {"risk_level": ["high"], "amount_gte": 10000},
      "projection": ["ticket_id", "proposed_action", "risk_level"]
    }
    """
    subscriber: str                   # 订阅者 agent_id
    topics: list[str]                 # 关心的 Topic 列表
    filters: dict = field(default_factory=dict)     # 过滤条件
    projection: list[str] = field(default_factory=list)  # 允许查看的字段


class SubscriptionManager:
    """订阅管理器。

    工作流程：
    1. Agent 调用 subscribe() 注册订阅规则
    2. 当新消息到达，调用 dispatch() 匹配规则
    3. 匹配成功 → 执行字段投影 → 推送给订阅者

    调用方式：
        manager.subscribe(Subscription(
            subscriber="approval_agent",
            topics=["action.proposed"],
            filters={"risk_level": ["high"]},
            projection=["ticket_id", "proposed_action", "risk_level"],
        ))
    """

    def __init__(self):
        self._subscriptions: list[Subscription] = []
        self._handlers: dict[str, callable] = {}  # agent_id → 推送回调

    def register_handler(self, agent_id: str, handler: callable):
        """注册 Agent 的消息推送回调。"""
        self._handlers[agent_id] = handler

    def subscribe(self, sub: Subscription):
        """注册订阅规则。"""
        self._subscriptions.append(sub)

    def _matches(self, sub: Subscription, msg: Message) -> bool:
        """判断消息是否匹配订阅规则。"""
        # Topic 匹配：消息 type 或 intent 在 topics 中
        msg_topics = {msg.envelope.type.value, msg.envelope.intent.value}
        if not msg_topics.intersection(set(sub.topics)):
            return False

        # Filter 匹配：如果是 dict payload，检查字段值
        payload = msg.payload
        if isinstance(payload, dict):
            for key, expected in sub.filters.items():
                actual = payload.get(key)
                if isinstance(expected, list) and actual not in expected:
                    return False
                elif isinstance(expected, (int, float)) and actual < expected:
                    return False

        return True

    async def dispatch(self, msg: Message):
        """将消息匹配订阅规则并推送。"""
        for sub in self._subscriptions:
            if not self._matches(sub, msg):
                continue
            # 字段投影：裁剪 payload 到只含 projection 指定的字段
            projected = msg
            if sub.projection and isinstance(msg.payload, dict):
                clipped_payload = project_fields(msg.payload, sub.projection)
                projected = msg.model_copy()
                projected.payload = clipped_payload
            # 推送给订阅者
            handler = self._handlers.get(sub.subscriber)
            if handler:
                await handler(projected)
