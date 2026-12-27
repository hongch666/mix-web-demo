import json
import re
from functools import lru_cache
from typing import Any, Optional

from langchain_core.tools import StructuredTool
from sqlalchemy import bindparam, text

from app.core.base import Logger
from app.core.constants import Messages, Prompts, Scripts
from app.core.db import get_db
from app.internal.agents.permissions.toolScope import (
    enforce_sql_row_scope,
    log_scope_denial,
)
from app.internal.agents.tools.toolSchemas import SqlQueryInput, TableSchemaInput


class FastapiSqlTool:
    """FastAPI 本地 MySQL 数据查询工具（直连）

    可查询的表: ai_history、ai_user_summary、ai_call、ai_user_config、mcp_server_config
    mcp_server_config 的 env_json、headers_json、args_json 为私密字段，表结构与 SQL 查询均会屏蔽
    """

    def __init__(self) -> None:
        """初始化 FastAPI SQL 查询工具并注入日志器"""
        self.logger = Logger

    async def get_tables(self, table_name: str = "") -> str:
        """获取 FastAPI 本地 MySQL 表结构"""
        try:
            name = table_name.strip()
            whitelist: list[str] = Messages.SQL_TOOL_FASTAPI_TABLE_WHITELIST
            if name and name not in whitelist:
                return Messages.SQL_TOOL_TABLE_NOT_IN_WHITELIST(name)
            target_tables: list[str] = [name] if name else list(whitelist)
            schemas: dict[str, list[dict[str, str]]] = await self._fetch_table_schemas(
                target_tables
            )
            if name and name not in schemas:
                return Messages.SQL_TOOL_TABLE_SCHEMA_NOT_FOUND(name)
            row_counts: dict[str, int] = await self._fetch_table_row_counts(
                target_tables
            )
            tables = [
                {
                    "table": table,
                    "row_count": row_counts.get(table, -1),
                    "columns": schemas.get(table, []),
                }
                for table in target_tables
            ]
            return json.dumps(tables, ensure_ascii=False, indent=2)
        except Exception as e:
            error_msg = Messages.SQL_TOOL_TABLE_SCHEMA_FAILED("FastAPI", e)
            self.logger.error(error_msg)
            return error_msg

    async def execute_query(
        self, query: str, params: Optional[dict[str, Any]] = None
    ) -> str:
        """执行 FastAPI 本地 MySQL 只读 SQL 查询"""
        try:
            if not query or not query.strip():
                return Messages.SQL_TOOL_QUERY_EMPTY

            normalized = query.strip()
            # 安全校验
            upper = normalized.upper()
            allowed = any(
                upper.startswith(p) for p in Messages.SQL_TOOL_ALLOWED_PREFIXES
            )
            if not allowed:
                return Messages.SQL_TOOL_FORBIDDEN_STATEMENT

            # 检查表名白名单
            whitelist = set(Messages.SQL_TOOL_FASTAPI_TABLE_WHITELIST)
            table_matches = re.findall(
                Messages.SQL_TOOL_TABLE_NAME_REGEX, normalized, re.IGNORECASE
            )
            table_names: list[str] = []
            for t in table_matches:
                table_lower = t.lower()
                if table_lower not in whitelist:
                    return Messages.SQL_TOOL_TABLE_NOT_IN_WHITELIST(t)
                table_names.append(table_lower)

            sensitive_denial = self._validate_sensitive_columns(normalized, table_names)
            if sensitive_denial:
                return sensitive_denial

            # 检查 LIMIT
            limit_match = re.search(
                Messages.SQL_TOOL_LIMIT_REGEX, normalized, re.IGNORECASE
            )
            if not limit_match:
                return Messages.SQL_TOOL_LIMIT_REQUIRED
            if int(limit_match.group(1)) > Messages.SQL_TOOL_MAX_LIMIT:
                return Messages.SQL_TOOL_LIMIT_EXCEEDED

            # 行级范围校验：非 admin 仅允许查询本人数据
            denial = enforce_sql_row_scope(normalized, params)
            if denial:
                log_scope_denial("FastapiSqlTool", denial)
                return denial

            # 执行查询
            async for session in get_db():
                result = await session.execute(text(normalized), params or {})
                rows = result.mappings().all()
                rows_list = [dict(r) for r in rows]

                if not rows_list:
                    return json.dumps(
                        {"columns": [], "rows": [], "row_count": 0},
                        ensure_ascii=False,
                    )

                columns = list(rows_list[0].keys())
                row_values = [[row.get(col) for col in columns] for row in rows_list]
                return json.dumps(
                    {
                        "columns": columns,
                        "rows": row_values,
                        "row_count": len(rows_list),
                    },
                    ensure_ascii=False,
                    default=str,
                )
            return Messages.SQL_TOOL_DB_SESSION_UNAVAILABLE
        except Exception as e:
            error_msg = Messages.SQL_TOOL_QUERY_FAILED("FastAPI", e)
            self.logger.error(error_msg)
            return error_msg

    def get_langchain_tools(self) -> list[StructuredTool]:
        """获取 LangChain Tool 对象列表"""

        return [
            StructuredTool(
                name=Messages.SQL_TOOL_FASTAPI_TABLE_TOOL_NAME,
                description=Prompts.FASTAPI_SQL_TABLE_TOOL_DESC,
                coroutine=self.get_tables,
                args_schema=TableSchemaInput,
            ),
            StructuredTool(
                name=Messages.SQL_TOOL_FASTAPI_QUERY_TOOL_NAME,
                description=Prompts.FASTAPI_SQL_QUERY_TOOL_DESC,
                coroutine=self.execute_query,
                args_schema=SqlQueryInput,
            ),
        ]

    async def _fetch_table_row_counts(self, table_names: list[str]) -> dict[str, int]:
        """按白名单表名逐表统计行数，单表统计失败时降级为 -1"""
        counts: dict[str, int] = {table: -1 for table in table_names}
        whitelist = set(Messages.SQL_TOOL_FASTAPI_TABLE_WHITELIST)
        async for session in get_db():
            for table in table_names:
                if table not in whitelist:
                    continue
                try:
                    result = await session.execute(
                        text(Scripts.SQL_TOOL_TABLE_COUNT_QUERY.format(table=table))
                    )
                    rows = result.mappings().all()
                    if rows:
                        counts[table] = int(rows[0]["cnt"])
                except Exception:
                    counts[table] = -1
            return counts
        return counts

    async def _fetch_table_schemas(
        self, table_names: list[str]
    ) -> dict[str, list[dict[str, str]]]:
        """按白名单表名从 information_schema 动态读取表结构并过滤私密字段"""
        query = text(Scripts.SQL_TOOL_TABLE_COLUMNS_QUERY).bindparams(
            bindparam("tables", expanding=True)
        )
        schemas: dict[str, list[dict[str, str]]] = {}
        sensitive_columns = Messages.SQL_TOOL_SENSITIVE_COLUMNS
        async for session in get_db():
            result = await session.execute(query, {"tables": table_names})
            for row in result.mappings().all():
                table_name = str(row["table_name"]).lower()
                column_name = str(row["name"])
                if column_name.lower() in sensitive_columns.get(table_name, ()):
                    continue
                schemas.setdefault(table_name, []).append(
                    {
                        "name": column_name,
                        "type": str(row["type"]),
                        "key": str(row["col_key"] or ""),
                        "comment": str(row["comment"] or ""),
                    }
                )
            return schemas
        return schemas

    @staticmethod
    def _validate_sensitive_columns(
        query: str, table_names: list[str]
    ) -> Optional[str]:
        """检查查询是否引用敏感表私密字段或通配符，命中返回拒绝消息"""
        without_literals = re.sub(Messages.SQL_TOOL_STRING_LITERAL_REGEX, "", query)
        for table_name in sorted(set(table_names)):
            sensitive_columns = Messages.SQL_TOOL_SENSITIVE_COLUMNS.get(table_name)
            if not sensitive_columns:
                continue
            for column in sensitive_columns:
                pattern = rf"(?<![A-Za-z0-9_]){re.escape(column)}(?![A-Za-z0-9_])"
                if re.search(pattern, without_literals, re.IGNORECASE):
                    return Messages.SQL_TOOL_SENSITIVE_COLUMN_FORBIDDEN(
                        table_name, sensitive_columns
                    )
            masked = re.sub(
                r"\bcount\s*\(\s*\*\s*\)",
                "",
                without_literals,
                flags=re.IGNORECASE,
            )
            if "*" in masked:
                return Messages.SQL_TOOL_SENSITIVE_TABLE_WILDCARD_FORBIDDEN(table_name)
        return None


@lru_cache
def get_fastapi_sql_tool() -> FastapiSqlTool:
    """获取 FastAPI SQL 工具实例"""
    return FastapiSqlTool()
