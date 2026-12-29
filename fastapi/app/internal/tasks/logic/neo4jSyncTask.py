import asyncio
import hashlib
from collections.abc import Awaitable
from datetime import datetime
from functools import lru_cache
from typing import Any, Optional, cast

from app.core.base import Logger, manual_task_lock, task_lock_context
from app.core.constants import Defaults, Messages, RedisKeys, Scripts
from app.core.db import Neo4jClient, get_neo4j_client, get_redis_client
from app.internal.cache import get_graph_candidate_cache, get_graph_signal_cache
from app.internal.clients import SpringClient, get_spring_client


async def invalidate_graph_signal_caches_full() -> None:
    """全量失效图谱信号与候选相似度缓存并跨实例广播，全量同步后调用"""
    await get_graph_signal_cache().invalidate_namespace()
    await get_graph_candidate_cache().invalidate_namespace()
    Logger.info(Messages.GRAPH_SIGNAL_CACHE_INVALIDATED)


async def invalidate_graph_signal_cache_for_articles(article_ids: list[int]) -> None:
    """按变更文章 id 部分失效信号缓存：信号1/2/3/5 按文章键精确删除并广播 id 列表

    候选相似标签信号的打分依赖整个候选集合，无法按文章部分失效，随本次一并整体失效
    """
    ids = sorted({int(aid) for aid in article_ids if aid})
    if not ids:
        return

    await get_graph_signal_cache().invalidate_ids(ids)
    await get_graph_candidate_cache().invalidate_namespace()
    Logger.info(Messages.GRAPH_SIGNAL_CACHE_INVALIDATED)


async def invalidate_graph_signal_cache_for_users(user_ids: list[int]) -> None:
    """按变更用户部分失效个性化信号缓存（兴趣标签/关注作者/同子分类）并广播用户列表

    候选相似标签信号不受用户行为影响，无需失效
    """
    ids = sorted({int(uid) for uid in user_ids if uid})
    if not ids:
        return

    await get_graph_signal_cache().invalidate_user_ids(ids)
    Logger.info(Messages.GRAPH_SIGNAL_CACHE_INVALIDATED)


async def mark_tombstoned_article_ids(ids: list[int]) -> None:
    """在当前服务的 Redis DB 中通过 set_many/Pipeline 批量写入文章删除墓碑"""
    if not ids:
        return
    redis_client = get_redis_client()
    mapping: dict[str, str] = {
        RedisKeys.article_deleted(article_id): "1" for article_id in ids
    }
    set_many: Any = getattr(redis_client, "set_many", None)
    if callable(set_many):
        await cast(
            Awaitable[bool],
            set_many(mapping, ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS),
        )
        return
    await asyncio.gather(
        *(
            redis_client.set(
                key,
                value,
                ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS,
            )
            for key, value in mapping.items()
        )
    )


async def filter_tombstoned_article_ids(ids: list[int]) -> tuple[list[int], list[int]]:
    """按 Redis 删除墓碑批量拆分可写文章与已删文章，优先 MGet 一次读回墓碑"""
    if not ids:
        return [], []
    redis_client = get_redis_client()
    get_many: Any = getattr(redis_client, "get_many", None)
    if callable(get_many):
        keys_by_key: dict[str, int] = {
            RedisKeys.article_deleted(article_id): article_id for article_id in ids
        }
        existing: dict[str, Any] = await cast(
            Awaitable[dict[str, Any]], get_many(list(keys_by_key))
        )
        tombstoned_set: set[int] = {
            keys_by_key[key]
            for key, value in existing.items()
            if value and key in keys_by_key
        }
    else:
        flags: list[Any] = await asyncio.gather(
            *(
                redis_client.exists(RedisKeys.article_deleted(article_id))
                for article_id in ids
            )
        )
        tombstoned_set = {
            article_id for article_id, flag in zip(ids, flags, strict=True) if flag
        }
    active_ids: list[int] = [
        article_id for article_id in ids if article_id not in tombstoned_set
    ]
    deleted_ids: list[int] = [
        article_id for article_id in ids if article_id in tombstoned_set
    ]
    return active_ids, deleted_ids


class KnowledgeGraphSyncService:
    """知识图谱同步服务：将 MySQL 业务数据同步到 Neo4j"""

    # 同步抓取专用超时（秒）：全量数据行较多，且需与并发批量评分/文章列表等，任务抢占 spring R2DBC 连接池，故单独使用较大超时，避免命中默认 5s 读取超时
    SYNC_FETCH_TIMEOUT: int = 30

    # 清理分批大小：每批单独提交事务，避免单事务 DELETE 过多关系击穿，Neo4j 事务内存上限（dbms.memory.transaction.total.max）
    CLEANUP_BATCH_SIZE: int = 1000

    def __init__(
        self,
        neo4j_client: Neo4jClient,
        spring_client: SpringClient,
    ) -> None:
        """初始化知识图谱同步服务，注入 Neo4j 客户端与 Spring 客户端"""
        self.logger = Logger
        self.client = neo4j_client
        self.spring_client = spring_client

    @staticmethod
    def _format_datetime(value: Any) -> str:
        """将 datetime 或字符串统一转为 ISO 格式时间串，空值回落当前时间"""
        if isinstance(value, datetime):
            return value.isoformat()
        if value:
            return str(value)
        return datetime.now().isoformat()

    @staticmethod
    def _compute_content_hash(title: Any, content: Any, tags: Any) -> str:
        """按标题、内容、标签拼接后计算文章内容 MD5 指纹"""
        raw_text = f"{title or ''}||{content or ''}||{tags or ''}"
        return hashlib.md5(raw_text.encode()).hexdigest()

    @staticmethod
    def _build_relation_key(*parts: Any) -> str:
        """用冒号拼接各部分生成图谱关系的唯一键"""
        return ":".join(str(part) for part in parts)

    @staticmethod
    def _extract_deleted_count(summary: Any) -> int:
        """从 Neo4j 写入结果统计中提取删除的节点与关系总数"""
        counters = getattr(summary, "counters", None)
        if counters is None:
            return 0
        return int(getattr(counters, "nodes_deleted", 0) or 0) + int(
            getattr(counters, "relationships_deleted", 0) or 0
        )

    @staticmethod
    def _build_article_tag_relations(
        articles: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """将文章的逗号分隔标签拆解为文章与标签的关联行"""
        relations: list[dict[str, Any]] = []
        for article in articles:
            article_id = article.get("id")
            tags = str(article.get("tags") or "")
            for tag_name in [item.strip() for item in tags.split(",") if item.strip()]:
                relations.append({"articleId": article_id, "tagName": tag_name})
        return relations

    async def _fetch_snapshot(
        self, last_sync_time: Optional[datetime] = None
    ) -> dict[str, list[dict[str, Any]]]:
        """通过Spring各模块独立接口并行获取业务表数据，避免直连MySQL"""
        updated_after = last_sync_time.isoformat() if last_sync_time else None
        # 同步类抓取返回数据量可能较大（全量几千行），使用专用大超时避免命中，远程调用默认 5s 读取超时；与并发批量评分/文章列表等任务抢占 spring，R2DBC 连接池时尤为必要
        fetch_timeout = self.SYNC_FETCH_TIMEOUT
        # 分类/子分类是基础维度，数据量小（通常数十~数百条）且极少变更，增量同步窗口内它们常无更新，若走 updated_after 会导致快照为空、基础节点永远无法写入 Neo4j，故始终全量抓取，确保基础维度完整
        categories_after = None
        sub_categories_after = None
        (
            users,
            categories,
            sub_categories,
            articles,
            likes,
            collects,
            comments,
            focus,
        ) = await asyncio.gather(
            self.spring_client.get_neo4j_sync_users(
                updated_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_categories(
                categories_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_sub_categories(
                sub_categories_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_articles(
                updated_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_likes(
                updated_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_collects(
                updated_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_comments(
                updated_after, timeout=fetch_timeout
            ),
            self.spring_client.get_neo4j_sync_focus(
                updated_after, timeout=fetch_timeout
            ),
        )
        return {
            "users": users,
            "categories": categories,
            "sub_categories": sub_categories,
            "articles": articles,
            "likes": likes,
            "collects": collects,
            "comments": comments,
            "focus": focus,
        }

    def _normalize_users(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将 Spring 返回的用户原始行归一化为图谱用户节点字段"""
        return [
            {
                "id": int(row.get("id") or 0),
                "name": row.get("name") or "",
                "age": int(row.get("age") or 0),
                "email": row.get("email") or "",
                "phone": row.get("phone") or "",
                "role": row.get("role") or "user",
                "img": row.get("img") or "",
                "signature": row.get("signature") or "",
                "createdAt": self._format_datetime(row.get("created_at")),
                "updatedAt": self._format_datetime(row.get("updated_at")),
            }
            for row in rows
            if row.get("id") is not None
        ]

    def _normalize_categories(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将 Spring 返回的一级分类原始行归一化为图谱分类节点字段"""
        return [
            {
                "id": int(row["id"]),
                "name": row.get("name") or "",
                "updatedAt": self._format_datetime(row.get("update_time")),
            }
            for row in rows
            if row.get("id") is not None
        ]

    def _normalize_sub_categories(
        self, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """将子分类原始行归一化为图谱子分类节点字段并保留父分类 ID"""
        return [
            {
                "id": int(row["id"]),
                "name": row.get("name") or "",
                "categoryId": int(row["category_id"])
                if row.get("category_id") is not None
                else None,
                "updatedAt": self._format_datetime(row.get("update_time")),
            }
            for row in rows
            if row.get("id") is not None
        ]

    @staticmethod
    def _is_published_article(row: dict[str, Any]) -> bool:
        """判断文章行是否为已发布状态，知识图谱只收录已发布文章"""
        return str(row.get("status") or "").strip() == "1"

    def _normalize_articles(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将文章原始行归一化为图谱文章节点字段并附加内容哈希，只保留已发布文章"""
        return [
            {
                "id": int(row["id"]),
                "title": row.get("title") or "",
                "tags": row.get("tags") or "",
                "status": str(row.get("status") or ""),
                "views": int(row.get("views") or 0),
                "userId": int(row["user_id"])
                if row.get("user_id") is not None
                else None,
                "subCategoryId": int(row["sub_category_id"])
                if row.get("sub_category_id") is not None
                else None,
                "createAt": self._format_datetime(row.get("create_at")),
                "updateAt": self._format_datetime(row.get("update_at")),
                "contentHash": self._compute_content_hash(
                    row.get("title"), row.get("content"), row.get("tags")
                ),
            }
            for row in rows
            if row.get("id") is not None and self._is_published_article(row)
        ]

    def _normalize_likes(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将点赞记录归一化为用户与文章两端的关系字段"""
        return [
            {
                "userId": int(row["user_id"]),
                "articleId": int(row["article_id"]),
                "createdAt": self._format_datetime(row.get("created_time")),
            }
            for row in rows
            if row.get("user_id") is not None and row.get("article_id") is not None
        ]

    def _normalize_collects(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将收藏记录复用点赞归一化逻辑转为关系字段"""
        return self._normalize_likes(rows)

    def _normalize_comments(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将评论记录归一化为评论关系字段"""
        return [
            {
                "commentId": int(row["id"]),
                "userId": int(row["user_id"]),
                "articleId": int(row["article_id"]),
                "createdAt": self._format_datetime(row.get("create_time")),
            }
            for row in rows
            if row.get("id") is not None
        ]

    def _normalize_focus(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将关注记录归一化为关注者与被关注者两端的关系字段"""
        return [
            {
                "followerId": int(row["user_id"]),
                "followedId": int(row["focus_id"]),
                "createdAt": self._format_datetime(row.get("created_time")),
            }
            for row in rows
            if row.get("user_id") is not None and row.get("focus_id") is not None
        ]

    async def _ensure_schema(self) -> None:
        """安装图谱约束与索引，唯一性声明来自 neomodel 模型"""
        await self.client.install_schema()

    async def _batch_write(
        self,
        rows: list[dict[str, Any]],
        cypher: str,
        label: str,
        batch_size: int = 500,
    ) -> int:
        """将归一化数据按批次执行 Cypher 写入并记录同步进度"""
        if not rows:
            self.logger.info(Messages.NEO4J_SYNC_NO_DATA(label))
            return 0

        total = 0
        for start in range(0, len(rows), batch_size):
            batch = rows[start : start + batch_size]
            await self.client.run_write_query(cypher, {"rows": batch})
            total += len(batch)
            self.logger.info(Messages.NEO4J_SYNC_PROGRESS(label, total, len(rows)))
        return total

    async def _prune_write(
        self, rows: list[dict[str, Any]], cypher: str, label: str
    ) -> None:
        """按主键分批删除与当前快照不一致的关系，空集合直接跳过"""
        if not rows:
            return
        await self._batch_write(rows, cypher, label)

    async def _prune_article_relations(self, articles: list[dict[str, Any]]) -> None:
        """写入前删除与当前快照不一致的文章关系，避免改子分类、作者或标签后残留旧关系"""
        sub_category_rows = [
            {"articleId": item["id"], "subCategoryId": item["subCategoryId"]}
            for item in articles
            if item.get("subCategoryId") is not None
        ]
        author_rows = [
            {"articleId": item["id"], "userId": item["userId"]}
            for item in articles
            if item.get("userId") is not None
        ]
        # 标签是集合语义：不在本次标签列表中的旧标签关系全部删除，标签被清空时 tagNames 为空即删除全部
        tag_rows = [
            {
                "articleId": item["id"],
                "tagNames": [
                    name.strip()
                    for name in str(item.get("tags") or "").split(",")
                    if name.strip()
                ],
            }
            for item in articles
        ]
        await self._prune_write(
            sub_category_rows,
            Scripts.NEO4J_PRUNE_ARTICLE_SUB_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_SUB_CATEGORY_RELATION,
        )
        await self._prune_write(
            author_rows,
            Scripts.NEO4J_PRUNE_ARTICLE_AUTHOR_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_AUTHOR_RELATION,
        )
        await self._prune_write(
            tag_rows,
            Scripts.NEO4J_PRUNE_ARTICLE_TAG_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_TAG_RELATION,
        )

    async def _prune_sub_category_relations(
        self, sub_categories: list[dict[str, Any]]
    ) -> None:
        """写入前删除与当前快照不一致的子分类与父分类关系"""
        rows = [
            {"subCategoryId": item["id"], "categoryId": item["categoryId"]}
            for item in sub_categories
            if item.get("categoryId") is not None
        ]
        await self._prune_write(
            rows,
            Scripts.NEO4J_PRUNE_SUB_CATEGORY_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_SUB_CATEGORY_RELATION,
        )

    async def _cleanup_write(
        self, cypher: str, params: dict[str, Any], label: str
    ) -> int:
        """按保留键分批清理图谱中已不存在的节点或关系，保留键为空时跳过防误删"""

        # 防御性保护：当待保留的键集合为空时，Cypher 的 `WHERE NOT key IN []`，会等价于 `WHERE true`，从而误删图中全部对应关系/节点，这通常意味着上游快照抓取失败（返回空），属于异常情况，必须跳过而非执行全量删除
        keep_keys = params.get("keys") or params.get("ids") or params.get("names")
        if not keep_keys:
            self.logger.warning(Messages.NEO4J_CLEANUP_SKIP_EMPTY(label))
            return 0
        total_deleted = 0
        if "keys" in params:
            # 关系类清理（`DELETE r`，通过 `WHERE NOT key IN $keys` 删关系）：可分批执行，每批单独提交事务，避免单事务内删除过多关系击穿，Neo4j 事务内存上限（dbms.memory.transaction.total.max）
            batch_size = self.CLEANUP_BATCH_SIZE
            for start in range(0, len(keep_keys), batch_size):
                batch = keep_keys[start : start + batch_size]
                batch_params = {**params, "keys": batch}
                summary = await self.client.run_write_query(cypher, batch_params)
                total_deleted += self._extract_deleted_count(summary)
        else:
            """
            节点类清理（`DETACH DELETE n`，通过 `WHERE NOT n.id IN $ids` 删节点）：语义是"删除不在该集合中的所有节点"，若分批切小 $ids，每批都会误删集合之外的全部节点（灾难+OOM），因此必须一次传入完整集合，确保只删除真正不存在的节点，若集合为空则由上面的保护直接跳过
            """
            summary = await self.client.run_write_query(cypher, params)
            total_deleted += self._extract_deleted_count(summary)
        self.logger.info(Messages.NEO4J_SYNC_CLEANUP(label, total_deleted))
        return total_deleted

    async def _has_graph_data(self) -> bool:
        """查询图谱节点总数判断图中是否已存在数据"""
        records = await self.client.run_query(Messages.NEO4J_GRAPH_COUNT_CYPHER)
        if not records:
            return False
        total = records[0].get("total", 0)
        try:
            return int(total) > 0
        except (TypeError, ValueError):
            return False

    async def _cleanup_deleted_graph_data(
        self,
        users: Optional[list[dict[str, Any]]] = None,
        categories: Optional[list[dict[str, Any]]] = None,
        sub_categories: Optional[list[dict[str, Any]]] = None,
        articles: Optional[list[dict[str, Any]]] = None,
        likes: Optional[list[dict[str, Any]]] = None,
        collects: Optional[list[dict[str, Any]]] = None,
        comments: Optional[list[dict[str, Any]]] = None,
        focus: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, int]:
        """按 MySQL 当前完整快照删除 Neo4j 中已经不存在的节点和关系

        注意：调用方（sync_all / sync_incremental）已经在第一阶段抓取并归一化了
        完整快照，这里必须复用传入的归一化数据，禁止再次调用 _fetch_snapshot，
        否则会触发第二次 8 并发远程抓取，叠加占用 spring R2DBC 连接池导致超时
        """
        self.logger.info(Messages.NEO4J_CLEANUP_DELETED_DATA_START_MESSAGE)

        # 直接复用调用方传入的归一化快照（同步任务第一阶段已抓取并归一化），不再二次远程抓取，避免并发占用 spring R2DBC 连接池导致超时
        users = users or []
        categories = categories or []
        sub_categories = sub_categories or []
        articles = articles or []
        likes = likes or []
        collects = collects or []
        comments = comments or []
        focus = focus or []
        article_tag_relations = self._build_article_tag_relations(articles)

        cleanup_result: dict[str, int] = {}

        cleanup_result["published_by"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_PUBLISHED_BY_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["id"], item["userId"])
                    for item in articles
                    if item.get("userId") is not None
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_PUBLISHED_BY_RELATION,
        )

        cleanup_result["article_sub_category"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_ARTICLE_SUB_CATEGORY_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["id"], item["subCategoryId"])
                    for item in articles
                    if item.get("subCategoryId") is not None
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_ARTICLE_SUB_CATEGORY_RELATION,
        )

        cleanup_result["sub_category_category"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_SUB_CATEGORY_CATEGORY_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["id"], item["categoryId"])
                    for item in sub_categories
                    if item.get("categoryId") is not None
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_SUB_CATEGORY_CATEGORY_RELATION,
        )

        cleanup_result["tagged_as"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_TAGGED_AS_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["articleId"], item["tagName"])
                    for item in article_tag_relations
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_TAGGED_AS_RELATION,
        )

        cleanup_result["likes"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_LIKES_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["userId"], item["articleId"])
                    for item in likes
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_LIKE_RELATION,
        )

        cleanup_result["collects"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_COLLECTS_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["userId"], item["articleId"])
                    for item in collects
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_COLLECT_RELATION,
        )

        cleanup_result["commented_on"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_COMMENTED_ON_CYPHER,
            {
                "keys": [
                    self._build_relation_key(
                        item["commentId"], item["userId"], item["articleId"]
                    )
                    for item in comments
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_COMMENT_RELATION,
        )

        cleanup_result["follows"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_FOLLOWS_CYPHER,
            {
                "keys": [
                    self._build_relation_key(item["followerId"], item["followedId"])
                    for item in focus
                ]
            },
            Messages.NEO4J_CLEANUP_LABEL_FOLLOW_RELATION,
        )

        cleanup_result["articles"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_ARTICLES_CYPHER,
            {"ids": [item["id"] for item in articles]},
            Messages.NEO4J_CLEANUP_LABEL_ARTICLE,
        )

        cleanup_result["users"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_USERS_CYPHER,
            {"ids": [item["id"] for item in users]},
            Messages.NEO4J_CLEANUP_LABEL_USER,
        )

        cleanup_result["sub_categories"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_SUB_CATEGORIES_CYPHER,
            {"ids": [item["id"] for item in sub_categories]},
            Messages.NEO4J_CLEANUP_LABEL_SUB_CATEGORY,
        )

        cleanup_result["categories"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_CATEGORIES_CYPHER,
            {"ids": [item["id"] for item in categories]},
            Messages.NEO4J_CLEANUP_LABEL_CATEGORY,
        )

        cleanup_result["tags"] = await self._cleanup_write(
            Scripts.NEO4J_CLEANUP_TAGS_CYPHER,
            {
                "names": sorted(
                    {
                        item["tagName"]
                        for item in article_tag_relations
                        if item.get("tagName")
                    }
                )
            },
            Messages.NEO4J_CLEANUP_LABEL_TAG,
        )

        cleanup_result["total"] = sum(cleanup_result.values())
        self.logger.info(Messages.NEO4J_SYNC_CLEANUP_COMPLETE(cleanup_result))
        return cleanup_result

    async def sync_all(self) -> dict[str, int]:
        """全量同步 MySQL 数据到 Neo4j"""
        self.logger.info(Messages.NEO4J_SYNC_START_MESSAGE)
        await self._ensure_schema()

        result: dict[str, int] = {}

        snapshot = await self._fetch_snapshot()
        users = self._normalize_users(snapshot.get("users", []))
        categories = self._normalize_categories(snapshot.get("categories", []))
        sub_categories = self._normalize_sub_categories(
            snapshot.get("sub_categories", [])
        )
        articles = self._normalize_articles(snapshot.get("articles", []))
        likes = self._normalize_likes(snapshot.get("likes", []))
        collects = self._normalize_collects(snapshot.get("collects", []))
        comments = self._normalize_comments(snapshot.get("comments", []))
        focus = self._normalize_focus(snapshot.get("focus", []))
        # 写入前先收敛关系：MERGE 只加不删，改子分类/作者/标签后必须清掉旧关系
        await self._prune_article_relations(articles)
        await self._prune_sub_category_relations(sub_categories)
        result["users"] = await self._batch_write(
            users, Scripts.NEO4J_MERGE_USERS_CYPHER, Messages.NEO4J_LABEL_USER
        )

        result["categories"] = await self._batch_write(
            categories,
            Scripts.NEO4J_MERGE_CATEGORIES_CYPHER,
            Messages.NEO4J_LABEL_CATEGORY,
        )

        result["sub_categories"] = await self._batch_write(
            sub_categories,
            Scripts.NEO4J_MERGE_SUB_CATEGORIES_CYPHER,
            Messages.NEO4J_LABEL_SUB_CATEGORY,
        )

        result["articles"] = await self._batch_write(
            articles,
            Scripts.NEO4J_MERGE_ARTICLES_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE,
        )

        tag_names: set[str] = set()
        article_tag_relations: list[dict[str, Any]] = []
        for article in articles:
            tags = str(article.get("tags") or "")
            for tag_name in [item.strip() for item in tags.split(",") if item.strip()]:
                tag_names.add(tag_name)
                article_tag_relations.append(
                    {"articleId": article["id"], "tagName": tag_name}
                )
        tags = [{"name": tag_name} for tag_name in sorted(tag_names)]
        result["tags"] = await self._batch_write(
            tags, Scripts.NEO4J_MERGE_TAGS_CYPHER, Messages.NEO4J_LABEL_TAG
        )

        sub_category_relations = [
            {"subCategoryId": item["id"], "categoryId": item["categoryId"]}
            for item in sub_categories
            if item.get("categoryId") is not None
        ]
        result["sub_category_belongs_to_category"] = await self._batch_write(
            sub_category_relations,
            Scripts.NEO4J_MERGE_SUB_CATEGORY_TO_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_SUB_CATEGORY_RELATION,
        )

        article_sub_relations = [
            {"articleId": item["id"], "subCategoryId": item["subCategoryId"]}
            for item in articles
            if item.get("subCategoryId") is not None
        ]
        result["belongs_to"] = await self._batch_write(
            article_sub_relations,
            Scripts.NEO4J_MERGE_ARTICLE_TO_SUB_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_SUB_CATEGORY_RELATION,
        )

        article_user_relations = [
            {"articleId": item["id"], "userId": item["userId"]}
            for item in articles
            if item.get("userId") is not None
        ]
        result["published_by"] = await self._batch_write(
            article_user_relations,
            Scripts.NEO4J_MERGE_PUBLISHED_BY_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_AUTHOR_RELATION,
        )

        result["tagged_as"] = await self._batch_write(
            article_tag_relations,
            Scripts.NEO4J_MERGE_TAGGED_AS_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_TAG_RELATION,
        )

        result["likes"] = await self._batch_write(
            likes,
            Scripts.NEO4J_MERGE_LIKES_CYPHER,
            Messages.NEO4J_LABEL_LIKE_RELATION,
        )

        result["collects"] = await self._batch_write(
            collects,
            Scripts.NEO4J_MERGE_COLLECTS_CYPHER,
            Messages.NEO4J_LABEL_COLLECT_RELATION,
        )

        result["commented_on"] = await self._batch_write(
            comments,
            Scripts.NEO4J_MERGE_COMMENTED_ON_CYPHER,
            Messages.NEO4J_LABEL_COMMENT_RELATION,
        )

        result["follows"] = await self._batch_write(
            focus,
            Scripts.NEO4J_MERGE_FOLLOWS_CYPHER,
            Messages.NEO4J_LABEL_FOLLOW_RELATION,
        )

        # 全量同步以全量快照 MERGE 重建图，cleanup 冗余且有误删风险，历史脏数据通过清空重建兜底
        self.logger.info(Messages.NEO4J_FULL_SYNC_SKIP_CLEANUP_MESSAGE)

        self.logger.info(Messages.NEO4J_SYNC_FULL_COMPLETE(result))
        await invalidate_graph_signal_caches_full()
        return result

    async def sync_incremental(
        self, last_sync_time: Optional[datetime]
    ) -> dict[str, int]:
        """增量同步 MySQL 数据到 Neo4j，如果图为空则退化为全量同步"""
        await self._ensure_schema()

        has_graph_data = await self._has_graph_data()
        if not has_graph_data:
            self.logger.info(Messages.NEO4J_GRAPH_EMPTY_FULL_SYNC_MESSAGE)
            return await self.sync_all()

        if last_sync_time is None:
            self.logger.info(Messages.NEO4J_GRAPH_EMPTY_FULL_SYNC_MESSAGE)
            return await self.sync_all()

        self.logger.info(Messages.NEO4J_INCREMENTAL_SYNC_START_MESSAGE)

        result: dict[str, int] = {}

        snapshot = await self._fetch_snapshot(last_sync_time)
        users = self._normalize_users(snapshot.get("users", []))
        categories = self._normalize_categories(snapshot.get("categories", []))
        sub_categories = self._normalize_sub_categories(
            snapshot.get("sub_categories", [])
        )
        articles = self._normalize_articles(snapshot.get("articles", []))
        likes = self._normalize_likes(snapshot.get("likes", []))
        collects = self._normalize_collects(snapshot.get("collects", []))
        comments = self._normalize_comments(snapshot.get("comments", []))
        focus = self._normalize_focus(snapshot.get("focus", []))
        # 写入前先收敛关系：增量的文章是水位线之后变更过的行，改子分类/作者/标签后必须清掉旧关系
        await self._prune_article_relations(articles)
        await self._prune_sub_category_relations(sub_categories)
        result["users"] = await self._batch_write(
            users, Scripts.NEO4J_MERGE_USERS_CYPHER, Messages.NEO4J_LABEL_USER
        )

        result["categories"] = await self._batch_write(
            categories,
            Scripts.NEO4J_MERGE_CATEGORIES_CYPHER,
            Messages.NEO4J_LABEL_CATEGORY,
        )

        result["sub_categories"] = await self._batch_write(
            sub_categories,
            Scripts.NEO4J_MERGE_SUB_CATEGORIES_CYPHER,
            Messages.NEO4J_LABEL_SUB_CATEGORY,
        )

        result["articles"] = await self._batch_write(
            articles,
            Scripts.NEO4J_MERGE_ARTICLES_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE,
        )

        tag_names: set[str] = set()
        article_tag_relations: list[dict[str, Any]] = []
        for article in articles:
            tags = str(article.get("tags") or "")
            for tag_name in [item.strip() for item in tags.split(",") if item.strip()]:
                tag_names.add(tag_name)
                article_tag_relations.append(
                    {"articleId": article["id"], "tagName": tag_name}
                )
        tags = [{"name": tag_name} for tag_name in sorted(tag_names)]
        result["tags"] = await self._batch_write(
            tags, Scripts.NEO4J_MERGE_TAGS_CYPHER, Messages.NEO4J_LABEL_TAG
        )

        sub_category_relations = [
            {"subCategoryId": item["id"], "categoryId": item["categoryId"]}
            for item in sub_categories
            if item.get("categoryId") is not None
        ]
        result["sub_category_belongs_to_category"] = await self._batch_write(
            sub_category_relations,
            Scripts.NEO4J_MERGE_SUB_CATEGORY_TO_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_SUB_CATEGORY_RELATION,
        )

        article_sub_relations = [
            {"articleId": item["id"], "subCategoryId": item["subCategoryId"]}
            for item in articles
            if item.get("subCategoryId") is not None
        ]
        result["belongs_to"] = await self._batch_write(
            article_sub_relations,
            Scripts.NEO4J_MERGE_ARTICLE_TO_SUB_CATEGORY_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_SUB_CATEGORY_RELATION,
        )

        article_user_relations = [
            {"articleId": item["id"], "userId": item["userId"]}
            for item in articles
            if item.get("userId") is not None
        ]
        result["published_by"] = await self._batch_write(
            article_user_relations,
            Scripts.NEO4J_MERGE_PUBLISHED_BY_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_AUTHOR_RELATION,
        )

        result["tagged_as"] = await self._batch_write(
            article_tag_relations,
            Scripts.NEO4J_MERGE_TAGGED_AS_CYPHER,
            Messages.NEO4J_LABEL_ARTICLE_TAG_RELATION,
        )

        result["likes"] = await self._batch_write(
            likes,
            Scripts.NEO4J_MERGE_LIKES_CYPHER,
            Messages.NEO4J_LABEL_LIKE_RELATION,
        )

        result["collects"] = await self._batch_write(
            collects,
            Scripts.NEO4J_MERGE_COLLECTS_CYPHER,
            Messages.NEO4J_LABEL_COLLECT_RELATION,
        )

        result["commented_on"] = await self._batch_write(
            comments,
            Scripts.NEO4J_MERGE_COMMENTED_ON_CYPHER,
            Messages.NEO4J_LABEL_COMMENT_RELATION,
        )

        result["follows"] = await self._batch_write(
            focus,
            Scripts.NEO4J_MERGE_FOLLOWS_CYPHER,
            Messages.NEO4J_LABEL_FOLLOW_RELATION,
        )

        # 增量同步不做"按快照删全图"的清理：增量快照仅含窗口内变更记录，
        # 不含已删除的记录，无法安全判断哪些节点/关系应从图中移除，若用
        # 增量快照执行清理（如 articles 仅 1 篇时 `WHERE NOT id IN [1篇]`），
        # 会误删全图绝大部分节点并击穿 Neo4j 事务内存上限（OOM）
        # 全图清理仅由全量同步 sync_all 在安全快照下执行；已删除数据的清理
        # 由周期性全量同步兜底
        self.logger.info(Messages.NEO4J_INCREMENTAL_SKIP_CLEANUP_MESSAGE)

        if not any(result.values()):
            self.logger.info(Messages.NEO4J_NO_INCREMENTAL_DATA_MESSAGE)

        # 分类/子分类变更影响同子分类信号的文章范围无法枚举，退化为整体失效；
        # 文章与用户行为变更则按已知 id 精确失效
        if categories or sub_categories:
            await invalidate_graph_signal_caches_full()
        else:
            await invalidate_graph_signal_cache_for_articles(
                [item["id"] for item in articles]
            )
            await invalidate_graph_signal_cache_for_users(
                [item["userId"] for item in likes + collects + comments]
                + [item["followerId"] for item in focus]
            )
        return result

    @staticmethod
    def _split_change_items(
        items: list[dict[str, Any]],
    ) -> tuple[list[int], list[int], Optional[int], str]:
        """拆分变更事件为写入主键、删除主键、触发用户与事件时间"""
        upsert_ids: list[int] = []
        delete_ids: list[int] = []
        trigger_user_id: Optional[int] = None
        occurred_at = ""
        for event in items:
            change_type = str(event.get("change_type") or "")
            ids = [int(item) for item in (event.get("ids") or []) if item is not None]
            if change_type == "delete":
                delete_ids.extend(ids)
            else:
                upsert_ids.extend(ids)
            trigger = event.get("trigger_user_id")
            if trigger is not None:
                trigger_user_id = int(trigger)
            if event.get("occurred_at"):
                occurred_at = str(event["occurred_at"])
        return upsert_ids, delete_ids, trigger_user_id, occurred_at

    async def sync_changes(self, events: list[dict[str, Any]]) -> dict[str, int]:
        """按变更事件精确同步图谱：节点按主键写入或删除，关系按主键两端写入或删除"""
        await self._ensure_schema()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for event in events:
            resource = str(event.get("resource") or "")
            if not resource:
                continue
            grouped.setdefault(resource, []).append(event)

        handlers = {
            "articles": self._sync_article_changes,
            "user": self._sync_user_changes,
            "category": self._sync_category_changes,
            "sub_category": self._sync_sub_category_changes,
            "likes": self._sync_like_changes,
            "collects": self._sync_collect_changes,
            "comments": self._sync_comment_changes,
            "focus": self._sync_focus_changes,
        }

        result: dict[str, int] = {}
        article_ids: list[int] = []
        behavior_user_ids: list[int] = []
        needs_full_invalidation = False
        for resource, items in grouped.items():
            handler = handlers.get(resource)
            if handler is None:
                self.logger.warning(f"{Messages.SYNC_NEO4J_EXACT_SKIPPED}: {resource}")
                continue
            result.update(await handler(items))

            # 文章变更可按文章 id 精确失效；点赞/收藏/评论/关注变更按触发用户失效其个性化信号；
            # 用户资料与分类维度变更的影响范围无法枚举，退化为整体失效
            if resource == "articles":
                upsert_ids, delete_ids, _, _ = self._split_change_items(items)
                article_ids.extend(upsert_ids)
                article_ids.extend(delete_ids)
            elif resource in {"likes", "collects", "comments", "focus"}:
                _, _, trigger_user_id, _ = self._split_change_items(items)
                if trigger_user_id is not None:
                    behavior_user_ids.append(trigger_user_id)
            else:
                needs_full_invalidation = True

        if needs_full_invalidation:
            await invalidate_graph_signal_caches_full()
        else:
            await invalidate_graph_signal_cache_for_articles(article_ids)
            await invalidate_graph_signal_cache_for_users(behavior_user_ids)
        return result

    async def _sync_article_changes(
        self, items: list[dict[str, Any]]
    ) -> dict[str, int]:
        """按变更事件同步文章节点及其子分类、作者、标签关系，删除时按 ID 清理"""
        upsert_ids, delete_ids, _, _ = self._split_change_items(items)
        result: dict[str, int] = {}
        if delete_ids:
            await mark_tombstoned_article_ids(delete_ids)
        if upsert_ids:
            upsert_ids, tombstoned_ids = await filter_tombstoned_article_ids(upsert_ids)
            delete_ids = sorted(set(delete_ids) | set(tombstoned_ids))
        if upsert_ids:
            rows = await self.spring_client.get_articles_by_ids(upsert_ids)
            articles = self._normalize_articles(rows)
            # 已取消发布或已删除的文章不进图，转为删除以清掉取消发布后残留的节点
            published_ids = {item["id"] for item in articles}
            delete_ids = sorted(set(delete_ids) | (set(upsert_ids) - published_ids))
            # 写入前先收敛关系，避免改子分类、作者或标签后旧关系残留
            await self._prune_article_relations(articles)
            result["articles"] = await self._batch_write(
                articles,
                Scripts.NEO4J_MERGE_ARTICLES_CYPHER,
                Messages.NEO4J_LABEL_ARTICLE,
            )
            sub_relations = [
                {"articleId": item["id"], "subCategoryId": item["subCategoryId"]}
                for item in articles
                if item.get("subCategoryId") is not None
            ]
            author_relations = [
                {"articleId": item["id"], "userId": item["userId"]}
                for item in articles
                if item.get("userId") is not None
            ]
            tag_relations = self._build_article_tag_relations(articles)
            result["belongs_to"] = await self._batch_write(
                sub_relations,
                Scripts.NEO4J_MERGE_ARTICLE_TO_SUB_CATEGORY_CYPHER,
                Messages.NEO4J_LABEL_ARTICLE_SUB_CATEGORY_RELATION,
            )
            result["published_by"] = await self._batch_write(
                author_relations,
                Scripts.NEO4J_MERGE_PUBLISHED_BY_CYPHER,
                Messages.NEO4J_LABEL_ARTICLE_AUTHOR_RELATION,
            )
            result["tagged_as"] = await self._batch_write(
                tag_relations,
                Scripts.NEO4J_MERGE_TAGGED_AS_CYPHER,
                Messages.NEO4J_LABEL_ARTICLE_TAG_RELATION,
            )
        if delete_ids:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_ARTICLES_BY_IDS_CYPHER, {"ids": delete_ids}
            )
            result["articles_deleted"] = len(delete_ids)
        return result

    async def _sync_user_changes(self, items: list[dict[str, Any]]) -> dict[str, int]:
        """按变更事件按 ID 拉取用户数据并同步或删除图谱用户节点"""
        upsert_ids, delete_ids, _, _ = self._split_change_items(items)
        result: dict[str, int] = {}
        if upsert_ids:
            rows = await self.spring_client.get_users_by_ids(upsert_ids)
            users = self._normalize_users(rows)
            result["users"] = await self._batch_write(
                users, Scripts.NEO4J_MERGE_USERS_CYPHER, Messages.NEO4J_LABEL_USER
            )
        if delete_ids:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_USERS_BY_IDS_CYPHER, {"ids": delete_ids}
            )
            result["users_deleted"] = len(delete_ids)
        return result

    async def _sync_category_changes(
        self, items: list[dict[str, Any]]
    ) -> dict[str, int]:
        """按变更事件按 ID 拉取分类数据并同步或删除图谱分类节点"""
        upsert_ids, delete_ids, _, _ = self._split_change_items(items)
        result: dict[str, int] = {}
        if upsert_ids:
            rows = await self.spring_client.get_categories_by_ids(upsert_ids)
            categories = self._normalize_categories(rows)
            result["categories"] = await self._batch_write(
                categories,
                Scripts.NEO4J_MERGE_CATEGORIES_CYPHER,
                Messages.NEO4J_LABEL_CATEGORY,
            )
        if delete_ids:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_CATEGORIES_BY_IDS_CYPHER, {"ids": delete_ids}
            )
            # 删除分类会级联删除其子分类，子分类节点需按 categoryId 一并删除，避免残留孤立节点
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_SUB_CATEGORIES_BY_CATEGORY_IDS_CYPHER,
                {"categoryIds": delete_ids},
            )
            result["categories_deleted"] = len(delete_ids)
        return result

    async def _sync_sub_category_changes(
        self, items: list[dict[str, Any]]
    ) -> dict[str, int]:
        """按变更事件同步子分类节点及其与父分类的从属关系"""
        upsert_ids, delete_ids, _, _ = self._split_change_items(items)
        result: dict[str, int] = {}
        if upsert_ids:
            rows = await self.spring_client.get_sub_categories_by_ids(upsert_ids)
            sub_categories = self._normalize_sub_categories(rows)
            # 写入前先收敛关系，避免改父分类后旧关系残留
            await self._prune_sub_category_relations(sub_categories)
            result["sub_categories"] = await self._batch_write(
                sub_categories,
                Scripts.NEO4J_MERGE_SUB_CATEGORIES_CYPHER,
                Messages.NEO4J_LABEL_SUB_CATEGORY,
            )
            relations = [
                {"subCategoryId": item["id"], "categoryId": item["categoryId"]}
                for item in sub_categories
                if item.get("categoryId") is not None
            ]
            result["sub_category_belongs_to_category"] = await self._batch_write(
                relations,
                Scripts.NEO4J_MERGE_SUB_CATEGORY_TO_CATEGORY_CYPHER,
                Messages.NEO4J_LABEL_SUB_CATEGORY_RELATION,
            )
        if delete_ids:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_SUB_CATEGORIES_BY_IDS_CYPHER, {"ids": delete_ids}
            )
            result["sub_categories_deleted"] = len(delete_ids)
        return result

    async def _sync_like_changes(self, items: list[dict[str, Any]]) -> dict[str, int]:
        """按变更事件同步用户对文章的点赞关系写入或删除"""
        return await self._sync_article_relation_changes(
            items,
            Scripts.NEO4J_MERGE_LIKES_CYPHER,
            Scripts.NEO4J_DELETE_LIKES_RELATIONS_CYPHER,
            Messages.NEO4J_LABEL_LIKE_RELATION,
        )

    async def _sync_collect_changes(
        self, items: list[dict[str, Any]]
    ) -> dict[str, int]:
        """按变更事件同步用户对文章的收藏关系写入或删除"""
        return await self._sync_article_relation_changes(
            items,
            Scripts.NEO4J_MERGE_COLLECTS_CYPHER,
            Scripts.NEO4J_DELETE_COLLECTS_RELATIONS_CYPHER,
            Messages.NEO4J_LABEL_COLLECT_RELATION,
        )

    async def _sync_article_relation_changes(
        self,
        items: list[dict[str, Any]],
        merge_cypher: str,
        delete_cypher: str,
        label: str,
    ) -> dict[str, int]:
        """点赞、收藏等以触发用户与目标文章为两端的关系同步"""
        upsert_rows: list[dict[str, Any]] = []
        delete_rows: list[dict[str, Any]] = []
        for event in items:
            trigger = event.get("trigger_user_id")
            if trigger is None:
                continue
            is_delete = str(event.get("change_type") or "") == "delete"
            for article_id in event.get("ids") or []:
                row = {
                    "userId": int(trigger),
                    "articleId": int(article_id),
                    "createdAt": str(event.get("occurred_at") or ""),
                }
                if is_delete:
                    delete_rows.append(row)
                else:
                    upsert_rows.append(row)
        result: dict[str, int] = {}
        if upsert_rows:
            result[label] = await self._batch_write(upsert_rows, merge_cypher, label)
        if delete_rows:
            await self.client.run_write_query(delete_cypher, {"rows": delete_rows})
            result[f"{label}_deleted"] = len(delete_rows)
        return result

    async def _sync_focus_changes(self, items: list[dict[str, Any]]) -> dict[str, int]:
        """按变更事件同步用户之间的关注关系写入或删除"""
        upsert_rows: list[dict[str, Any]] = []
        delete_rows: list[dict[str, Any]] = []
        for event in items:
            trigger = event.get("trigger_user_id")
            if trigger is None:
                continue
            is_delete = str(event.get("change_type") or "") == "delete"
            for followed_id in event.get("ids") or []:
                row = {
                    "followerId": int(trigger),
                    "followedId": int(followed_id),
                    "createdAt": str(event.get("occurred_at") or ""),
                }
                if is_delete:
                    delete_rows.append(row)
                else:
                    upsert_rows.append(row)
        result: dict[str, int] = {}
        if upsert_rows:
            result["follows"] = await self._batch_write(
                upsert_rows,
                Scripts.NEO4J_MERGE_FOLLOWS_CYPHER,
                Messages.NEO4J_LABEL_FOLLOW_RELATION,
            )
        if delete_rows:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_FOLLOWS_RELATIONS_CYPHER, {"rows": delete_rows}
            )
            result["follows_deleted"] = len(delete_rows)
        return result

    async def _sync_comment_changes(
        self, items: list[dict[str, Any]]
    ) -> dict[str, int]:
        """按变更事件按 ID 拉取评论并同步或删除评论关系"""
        upsert_ids, delete_ids, _, _ = self._split_change_items(items)
        result: dict[str, int] = {}
        if upsert_ids:
            rows = await self.spring_client.get_comments_by_ids(upsert_ids)
            comments = self._normalize_comments(rows)
            result["commented_on"] = await self._batch_write(
                comments,
                Scripts.NEO4J_MERGE_COMMENTED_ON_CYPHER,
                Messages.NEO4J_LABEL_COMMENT_RELATION,
            )
        if delete_ids:
            await self.client.run_write_query(
                Scripts.NEO4J_DELETE_COMMENTED_ON_BY_IDS_CYPHER,
                {"commentIds": delete_ids},
            )
            result["commented_on_deleted"] = len(delete_ids)
        return result


@lru_cache
def get_knowledge_graph_sync_service() -> KnowledgeGraphSyncService:
    """获取知识图谱同步服务单例"""
    return KnowledgeGraphSyncService(get_neo4j_client(), get_spring_client())


async def _sync_neo4j_changes(events: list[dict[str, Any]]) -> None:
    """执行 Neo4j 精确同步并记录结果，异常向上抛出供 MQ 重试"""
    try:
        service = get_knowledge_graph_sync_service()
        result = await service.sync_changes(events)
        Logger.info(f"{Messages.SYNC_NEO4J_EXACT_COMPLETED}: {result}")
    except Exception as e:
        Logger.error(Messages.NEO4J_MYSQL_SYNC_FAILED(e))
        raise


async def sync_neo4j_changes_async(events: list[dict[str, Any]]) -> None:
    """按变更事件精确同步 Neo4j，使用 Redis 分布式锁等待上一个任务完成"""
    if not events:
        return
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_NEO4J_SYNC
    async with task_lock_context(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        max_wait_seconds=Defaults.LOCK_SYNC_EVENT_WAIT_SECONDS,
    ):
        await _sync_neo4j_changes(events)


async def sync_neo4j_manually_async(
    force_full: bool, max_wait_seconds: Optional[float] = None
) -> None:
    """手动触发 Neo4j 增量兜底或全量重建，进程串行加有限等待分布式锁"""
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_NEO4J_SYNC
    async with manual_task_lock(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        max_wait_seconds=max_wait_seconds,
    ):
        await _sync_mysql_to_neo4j(force_full=force_full)


async def _save_sync_time(sync_time: datetime) -> None:
    """将 Neo4j 同步时间保存到 Redis"""
    try:
        redis_client = get_redis_client()
        await redis_client.set(RedisKeys.NEO4J_SYNC_TIME, sync_time.isoformat())
        Logger.info(Messages.NEO4J_SYNC_TIME_SAVED(sync_time.isoformat()))
    except Exception as e:
        Logger.error(Messages.NEO4J_SYNC_TIME_SAVE_FAILED(e))


async def _get_last_sync_time() -> Optional[datetime]:
    """从 Redis 获取上次 Neo4j 同步时间"""
    try:
        redis_client = get_redis_client()
        timestamp_str = await redis_client.get(RedisKeys.NEO4J_SYNC_TIME)
        if timestamp_str:
            return datetime.fromisoformat(timestamp_str)
    except Exception as e:
        Logger.warning(Messages.NEO4J_SYNC_TIME_READ_FAILED(e))
    return None


async def _sync_mysql_to_neo4j(force_full: bool = False) -> dict[str, int]:
    """同步 MySQL 数据到 Neo4j

    force_full=False（默认，增量同步）：仅同步窗口内变更的数据，不做全图清理，
        避免用增量快照误删全图（见 sync_incremental 说明）
    force_full=True（全量同步）：拉取全量快照并安全执行清理，用于周期性兜底
        清理 MySQL 中已删除的记录
    """
    sync_start_time = datetime.now()
    Logger.info(Messages.NEO4J_TASK_START_MESSAGE)

    try:
        sync_service = get_knowledge_graph_sync_service()
        if force_full:
            result = await sync_service.sync_all()
        else:
            last_sync_time = await _get_last_sync_time()
            result = await sync_service.sync_incremental(last_sync_time)
        if any(result.values()):
            await _save_sync_time(sync_start_time)
        Logger.info(Messages.NEO4J_TASK_FINISH_MESSAGE(result))
        return result
    except Exception as e:
        Logger.error(Messages.NEO4J_MYSQL_SYNC_FAILED(e))
        return {}


async def sync_mysql_to_neo4j_async(force_full: bool = False) -> None:
    """同步 MySQL 数据到 Neo4j，使用 Redis 分布式锁避免多实例重复执行

    force_full=True 时执行全量同步（含安全清理），用于周期性兜底清理已删除数据
    """
    lock_key: str = RedisKeys.LOCK_TASK_NEO4J_SYNC
    lock_expire: int = RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE

    redis_client = get_redis_client()
    async with task_lock_context(
        redis_client,
        lock_key,
        lock_expire,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        scheduled=True,
    ) as acquired:
        if not acquired:
            return
        await _sync_mysql_to_neo4j(force_full=force_full)
