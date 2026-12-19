class SyncConstants:
    """同步增量事件契约与目标常量"""

    # ===== 同步目标 =====

    TARGET_VECTOR: str = "vector"
    """向量库同步目标标识"""

    TARGET_NEO4J: str = "neo4j"
    """Neo4j 图谱同步目标标识"""

    TARGET_WAREHOUSE: str = "warehouse"
    """ClickHouse 数仓同步目标标识"""

    # ===== 事件契约 =====

    SCHEMA_VERSION: int = 1
    """同步事件消息契约版本"""

    RESOURCE_ARTICLES: str = "articles"
    """文章资源名，向量同步仅支持该资源"""

    ALLOWED_RESOURCES: tuple[str, ...] = (
        "articles",
        "user",
        "category",
        "sub_category",
        "likes",
        "collects",
        "comments",
        "focus",
    )
    """同步事件允许的资源名集合，与 Spring SyncResource 对齐"""

    CHANGE_INSERT: str = "insert"
    """同步事件变更类型：新增"""

    CHANGE_UPDATE: str = "update"
    """同步事件变更类型：更新"""

    CHANGE_DELETE: str = "delete"
    """同步事件变更类型：删除"""

    ALLOWED_CHANGE_TYPES: tuple[str, ...] = (
        CHANGE_INSERT,
        CHANGE_UPDATE,
        CHANGE_DELETE,
    )
    """同步事件允许的变更类型集合"""
