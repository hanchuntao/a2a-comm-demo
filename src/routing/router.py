# src/routing/router.py
"""定向消息路由：一对一发送，支持超时和回调。"""

import asyncio
import time
from dataclasses import dataclass, field
from src.protocol.message import Message


@dataclass
class RouteResult:
    """一次路由的结果。"""
    success: bool
    response: Message | None = None
    error: str = ""


class AgentRouter:
    """定向消息路由器。

    工作原理：
    1. 每个 Agent 注册时提供 receive 回调
    2. send() 根据 recipient.agent_id 找到目标 Agent 的回调并调用
    3. 如果 requires_response=True，等待目标返回（带超时）

    放在项目哪里：初始化时创建单例，所有 Agent 注册到它。
    """

    def __init__(self):
        self._routes: dict[str, callable] = {}  # agent_id → receive 回调
        self._pending: dict[str, asyncio.Future] = {}  # message_id → 等待响应的 Future

    def register(self, agent_id: str, handler: callable):
        """注册 Agent 的消息处理回调。

        handler 签名：async def handle(msg: Message) -> Message
        """
        self._routes[agent_id] = handler

    async def send(self, msg: Message) -> RouteResult:
        """发送定向消息，等待响应（如果 requires_response=True）。

        调用方式（调度器代码）：
            result = await router.send(msg)
            if result.success:
                print(result.response.payload.risk_level)
        """
        target = msg.envelope.recipient.agent_id
        sender_id = msg.envelope.sender.agent_id
        intent = msg.envelope.intent.value if hasattr(msg.envelope.intent, 'value') else str(msg.envelope.intent)

        if target not in self._routes:
            return RouteResult(success=False, error=f"Agent '{target}' not registered")

        handler = self._routes[target]

        if msg.envelope.requires_response:
            start = time.perf_counter()
            print(f"  [Router] {sender_id} → {target}: {intent}")
            # 创建 Future 用于接收响应
            future = asyncio.get_event_loop().create_future()
            self._pending[msg.message_id] = future
            try:
                # 把消息发给目标 Agent
                await handler(msg)
                # 等待响应，带超时
                deadline = msg.envelope.deadline_ms / 1000.0
                response = await asyncio.wait_for(future, timeout=deadline)
                elapsed_ms = (time.perf_counter() - start) * 1000
                print(f"  [Router] {target} → {sender_id}: {intent} (回复, {elapsed_ms:.1f}ms)")
                return RouteResult(success=True, response=response)
            except asyncio.TimeoutError:
                elapsed_ms = (time.perf_counter() - start) * 1000
                print(f"  [Router] {sender_id} → {target}: {intent} (超时, {elapsed_ms:.1f}ms)")
                return RouteResult(success=False, error="Timeout")
            finally:
                self._pending.pop(msg.message_id, None)
        else:
            # 不需要响应，fire-and-forget
            print(f"  [Router] {sender_id} → {target}: {intent} (fire-and-forget)")
            await handler(msg)
            return RouteResult(success=True)

    def resolve_pending(self, response: Message):
        """当 Agent 返回结果时，解析对应的 pending Future。

        由 Agent 基类在 send(reply) 时自动调用。
        """
        parent_id = response.envelope.causality.parent_message_id if response.envelope.causality else ""
        future = self._pending.get(parent_id)
        if future and not future.done():
            future.set_result(response)
