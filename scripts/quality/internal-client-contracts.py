#!/usr/bin/env python3
"""校验服务间 Client 使用的 HTTP 操作仍存在于下游 OpenAPI 文档"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTTP_METHODS = {"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"}
SERVICE_DOCS = {
    "spring": ROOT / "spring/docs/openapi.json",
    "gozero": ROOT / "gozero/app/docs/openapi.json",
    "nestjs": ROOT / "nestjs/docs/openapi.json",
    "fastapi": ROOT / "fastapi/docs/openapi.json",
}
CLIENT_SERVICE_NAMES = {
    "fastapiclient": "fastapi",
    "gozeroclient": "gozero",
    "nestjsclient": "nestjs",
    "springclient": "spring",
}


@dataclass(frozen=True)
class ClientOperation:
    """保存从一个项目内 Client 调用点提取出的 HTTP 操作"""

    service: str
    method: str
    path: str
    source: Path
    line: int


def _matching_delimiter(
    source: str, opening_index: int, opening: str, closing: str
) -> int:
    """跳过字符串与注释后查找代码块的配对结束符"""
    depth = 0
    quote = ""
    escaped = False
    line_comment = False
    block_comment = False
    index = opening_index

    while index < len(source):
        char = source[index]
        next_char = source[index + 1] if index + 1 < len(source) else ""

        if line_comment:
            if char == "\n":
                line_comment = False
            index += 1
            continue
        if block_comment:
            if char == "*" and next_char == "/":
                block_comment = False
                index += 2
                continue
            index += 1
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            index += 1
            continue
        if char == "/" and next_char == "/":
            line_comment = True
            index += 2
            continue
        if char == "/" and next_char == "*":
            block_comment = True
            index += 2
            continue
        if char in "'\"`":
            quote = char
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return index
        index += 1

    return -1


def _call_blocks(source: str, marker: str) -> Iterable[tuple[int, str]]:
    """枚举指定调用表达式的源代码位置与参数块"""
    search_from = 0
    while True:
        marker_index = source.find(marker, search_from)
        if marker_index < 0:
            return
        opening_index = source.find("(", marker_index + len(marker))
        if opening_index < 0:
            return
        closing_index = _matching_delimiter(source, opening_index, "(", ")")
        if closing_index < 0:
            yield marker_index, ""
            return
        yield marker_index, source[opening_index + 1 : closing_index]
        search_from = closing_index + 1


def _normalize_path(path: str) -> str:
    """把不同语言的路径参数写法统一为 OpenAPI 花括号形式"""
    path = re.sub(r"\$\{[^}]+\}", "{}", path)
    path = re.sub(r"\{[^}]+\}", "{}", path)
    path = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", "{}", path)
    path = re.sub(r"<([A-Za-z_][A-Za-z0-9_]*)>", "{}", path)
    return path.rstrip("/") or "/"


def _decode_quoted_string(value: str) -> str | None:
    """读取 JSON 兼容的双引号字符串"""
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, str) else None


def _extract_spring(source_file: Path) -> list[ClientOperation]:
    """提取 Spring WebClient 项目封装中的下游调用"""
    source = source_file.read_text(encoding="utf-8")
    operations: list[ClientOperation] = []
    for offset, block in _call_blocks(source, "serviceWebClient.request"):
        method_match = re.search(r"HttpMethod\.([A-Z]+)", block)
        target_match = re.search(r',\s*"([a-z]+)"\s*,\s*"(/[^"\n]*)"', block)
        if method_match is None or target_match is None:
            raise ValueError(
                f"无法解析 Spring Client 调用：{source_file}:{source.count(chr(10), 0, offset) + 1}"
            )
        operations.append(
            ClientOperation(
                target_match.group(1),
                method_match.group(1),
                target_match.group(2),
                source_file,
                source.count("\n", 0, offset) + 1,
            )
        )
    return operations


def _extract_go(source_file: Path) -> list[ClientOperation]:
    """提取 GoZero 按服务目录组织的 CallService 调用"""
    source = source_file.read_text(encoding="utf-8")
    service = CLIENT_SERVICE_NAMES.get(source_file.parent.name.lower())
    if service is None:
        return []

    operations: list[ClientOperation] = []
    for offset, block in _call_blocks(source, "CallService"):
        path_match = re.search(
            r',\s*("(?:\\.|[^"\\])*")\s*,\s*client\.RequestOptions\s*\{',
            block,
        )
        method_match = re.search(
            r'Method:\s*(?:"([A-Z]+)"|http\.Method([A-Z]+))', block
        )
        path = _decode_quoted_string(path_match.group(1)) if path_match else None
        if path is None or method_match is None:
            raise ValueError(
                f"无法解析 GoZero Client 调用：{source_file}:{source.count(chr(10), 0, offset) + 1}"
            )
        operations.append(
            ClientOperation(
                service,
                method_match.group(1) or method_match.group(2),
                path,
                source_file,
                source.count("\n", 0, offset) + 1,
            )
        )
    return operations


def _extract_nestjs(source_file: Path) -> list[ClientOperation]:
    """提取 NestJS NacosService.call 的字面路径与服务名"""
    source = source_file.read_text(encoding="utf-8")
    operations: list[ClientOperation] = []
    for offset, block in _call_blocks(source, "nacosService.call"):
        method_match = re.search(r'method:\s*["\']([A-Z]+)["\']', block)
        path_expression_match = re.search(
            r"path:\s*(.*?)(?=,\s*[A-Za-z_$][\w$]*\s*:|\s*$)",
            block,
            re.DOTALL,
        )
        service_match = re.search(r"serviceName:\s*([^,\n]+)", block)
        if (
            method_match is None
            or path_expression_match is None
            or service_match is None
        ):
            raise ValueError(
                f"无法解析 NestJS Client 调用：{source_file}:{source.count(chr(10), 0, offset) + 1}"
            )
        paths = re.findall(r"[`'\"](/[^`'\"]*)[`'\"]", path_expression_match.group(1))
        if not paths:
            raise ValueError(
                f"无法解析 NestJS Client 路径：{source_file}:{source.count(chr(10), 0, offset) + 1}"
            )
        service_expression = service_match.group(1).strip()
        service_literal = re.fullmatch(
            r"[\"'](spring|gozero|nestjs|fastapi)[\"']", service_expression
        )
        service_constant = re.search(
            r"(SPRING|GOZERO|NESTJS|FASTAPI)_SERVICE_NAME", service_expression
        )
        service = (
            service_literal.group(1)
            if service_literal
            else (service_constant.group(1).lower() if service_constant else None)
        )
        if service is None:
            raise ValueError(
                f"无法识别 NestJS Client 目标服务：{source_file}:{source.count(chr(10), 0, offset) + 1}"
            )
        for path in paths:
            operations.append(
                ClientOperation(
                    service,
                    method_match.group(1),
                    path,
                    source_file,
                    source.count("\n", 0, offset) + 1,
                )
            )
    return operations


def _python_string(node: ast.expr) -> str | None:
    """提取 Python 字符串常量，并将 f-string 插值转成路径参数"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                parts.append("{}")
            else:
                return None
        return "".join(parts)
    return None


def _extract_fastapi(source_file: Path) -> list[ClientOperation]:
    """提取 FastAPI 项目 Client 调用的服务、方法與路径"""
    source = source_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(source_file))
    service = CLIENT_SERVICE_NAMES.get(source_file.stem.lower())
    if service is None:
        return []

    operations: list[ClientOperation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function_name = node.func.id if isinstance(node.func, ast.Name) else ""
        if function_name != "call_remote_service":
            continue
        keywords = {
            keyword.arg: keyword.value for keyword in node.keywords if keyword.arg
        }
        path = _python_string(keywords["path"]) if "path" in keywords else None
        method = _python_string(keywords["method"]) if "method" in keywords else "GET"
        if path is None or method is None:
            raise ValueError(
                f"无法解析 FastAPI Client 调用：{source_file}:{node.lineno}"
            )
        operations.append(
            ClientOperation(service, method, path, source_file, node.lineno)
        )
    return operations


def _load_openapi_operations(service: str) -> set[tuple[str, str]]:
    """读取目标服务静态 OpenAPI 中的路径与方法集合"""
    document_path = SERVICE_DOCS[service]
    document = json.loads(document_path.read_text(encoding="utf-8"))
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise ValueError(f"OpenAPI 缺少 paths：{document_path}")

    operations: set[tuple[str, str]] = set()
    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method in path_item:
            if method.upper() in HTTP_METHODS:
                operations.add((_normalize_path(path), method.upper()))
    return operations


def _collect_client_operations() -> list[ClientOperation]:
    """扫描四个服务的项目内 Client 封装"""
    operations: list[ClientOperation] = []
    spring_root = ROOT / "spring/src/main/java/com/hcsy/spring/infra/client"
    for source_file in spring_root.glob("*.java"):
        if source_file.name not in {
            "ServiceWebClient.java",
            "ServiceRequestOptions.java",
        }:
            operations.extend(_extract_spring(source_file))

    go_root = ROOT / "gozero/app/internal/client"
    for source_file in go_root.glob("*/*.go"):
        if not source_file.name.endswith("_test.go"):
            operations.extend(_extract_go(source_file))

    nest_root = ROOT / "nestjs/src/module/common/client"
    for source_file in nest_root.rglob("*.ts"):
        if not source_file.name.endswith(".spec.ts"):
            operations.extend(_extract_nestjs(source_file))

    fastapi_root = ROOT / "fastapi/app/internal/clients"
    for source_file in fastapi_root.glob("*.py"):
        if source_file.name != "__init__.py":
            operations.extend(_extract_fastapi(source_file))
    return operations


def check_contracts() -> int:
    """比较项目内客户端操作与服务端 OpenAPI 路由"""
    errors: list[str] = []
    operations = _collect_client_operations()
    if not operations:
        print("未发现可校验的内部 Client 调用", file=sys.stderr)
        return 1

    openapi_by_service: dict[str, set[tuple[str, str]]] = {}
    for service, document_path in SERVICE_DOCS.items():
        if not document_path.is_file():
            errors.append(
                f"缺少 {service} OpenAPI 文档：{document_path.relative_to(ROOT)}"
            )
            continue
        try:
            openapi_by_service[service] = _load_openapi_operations(service)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            errors.append(f"无法读取 {service} OpenAPI 文档：{error}")

    for operation in operations:
        target_operations = openapi_by_service.get(operation.service)
        location = f"{operation.source.relative_to(ROOT)}:{operation.line}"
        if target_operations is None:
            errors.append(f"{location}: 未加载目标服务 {operation.service} 的 OpenAPI")
            continue
        key = (_normalize_path(operation.path), operation.method.upper())
        if key not in target_operations:
            errors.append(
                f"{location}: {operation.method.upper()} {operation.path}"
                f" 不存在于 {operation.service} OpenAPI"
            )

    if errors:
        print("内部 Client 与 OpenAPI 契约不一致：", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(f"内部 Client 与 OpenAPI 路由契约一致：已校验 {len(operations)} 个调用")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--check"):
        print("用法: internal-client-contracts.py [--check]", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(check_contracts())
