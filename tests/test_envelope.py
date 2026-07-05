"""测试信封生成与过期检查。"""

from src.protocol.envelope import Envelope, Sender, Recipient, generate_message_id
from src.protocol.types import MessageType, Intent, RecipientMode


def test_message_id_format():
    mid = generate_message_id()
    assert mid.startswith("msg_")
    assert len(mid) == 16  # msg_ + 12 hex chars


def test_create_envelope():
    env = Envelope.create(
        msg_type=MessageType.TASK_REQUEST,
        intent=Intent.REVIEW_REPLY_RISK,
        sender=Sender(agent_id="support_agent", role="support"),
        recipient=Recipient(mode=RecipientMode.DIRECT, agent_id="quality_agent"),
        ticket_id="T4821",
    )
    assert env.type == MessageType.TASK_REQUEST
    assert env.trace_id.startswith("ticket_T4821")


def test_envelope_not_expired():
    env = Envelope.create(
        msg_type=MessageType.EVENT,
        intent=Intent.TICKET_RECEIVED,
        sender=Sender(agent_id="system", role="system"),
        recipient=Recipient(mode=RecipientMode.BROADCAST),
    )
    assert not env.is_expired()
