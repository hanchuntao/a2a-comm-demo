# examples/ticket_workflow.py
"""完整工单流程演示：客服 → 质检 → 缺失事实 → 审批 → 执行。

运行方式：
    cd a2a-comm-demo
    python examples/ticket_workflow.py

LLM 模式：
    设置环境变量 LLM_API_KEY 后运行，Agent 将使用 LLM 生成/审查回复。
    $env:LLM_API_KEY="sk-xxx"; python examples/ticket_workflow.py

降级模式：
    未设置 LLM_API_KEY 时自动降级为内置规则逻辑，无需额外配置。
"""

import asyncio
import yaml
import os

from src.protocol.types import Intent
from src.protocol.message import Message
from src.routing.router import AgentRouter
from src.routing.publisher import BroadcastPublisher
from src.routing.subscriber import SubscriptionManager
from src.agents.support_agent import SupportAgent
from src.agents.quality_agent import QualityAgent
from src.observability.logger import MessageLogger


# ─── 加载配置 ───
# 优先从脚本所在目录推导项目根目录，失败时回退到当前工作目录
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)  # examples/ 的父目录即为项目根
CONFIG_PATH = os.path.join(PROJECT_ROOT, "config", "protocol_config.yaml")
config = {}
try:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
except FileNotFoundError:
    # 回退：尝试从当前工作目录查找
    fallback_path = os.path.join(os.getcwd(), "config", "protocol_config.yaml")
    try:
        with open(fallback_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print(f"[Warning] 配置文件未找到，使用默认配置")


# ─── 初始化基础设施 ───
router = AgentRouter()
publisher = BroadcastPublisher()
subscriber = SubscriptionManager()
logger = MessageLogger()


# ─── 注册 Agent ───
support = SupportAgent("support_agent", llm_config=config)
quality = QualityAgent("quality_agent", llm_config=config)

support.set_router(router)
quality.set_router(router)
router.register("support_agent", support.receive)
router.register("quality_agent", quality.receive)

# LLM 状态提示
if support.llm and support.llm.is_available:
    print(f"[Info] LLM 已就绪，model={support.llm.model}")
else:
    print("[Info] LLM 未配置（设置 LLM_API_KEY 环境变量以启用），使用规则降级模式")


# ─── 启动流程 ───
async def main():
    print()
    print("=" * 60)
    print("  Agent 间通信链路演示 — 工单质检流程")
    print("=" * 60)
    print("""
  ① SupportAgent 构造 ReviewRequest 消息（意图: REVIEW_REPLY_RISK）
     包含：回复草案、拟执行动作、已确认事实、缺失信息等
  ② SupportAgent → [Router] → QualityAgent（定向路由）
     Message.create_task_request(target_agent='quality_agent')
  ③ QualityAgent 接收消息，执行质检（LLM 或规则降级）
  ④ QualityAgent → [Router] → SupportAgent（回复路由）
     Message.create_task_result() → send_reply() → resolve_pending()
""")
    print("-" * 60)
    trigger = Message.create_event(
        ticket_id="T4821",
        intent=Intent.TICKET_RECEIVED,
    )
    await support.receive(trigger)
    print("-" * 60)
    print("  通信链路演示完成")
    print()


if __name__ == "__main__":
    asyncio.run(main())
