from tests.internal.api.router_test_support import RouterAuth, router_client

from app.internal.api.test.testRouter import router


def test_fastapi_endpoint_returns_hello_message(router_auth: RouterAuth) -> None:
    with router_client(router) as client:
        response = client.get("/test/fastapi")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == "Hello, I am FastAPI!"
