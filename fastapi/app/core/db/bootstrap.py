import asyncio

from .clickhouse import create_warehouse_tables_async
from .mysql import create_tables_async
from .postgresql import ensure_pgvector_extension_async


async def init_databases_async() -> bool:
    """按存储分别并发初始化，返回 MySQL 业务表初始化是否成功"""

    mysql_initialized, _, _ = await asyncio.gather(
        create_tables_async(),
        create_warehouse_tables_async(),
        ensure_pgvector_extension_async(),
    )
    return mysql_initialized
