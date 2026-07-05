"""测试定向路由器。"""

import asyncio
import pytest
from src.routing.router import AgentRouter
from src.protocol.message import Message
from src.protocol.envelope import Sender
from src.protocol.types import Intent


@pytest.mark.asyncio
async def test_send_and_reply():
    router = AgentRouter()
    received = []

    async def handler(msg: Message):
        received.append(msg)
        # 模拟回复
        reply = Message.create_task_result(
            ticket_id=msg.envelope.ticket_id,
            intent=Intent.REVIEW_COMPLETED,
            sender=Sender(agent_id="test_agent", role="test"),
            payload={"result": "ok"},
            parent_msg_id=msg.message_id,
        )
        # 在实际框架中由 BaseAgent.send_reply 调用
        # 这里手动解析
        router.resolve_pending(reply)

    router.register("test_agent", handler)

    msg = Message.create_task_request(
        ticket_id="T001",
        intent=Intent.REVIEW_REPLY_RISK,
        sender=Sender(agent_id="caller", role="test"),
        target_agent="test_agent",
    )
    result = await router.send(msg)

    assert result.success
    assert len(received) == 1
    assert result.response.payload == {"result": "ok"}
