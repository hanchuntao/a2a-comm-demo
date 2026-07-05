# src/agents/base_agent.py
"""Agent 基类：提供 receive / send_reply 标准接口，内置 LLM 支持。"""

from src.protocol.message import Message


class BaseAgent:
    """所有 Agent 的基类。

    子类只需实现 process()，收发逻辑由基类处理。

    LLM 使用方式：
        if self.llm and self.llm.is_available:
            reply = self.llm.chat([...])
        未配置 API key 时 self.llm.is_available 为 False，子类应降级到规则逻辑。
    """

    def __init__(self, agent_id: str, llm_config: dict = None):
        self.agent_id = agent_id
        self._router = None
        self.llm = None

        # 可选初始化 LLM 客户端
        if llm_config:
            try:
                from src.llm.client import LLMClient
                self.llm = LLMClient.from_config(llm_config)
            except Exception:
                pass  # LLM 是可选依赖，初始化失败不影响 Agent 运行

    def set_router(self, router):
        """注入路由器（由框架在 register 时调用）。"""
        self._router = router

    async def receive(self, msg: Message):
        """接收消息入口。由路由器调用。"""
        intent = msg.envelope.intent.value if hasattr(msg.envelope.intent, 'value') else str(msg.envelope.intent)
        sender_id = msg.envelope.sender.agent_id
        print(f"[{self.agent_id}] 收到消息: intent={intent}, from={sender_id}")
        await self.process(msg)

    async def process(self, msg: Message):
        """处理消息。子类必须重写。"""
        raise NotImplementedError

    async def send_reply(self, reply: Message):
        """发送回复。自动解析 pending Future。"""
        if self._router:
            self._router.resolve_pending(reply)
