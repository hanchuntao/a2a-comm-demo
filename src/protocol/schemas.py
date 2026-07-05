# src/protocol/schemas.py
"""各业务场景的 Payload 定义。Agent 填内容，Pydantic 做校验。"""

from pydantic import BaseModel, Field
from .types import RiskLevel, ApprovalResult


# ─── 3.1 确认事实 ───
class ConfirmedFact(BaseModel):
    """一条已确认的事实。

    为什么需要 source 和 observed_at：
    - source：出问题时能追踪到哪个 API 返回的
    - observed_at：外部状态变化时能判断事实是否过期
    """
    key: str                        # 事实名，如 "delay_days"
    value: str | int | float        # 事实值
    source: str                     # 来源：order_api / ticket_history / policy_db
    observed_at: str                # ISO 8601 时间戳


# ─── 3.2 拟执行动作 ───
class ProposedAction(BaseModel):
    """Agent 拟执行的动作。

    为什么草案和动作分开：
    - draft_reply 是给用户看的文本
    - proposed_actions 是系统内部决策
    混在一起会导致执行 Agent 把"建议"当成"指令"。
    """
    action: str                     # 动作名，如 "check_compensation_eligibility"
    risk_level: RiskLevel = RiskLevel.MEDIUM
    params: dict = Field(default_factory=dict)


# ─── 3.3 质检复核请求 ───
class ReviewRequestPayload(BaseModel):
    """客服 Agent → 质检 Agent：请复核此回复草案的风险。

    使用场景：客服生成回复后，在发给用户之前先送给质检审查。
    """
    draft_reply: str                           # 给用户的回复文本草案
    proposed_actions: list[ProposedAction]     # 拟执行的系统动作
    confirmed_facts: list[ConfirmedFact]       # 当前已知确认事实
    evidence_refs: list[str] = Field(          # 证据引用（可回查）
        default_factory=list,
        description="格式：policy:shipping_delay:v18 或 ticket_note:T4821:2026-06-22"
    )
    missing_facts: list[str] = Field(          # 当前缺失的条件
        default_factory=list,
        description="如：是否已发放过补偿"
    )
    required_output_schema: str = "quality_review_result.v1"


# ─── 3.4 阻塞问题 ───
class BlockingIssue(BaseModel):
    """一个阻塞条件：导致当前动作无法继续的原因。"""
    code: str          # 错误码，如 "MISSING_COMPENSATION_HISTORY"
    message: str       # 人类可读说明


# ─── 3.5 质检复核结果 ───
class ReviewResultPayload(BaseModel):
    """质检 Agent → 调度器：复核结果。

    为什么需要 allowed_next_actions 和 forbidden_next_actions：
    - 这不是"建议"，而是"指令"
    - 调度器据此驱动/阻止后续 Agent 的行为
    """
    risk_level: RiskLevel
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    blocking_issues: list[BlockingIssue] = Field(default_factory=list)
    allowed_next_actions: list[str] = Field(default_factory=list)
    forbidden_next_actions: list[str] = Field(default_factory=list)
    review_summary: str


# ─── 3.6 缺失事实请求 ───
class MissingFactRequestPayload(BaseModel):
    """质检 Agent → 执行 Agent：请补充缺失事实。"""
    missing_fact: str              # 缺失的事实名
    reason: str                    # 为什么需要这个事实
    preferred_tool: str            # 推荐使用的查询工具
    blocks: list[str]              # 被阻塞的动作列表


# ─── 3.7 事实失效通知 ───
class FactInvalidatedPayload(BaseModel):
    """外部状态变化 → 所有相关 Agent：你的事实已过期。"""
    fact_key: str                  # 过期的事实名
    old_value: str                 # 旧值
    new_value: str                 # 新值
    invalidates_messages: list[str]  # 受影响的消息 ID 列表
    required_action: str           # 需要执行的补救动作


# ─── 3.8 审批决策 ───
class ApprovalDecisionPayload(BaseModel):
    """审批 Agent → 执行 Agent：授权/拒绝/附条件。"""
    decision: ApprovalResult
    reason: str = ""
    conditions: list[str] = Field(default_factory=list)  # conditional 时的条件
    authorized_actions: list[str] = Field(default_factory=list)
    expires_at: str | None = None  # 授权过期时间


# ─── 3.9 副作用动作预览 ───
class ActionPreviewPayload(BaseModel):
    """执行 Agent → 审批 Agent：执行前预览。"""
    action: str                    # 即将执行的动作
    target: str                    # 动作目标（订单号/用户ID）
    params: dict                   # 动作参数
    impact_preview: str            # 影响范围说明
    risk_level: RiskLevel


# ─── 3.10 超时通知 ───
class TimeoutPayload(BaseModel):
    """调度器 → 相关 Agent：某任务超时。"""
    task_id: str
    waiting_for: str               # 等谁（agent_id）
    elapsed_ms: int
    fallback: str                  # 降级路径
