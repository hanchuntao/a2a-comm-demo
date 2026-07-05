"""测试订阅匹配与字段投影。"""

import pytest
from src.routing.subscriber import SubscriptionManager, Subscription


@pytest.mark.asyncio
async def test_subscription_filters():
    manager = SubscriptionManager()
    delivered = []

    async def handler(msg):
        delivered.append(msg)

    manager.register_handler("approval_agent", handler)

    manager.subscribe(Subscription(
        subscriber="approval_agent",
        topics=["action.preview"],
        filters={"risk_level": ["high"]},
        projection=["ticket_id", "risk_level"],
    ))

    # 构造一条匹配的消息
    from src.protocol.message import Message
    from src.protocol.envelope import Envelope, Sender, Recipient
    from src.protocol.types import MessageType, Intent, RecipientMode

    env = Envelope(
        message_id="msg_test_001",
        type=MessageType.ACTION_PREVIEW,
        intent=Intent.REVIEW_REPLY_RISK,  # 使用已有 intent 测试
        sender=Sender(agent_id="exec", role="execution"),
        recipient=Recipient(mode=RecipientMode.SUBSCRIBE),
    )
    msg = Message(envelope=env, payload={
        "ticket_id": "T001",
        "risk_level": "high",
        "user_profile": "SHOULD_NOT_APPEAR",
        "action_type": "refund",
    })
    await manager.dispatch(msg)

    assert len(delivered) == 1
    # 投影应裁剪掉 user_profile
    assert "user_profile" not in delivered[0].payload
    assert "ticket_id" in delivered[0].payload
