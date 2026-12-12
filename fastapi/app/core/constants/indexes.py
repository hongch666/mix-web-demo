class PostgreSQLExtension:
    """pgvector 扩展定义，向量表与索引由 LangChain 与人工 DDL 维护"""

    # ===== 扩展 =====

    CREATE: str = "CREATE EXTENSION IF NOT EXISTS vector"
    """pgvector 扩展，向量类型与检索算子依赖它，表创建前必须先启用"""


class ClickHouseIndexes:
    """ClickHouse 跳数索引与 TTL 定义，只在本次新建表时执行，已有表不做变更"""

    # ===== 跳数索引 =====

    DATA_SKIPPING: tuple[tuple[str, str, str, str], ...] = (
        ("dwd_user_action", "idx_action_type", "action_type", "set(64)"),
        ("dwd_user_action", "idx_user_id", "user_id", "minmax"),
        ("dwd_user_action", "idx_article_id", "article_id", "minmax"),
        ("dwd_api_call", "idx_api_path", "api_path", "bloom_filter(0.01)"),
        ("ods_api_log", "idx_api_path", "api_path", "bloom_filter(0.01)"),
        ("ods_article_log", "idx_action", "action", "set(64)"),
        ("ods_article_log", "idx_created_at", "created_at", "minmax"),
    )
    """按查询过滤列补建跳数索引，排序键保持 event_id 以维持 ReplacingMergeTree 去重"""

    # ===== TTL =====

    TTL: tuple[tuple[str, str], ...] = (
        ("ods_api_log", "created_at + INTERVAL 24 MONTH"),
        ("ods_article_log", "created_at + INTERVAL 24 MONTH"),
        ("dwd_api_call", "action_date + INTERVAL 24 MONTH"),
        ("dwd_user_action", "action_date + INTERVAL 24 MONTH"),
    )
    """日志类事件表保留 24 个月，表必须按月分区才能按分区淘汰"""
