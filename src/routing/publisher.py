# src/routing/publisher.py
"""广播发布：仅用于全局事件（工单关闭、政策更新、运行取消）。"""

import asyncio
from src.protocol.message import Message


class BroadcastPublisher:
    """广播发布者。

    为什么广播不传普通消息：所有 Agent 都能收到广播 → 上下文噪声。
    仅允许以下事件走广播：
    - ticket.closed / ticket.escalated
    - policy.version_changed
    - run.cancelled

    调用方式：
        await publisher.publish(msg)
    """

    def __init__(self):
        self._listeners: list[callable] = []  # 所有 Agent 的广播回调

    def subscribe(self, handler: callable):
        """注册广播监听。

        handler 签名：async def on_broadcast(msg: Message) -> None
        """
        self._listeners.append(handler)

    async def publish(self, msg: Message):
        """向所有注册的监听者广播消息。fire-and-forget。"""
        tasks = [handler(msg) for handler in self._listeners]
        await asyncio.gather(*tasks, return_exceptions=True)
