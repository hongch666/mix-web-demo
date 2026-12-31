from typing import Any, cast

from fastapi import Depends, FastAPI, Request
from fastapi.routing import APIRoute
from pydantic import ValidationError
from strawberry.fastapi import GraphQLRouter
from strawberry.http import GraphQLHTTPResponse
from strawberry.types import ExecutionResult

from app.core.constants import Messages
from app.core.base import Logger
from app.core.errors import BusinessException
from app.core.middleware import get_current_trace_id

from .graphqlAuth import require_subgraph_token
from .graphqlContext import GraphqlContext, get_graphql_context
from .graphqlSchema import schema


class SubgraphRouter(GraphQLRouter[GraphqlContext, None]):
    """将字段错误转换为联邦网关共享的错误格式"""

    async def process_result(
        self, request: Request, result: ExecutionResult
    ) -> GraphQLHTTPResponse:
        response = await super().process_result(request, result)
        for error, formatted in zip(
            result.errors or [], response.get("errors") or [], strict=True
        ):
            cause = error.original_error
            if isinstance(cause, BusinessException):
                status, message, error_id = (
                    cause.status_code,
                    cause.message,
                    cause.error,
                )
                code = "BUSINESS_ERROR"
            elif cause is None or isinstance(cause, (ValidationError, ValueError)):
                status, message, error_id = (
                    400,
                    Messages.GRAPHQL_ARGUMENTS_INVALID,
                    "BAD_REQUEST",
                )
                code = "BAD_USER_INPUT"
            else:
                Logger.error(
                    f"{Messages.GRAPHQL_FIELD_EXECUTION_FAILED_PREFIX}{error.path}: {cause}"
                )
                status, message, error_id = (
                    500,
                    Messages.GRAPHQL_SERVICE_BUSY,
                    "INTERNAL_SERVER_ERROR",
                )
                code = "INTERNAL_SERVER_ERROR"
            payload = cast(dict[str, Any], formatted)
            payload["message"] = message
            payload["extensions"] = {
                "httpStatus": status,
                "msg": message,
                "code": code,
                "errorId": error_id,
                "service": "fastapi",
                "traceId": get_current_trace_id(),
            }
        return response


def setup_graphql(app: FastAPI) -> None:
    """仅注册内部 GraphQL POST 路由"""
    router = SubgraphRouter(
        schema,
        dependencies=[Depends(require_subgraph_token)],
        context_getter=get_graphql_context,
        graphql_ide=None,
        allow_queries_via_get=False,
        subscription_protocols=(),
    )
    router.routes[:] = [
        route
        for route in router.routes
        if isinstance(route, APIRoute) and route.methods == {"POST"}
    ]
    app.include_router(router, prefix="/_graphql", include_in_schema=False)
