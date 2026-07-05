#!/usr/bin/env python3
# examples/full_workflow.py
"""完整的多 Agent 协作链路演示。

展示 Orchestrator 如何串联 SupportAgent → QualityAgent →
[ApprovalAgent →] ExecutionAgent 的完整工单处理流程。

用法：
    cd a2a-comm-demo
    python examples/full_workflow.py

LLM 可选：设置 LLM_API_KEY 环境变量启用 LLM 决策，否则使用规则降级。
"""

import asyncio
import yaml
import os
import sys

# 将项目根目录加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agents.base_agent import BaseAgent
from src.agents.support_agent import SupportAgent
from src.agents.quality_agent import QualityAgent
from src.agents.approval_agent import ApprovalAgent
from src.agents.execution_agent import ExecutionAgent
from src.agents.orchestrator import Orchestrator
from src.protocol.message import Message
from src.protocol.types import Intent, MessageType


def load_config(config_path: str) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def print_banner():
    print("\n" + "=" * 60)
    print("  Agent Protocol - 完整多 Agent 协作工作流演示")
    print("=" * 60)
    print()


async def run_simple_workflow(config: dict):
    """运行一个简单但完整的工单处理工作流。"""

    # ─── 1. 初始化 Agent ───
    llm_config = config.get("llm")

    support = SupportAgent("support_agent", llm_config)
    quality = QualityAgent("quality_agent", llm_config)
    approval = ApprovalAgent("approval_agent", llm_config)
    execution = ExecutionAgent("execution_agent", llm_config)
    orchestrator = Orchestrator("orchestrator", llm_config)

    print("[Setup] Agent 实例已创建")
    print(f"  LLM 状态: {'已启用' if support.llm and support.llm.is_available else '未配置（规则降级）'}")
    print()

    # ─── 2. 设置路由器并注册 ───
    from src.routing.router import AgentRouter

    router = AgentRouter()

    # 关键：set_router 必须在 register 之前
    support.set_router(router)
    quality.set_router(router)
    approval.set_router(router)
    execution.set_router(router)
    orchestrator.set_router(router)

    router.register("support_agent", support.receive)
    router.register("quality_agent", quality.receive)
    router.register("approval_agent", approval.receive)
    router.register("execution_agent", execution.receive)
    router.register("orchestrator", orchestrator.receive)

    print("[Setup] 路由注册完成")
    print()

    # ─── 3. 模拟用户提交工单 ───
    ticket_id = "T4821"

    print("-" * 60)
    print(f"[用户] 提交工单 {ticket_id}")
    print("-" * 60)
    print("""
  Agent 间通信链路（Orchestrator 编排）:
  ┌─────────────────────────────────────────────────────────┐
  │ ① Orchestrator → [Router] → SupportAgent                │
  │    意图: DRAFT_CREATED                                  │
  │    内容: 用户问题描述（物流延迟、要求补偿等）              │
  │                                                         │
  │ ② SupportAgent 生成回复草案，构造 ReviewRequest          │
  │    意图: REVIEW_REPLY_RISK                              │
  │                                                         │
  │ ③ SupportAgent → [Router] → QualityAgent（内部调用质检）  │
  │    将草案路由到质检 Agent，等待风险审查结果               │
  │                                                         │
  │ ④ QualityAgent → [Router] → SupportAgent（质检结果回复）  │
  │    返回 risk=RiskLevel.LOW / MEDIUM / HIGH               │
  │                                                         │
  │ ⑤ SupportAgent → [Router] → Orchestrator（总回复）       │
  │    意图: REVIEW_COMPLETED                               │
  │    内容: 携带完整质检结果                                 │
  │                                                         │
  │ ⑥ Orchestrator 根据风险等级分叉处理:                      │
  │    LOW    → ExecutionAgent 直接执行                      │
  │    MEDIUM → ExecutionAgent 补充事实 → 执行               │
  │    HIGH   → ApprovalAgent 审批 → ExecutionAgent 执行     │
  └─────────────────────────────────────────────────────────┘
""")
    print()

    # 发送 ticket.received 事件到 orchestrator
    ticket_event = Message.create_event(
        ticket_id=ticket_id,
        intent=Intent.TICKET_RECEIVED,
        payload={
            "customer_id": "C1001",
            "issue": "物流延迟4天，要求补偿",
            "product": "订单#550e8400-e29b-41d4-a716-446655440000",
            "priority": "normal",
            "channel": "app",
        },
    )

    # Orchestrator 接收事件，启动完整工作流
    await orchestrator.receive(ticket_event)

    # 等待所有异步任务完成
    await asyncio.sleep(0.5)

    # ─── 4. 输出汇总 ───
    print("\n" + "=" * 60)
    print(f"  工单 {ticket_id} 处理完成")
    print("=" * 60)
    print("""
工作流链路回顾：
  user → Orchestrator → SupportAgent (生成草案)
                      → QualityAgent (质检)
                      → ExecutionAgent (查询政策)
                      → ExecutionAgent (更新状态)
""")

    print("""
组件状态：
  Orchestrator   ✓ 已实现 — 编排 Support/Quality/Approval/Execution
  SupportAgent   ✓ 已实现 — LLM 生成 + 规则降级
  QualityAgent   ✓ 已实现 — LLM 质检 + 规则降级
  ApprovalAgent  ✓ 已实现 — LLM 审批 + 规则降级
  ExecutionAgent ✓ 已实现 — LLM 执行 + 规则降级
""")


async def main():
    print_banner()

    config_path = os.path.join(
        os.path.dirname(__file__), "..", "config", "protocol_config.yaml"
    )
    config = load_config(config_path)

    await run_simple_workflow(config)


if __name__ == "__main__":
    asyncio.run(main())
