import traceback
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Messages, Scripts
from app.core.telemetry.metrics import db_pool

Base = declarative_base()

server_config: dict[str, Any] = load_config("server")
mysql_config: dict[str, Any] = load_config("database")["mysql"]
SERVER_MODE: str = str(server_config["mode"]).strip().lower()
HOST: str = mysql_config["host"]
PORT: int = mysql_config["port"]
DATABASE: str = mysql_config["database"]
USER: str = mysql_config["user"]
PASSWORD: str = str(mysql_config["password"])
ENCODED_PASSWORD: str = quote_plus(str(PASSWORD))

ASYNC_DATABASE_URL: str = f"mysql+aiomysql://{USER}:{ENCODED_PASSWORD}@{HOST}:{PORT}/{DATABASE}?charset=utf8mb4"

POOL_SIZE: int = int(mysql_config["pool_size"])
MAX_OVERFLOW: int = int(mysql_config["max_overflow"])
POOL_RECYCLE: int = int(mysql_config["pool_recycle"])
POOL_PRE_PING: bool = mysql_config["pool_pre_ping"]
POOL_TIMEOUT: int = int(mysql_config["pool_timeout"])
AUTOCOMMIT: bool = mysql_config["autocommit"]
# SQL 日志回显开关：优先使用显式配置，未配置时根据 SERVER_MODE 自动判断
_echo_val = mysql_config.get("echo")
ECHO: bool = _echo_val if _echo_val is not None else SERVER_MODE == "dev"

async_engine: AsyncEngine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=ECHO,
    pool_pre_ping=POOL_PRE_PING,
    pool_recycle=POOL_RECYCLE,
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_timeout=POOL_TIMEOUT,
    connect_args={
        "autocommit": AUTOCOMMIT,
    },
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    autoflush=False,
    expire_on_commit=False,
    class_=AsyncSession,
)

if isinstance(async_engine.pool, AsyncAdaptedQueuePool):
    db_pool.labels("mysql", "used").set_function(async_engine.pool.checkedout)
    if POOL_SIZE > 0 and MAX_OVERFLOW >= 0:
        db_pool.labels("mysql", "limit").set(POOL_SIZE + MAX_OVERFLOW)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库异步会话（aiomysql 驱动，不阻塞 asyncio 事件循环）

    使用 AsyncSessionLocal + aiomysql 异步驱动，所有数据库操作均通过
    await 执行，完全释放 asyncio 事件循环
    """
    async with AsyncSessionLocal() as session:
        yield session


async def create_tables_async() -> bool:
    """
    创建缺失的表及其索引，补齐默认 AI 模型配置，返回是否插入了配置

    SQLAlchemy 的 create_all 只负责创建缺失的表与其声明的索引，不会执行已有表的结构迁移；
    已有表的新增索引属于人工 DDL，启动期不再补齐
    """

    try:
        async with async_engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            seeded = await connection.execute(text(Scripts.INSERT_AI_USER_CONFIG))
        Logger.info(Messages.DATABASE_TABLE_INITIALIZATION_SUCCESS)
        return seeded.rowcount > 0
    except Exception as e:
        Logger.error(Messages.DATABASE_TABLE_CREATION_FAILED(e))
        Logger.error(traceback.format_exc())
        return False
