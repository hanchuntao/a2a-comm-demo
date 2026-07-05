# src/security/projection.py
"""字段投影引擎：按白名单裁剪 payload。"""


def project_fields(payload: dict, allowed_fields: list[str]) -> dict:
    """从 payload 中只保留 allowed_fields 指定的字段。

    为什么需要这个：订阅 Agent 不应看到完整 payload。
    例如审批 Agent 只需要 ticket_id / proposed_action / risk_level，
    不需要客服润色过程、完整用户画像或底层日志。

    调用方式：
        clipped = project_fields(original_payload, ["ticket_id", "risk_level"])
    """
    if not allowed_fields:
        return payload  # 空白名单 = 全部允许（不推荐）
    return {k: v for k, v in payload.items() if k in allowed_fields}
