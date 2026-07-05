# src/llm/client.py
"""LLM 客户端：支持 OpenAI 兼容接口。"""

import os
from openai import OpenAI


class LLMClient:
    """OpenAI 兼容 LLM 客户端。

    用法：
        # 方式 1：直接传参
        client = LLMClient(
            base_url="https://api.openai.com/v1",
            api_key="sk-xxx",
            model="gpt-4o-mini",
        )

        # 方式 2：从配置文件创建
        client = LLMClient.from_config(config_dict)

        # 调用
        reply = client.chat([
            {"role": "system", "content": "你是一个助手"},
            {"role": "user", "content": "你好"},
        ])
    """

    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        model: str = "gpt-4o-mini",
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ):
        self.base_url = base_url
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = None

        if self.api_key:
            self._client = OpenAI(base_url=self.base_url, api_key=self.api_key)

    @property
    def is_available(self) -> bool:
        """检查 LLM 客户端是否可用（已配置 API key）。"""
        return self._client is not None

    def chat(self, messages: list[dict]) -> str:
        """发送对话请求，返回回复文本。

        Raises:
            ValueError: API key 未配置时抛出，调用方应捕获并降级。
        """
        if not self._client:
            raise ValueError(
                "LLM API key 未配置。设置环境变量 LLM_API_KEY 后重试，"
                "或在创建 LLMClient 时传入 api_key。"
            )

        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        return response.choices[0].message.content

    @classmethod
    def from_config(cls, config: dict) -> "LLMClient":
        """从配置字典创建 LLMClient。

        配置示例：
            config = {
                "llm": {
                    "provider": "openai_compatible",
                    "base_url": "https://api.openai.com/v1",
                    "api_key": "${LLM_API_KEY}",
                    "model": "gpt-4o-mini",
                    "temperature": 0.1,
                    "max_tokens": 2048,
                }
            }
        """
        llm_cfg = config.get("llm", {})
        api_key = llm_cfg.get("api_key", "")

        # 解析 ${ENV_VAR} 格式的环境变量引用
        if api_key.startswith("${") and api_key.endswith("}"):
            env_var = api_key[2:-1]
            api_key = os.environ.get(env_var, "")

        return cls(
            base_url=llm_cfg.get("base_url", "https://api.openai.com/v1"),
            api_key=api_key,
            model=llm_cfg.get("model", "gpt-4o-mini"),
            temperature=llm_cfg.get("temperature", 0.1),
            max_tokens=llm_cfg.get("max_tokens", 2048),
        )
