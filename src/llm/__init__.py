# src/llm/__init__.py
"""LLM 接入层：OpenAI 兼容客户端 + 系统提示词模板。"""

from .client import LLMClient
from .prompts import QUALITY_REVIEW_SYSTEM, SUPPORT_REPLY_SYSTEM

__all__ = ["LLMClient", "QUALITY_REVIEW_SYSTEM", "SUPPORT_REPLY_SYSTEM"]
