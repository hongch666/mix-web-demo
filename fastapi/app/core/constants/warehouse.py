from datetime import datetime
from typing import Final


class WarehouseScripts:
    """ClickHouse 数仓同步和汇总 SQL"""

    # ===== ODS 表与水位线 =====

    ODS_ARTICLE_LOG_TABLE: Final[str] = "ods_article_log"
    """文章日志的 ODS 表名"""

    ODS_API_LOG_TABLE: Final[str] = "ods_api_log"
    """API 日志的 ODS 表名"""

    API_LOG_RETENTION_MONTHS: Final[int] = 3
    """API 日志在数仓的保留月数，须与 NestJS 侧 Defaults.LOG_RETENTION_MONTHS 保持一致"""

    API_LOG_TIMEZONE: Final[str] = "Asia/Shanghai"
    """API 日志的时间基准时区，与 NestJS 落库时格式化 created_at 使用的时区一致"""

    ODS_API_LOG_EXPIRED_PARTITIONS: Final[str] = (
        "SELECT DISTINCT toString(toYYYYMM(created_at)) FROM warehouse.ods_api_log "
        "WHERE created_at < %(cutoff)s"
    )
    """查询数仓中已超过保留期的 API 日志月份分区"""

    ODS_API_LOG_DELETE_EXPIRED: Final[str] = (
        "ALTER TABLE warehouse.ods_api_log DELETE IN PARTITION %(partition)s "
        "WHERE created_at < %(cutoff)s SETTINGS mutations_sync = 2"
    )
    """删除保留期截止点之前的 API 日志，限定边界分区并同步等待 mutation 完成，避免重建分区读回已删数据"""

    LOG_DELETION_TABLE: Final[str] = "log_deletions"
    """日志删除墓碑的同步水位标识，对应 NestJS 侧 /log-deletions/internal/sync 接口"""

    LOG_DELETION_ODS_TABLES: Final[dict[str, str]] = {
        "api": "ods_api_log",
        "article": "ods_article_log",
    }
    """墓碑日志类型到数仓 ODS 表的映射，取值与 NestJS 侧 LogTypes 对齐"""

    LOG_DELETION_BATCH_SIZE: Final[int] = 1000
    """墓碑同步的单页条数"""

    LOG_PARTITION_IDS: Final[str] = (
        "SELECT DISTINCT partition_id FROM system.parts "
        "WHERE database = 'warehouse' AND table = %(table)s AND active"
    )
    """查询指定数仓表当前存在的分区编号，用于跳过已被保留期清理删除的分区"""

    ODS_LOG_DELETE_BY_IDS: Final[str] = (
        "DELETE IN PARTITION %(partition)s WHERE event_id IN %(event_ids)s "
        "SETTINGS mutations_sync = 2"
    )
    """按主键删除 ODS 日志的语句片段，调用方在其前面拼上 ALTER TABLE warehouse.<表名>"""

    ODS_LOG_DELETE_BY_IDS_UNPARTITIONED: Final[str] = (
        "DELETE WHERE event_id IN %(event_ids)s SETTINGS mutations_sync = 2"
    )
    """墓碑缺少原日志时间时的删除语句片段，退化为不限定分区"""

    SNAPSHOT_DELETE_BY_IDS: Final[str] = (
        "DELETE WHERE id IN %(ids)s SETTINGS mutations_sync = 2"
    )
    """按主键删除当前态快照表的语句片段，调用方拼接 ALTER TABLE warehouse.<表名>"""
    SNAPSHOT_DELETE_BY_CATEGORY_IDS: Final[str] = (
        "DELETE WHERE category_id IN %(category_ids)s SETTINGS mutations_sync = 2"
    )
    """按分类主键删除子分类快照行的语句片段，用于分类级联删除后的子分类清理"""

    RELATION_ODS_KEYS: Final[dict[str, tuple[str, str, str]]] = {
        "likes": ("ods_likes", "article_id", "created_time"),
        "collects": ("ods_collects", "article_id", "created_time"),
        "focus": ("ods_focus", "focus_id", "created_time"),
    }
    """关系类删除事件对应的 ODS 目标表、业务键列与时间列，事件 ids 为该业务键而非关系行主键"""

    ARTICLE_RELATION_CASCADE_KEYS: Final[dict[str, tuple[str, str, str]]] = {
        "likes": ("ods_likes", "article_id", "created_time"),
        "collects": ("ods_collects", "article_id", "created_time"),
        "comments": ("ods_comments", "article_id", "create_time"),
    }
    """文章取消发布级联清理互动对应的 ODS 目标表、业务键列与时间列"""

    ODS_RELATION_DELETE_SQL: Final[str] = (
        "DELETE WHERE {predicate} SETTINGS mutations_sync = 2"
    )
    """按谓词删除关系类 ODS 行的语句模板，表名与列名只由白名单填充"""
    ODS_RELATION_PARTITION_SQL: Final[str] = (
        "SELECT DISTINCT formatDateTime({time_column}, '%Y%m') "
        "FROM warehouse.{table} "
        "WHERE {predicate}"
    )
    """删除关系行前查询其所属月份分区，供分区表重建"""
    RELATION_DELETE_PREDICATE_BY_USER_AND_KEY: Final[str] = (
        "user_id = %(user_id)s AND {column} IN %(ids)s"
    )
    """关系取消事件按触发用户与业务键定位 ODS 行的谓词模板"""
    RELATION_DELETE_PREDICATE_BY_KEY: Final[str] = "{column} IN %(ids)s"
    """文章取消发布级联清理按业务键定位关联 ODS 行的谓词模板"""

    WATERMARK_DELETE_BY_TABLE: Final[str] = (
        "ALTER TABLE warehouse.sync_watermark DELETE WHERE table_name = %(table_name)s"
    )
    """清理同表旧水位线的模板，ClickHouse 没有行级 UPSERT，只能先删后写"""

    WAREHOUSE_AGENT_QUERIES: Final[dict[str, str]] = {
        "platform_stats": """
            SELECT total_views, total_articles, active_authors, average_views,
                   total_likes, average_likes, total_collects, average_collects
            FROM warehouse.ads_platform_stats FINAL
            ORDER BY stat_time DESC LIMIT 1
        """,
        "top_articles": """
            SELECT id, title, tags, status, views, create_at, update_at, user_id,
                   sub_category_id
            FROM warehouse.ads_top10_articles FINAL
            ORDER BY views DESC
            LIMIT %(limit)s
        """,
        "category_stats": """
            SELECT parent_category_id, category_name, article_count
            FROM warehouse.ads_category_stats FINAL
            ORDER BY article_count DESC
            LIMIT %(limit)s
        """,
        "monthly_publish": """
            SELECT year_month, article_count
            FROM warehouse.ads_monthly_publish FINAL
            ORDER BY year_month DESC
            LIMIT %(limit)s
        """,
        "api_average_speed": """
            SELECT api_path, api_method, api_description, avg_response_time, call_count
            FROM warehouse.ads_api_average_speed FINAL
            ORDER BY avg_response_time DESC
            LIMIT %(limit)s
        """,
        "api_called_count": """
            SELECT api_path, api_method, api_description, call_count, avg_response_time
            FROM warehouse.ads_api_called_count FINAL
            ORDER BY call_count DESC
            LIMIT %(limit)s
        """,
        "search_keywords": """
            SELECT keyword, search_count
            FROM warehouse.ads_search_keywords FINAL
            ORDER BY search_count DESC, keyword
            LIMIT %(limit)s
        """,
        "user_profile": """
            SELECT s.user_id, ifNull(u.name, ''), s.total_articles,
                   s.total_views_received, s.total_likes_received,
                   s.total_collects_received, s.total_followers,
                   s.total_likes_given, s.total_collects_given,
                   s.total_comments, s.total_focus, s.last_active_time
            FROM warehouse.ads_user_stats AS s FINAL
            LEFT JOIN warehouse.dim_user AS u FINAL ON s.user_id = u.id
            WHERE s.user_id = %(user_id)s
            LIMIT %(limit)s
        """,
        "user_daily_actions": """
            SELECT stat_date, like_count, collect_count, comment_count,
                   focus_count, view_count, last_active_time
            FROM warehouse.ads_user_day FINAL
            WHERE user_id = %(user_id)s
              AND stat_date >= %(start_date)s AND stat_date < %(end_date)s
            ORDER BY stat_date DESC
            LIMIT %(limit)s
        """,
        "user_view_articles": """
            SELECT article_id, article_title, view_count
            FROM warehouse.ads_user_view_articles FINAL
            WHERE user_id = %(user_id)s
            ORDER BY view_count DESC
            LIMIT %(limit)s
        """,
    }
    """Agent 数仓工具使用的固定 ADS 查询，避免模型直接拼接 ClickHouse SQL"""
    # ===== 数仓 Agent 数据集元信息 =====

    WAREHOUSE_AGENT_DATASETS: Final[tuple[str, ...]] = tuple(
        WAREHOUSE_AGENT_QUERIES.keys()
    )
    """数仓工具支持的数据集清单"""
    WAREHOUSE_AGENT_USER_DATASETS: Final[frozenset[str]] = frozenset(
        {"user_profile", "user_daily_actions", "user_view_articles"}
    )
    """需要按用户维度过滤的数据集清单"""
    WAREHOUSE_AGENT_DATASET_DESCRIPTIONS: Final[dict[str, str]] = {
        "platform_stats": "平台总浏览量、文章数、作者数、点赞和收藏",
        "top_articles": "阅读量最高的文章榜单",
        "category_stats": "分类文章数量",
        "monthly_publish": "月度文章发布趋势",
        "api_average_speed": "接口平均响应时间",
        "api_called_count": "接口调用次数",
        "search_keywords": "搜索关键词及搜索次数，按次数降序",
        "user_profile": "指定用户的累计画像指标",
        "user_daily_actions": "指定用户的日行为汇总",
        "user_view_articles": "指定用户浏览文章及次数",
    }
    """数仓数据集的说明文案，用于工具描述"""
    WAREHOUSE_AGENT_RESULT_COLUMNS: Final[dict[str, list[str]]] = {
        "platform_stats": [
            "total_views",
            "total_articles",
            "active_authors",
            "average_views",
            "total_likes",
            "average_likes",
            "total_collects",
            "average_collects",
        ],
        "top_articles": [
            "id",
            "title",
            "tags",
            "status",
            "views",
            "create_at",
            "update_at",
            "user_id",
            "sub_category_id",
        ],
        "category_stats": ["parent_category_id", "category_name", "article_count"],
        "monthly_publish": ["year_month", "article_count"],
        "api_average_speed": [
            "api_path",
            "api_method",
            "api_description",
            "avg_response_time",
            "call_count",
        ],
        "api_called_count": [
            "api_path",
            "api_method",
            "api_description",
            "call_count",
            "avg_response_time",
        ],
        "search_keywords": ["keyword", "search_count"],
        "user_profile": [
            "user_id",
            "user_name",
            "total_articles",
            "total_views_received",
            "total_likes_received",
            "total_collects_received",
            "total_followers",
            "total_likes_given",
            "total_collects_given",
            "total_comments",
            "total_focus",
            "last_active_time",
        ],
        "user_daily_actions": [
            "stat_date",
            "like_count",
            "collect_count",
            "comment_count",
            "focus_count",
            "view_count",
            "last_active_time",
        ],
        "user_view_articles": ["article_id", "article_title", "view_count"],
    }
    """数仓数据集的输出列清单"""

    # ========== 数仓刷新 SQL（复杂多表聚合由 ClickHouse 执行） ==========

    BATCH_SIZE: Final[int] = 1000
    """同步写入的单批行数"""
    ARTICLE_LOG_BATCH_SIZE: Final[int] = 5000
    """文章日志同步的单批行数"""
    EPOCH_DATETIME: Final[datetime] = datetime(1970, 1, 1)
    """增量同步起始时间的基准值"""
    REMOTE_SOURCES: Final[tuple[tuple[str, str, tuple[str, ...]], ...]] = (
        (
            "ods_articles",
            "articles",
            (
                "id",
                "title",
                "content",
                "user_id",
                "sub_category_id",
                "tags",
                "status",
                "views",
                "create_at",
                "update_at",
            ),
        ),
        (
            "ods_user",
            "user",
            (
                "id",
                "name",
                "email",
                "phone",
                "age",
                "role",
                "img",
                "signature",
                "auth_provider",
                "last_login_at",
                "create_at",
                "update_at",
            ),
        ),
        ("ods_category", "category", ("id", "name", "create_time", "update_time")),
        (
            "ods_sub_category",
            "sub_category",
            ("id", "name", "category_id", "create_time", "update_time"),
        ),
        ("ods_likes", "likes", ("id", "article_id", "user_id", "created_time")),
        ("ods_collects", "collects", ("id", "article_id", "user_id", "created_time")),
        (
            "ods_comments",
            "comments",
            (
                "id",
                "user_id",
                "article_id",
                "star",
                "content",
                "create_time",
                "update_time",
            ),
        ),
        ("ods_focus", "focus", ("id", "user_id", "focus_id", "created_time")),
    )
    """远程数据源清单，每项为 ODS 表、源表与列名"""
    DATETIME_COLUMNS: Final[frozenset[str]] = frozenset(
        {
            "create_at",
            "update_at",
            "create_time",
            "update_time",
            "created_time",
            "last_login_at",
        }
    )
    """需要按时间解析的列名集合"""
    STRING_COLUMNS: Final[frozenset[str]] = frozenset(
        {
            "tags",
            "role",
            "img",
            "signature",
            "title",
            "name",
            "content",
            "email",
            "phone",
            "auth_provider",
        }
    )
    """按字符串处理的列名集合"""
    INTEGER_COLUMNS: Final[frozenset[str]] = frozenset(
        {
            "status",
            "views",
            "id",
            "user_id",
            "article_id",
            "sub_category_id",
            "category_id",
            "focus_id",
            "age",
        }
    )
    """按整数处理的列名集合"""
    FLOAT_COLUMNS: Final[frozenset[str]] = frozenset({"star"})
    """按浮点处理的列名集合"""

    # 数仓增量刷新说明
    # 派生表分两类维护方式：
    #   1) 分区表：按日期累积增长，仅重建本次有新数据涉及的月份分区，避免每轮同步全量重建
    #   2) 快照表：维度表与全局聚合快照，无日期分区，按依赖图只重建本次源表变更影响到的表
    # 两类表的依赖关系与执行顺序见文件末尾的依赖图与 REFRESH 批次

    SOURCE_DIRTY_DATE_FIELD: Final[dict[str, str]] = {
        "ods_article_log": "created_at",
        "ods_api_log": "created_at",
        "ods_likes": "created_time",
        "ods_collects": "created_time",
        "ods_comments": "create_time",
        "ods_focus": "created_time",
    }
    """各数据源判断新增数据的时间字段"""

    PARTITION_DROP_TEMPLATE: Final[str] = "ALTER TABLE warehouse.%s DROP PARTITION %s"
    """删除指定分区的模板"""

    TRUNCATE_TEMPLATE: Final[str] = "TRUNCATE TABLE warehouse.%s"
    """清空整表的模板"""

    REFRESH_DIM_USER: Final[str] = """
        INSERT INTO warehouse.dim_user (id, name, role, img, signature, create_at, update_at)
        SELECT id, name, role, img, signature, create_at, update_at
        FROM warehouse.ods_user FINAL
    """
    """刷新用户维度表的 SQL，ODS 全字段在此裁剪为维度所需的列"""
    REFRESH_DIM_CATEGORY: Final[str] = """
        INSERT INTO warehouse.dim_category
            (sub_category_id, sub_category_name, parent_category_id, parent_category_name, update_time)
        SELECT sc.id, sc.name, sc.category_id, ifNull(c.name, ''), sc.update_time
        FROM warehouse.ods_sub_category AS sc FINAL
        LEFT JOIN warehouse.ods_category AS c FINAL ON sc.category_id = c.id
    """
    """刷新分类维度表的 SQL"""
    REFRESH_DWD_ARTICLE: Final[str] = """
        INSERT INTO warehouse.dwd_article_event
        SELECT a.id, a.title, a.user_id, a.views, a.status,
               a.sub_category_id, ifNull(d.parent_category_id, 0),
               ifNull(d.parent_category_name, ''), toDate(a.create_at),
               a.create_at, a.update_at
        FROM warehouse.ods_articles AS a FINAL
        LEFT JOIN warehouse.dim_category AS d FINAL ON a.sub_category_id = d.sub_category_id
        WHERE a.status = 1
    """
    """刷新文章明细表的 SQL"""
    REFRESH_DWD_ACTION: Final[str] = """
        INSERT INTO warehouse.dwd_user_action
        -- 主数据源：MongoDB 事件流（12 类行为，含 view 与 unlike 等负信号）
        -- 关注行的 article_id 为 -1（与文章无关），被关注用户存在 content.targetUserId
        SELECT event_id, 'article_log', 0, action, user_id, article_id,
               toDate(created_at), created_at FROM warehouse.ods_article_log FINAL
        WHERE toString(toYYYYMM(created_at)) = %(partition)s
        UNION ALL
        -- 补充数据源：仅取事件流起点之前的关系表存量，避免与事件流重复计数
        -- 存量关注同样以 article_id = -1 对齐事件流语义，目标用户由 ods_focus.focus_id 单独统计
        SELECT concat('like:', toString(id)), 'likes', id, 'like', user_id,
               article_id, toDate(created_time), created_time FROM warehouse.ods_likes FINAL
        WHERE created_time < (SELECT ifNull(min(created_at), toDateTime('1970-01-01 00:00:00')) FROM warehouse.ods_article_log)
          AND toString(toYYYYMM(created_time)) = %(partition)s
        UNION ALL
        SELECT concat('collect:', toString(id)), 'collects', id, 'collect', user_id,
               article_id, toDate(created_time), created_time FROM warehouse.ods_collects FINAL
        WHERE created_time < (SELECT ifNull(min(created_at), toDateTime('1970-01-01 00:00:00')) FROM warehouse.ods_article_log)
          AND toString(toYYYYMM(created_time)) = %(partition)s
        UNION ALL
        SELECT concat('comment:', toString(id)), 'comments', id, 'comment', user_id,
               article_id, toDate(create_time), create_time FROM warehouse.ods_comments FINAL
        WHERE create_time < (SELECT ifNull(min(created_at), toDateTime('1970-01-01 00:00:00')) FROM warehouse.ods_article_log)
          AND toString(toYYYYMM(create_time)) = %(partition)s
        UNION ALL
        SELECT concat('focus:', toString(id)), 'focus', id, 'focus', user_id,
               -1, toDate(created_time), created_time FROM warehouse.ods_focus FINAL
        WHERE created_time < (SELECT ifNull(min(created_at), toDateTime('1970-01-01 00:00:00')) FROM warehouse.ods_article_log)
          AND toString(toYYYYMM(created_time)) = %(partition)s
    """
    """刷新行为明细表的 SQL"""
    REFRESH_DWS_ARTICLE: Final[str] = """
        INSERT INTO warehouse.dws_article_day
        -- 行为按日聚合为主驱动（不依赖文章发布日），文章维度 LEFT JOIN 补齐
        -- views 为文章当前累计浏览量冗余；每日新增浏览由 view_count 列体现
        -- 文章维度缺失说明文章已删除或从未入仓，这类浏览记录不再计入 view_count
        SELECT
            x.stat_date,
            x.article_id,
            ifNull(a.user_id, 0) AS user_id,
            ifNull(a.parent_category_id, 0) AS parent_category_id,
            ifNull(a.views, 0) AS views,
            x.like_count,
            x.collect_count,
            x.comment_count,
            if(a.id > 0, x.view_count, 0) AS view_count
        FROM
        (
            SELECT action_date AS stat_date, article_id,
                   countIf(action_type = 'like') AS like_count,
                   countIf(action_type = 'collect') AS collect_count,
                   countIf(action_type = 'comment') AS comment_count,
                   countIf(action_type = 'view') AS view_count
            FROM warehouse.dwd_user_action FINAL
            WHERE article_id > 0
              AND toString(toYYYYMM(action_date)) = %(partition)s
            GROUP BY action_date, article_id
        ) AS x
        LEFT JOIN warehouse.dwd_article_event AS a FINAL ON x.article_id = a.id
    """
    """刷新文章汇总表的 SQL"""
    REFRESH_DWS_USER: Final[str] = """
        INSERT INTO warehouse.dws_user_day
        SELECT action_date, user_id,
               countIf(action_type = 'like'), countIf(action_type = 'collect'),
               countIf(action_type = 'comment'), countIf(action_type = 'focus'),
               uniqExactIf(article_id, action_type = 'like'), max(action_time)
        FROM warehouse.dwd_user_action FINAL
        WHERE toString(toYYYYMM(action_date)) = %(partition)s
        GROUP BY action_date, user_id
    """
    """刷新用户汇总表的 SQL"""
    REFRESH_ADS: Final[tuple[str, ...]] = (
        """
        INSERT INTO warehouse.ads_top10_articles
        SELECT a.id, a.title, '', a.status, a.views, a.create_at, a.update_at,
               a.user_id, ifNull(u.name, ''), a.sub_category_id, now()
        FROM warehouse.dwd_article_event AS a FINAL
        LEFT JOIN warehouse.dim_user AS u FINAL ON a.user_id = u.id
        ORDER BY a.views DESC LIMIT 10
        """,
        """
        INSERT INTO warehouse.ads_category_stats
        SELECT parent_category_id, any(parent_category_name), count(), now()
        FROM warehouse.dwd_article_event FINAL GROUP BY parent_category_id
        """,
        # 不能用 formatDateTime(create_at, '%Y-%m')：SQL 走驱动 pyformat 参数化，% 会被当成占位符导致 unsupported format character 报错，改等价字符串截取
        """
        INSERT INTO warehouse.ads_monthly_publish
        SELECT substring(toString(create_at), 1, 7), count(), now()
        FROM warehouse.dwd_article_event FINAL
        GROUP BY substring(toString(create_at), 1, 7)
        """,
        """
        INSERT INTO warehouse.ads_platform_stats
        SELECT 1, now(), sum(views), count(), uniqExact(user_id), avg(views),
               (SELECT count() FROM warehouse.dwd_user_action FINAL WHERE action_type = 'like'),
               if(count() = 0, 0, (SELECT count() FROM warehouse.dwd_user_action FINAL WHERE action_type = 'like') / count()),
               (SELECT count() FROM warehouse.dwd_user_action FINAL WHERE action_type = 'collect'),
               if(count() = 0, 0, (SELECT count() FROM warehouse.dwd_user_action FINAL WHERE action_type = 'collect') / count())
        FROM warehouse.dwd_article_event FINAL
        """,
    )
    """刷新文章相关应用层表的 SQL 列表"""

    REFRESH_ADS_USER_DAY: Final[str] = """
        INSERT INTO warehouse.ads_user_day
        -- 文章维度缺失说明文章已删除或从未入仓，这类浏览记录不再计入 view_count
        SELECT ua.action_date, ua.user_id,
               countIf(ua.action_type = 'like'), countIf(ua.action_type = 'collect'),
               countIf(ua.action_type = 'comment'), countIf(ua.action_type = 'focus'),
               countIf(ua.action_type = 'view' AND a.id > 0), max(ua.action_time), now()
        FROM warehouse.dwd_user_action AS ua FINAL
        LEFT JOIN warehouse.dwd_article_event AS a FINAL ON ua.article_id = a.id
        WHERE toString(toYYYYMM(ua.action_date)) = %(partition)s
        GROUP BY ua.action_date, ua.user_id
    """
    """刷新用户日活应用层表的 SQL"""

    REFRESH_ADS_USER_VIEW_ARTICLES: Final[str] = """
        INSERT INTO warehouse.ads_user_view_articles
        -- 内连接只保留能关联到文章维度的浏览记录，文章已删除或从未入仓的记录直接丢弃
        SELECT v.user_id, v.article_id, a.title, v.view_count, now()
        FROM
        (
            SELECT user_id, article_id, count() AS view_count
            FROM warehouse.dwd_user_action FINAL
            WHERE action_type = 'view' AND article_id > 0
            GROUP BY user_id, article_id
        ) AS v
        INNER JOIN warehouse.dwd_article_event AS a FINAL ON v.article_id = a.id
    """
    """刷新用户浏览文章应用层表的 SQL"""

    REFRESH_ADS_USER_STATS: Final[str] = """
        INSERT INTO warehouse.ads_user_stats
        SELECT
            u.id AS user_id,
            ifNull(gl.total_likes_given, 0),
            ifNull(gc.total_collects_given, 0),
            ifNull(cm.total_comments, 0),
            ifNull(gf.total_focus, 0),
            ifNull(g.total_views_given, 0),
            ifNull(p.total_articles, 0),
            ifNull(p.total_views_received, 0),
            ifNull(p.total_likes_received, 0),
            ifNull(p.total_collects_received, 0),
            ifNull(f.total_followers, 0),
            ifNull(g.last_active_time, toDateTime('1970-01-01 00:00:00')),
            now()
        FROM warehouse.dim_user AS u FINAL
        LEFT JOIN
        (
            SELECT user_id, count() AS total_likes_given
            FROM warehouse.ods_likes FINAL
            GROUP BY user_id
        ) AS gl ON u.id = gl.user_id
        LEFT JOIN
        (
            SELECT user_id, count() AS total_collects_given
            FROM warehouse.ods_collects FINAL
            GROUP BY user_id
        ) AS gc ON u.id = gc.user_id
        LEFT JOIN
        (
            SELECT user_id, count() AS total_comments
            FROM warehouse.ods_comments FINAL
            GROUP BY user_id
        ) AS cm ON u.id = cm.user_id
        LEFT JOIN
        (
            SELECT user_id, count() AS total_focus
            FROM warehouse.ods_focus FINAL
            GROUP BY user_id
        ) AS gf ON u.id = gf.user_id
        LEFT JOIN
        (
            -- 浏览行为只来自事件流，文章维度缺失说明文章已删除或从未入仓，这类浏览记录不再计入 total_views_given
            SELECT ua.user_id,
                   countIf(ua.action_type = 'view' AND a.id > 0) AS total_views_given,
                   max(ua.action_time) AS last_active_time
            FROM warehouse.dwd_user_action AS ua FINAL
            LEFT JOIN warehouse.dwd_article_event AS a FINAL ON ua.article_id = a.id
            GROUP BY ua.user_id
        ) AS g ON u.id = g.user_id
        LEFT JOIN
        (
            -- 点赞与收藏按关系快照表统计当前值，关系取消或文章取消发布后对应行会从 ODS 同步删除
            SELECT a.user_id AS author_id,
                   count() AS total_articles,
                   sum(a.views) AS total_views_received,
                   sum(ifNull(l.like_count, 0)) AS total_likes_received,
                   sum(ifNull(c.collect_count, 0)) AS total_collects_received
            FROM warehouse.dwd_article_event AS a FINAL
            LEFT JOIN
            (
                SELECT article_id, count() AS like_count
                FROM warehouse.ods_likes FINAL
                GROUP BY article_id
            ) AS l ON a.id = l.article_id
            LEFT JOIN
            (
                SELECT article_id, count() AS collect_count
                FROM warehouse.ods_collects FINAL
                GROUP BY article_id
            ) AS c ON a.id = c.article_id
            GROUP BY a.user_id
        ) AS p ON u.id = p.author_id
        LEFT JOIN
        (
            SELECT focus_id AS author_id, count() AS total_followers
            FROM warehouse.ods_focus FINAL
            WHERE focus_id > 0
            GROUP BY focus_id
        ) AS f ON u.id = f.author_id
    """
    """刷新用户画像应用层表的 SQL，关系类指标按 ODS 关系快照统计当前值"""

    REFRESH_DWD_API_CALL: Final[str] = """
        INSERT INTO warehouse.dwd_api_call
        SELECT event_id, api_path, api_method, api_description, user_id, username,
               response_time, toDate(created_at), created_at
        FROM warehouse.ods_api_log FINAL
        WHERE toString(toYYYYMM(created_at)) = %(partition)s
    """
    """刷新 API 调用明细表的 SQL"""

    REFRESH_DWS_API_DAY: Final[str] = """
        INSERT INTO warehouse.dws_api_day
        SELECT action_date, api_path, api_method, api_description,
               count(), sum(response_time), max(response_time)
        FROM warehouse.dwd_api_call FINAL
        WHERE toString(toYYYYMM(action_date)) = %(partition)s
        GROUP BY action_date, api_path, api_method, api_description
    """
    """刷新 API 日汇总表的 SQL"""

    REFRESH_ADS_API: Final[tuple[str, ...]] = (
        """
        INSERT INTO warehouse.ads_api_average_speed
        SELECT api_path, api_method, api_description,
               round(sum(total_response_time) / greatest(sum(call_count), 1), 2),
               sum(call_count), now()
        FROM warehouse.dws_api_day
        GROUP BY api_path, api_method, api_description
        """,
        """
        INSERT INTO warehouse.ads_api_called_count
        SELECT api_path, api_method, api_description,
               sum(call_count),
               round(sum(total_response_time) / greatest(sum(call_count), 1), 2), now()
        FROM warehouse.dws_api_day
        GROUP BY api_path, api_method, api_description
        """,
    )
    """刷新 API 分析应用层表的 SQL 列表"""

    REFRESH_ADS_SEARCH_KEYWORDS: Final[str] = """
        INSERT INTO warehouse.ads_search_keywords (keyword, search_count, stat_time)
        SELECT keyword, count(), now()
        FROM
        (
            SELECT if(
                       JSONExtractString(content, 'Keyword') != '',
                       JSONExtractString(content, 'Keyword'),
                       JSONExtractString(content, '_keyword')
                   ) AS keyword
            FROM warehouse.ods_article_log FINAL
            WHERE action = 'search'
        )
        WHERE keyword != ''
        GROUP BY keyword
    """
    """刷新搜索关键词应用层表的 SQL，按关键词聚合搜索次数供词云按热度排序"""

    # ========== 派生层刷新执行顺序 ==========

    PARTITIONED_REFRESH_STEPS: Final[dict[str, tuple[str, str]]] = {
        "dwd_user_action": (REFRESH_DWD_ACTION, "action_date"),
        "dwd_api_call": (REFRESH_DWD_API_CALL, "action_date"),
        "dws_article_day": (REFRESH_DWS_ARTICLE, "stat_date"),
        "dws_user_day": (REFRESH_DWS_USER, "stat_date"),
        "dws_api_day": (REFRESH_DWS_API_DAY, "action_date"),
        "ads_user_day": (REFRESH_ADS_USER_DAY, "stat_date"),
    }
    """分区刷新步骤与执行语句的对应关系"""

    PARTITIONED_REFRESH_ORDER: Final[tuple[str, ...]] = (
        "dwd_user_action",
        "dwd_api_call",
        "dws_article_day",
        "dws_user_day",
        "dws_api_day",
        "ads_user_day",
    )
    """分区刷新的执行顺序"""

    # ========== 快照表依赖关系 ==========

    SNAPSHOT_DEPENDENCIES: Final[dict[str, frozenset[str]]] = {
        "dim_user": frozenset({"ods_user"}),
        "dim_category": frozenset({"ods_sub_category", "ods_category"}),
        "dwd_article_event": frozenset({"ods_articles", "dim_category"}),
        "ads_top10_articles": frozenset({"dwd_article_event", "dim_user"}),
        "ads_category_stats": frozenset({"dwd_article_event"}),
        "ads_monthly_publish": frozenset({"dwd_article_event"}),
        "ads_search_keywords": frozenset({"ods_article_log"}),
        "ads_platform_stats": frozenset({"dwd_article_event", "dwd_user_action"}),
        "ads_user_view_articles": frozenset({"dwd_user_action", "dwd_article_event"}),
        "ads_user_stats": frozenset(
            {
                "dim_user",
                "dwd_user_action",
                "dwd_article_event",
                "ods_article_log",
                "ods_focus",
                "ods_likes",
                "ods_collects",
                "ods_comments",
            }
        ),
        "ads_api_average_speed": frozenset({"dws_api_day"}),
        "ads_api_called_count": frozenset({"dws_api_day"}),
    }
    """快照表之间的依赖关系"""

    PARTITIONED_DEPENDENCIES: Final[dict[str, frozenset[str]]] = {
        "dwd_user_action": frozenset(
            {
                "ods_article_log",
                "ods_likes",
                "ods_collects",
                "ods_comments",
                "ods_focus",
            }
        ),
        "dwd_api_call": frozenset({"ods_api_log"}),
        "dws_article_day": frozenset({"dwd_user_action", "dwd_article_event"}),
        "dws_user_day": frozenset({"dwd_user_action"}),
        "dws_api_day": frozenset({"dwd_api_call"}),
        "ads_user_day": frozenset({"dwd_user_action"}),
    }
    """分区表之间的依赖关系"""

    UPSTREAM_SNAPSHOT_STEPS: Final[tuple[tuple[str, str], ...]] = (
        ("dim_user", REFRESH_DIM_USER),
        ("dim_category", REFRESH_DIM_CATEGORY),
        ("dwd_article_event", REFRESH_DWD_ARTICLE),
        ("ads_top10_articles", REFRESH_ADS[0]),
        ("ads_category_stats", REFRESH_ADS[1]),
        ("ads_monthly_publish", REFRESH_ADS[2]),
        ("ads_search_keywords", REFRESH_ADS_SEARCH_KEYWORDS),
    )
    """上游快照的刷新步骤"""

    DOWNSTREAM_SNAPSHOT_STEPS: Final[tuple[tuple[str, str], ...]] = (
        ("ads_platform_stats", REFRESH_ADS[3]),
        ("ads_user_view_articles", REFRESH_ADS_USER_VIEW_ARTICLES),
        ("ads_user_stats", REFRESH_ADS_USER_STATS),
        ("ads_api_average_speed", REFRESH_ADS_API[0]),
        ("ads_api_called_count", REFRESH_ADS_API[1]),
    )
    """下游快照的刷新步骤"""
