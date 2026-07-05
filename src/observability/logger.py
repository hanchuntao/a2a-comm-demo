# src/observability/logger.py
"""消息日志：按 trace_id 串联消息链。

为什么需要：
一次工单处理结束后的 trace 链比完整聊天记录更有调试价值。
它能回答：系统为什么进入审批、为什么没有发券、哪个事实阻塞了动作。
"""

import json
from datetime import datetime, timezone
from src.protocol.message import Message


class MessageLogger:
    """消息日志记录器。

    输出格式：每行一条 JSON（方便 grep 和导入 ELK）。
    """

    def __init__(self, log_file: str = "message_trace.jsonl"):
        self._log_file = log_file

    def log(self, msg: Message):
        """记录一条消息到日志。"""
        entry = {
            "message_id": msg.message_id,
            "trace_id": msg.trace_id,
            "ticket_id": msg.envelope.ticket_id,
            "type": msg.envelope.type.value,
            "intent": msg.envelope.intent.value,
            "sender": msg.envelope.sender.agent_id,
            "recipient": msg.envelope.recipient.agent_id,
            "parent": (
                msg.envelope.causality.parent_message_id
                if msg.envelope.causality else None
            ),
            "logged_at": datetime.now(timezone.utc).isoformat(),
        }
        with open(self._log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def replay_trace(trace_id: str, log_file: str = "message_trace.jsonl") -> list[dict]:
    """重放一条 trace 的所有消息（调试用）。"""
    chain = []
    with open(log_file, "r", encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            if entry.get("trace_id") == trace_id:
                chain.append(entry)
    return sorted(chain, key=lambda e: e["logged_at"])
