from unittest.mock import AsyncMock

import pytest

from app import lifespan as app_lifespan


@pytest.mark.anyio
async def test_startup_sync_runs_user_warehouse_and_full_neo4j(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = object()
    sync_warehouse = AsyncMock()
    sync_neo4j = AsyncMock()
    monkeypatch.setattr(app_lifespan, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(app_lifespan, "sync_warehouse_async", sync_warehouse)
    monkeypatch.setattr(app_lifespan, "sync_mysql_to_neo4j_async", sync_neo4j)

    await app_lifespan._sync_oauth_migration_data_on_startup()

    sync_warehouse.assert_awaited_once_with(
        spring_client=spring_client, resources=["user"]
    )
    sync_neo4j.assert_awaited_once_with(force_full=True)
