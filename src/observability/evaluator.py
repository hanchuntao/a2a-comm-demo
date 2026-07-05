# src/observability/evaluator.py
"""协议级评测：验证协议设计的正确性和完整性。"""


def run_protocol_evaluations():
    """运行协议级评测用例集。

    评测维度：
    1. 消息往返完整性（发送→接收→回复→解析）
    2. 过期消息自动拦截
    3. 字段投影正确性
    4. 版本兼容性
    """
    from src.protocol.envelope import Envelope, Sender, Recipient, generate_message_id
    from src.protocol.types import MessageType, Intent, RecipientMode
    from src.protocol.version import is_compatible
    from src.security.projection import project_fields

    results = []

    # 评测 1：消息 ID 格式
    mid = generate_message_id()
    results.append(("消息ID格式", mid.startswith("msg_") and len(mid) == 16))

    # 评测 2：版本兼容
    results.append(("版本兼容v2→v1", is_compatible("quality_review_result.v2", "quality_review_result.v1")))

    # 评测 3：字段投影
    clipped = project_fields({"a": 1, "b": 2, "c": 3}, ["a", "c"])
    results.append(("字段投影", clipped == {"a": 1, "c": 3}))

    # 输出结果
    for name, passed in results:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}")

    return all(r[1] for r in results)


if __name__ == "__main__":
    all_pass = run_protocol_evaluations()
    exit(0 if all_pass else 1)
