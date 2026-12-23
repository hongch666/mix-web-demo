from .clickhouse import create_warehouse_tables_async
from .mysql import create_tables_async
from .postgresql import ensure_pgvector_extension_async


async def init_databases_async() -> bool:
    """按存储分别初始化，返回 MySQL 业务表初始化是否成功"""

    mysql_initialized = await create_tables_async()
    await create_warehouse_tables_async()
    await ensure_pgvector_extension_async()
    return mysql_initialized
