from fastapi import FastAPI

from app.core.config import load_config
from app.core.constants import SwaggerConfig
from app.core.errors import exception_handlers
from app.core.middleware import middlewares
from app.core.swagger import setup_openapi
from app.core.telemetry import instrument_fastapi
from app.internal.api import routers

from .lifespan import lifespan


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例

    Returns:
        FastAPI: 配置完成的 FastAPI 应用实例
    """
    app: FastAPI = FastAPI(
        title=SwaggerConfig.SWAGGER_TITLE,
        description=SwaggerConfig.SWAGGER_DESCRIPTION,
        version=SwaggerConfig.SWAGGER_VERSION,
        openapi_tags=SwaggerConfig.OPENAPI_TAGS,
        lifespan=lifespan,
    )

    # ASGI 服务器监控与追踪
    instrument_fastapi(app)

    # 覆写 openapi 方法以设置 OpenAPI 版本
    setup_openapi(app)

    # 添加中间件
    for middleware in middlewares:
        app.add_middleware(middleware)

    # 添加异常处理器
    for exception_class, handler in exception_handlers.items():
        app.add_exception_handler(exception_class, handler)

    # 注册路由
    for router in routers:
        app.include_router(router)

    # lazy-import: 仅在创建应用时初始化 GraphQL schema
    from app.internal.graphql import setup_graphql

    if load_config("graphql").get("enabled", True):
        setup_graphql(app)
    return app
