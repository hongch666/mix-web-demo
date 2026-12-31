from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware


class GraphqlCorsMiddleware(BaseHTTPMiddleware):
    """允许本机 Swagger 页面直接调试子图"""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path != "/_graphql":
            return await call_next(request)
        origin = request.headers.get("origin")
        if origin not in (
            "http://localhost:8080",
            "http://127.0.0.1:8080",
        ):
            return await call_next(request)
        headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
        if request.method == "OPTIONS":
            return Response(
                status_code=204,
                headers={
                    **headers,
                    "Access-Control-Allow-Methods": "POST",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type, X-User-Id, X-Internal-Token",
                },
            )
        response = await call_next(request)
        response.headers.update(headers)
        response.headers["Cache-Control"] = "no-store"
        return response
