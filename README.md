---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: 41b1ca04b8a988d8362f0617c7907a58_6528964b77c111f1a8895254002afed2
    ReservedCode1: NsxLapMdEWiv4zC3SRT1OfQyFhenHH8yapQyLfq5PTMkNm8EBG9nuUSaUblRQcygKGsE3odq+zBe1x1+wj2WZ1qTffoRsL1ZofahhPX3i0Fvbx4L4wtoyFt5voDF7/uk/pdmtGGRT6QAdYaQMPlpbBflqKu9LrCBOeidfofPahuEinepxSPdFpGvmSM=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: 41b1ca04b8a988d8362f0617c7907a58_6528964b77c111f1a8895254002afed2
    ReservedCode2: NsxLapMdEWiv4zC3SRT1OfQyFhenHH8yapQyLfq5PTMkNm8EBG9nuUSaUblRQcygKGsE3odq+zBe1x1+wj2WZ1qTffoRsL1ZofahhPX3i0Fvbx4L4wtoyFt5voDF7/uk/pdmtGGRT6QAdYaQMPlpbBflqKu9LrCBOeidfofPahuEinepxSPdFpGvmSM=
---



# Agent Protocol

Agent 间通信协议参考实现 —— 基于发布/订阅模式的多 Agent 协作框架，支持 LLM 驱动决策与规则降级双路径。

## 架构概览

```
User → Orchestrator → SupportAgent (生成回复草案)
                    → QualityAgent (质检，输出 LOW/MEDIUM/HIGH 风险等级)
                         ├── LOW    → ExecutionAgent (直接执行)
                         ├── MEDIUM → ExecutionAgent (补充事实) → QualityAgent (复检)
                         └── HIGH   → ApprovalAgent (审批) → ExecutionAgent (执行)
```

核心设计原则：

- **协议优先**：所有 Agent 通过标准化 Message/Envelope 通信，松耦合可替换
- **LLM 优先 + 规则降级**：配置 LLM_API_KEY 时走 LLM 决策，未配置时自动降级为内置规则
- **安全分级**：高风险操作自动触发审批流，中低风险可配置免审批

## 环境要求

- Python **3.10+**
- 依赖：`pydantic>=2.0`, `pyyaml`, `openai>=1.0`（LLM 可选）

## 安装

```bash
cd a2a-comm-demo
pip install -r requirements.txt
pip install -e .
```

`pip install -e .` 以可编辑模式安装项目，使 `src` 包加入 Python 路径，后续所有示例可直接运行。

## 项目结构

```
a2a-comm-demo/
├── config/
│   └── protocol_config.yaml      # 全局配置（LLM、工作流、Agent 订阅）
├── examples/
│   ├── ticket_workflow.py        # 简单两 Agent 流程（Support → Quality）
│   └── full_workflow.py          # 完整五 Agent 协作链路
├── src/
│   ├── agents/
│   │   ├── base_agent.py         # Agent 基类（LLM 初始化、路由注册）
│   │   ├── support_agent.py      # 客服 Agent：生成回复草案 & 确认事实
│   │   ├── quality_agent.py      # 质检 Agent：审核回复，输出风险等级
│   │   ├── approval_agent.py     # 审批 Agent：按阈值分级审批高风险操作
│   │   ├── execution_agent.py    # 执行 Agent：执行任务操作（查政策/发通知等）
│   │   └── orchestrator.py       # 调度器：编排完整工单处理链路
│   ├── llm/
│   │   ├── client.py             # OpenAI 兼容 LLM 客户端
│   │   └── prompts.py            # 系统提示词模板
│   ├── protocol/
│   │   ├── types.py              # 核心类型定义（Intent, RiskLevel, MessageType 等）
│   │   ├── envelope.py           # 消息信封（过期检测、发送者/接收者）
│   │   ├── message.py            # Message 构建器
│   │   ├── schemas.py            # Payload Schema 定义
│   │   └── version.py            # Schema 版本兼容检查
│   ├── routing/
│   │   ├── router.py             # AgentRouter：定向消息路由
│   │   ├── subscriber.py         # SubscriptionManager：话题订阅匹配
│   │   └── publisher.py          # BroadcastPublisher：广播发布
│   ├── security/
│   │   ├── policy.py             # 可见性/敏感度策略
│   │   └── projection.py         # 字段投影过滤
│   ├── state/
│   │   ├── state_machine.py      # 工单状态机
│   │   └── fact_store.py         # 事实存储器
│   └── observability/
│       ├── logger.py             # 消息日志记录
│       └── evaluator.py          # 评测器
└── tests/
    ├── test_envelope.py          # 信封生成与过期检测
    ├── test_router.py            # 定向路由
    ├── test_subscriber.py        # 订阅匹配与字段投影
    └── test_state_machine.py     # 工单状态机
```

## 快速开始

### 运行简单示例（2 Agent）

```bash
python examples/ticket_workflow.py
```

输出示例：

```
[Info] LLM 未配置（设置 LLM_API_KEY 环境变量以启用），使用规则降级模式

============================================================
  Agent 间通信链路演示 — 工单质检流程
============================================================

  ① SupportAgent 构造 ReviewRequest 消息（意图: REVIEW_REPLY_RISK）
     包含：回复草案、拟执行动作、已确认事实、缺失信息等
  ② SupportAgent → [Router] → QualityAgent（定向路由）
     Message.create_task_request(target_agent='quality_agent')
  ③ QualityAgent 接收消息，执行质检（LLM 或规则降级）
  ④ QualityAgent → [Router] → SupportAgent（回复路由）
     Message.create_task_result() → send_reply() → resolve_pending()

------------------------------------------------------------
[support_agent] 收到消息: intent=ticket.received, from=system
[Router] support_agent → quality_agent: review_reply_risk
[quality_agent] 收到消息: intent=review_reply_risk, from=support_agent
[Router] quality_agent → support_agent: review_reply_risk (回复, 耗时 0.3ms)
[SupportAgent] 质检结果: risk=RiskLevel.LOW
  阻塞: []
  允许: ['send_safe_reply']
  禁止: []
------------------------------------------------------------
  通信链路演示完成
```
> 以上为规则降级模式（未配置 LLM_API_KEY）的输出。配置 LLM 后，SupportAgent 将生成更丰富的回复草案，QualityAgent 会输出详细的质检报告。

### 运行完整多 Agent 协作

```bash
python examples/full_workflow.py
```

展示 Orchestrator 串联 SupportAgent → QualityAgent → ApprovalAgent → ExecutionAgent 的完整工单处理链路。

输出示例：

```
============================================================
  Agent Protocol - 完整多 Agent 协作工作流演示
============================================================

[Setup] Agent 实例已创建
  LLM 状态: 未配置（规则降级）

[Setup] 路由注册完成

------------------------------------------------------------
[用户] 提交工单 T4821
------------------------------------------------------------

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


[orchestrator] 收到消息: intent=ticket.received, from=system

[Orchestrator] 启动工单处理: T4821
[Orchestrator] 阶段1: 意图分类完成
[Orchestrator] 阶段2: 请求客服生成回复草案（含质检）
[Router] orchestrator → support_agent: draft.created
[support_agent] 收到消息: intent=draft.created, from=orchestrator
[Router] support_agent → quality_agent: review_reply_risk
[quality_agent] 收到消息: intent=review_reply_risk, from=support_agent
[Router] quality_agent → support_agent: review_reply_risk (回复, 耗时 0.2ms)
[SupportAgent] 质检结果: risk=RiskLevel.LOW
  阻塞: []
  允许: ['send_safe_reply']
  禁止: []
[Router] support_agent → orchestrator: draft.created (回复, 耗时 0.4ms)
[Orchestrator] 质检完成: risk=RiskLevel.LOW
  [Orchestrator] 低风险，直接执行: ['send_safe_reply']
[Router] orchestrator → execution_agent: review_reply_risk
[execution_agent] 收到消息: intent=review_reply_risk, from=orchestrator
[Router] execution_agent → orchestrator: review_reply_risk (回复, 耗时 0.1ms)
  [Orchestrator] 执行完成: 安全回复已发送（低风险，无需审批）

[Orchestrator] 工单 T4821 处理完成


============================================================
  工单 T4821 处理完成
============================================================

工作流链路回顾：
  user → Orchestrator → SupportAgent (生成草案)
                      → QualityAgent (质检)
                      → ExecutionAgent (查询政策)
                      → ExecutionAgent (更新状态)


组件状态：
  Orchestrator   ✓ 已实现 — 编排 Support/Quality/Approval/Execution
  SupportAgent   ✓ 已实现 — LLM 生成 + 规则降级
  QualityAgent   ✓ 已实现 — LLM 质检 + 规则降级
  ApprovalAgent  ✓ 已实现 — LLM 审批 + 规则降级
  ExecutionAgent ✓ 已实现 — LLM 执行 + 规则降级
```
> 以上为规则降级模式输出。配置 LLM_API_KEY 后各 Agent 将由 LLM 驱动，输出更丰富。

### 运行测试

```bash
pytest tests/ -v
```

包含 4 个测试文件，覆盖信封、路由、订阅匹配、状态机。

## LLM 配置

LLM 为**可选依赖**。设置环境变量 `LLM_API_KEY` 后，所有 Agent 自动切换到 LLM 驱动模式。

```bash
# PowerShell
$env:LLM_API_KEY="sk-xxx"
python examples/ticket_workflow.py

# CMD
set LLM_API_KEY=sk-xxx
python examples/ticket_workflow.py
```

配置文件 `config/protocol_config.yaml` 中的 LLM 相关项：

```yaml
llm:
  provider: "openai_compatible"
  base_url: "https://api.openai.com/v1"  # 可改为本地/私有模型地址
  api_key: "${LLM_API_KEY}"               # 从环境变量读取
  model: "gpt-4o-mini"
  temperature: 0.1
  max_tokens: 2048
```

支持的 LLM 提供商：任何兼容 OpenAI API 接口的服务（OpenAI、Azure OpenAI、vLLM、Ollama、LocalAI 等）。

## 新增自定义 Agent

1. **创建 Agent 文件**，继承 `BaseAgent`：

```python
# src/agents/my_agent.py
from .base_agent import BaseAgent
from ..protocol.message import Message

class MyAgent(BaseAgent):
    async def process(self, msg: Message):
        # LLM 决策（如果可用）
        if self.llm and self.llm.is_available:
            return await self._llm_process(msg)
        # 规则降级
        return await self._rule_process(msg)
```

2. **注册订阅**：在 `config/protocol_config.yaml` 的 `agents` 列表中配置 `subscriptions`。

3. **注册路由**：

```python
from src.agents.my_agent import MyAgent

agent = MyAgent("my_agent", llm_config=config)
agent.set_router(router)
router.register("my_agent", agent.receive)
```

所有 Agent 遵循统一的 `async def receive(self, msg: Message)` 入口和 `async def process(self, msg: Message)` 处理接口。

## 生产环境升级路线图

当前项目成熟度：**Demo / PoC 级别**（协议设计完整度 85%，系统工程基础设施待补充）。

| 阶段 | 目标 | 关键任务 |
|------|------|----------|
| **阶段一：核心补齐** | Agent 体系完整 | ✅ ExecutionAgent、ApprovalAgent、Orchestrator 已实现 |
| **阶段二：工程加固** | 生产可用 | 持久化存储（替代全内存）、配置热加载、错误重试与幂等、容器化部署 |
| **阶段三：可观测+安全** | 生产可控 | 认证与加密（TLS/API Key）、指标采集（Prometheus）、审计日志、消息持久化与重放 |
| **阶段四：性能+运维** | 生产稳定 | 水平扩展、消息队列解耦（Redis/RabbitMQ）、灰度发布、SLA 监控告警 |

## 许可证

MIT License
