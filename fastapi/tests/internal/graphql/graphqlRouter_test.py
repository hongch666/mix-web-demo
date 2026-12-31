import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from graphql import GraphQLError
from strawberry.types import ExecutionResult

from app.core.constants import Messages
from app.core.errors import BusinessException, exception_handlers
from app.internal.graphql import schema, setup_graphql
import app.internal.graphql.graphqlRouter as graphql_router_module


def _build_app() -> FastAPI:
    """构造挂载 GraphQL 子图路由的最小应用"""
    app = FastAPI()
    for exception_class, handler in exception_handlers.items():
        app.add_exception_handler(exception_class, handler)
    setup_graphql(app)
    return app


def test_subgraph_only_registers_post_and_hides_it_from_openapi() -> None:
    """子图仅注册 POST 路由，不暴露 OpenAPI 且无令牌请求返回 401"""
    app = _build_app()
    client = TestClient(app)

    assert "/_graphql" not in app.openapi()["paths"]
    assert client.get("/_graphql").status_code == 405
    response = client.post("/_graphql", json={"query": "{ chatBootstrap { models } }"})
    assert response.status_code == 401


def _process_result(original_error: BaseException) -> dict:
    """使用真实子图 Router 处理带原始异常的执行结果"""
    router = graphql_router_module.SubgraphRouter(schema)
    request = SimpleNamespace(headers={}, method="POST", url="/_graphql")
    error = GraphQLError("boom", original_error=original_error)
    result = ExecutionResult(data=None, errors=[error])
    return asyncio.run(router.process_result(request, result))  # type: ignore[arg-type]


def test_process_result_maps_business_exception_to_shared_error_shape() -> None:
    """业务异常保留状态码与中文消息并映射为共享扩展结构"""
    response = _process_result(BusinessException("无权访问", 403, "NO_PERMISSION"))

    error = response["errors"][0]
    assert error["message"] == "无权访问"
    assert error["extensions"] == {
        "httpStatus": 403,
        "msg": "无权访问",
        "code": "BUSINESS_ERROR",
        "errorId": "NO_PERMISSION",
        "service": "fastapi",
        "traceId": None,
    }


def test_process_result_maps_validation_error_to_bad_user_input() -> None:
    """参数校验类异常映射为 400 与统一参数错误提示"""
    response = _process_result(ValueError("invalid user id"))

    error = response["errors"][0]
    assert error["message"] == Messages.GRAPHQL_ARGUMENTS_INVALID
    assert error["extensions"] == {
        "httpStatus": 400,
        "msg": Messages.GRAPHQL_ARGUMENTS_INVALID,
        "code": "BAD_USER_INPUT",
        "errorId": "BAD_REQUEST",
        "service": "fastapi",
        "traceId": None,
    }


def test_process_result_masks_unexpected_exception_as_server_busy() -> None:
    """未知异常脱敏为 500 服务繁忙错误，不泄露内部异常信息"""
    response = _process_result(RuntimeError("database password leaked"))

    error = response["errors"][0]
    assert error["message"] == Messages.GRAPHQL_SERVICE_BUSY
    assert error["extensions"] == {
        "httpStatus": 500,
        "msg": Messages.GRAPHQL_SERVICE_BUSY,
        "code": "INTERNAL_SERVER_ERROR",
        "errorId": "INTERNAL_SERVER_ERROR",
        "service": "fastapi",
        "traceId": None,
    }
