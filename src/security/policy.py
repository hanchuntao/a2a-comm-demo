# src/security/policy.py
"""消息安全策略校验器。"""

from src.protocol.message import Message
from src.protocol.types import Sensitivity, Visibility


def validate_policy(msg: Message) -> tuple[bool, str]:
    """校验消息的安全策略。

    返回值：(是否通过, 失败原因)

    检查项：
    1. CONFIDENTIAL 消息不能走广播
    2. 过期消息自动拦截
    """
    if msg.envelope.is_expired():
        return False, f"Message {msg.message_id} expired"

    if (
        msg.envelope.policy.sensitivity == Sensitivity.CONFIDENTIAL
        and msg.envelope.recipient.mode.value == "broadcast"
    ):
        return False, "CONFIDENTIAL messages cannot be broadcast"

    return True, "OK"
