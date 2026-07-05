# src/agents/execution_agent.py
"""执行 Agent：执行任务请求，返回执行结果。支持 LLM + 规则降级。

职责：
- 接收 task.request（查询补偿历史、查政策等）和 task.cancelled
- 执行后返回 task.result
- 高风险动作执行前发送 action.preview 给审批 Agent
"""

import json
from datetime import datetime, timezone

from .base_agent import BaseAgent
from src.protocol.message import Message
from src.protocol.types import Intent, RiskLevel, MessageType
from src.protocol.envelope import Sender
from src.protocol.schemas import ActionPreviewPayload


# ─── 执行 Agent 的 LLM 提示词 ───
EXECUTION_SYSTEM = """你是一个多 Agent 系统中的执行层。你的职责是接收任务请求，查询或执行操作，返回结构化结果。

你可以执行以下操作：
1. **query_compensation_history**：查询用户的补偿历史记录
2. **check_policy**：查询当前生效的补偿/延迟政策
3. **query_order_status**：查询订单当前状态
4. **update_ticket_status**：更新工单状态（如"待补偿"、"已解决"）
5. **send_notification**：向用户发送通知
6. **send_safe_reply**：发送无需审批的安全回复（低风险，直接执行）
7. **promise_coupon**：承诺发放优惠券/补偿券
8. **close_ticket**：关闭工单

对于高风险操作（退款、发券、关单、改派、发送通知、promise_coupon、close_ticket），在执行前必须先生成 ActionPreview，等待审批通过后再执行。

请返回 JSON：
{
    "action": "执行的动作名",
    "result": {"key": "value", ...},
    "new_facts": [{"key": "事实名", "value": "事实值", "source": "数据来源"}],
    "risk_level": "low|medium|high",
    "needs_approval": true/false,
    "summary": "一句话执行总结"
}

只返回有效的 JSON。"""


class ExecutionAgent(BaseAgent):
    """执行 Agent：LLM 执行 + 规则降级。

    订阅 topics: task.request, task.cancelled
    """

    # 模拟数据存储（规则降级时使用）
    _mock_compensation_db = {
        "T4821": {"has_previous": False, "last_amount": 0},
        "T5000": {"has_previous": True, "last_amount": 20},
    }
    _mock_policies = {
        "shipping_delay": {
            "version": "v18",
            "max_compensation": 50,
            "eligible_delay_days": 3,
            "promotion_exception": True,  # 大促顺延规则
        }
    }
    _mock_orders = {
        "T4821": {"status": "shipped", "delay_days": 4, "is_promotion": False},
    }

    async def process(self, msg: Message):
        intent = msg.envelope.intent
        ticket_id = msg.envelope.ticket_id
        from_agent = msg.envelope.sender.agent_id

        # 处理取消消息
        if msg.envelope.type == MessageType.TASK_CANCELLED:
            await self._handle_cancellation(msg)
            return

        payload = msg.payload
        action_name = ""
        if isinstance(payload, dict):
            action_name = payload.get("action", payload.get("missing_fact", "unknown"))

        # 收消息日志
        print(f"┌─ [ExecutionAgent] ─────────────────────────────")
        print(f"│ 收到消息: intent=REVIEW_REPLY_RISK, from={from_agent}")
        print(f"│ 工单: {ticket_id}, 动作: {action_name}")

        result = None

        # ─── 路径 1：LLM 执行 ───
        if self.llm and self.llm.is_available:
            try:
                print(f"├─ 分析中...")
                print(f"│ LLM 执行中...")
                result = await self._llm_execute(payload, msg)
            except Exception as e:
                print(f"│ LLM 调用失败: {e}，降级到规则执行")

        # ─── 路径 2：规则降级 ───
        if result is None:
            result = self._rule_based_execute(payload, msg)

        # 展示执行结果
        print(f"├─ 决策结果:")
        print(f"│ action={result.get('action', 'unknown')}")
        print(f"│ summary={result.get('summary', '')}")
        print(f"│ risk_level={result.get('risk_level', 'low')}, needs_approval={result.get('needs_approval', False)}")

        # 如果需要审批，先发预览
        if result.get("needs_approval") and self._router:
            await self._request_approval(result, msg)

        # 返回执行结果
        reply = Message.create_task_result(
            ticket_id=ticket_id,
            intent=Intent.ACTION_EXECUTED,
            sender=Sender(agent_id=self.agent_id, role="execution"),
            payload=result,
            parent_msg_id=msg.message_id,
        )
        await self.send_reply(reply)
        print(f"└─ 发送回复: intent=ACTION_EXECUTED, target={from_agent} ─────────────────")

    async def _llm_execute(self, payload, msg: Message) -> dict:
        """使用 LLM 执行任务。"""
        task_desc = ""
        if isinstance(payload, dict):
            task_desc = json.dumps(payload, ensure_ascii=False, indent=2)
        else:
            task_desc = str(payload)

        user_prompt = f"""请执行以下任务：

工单 ID：{msg.envelope.ticket_id}
任务描述：
{task_desc}

可用操作：query_compensation_history、check_policy、query_order_status、update_ticket_status、send_notification

请返回执行结果 JSON。"""

        response = self.llm.chat([
            {"role": "system", "content": EXECUTION_SYSTEM},
            {"role": "user", "content": user_prompt},
        ])
        return self._parse_response(response)

    def _parse_response(self, response: str) -> dict:
        """解析 LLM 返回的 JSON。"""
        text = response.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        return json.loads(text)

    # ─── 规则降级逻辑 ───

    def _rule_based_execute(self, payload, msg: Message) -> dict:
        """基于规则执行任务。"""
        ticket_id = msg.envelope.ticket_id
        action = "unknown"
        params = {}

        if isinstance(payload, dict):
            action = payload.get("action", payload.get("missing_fact", ""))
            params = payload.get("params", {})

        # 补偿历史查询
        if "compensation" in action.lower() or "补偿" in action:
            record = self._mock_compensation_db.get(ticket_id, {"has_previous": False})
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: compensation/补偿 → query_compensation_history")
            return {
                "action": "query_compensation_history",
                "result": {
                    "has_previous_compensation": record["has_previous"],
                    "last_amount": record.get("last_amount", 0),
                },
                "new_facts": [
                    {
                        "key": "compensation_history",
                        "value": f"用户{'已' if record['has_previous'] else '未'}获得过补偿",
                        "source": "compensation_db",
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                    }
                ],
                "risk_level": "low",
                "needs_approval": False,
                "summary": f"查询到工单 {ticket_id} {'有' if record['has_previous'] else '无'}补偿历史",
            }

        # 政策查询
        if "policy" in action.lower() or "政策" in action:
            policy = self._mock_policies.get("shipping_delay", {})
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: policy/政策 → check_policy")
            return {
                "action": "check_policy",
                "result": policy,
                "new_facts": [
                    {
                        "key": "shipping_policy",
                        "value": f"延迟{dict(policy).get('eligible_delay_days', 3)}天以上可补偿，上限{dict(policy).get('max_compensation', 50)}元",
                        "source": "policy_db",
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                    }
                ],
                "risk_level": "low",
                "needs_approval": False,
                "summary": "已查询当前生效的延迟补偿政策 v18",
            }

        # 订单状态查询
        if "order" in action.lower() or "订单" in action:
            order = self._mock_orders.get(ticket_id, {})
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: order/订单 → query_order_status")
            return {
                "action": "query_order_status",
                "result": order,
                "new_facts": [
                    {
                        "key": f"order_{k}",
                        "value": v,
                        "source": "order_api",
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                    }
                    for k, v in order.items()
                ],
                "risk_level": "low",
                "needs_approval": False,
                "summary": f"订单状态: {order.get('status', 'unknown')}",
            }

        # 发送通知（高风险，需审批）
        if "notif" in action.lower() or "通知" in action:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: notif/通知 → send_notification (需审批)")
            return {
                "action": "send_notification",
                "result": {"status": "pending_approval"},
                "new_facts": [],
                "risk_level": "medium",
                "needs_approval": True,
                "summary": "等待审批后才能发送通知",
            }

        # 更新工单状态
        if "ticket" in action.lower() or "工单" in action or "update" in action.lower():
            new_status = params.get("status", "resolved")
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: ticket/update → update_ticket_status")
            return {
                "action": "update_ticket_status",
                "result": {"new_status": new_status},
                "new_facts": [
                    {
                        "key": "ticket_status",
                        "value": new_status,
                        "source": "ticket_system",
                        "observed_at": datetime.now(timezone.utc).isoformat(),
                    }
                ],
                "risk_level": "low",
                "needs_approval": False,
                "summary": f"工单状态已更新为 {new_status}",
            }

        # 安全回复（低风险，直接执行，无需审批。匹配 send_safe_reply 等质检通过的 safe 动作）
        if "safe" in action.lower() or ("reply" in action.lower() and "notif" not in action.lower()) or "send" in action.lower():
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: safe/reply/send → send_safe_reply (低风险)")
            return {
                "action": "send_safe_reply",
                "result": {"status": "sent", "channel": "app"},
                "new_facts": [],
                "risk_level": "low",
                "needs_approval": False,
                "summary": "安全回复已发送（低风险，无需审批）",
            }

        # 关闭工单（需审批）
        if "close" in action.lower() or "关单" in action:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: close/关单 → close_ticket (需审批)")
            return {
                "action": "close_ticket",
                "result": {"status": "pending_approval"},
                "new_facts": [],
                "risk_level": "high",
                "needs_approval": True,
                "summary": "等待审批后才能关闭工单",
            }

        # 发放优惠券/承诺补偿（需审批）
        if "coupon" in action.lower() or "promise" in action.lower() or "补偿" in action:
            print(f"├─ 分析中...")
            print(f"│ 规则匹配: coupon/promise → promise_coupon (需审批)")
            return {
                "action": "promise_coupon",
                "result": {"status": "pending_approval"},
                "new_facts": [],
                "risk_level": "high",
                "needs_approval": True,
                "summary": "等待审批后才能发放补偿券",
            }

        # 默认：返回空结果
        print(f"├─ 分析中...")
        print(f"│ 未匹配任何规则 → 未知动作: {action}")
        return {
            "action": action,
            "result": {"status": "unknown_action"},
            "new_facts": [],
            "risk_level": "low",
            "needs_approval": False,
            "summary": f"未知动作: {action}",
        }

    async def _request_approval(self, result: dict, msg: Message):
        """向审批 Agent 发送预览请求。"""
        preview = Message.create_task_request(
            ticket_id=msg.envelope.ticket_id,
            intent=Intent.REVIEW_REPLY_RISK,
            sender=Sender(agent_id=self.agent_id, role="execution"),
            target_agent="approval_agent",
            payload=ActionPreviewPayload(
                action=result.get("action", "unknown"),
                target=msg.envelope.ticket_id,
                params=result.get("result", {}),
                impact_preview=result.get("summary", ""),
                risk_level=RiskLevel(result.get("risk_level", "medium")),
            ),
            parent_msg_id=msg.message_id,
            step_id="approval_required",
        )
        print(f"│ 已发起审批请求 → approval_agent")
        approval_result = await self._router.send(preview)
        if approval_result.success:
            decision = approval_result.response.payload
            decision_str = decision.decision.value if hasattr(decision, 'decision') else str(decision)
            print(f"│ 审批结果: {decision_str}")
            if hasattr(decision, 'decision') and str(decision.decision) == "denied":
                result["result"]["status"] = "rejected_by_approval"
                result["summary"] += "（审批已拒绝）"
        else:
            print(f"│ 审批请求失败: {approval_result.error}")

    async def _handle_cancellation(self, msg: Message):
        """处理任务取消。"""
        print(f"┌─ [ExecutionAgent] ─────────────────────────────")
        print(f"│ 任务已取消: {msg.envelope.ticket_id}")
        print(f"└─ 发送回复: intent=ACTION_EXECUTED ─────────────────")
        reply = Message.create_task_result(
            ticket_id=msg.envelope.ticket_id,
            intent=Intent.ACTION_EXECUTED,
            sender=Sender(agent_id=self.agent_id, role="execution"),
            payload={"action": "cancelled", "result": {"status": "cancelled"}},
            parent_msg_id=msg.message_id,
        )
        await self.send_reply(reply)
