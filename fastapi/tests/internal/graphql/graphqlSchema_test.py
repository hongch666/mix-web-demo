import asyncio

from app.internal.graphql import schema


def test_schema_disables_introspection_without_extension_init_error() -> None:
    """校验内省禁用扩展按实例注册，查询内省只返回校验错误而不是初始化 TypeError"""
    result = asyncio.run(schema.execute("query { __schema { types { name } } }"))
    assert result.data is None
    assert result.errors
    assert all(
        "introspection has been disabled" in error.message for error in result.errors
    )
