from .clickhouse import create_warehouse_tables_async
from .mysql import create_tables_async
from .postgresql import ensure_pgvector_extension_async


async def init_databases_async() -> None:
    """按存储分别初始化：只创建缺失的表，索引随建表创建，已有表不做变更"""

    await create_tables_async()
    await create_warehouse_tables_async()
    await ensure_pgvector_extension_async()
