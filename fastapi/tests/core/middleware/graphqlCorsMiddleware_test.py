from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.middleware import GraphqlCorsMiddleware

LOCAL_ORIGIN = "http://localhost:8080"


def build_client() -> TestClient:
    """构造挂载 GraphQL CORS 中间件的最小应用"""
    app = FastAPI()
    app.add_middleware(GraphqlCorsMiddleware)

    @app.post("/_graphql")
    def graphql_endpoint() -> dict[str, bool]:
        """模拟 GraphQL 子图 POST 路由"""
        return {"ok": True}

    @app.post("/other")
    def other_endpoint() -> dict[str, bool]:
        """模拟非 GraphQL 路由"""
        return {"ok": True}

    return TestClient(app)


def test_post_from_local_origin_gets_cors_and_no_store_headers() -> None:
    """本机 Swagger 来源请求子图时回显 CORS 并禁止缓存"""
    client = build_client()
    response = client.post("/_graphql", headers={"Origin": LOCAL_ORIGIN})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == LOCAL_ORIGIN
    assert response.headers["vary"] == "Origin"
    assert response.headers["cache-control"] == "no-store"


def test_post_from_other_origin_skips_cors_headers() -> None:
    """非本机白名单来源不附加 CORS 响应头"""
    client = build_client()
    response = client.post(
        "/_graphql",
        headers={"Origin": "http://evil.example.com"},
    )
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
    assert "cache-control" not in response.headers


def test_non_graphql_path_is_not_touched() -> None:
    """非 /_graphql 路径即使来源匹配也不加 GraphQL 缓存头"""
    client = build_client()
    response = client.post("/other", headers={"Origin": LOCAL_ORIGIN})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
    assert "cache-control" not in response.headers


def test_options_preflight_from_local_origin_returns_204() -> None:
    """本机来源的 OPTIONS 预检直接返回 204 与允许的方法和请求头"""
    client = build_client()
    response = client.options("/_graphql", headers={"Origin": LOCAL_ORIGIN})
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == LOCAL_ORIGIN
    assert response.headers["vary"] == "Origin"
    assert response.headers["access-control-allow-methods"] == "POST"
    assert "X-Internal-Token" in response.headers["access-control-allow-headers"]
    assert "Authorization" in response.headers["access-control-allow-headers"]


def test_options_preflight_from_other_origin_is_not_intercepted() -> None:
    """非白名单来源预检不返回 204 也不携带 CORS 头"""
    client = build_client()
    response = client.options(
        "/_graphql",
        headers={"Origin": "http://evil.example.com"},
    )
    assert response.status_code != 204
    assert "access-control-allow-origin" not in response.headers
