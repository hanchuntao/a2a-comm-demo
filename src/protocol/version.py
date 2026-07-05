# src/protocol/version.py
"""Schema 版本注册与兼容检查。"""


# 版本兼容矩阵：新版本 -> 兼容的旧版本列表
COMPATIBILITY_MATRIX = {
    "quality_review_result.v2": ["quality_review_result.v1"],
    "quality_review_result.v1": [],
}


def is_compatible(schema: str, target_version: str) -> bool:
    """判断 schema 是否兼容 target_version。

    调用方式：
        is_compatible("quality_review_result.v2", "quality_review_result.v1") → True
        is_compatible("quality_review_result.v1", "quality_review_result.v2") → False
    """
    if schema == target_version:
        return True
    compatible_list = COMPATIBILITY_MATRIX.get(schema, [])
    return target_version in compatible_list


def register_version(new_version: str, compatible_with: list[str]):
    """注册新的 Schema 版本。

    调用方式（升级质检结果 schema 时）：
        register_version("quality_review_result.v3", ["v2", "v1"])
    """
    COMPATIBILITY_MATRIX[new_version] = compatible_with
