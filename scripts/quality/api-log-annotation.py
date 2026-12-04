#!/usr/bin/env python3
"""检查四个服务的接口日志标注覆盖与 skipMq 语义，只读不修改文件"""

import argparse
import ast
import re
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
HTTP_METHODS = {"get", "post", "put", "delete", "patch"}
SERVICE_LABELS = {
    "spring": "Spring",
    "gozero": "GoZero",
    "nestjs": "NestJS",
    "fastapi": "FastAPI",
}


def rel(path: Path) -> str:
    """输出相对仓库根目录的路径"""

    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def report(issues: list[str], total: int, service: str) -> int:
    """统一输出检查结果并返回退出码"""

    for issue in issues:
        print(f"[ERROR] {issue}")
    if issues:
        print(f"[ERROR] {SERVICE_LABELS[service]} 接口日志标注检查未通过，共 {len(issues)} 处问题")
        return 1
    print(f"[INFO] {SERVICE_LABELS[service]} 接口日志标注检查通过，共 {total} 个接口")
    return 0


def is_internal_path(path: str) -> bool:
    """内部接口路径包括 /internal 前缀与 /test 测试接口"""

    return "/internal" in path or "/test" in path


def annotation_block(lines: list[str], start: int, signature: int, floor: int) -> str:
    """取映射注解到方法签名之间的注解块，并向前带上紧邻的注解行"""

    begin = start
    while begin > floor and lines[begin - 1].strip():
        previous = lines[begin - 1].strip()
        if previous == "}" or previous.startswith("@Override"):
            break
        begin -= 1
    return "\n".join(lines[begin : signature + 1])


def find_signature(lines: list[str], start: int, pattern: str) -> Optional[int]:
    """从映射注解向下找方法签名行"""

    for index in range(start, len(lines)):
        if re.search(pattern, lines[index]):
            return index
    return None


def check_spring() -> int:
    """检查 Spring Controller 的 @ApiLog 覆盖与 skipMq 语义"""

    root = ROOT / "spring/src/main/java/com/hcsy/spring/web/controller"
    issues: list[str] = []
    total = 0
    for path in sorted(root.rglob("*.java")):
        lines = path.read_text(encoding="utf-8").splitlines()
        class_index = next(
            (
                index
                for index, line in enumerate(lines)
                if re.search(r"\b(?:public\s+)?class\s+\w+", line)
            ),
            None,
        )
        if class_index is None:
            continue
        class_prefix = ""
        for line in lines[:class_index]:
            match = re.search(r'@RequestMapping\s*\(\s*"([^"]+)"', line)
            if match:
                class_prefix = match.group(1)

        for index in range(class_index + 1, len(lines)):
            mapping = re.search(
                r"@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping)\s*\(",
                lines[index],
            )
            if not mapping:
                continue
            signature = find_signature(
                lines, index + 1, r"\b(?:public|protected)\s+[^;=]*\b\w+\s*\("
            )
            if signature is None:
                continue
            block = annotation_block(lines, index, signature, class_index)
            method_match = re.search(
                r"\b(?:public|protected)\s+[^;=]*?\b([A-Za-z_]\w*)\s*\(",
                lines[signature],
            )
            method_name = method_match.group(1) if method_match else "unknown"
            path_match = re.search(r'"([^"]+)"', lines[index])
            full_path = class_prefix + (path_match.group(1) if path_match else "")
            total += 1
            need_skip = (
                "@RequireInternalToken" in block or is_internal_path(full_path)
            )
            api_log = re.search(r"@ApiLog\s*\((.*?)\)\s*(?:\n|$)", block, re.S)
            where = f"{rel(path)}:{index + 1} {method_name}"
            if not api_log:
                issues.append(f"{where} 缺少 @ApiLog")
            elif need_skip and not re.search(r"skipMq\s*=\s*true", api_log.group(1)):
                issues.append(f"{where} 内部接口需声明 skipMq = true")
    return report(issues, total, "spring")


def check_nestjs() -> int:
    """检查 NestJS Controller 的 @ApiLog 覆盖与 skipMq 语义"""

    root = ROOT / "nestjs/src"
    issues: list[str] = []
    total = 0
    for path in sorted(root.rglob("*.controller.ts")):
        lines = path.read_text(encoding="utf-8").splitlines()
        class_match = re.search(r'@Controller\("([^"]+)"\)', "\n".join(lines))
        class_prefix = class_match.group(1) if class_match else ""
        for index, line in enumerate(lines):
            if not re.search(r"@(Get|Post|Put|Delete|Patch|All)\s*\(", line):
                continue
            signature = find_signature(
                lines,
                index + 1,
                r"^\s*(?:public\s+|private\s+|protected\s+)?async\s+[A-Za-z_]\w*\s*\(",
            )
            if signature is None:
                continue
            block = annotation_block(lines, index, signature, -1)
            method_match = re.search(
                r"\basync\s+([A-Za-z_]\w*)\s*\(", lines[signature]
            )
            method_name = method_match.group(1) if method_match else "unknown"
            path_match = re.search(r'"([^"]+)"', line)
            full_path = class_prefix + (path_match.group(1) if path_match else "")
            total += 1
            need_skip = (
                "@RequireInternalToken" in block or is_internal_path(full_path)
            )
            api_log = re.search(r"@ApiLog\s*\((.*?)\)\s*(?:\n|$)", block, re.S)
            where = f"{rel(path)}:{index + 1} {method_name}"
            if not api_log:
                issues.append(f"{where} 缺少 @ApiLog")
            elif need_skip and not re.search(r"skipMq:\s*true", api_log.group(1)):
                issues.append(f"{where} 内部接口需声明 skipMq: true")
    return report(issues, total, "nestjs")


def decorator_name(decorator: ast.expr) -> Optional[str]:
    """取装饰器函数名，同时支持 @dec 与 @dec(...) 两种写法"""

    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def decorator_call(decorator: ast.expr) -> Optional[ast.Call]:
    """取装饰器对应的调用节点"""

    return decorator if isinstance(decorator, ast.Call) else None


def check_fastapi() -> int:
    """检查 FastAPI 路由函数的日志装饰器覆盖与 skip_mq 语义"""

    root = ROOT / "fastapi/app/internal/api"
    issues: list[str] = []
    total = 0
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        prefix = ""
        for node in tree.body:
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                continue
            if not any(
                isinstance(target, ast.Name) and target.id == "router"
                for target in node.targets
            ):
                continue
            for keyword in node.value.keywords:
                if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant):
                    prefix = str(keyword.value.value)

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            route: Optional[ast.Call] = None
            for decorator in node.decorator_list:
                call = decorator_call(decorator)
                if (
                    call is not None
                    and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "router"
                    and call.func.attr in HTTP_METHODS
                ):
                    route = call
                    break
            if route is None:
                continue
            route_path = ""
            if route.args and isinstance(route.args[0], ast.Constant):
                route_path = str(route.args[0].value)
            full_path = prefix + route_path
            total += 1
            names = {decorator_name(item) for item in node.decorator_list}
            need_skip = (
                "requireInternalToken" in names or is_internal_path(full_path)
            )
            log_call = next(
                (
                    decorator_call(item)
                    for item in node.decorator_list
                    if decorator_name(item) in {"log", "logWithConfig"}
                ),
                None,
            )
            where = f"{rel(path)}:{route.lineno} {node.name}"
            if log_call is None:
                issues.append(f"{where} 缺少 @log 或 @logWithConfig")
            elif need_skip and not any(
                keyword.arg == "skip_mq"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
                for keyword in log_call.keywords
            ):
                issues.append(f"{where} 内部接口需声明 skip_mq=True")
    return report(issues, total, "fastapi")


def check_gozero() -> int:
    """检查 GoZero .api 路由对应 handler 的 ApplyApiLog 覆盖与 SkipMq 语义"""

    api_root = ROOT / "gozero/api"
    handler_root = ROOT / "gozero/app/internal/handler"
    handlers: dict[str, tuple[Path, str]] = {}
    for path in sorted(handler_root.rglob("*.go")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"func\s+(\w+)\s*\(", text):
            handlers.setdefault(match.group(1), (path, text))

    issues: list[str] = []
    total = 0
    route_pattern = re.compile(r"^(get|post|put|delete|patch)\s+(\S+)", re.I)
    for path in sorted(api_root.rglob("*.api")):
        lines = path.read_text(encoding="utf-8").splitlines()
        in_server = False
        internal = False
        prefix = ""
        pending: Optional[tuple[str, int, bool, str]] = None
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("@server"):
                in_server = True
                internal = False
                prefix = ""
                continue
            if in_server and stripped.startswith(")"):
                in_server = False
                continue
            if in_server:
                if stripped.startswith("prefix:"):
                    prefix = stripped.split(":", 1)[1].strip()
                if stripped.startswith("middleware:") and "InternalServiceMiddleware" in stripped:
                    internal = True
                continue
            if stripped.startswith("@handler"):
                name_match = re.search(r"@handler\s+(\w+)", stripped)
                if name_match:
                    pending = (name_match.group(1), index + 1, internal, prefix)
                continue
            route_match = route_pattern.match(stripped)
            if not route_match or pending is None:
                continue
            name, handler_line, pending_internal, pending_prefix = pending
            pending = None
            full_path = pending_prefix + route_match.group(2)
            need_skip = pending_internal or is_internal_path(full_path)
            total += 1
            where = f"{rel(path)}:{index + 1} {name}"
            handler = handlers.get(name)
            if handler is None:
                issues.append(f"{where} 找不到 handler 文件")
                continue
            handler_path, handler_text = handler
            has_skip = bool(re.search(r"ApplyApiLogSkipMq\s*\(", handler_text))
            has_normal = bool(re.search(r"ApplyApiLog\s*\(", handler_text))
            if not has_skip and not has_normal:
                issues.append(f"{rel(handler_path)}:{handler_line} {name} 缺少 ApplyApiLog 或 ApplyApiLogSkipMq")
            elif need_skip and not has_skip:
                issues.append(f"{rel(handler_path)}:{handler_line} {name} 内部接口需使用 ApplyApiLogSkipMq")
            elif not need_skip and not has_normal:
                issues.append(f"{rel(handler_path)}:{handler_line} {name} 需使用 ApplyApiLog")
    return report(issues, total, "gozero")


def main() -> int:
    """命令行入口，只支持只读检查"""

    parser = argparse.ArgumentParser(description="检查四个服务的接口日志标注")
    parser.add_argument(
        "--check",
        required=True,
        choices=sorted(SERVICE_LABELS),
        help="待检查的服务",
    )
    args = parser.parse_args()
    return {
        "spring": check_spring,
        "gozero": check_gozero,
        "nestjs": check_nestjs,
        "fastapi": check_fastapi,
    }[args.check]()


if __name__ == "__main__":
    sys.exit(main())
