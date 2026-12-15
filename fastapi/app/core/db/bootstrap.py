from .clickhouse import create_warehouse_tables_async
from .mysql import create_tables_async
from .postgresql import ensure_pgvector_extension_async


async def init_databases_async() -> bool:
    """按存储分别初始化，返回 MySQL 是否插入了默认 AI 模型配置"""

    ai_configs_seeded = await create_tables_async()
    await create_warehouse_tables_async()
    await ensure_pgvector_extension_async()
    return ai_configs_seeded
