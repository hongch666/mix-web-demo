from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import exception_handlers
from app.internal.graphql import setup_graphql


def test_subgraph_only_registers_post_and_hides_it_from_openapi() -> None:
    app = FastAPI()
    for exception_class, handler in exception_handlers.items():
        app.add_exception_handler(exception_class, handler)
    setup_graphql(app)
    client = TestClient(app)

    assert "/_graphql" not in app.openapi()["paths"]
    assert client.get("/_graphql").status_code == 405
    response = client.post("/_graphql", json={"query": "{ chatBootstrap { models } }"})
    assert response.status_code == 401
