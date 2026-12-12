import asyncio
from functools import lru_cache
from typing import Any

import psycopg2

from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Messages, PostgreSQLExtension


def get_postgres_config() -> dict[str, Any]:
    """获取 PostgreSQL 配置"""
    return load_config("database")["postgres"]


@lru_cache
def get_pgvector_connection_string() -> str:
    """
    获取 PostgreSQL 向量存储连接字符串（LangChain PGVector 使用）

    Returns:
        psycopg2 格式连接字符串: postgresql+psycopg2://user:password@host:port/database
    """
    try:
        cfg = get_postgres_config()
        connection_string = (
            f"postgresql+psycopg2://{cfg['user']}:{cfg['password']}"
            f"@{cfg['host']}:{cfg['port']}/{cfg['database']}"
        )
        Logger.info(
            Messages.POSTGRES_CONNECTION_STRING_CREATED(
                cfg["host"], cfg["port"], cfg["database"]
            )
        )
        return connection_string
    except Exception as e:
        Logger.error(Messages.POSTGRES_CONNECTION_STRING_CREATE_FAILED(e))
        raise


async def ensure_pgvector_extension_async() -> None:
    """启用 pgvector 扩展

    向量表由 LangChain PGVector 在首次写入时创建，ANN 索引与列维度属于人工 DDL，
    启动期不再补齐，避免对已有表做结构变更
    """

    await asyncio.to_thread(_ensure_pgvector_extension_sync)


def _ensure_pgvector_extension_sync() -> None:
    """同步执行扩展创建 DDL，由异步入口放入线程池调用"""

    cfg: dict[str, Any] = get_postgres_config()
    try:
        connection = psycopg2.connect(
            host=cfg["host"],
            port=cfg["port"],
            dbname=cfg["database"],
            user=cfg["user"],
            password=cfg["password"],
            connect_timeout=5,
        )
    except Exception as e:
        Logger.error(Messages.PGVECTOR_EXTENSION_INITIALIZATION_FAILED(e))
        return

    try:
        # DDL 自带 IF NOT EXISTS，autocommit 避免长事务持有锁
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(PostgreSQLExtension.CREATE)
        Logger.info(Messages.PGVECTOR_EXTENSION_INITIALIZATION_SUCCESS)
    except Exception as e:
        Logger.error(Messages.PGVECTOR_EXTENSION_INITIALIZATION_FAILED(e))
    finally:
        connection.close()
