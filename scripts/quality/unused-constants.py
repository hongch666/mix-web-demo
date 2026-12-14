#!/usr/bin/env python3
"""常量成员引用检查与清理

规范：常量类与常量包中的成员必须在服务代码中被引用，未被引用的成员属于死代码。
四个服务统一执行：
- Spring：common/constants 下 Java 类的字段、静态方法与枚举常量
- GoZero：app/common/constants 下的 const / var / func / type 顶层声明
- NestJS：src/common/constants 下常量类的 static 成员
- FastAPI：app/core/constants 下常量类的成员与方法

引用范围覆盖各服务源码与测试代码：
- Spring 扫描 spring/src 下全部 .java
- GoZero 扫描 Go 模块内全部 .go（含测试）
- NestJS 扫描 nestjs 下全部 .ts（含 spec，排除 node_modules / dist）
- FastAPI 扫描 fastapi 下全部 .py（含 tests，排除 .venv）

成员定义处的声明本身不计入引用；注释、字符串字面量中的同名文本不计入引用。

用法：
  python scripts/quality/unused-constants.py --check <路径...>
  python scripts/quality/unused-constants.py --fix <路径...>

路径可以是常量目录或其中的单个文件
退出码：0 通过，1 存在未被引用的成员或处理失败
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SUFFIXES = {".java", ".go", ".ts", ".py"}
SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "coverage",
    ".jest-cache",
    "target",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
}
SECTION_PATTERN = re.compile(
    r"^[ \t]*(?://|#|/\*)[ \t]*={3,}[ \t]*(\S.*?)[ \t]*={3,}[ \t]*(?:\*/)?[ \t]*$"
)
JAVA_TYPE = re.compile(
    r"^(?:public\s+|final\s+|abstract\s+)*(class|interface|enum|record)\s+(\w+)",
    re.MULTILINE,
)
TS_CLASS = re.compile(r"^(?:export\s+)?(?:abstract\s+)?class\s+(\w+)", re.MULTILINE)
GO_BLOCK_START = re.compile(r"^(const|var)\s*\(\s*$")
GO_SINGLE = re.compile(r"^(const|var)\s+([A-Za-z_]\w*)\b")
GO_FUNC = re.compile(r"^func\s+([A-Za-z_]\w*)\s*\(")
GO_TYPE = re.compile(r"^type\s+([A-Za-z_]\w*)\b")
PY_CLASS_MEMBER = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Assign, ast.AnnAssign)


@dataclass(frozen=True)
class Finding:
    """一处未使用常量成员及其删除区间"""

    path: Path
    line: int
    label: str
    start: int
    end: int


@dataclass(frozen=True)
class Member:
    """常量文件中的一个成员"""

    path: Path
    name: str
    label: str
    line: int
    start_line: int
    end_line: int
    kind: str
    extra: str = ""


def read_text(path: Path) -> str:
    """按原始换行读取 UTF-8 文本"""
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def write_text(path: Path, text: str) -> None:
    """按原始换行写入 UTF-8 文本"""
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def iter_files(root: Path, suffix: str) -> list[Path]:
    """递归收集指定后缀的文件，跳过构建产物与本地依赖目录"""
    files: list[Path] = []
    for item in sorted(root.rglob(f"*{suffix}")):
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        if item.name.endswith(".d.ts") and suffix == ".ts":
            continue
        files.append(item)
    return files


def collect_constant_files(paths: list[str]) -> list[Path]:
    """展开命令行路径，目录只收集常量目录顶层的常量文件"""
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(raw)
        if path.is_dir():
            for item in sorted(path.iterdir()):
                if item.is_file() and item.suffix in SUFFIXES:
                    files.append(item)
        elif path.suffix in SUFFIXES:
            files.append(path)
    return files


def find_ancestor(path: Path, name: str) -> Path | None:
    """向上查找指定名称的祖先目录"""
    current = path.resolve()
    for candidate in [current, *current.parents]:
        if candidate.name == name:
            return candidate
    return None


def scan_root_for(path: Path, suffix: str) -> tuple[Path, bool]:
    """返回该常量文件对应的引用扫描根目录与目录内文件是否需要匹配"""

    def walk_up(current: Path, predicate) -> Path | None:
        for candidate in [current, *current.parents]:
            if predicate(candidate):
                return candidate
        return None

    if suffix == ".java":
        src = find_ancestor(path, "src")
        return (src or path.parent, True)
    if suffix == ".go":
        module = walk_up(path.resolve().parent, lambda d: (d / "go.mod").is_file())
        return (module or path.parent, True)
    if suffix == ".ts":
        src = find_ancestor(path, "src")
        if src is not None:
            return (src.parent, True)
        return (path.parent, True)
    app = find_ancestor(path, "app")
    if app is not None:
        return (app.parent, True)
    return (path.parent, True)


def line_index(text: str, offset: int) -> int:
    """字符偏移转 0-based 行号"""
    return text.count("\n", 0, offset)


def line_offsets(lines: list[str]) -> list[int]:
    """每行起始字符偏移"""
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    return offsets


def span_for_lines(
    text: str, lines: list[str], start_line: int, end_line: int
) -> tuple[int, int]:
    """1-based 闭区间行号转为字符区间，并把紧随其后的一个空行一并删除"""
    end = end_line
    if end < len(lines) and lines[end].strip() == "":
        end += 1
    offsets = line_offsets(lines)
    return offsets[start_line - 1], offsets[end]


def apply_findings(findings: list[Finding]) -> tuple[int, list[Finding]]:
    """按字符区间删除未使用成员，返回处理的文件数与实际应用的成员"""
    by_path: dict[Path, list[Finding]] = {}
    for item in findings:
        by_path.setdefault(item.path, []).append(item)
    applied: list[Finding] = []
    for path, items in by_path.items():
        text = read_text(path)
        # 由后向前应用，避免偏移漂移；区间重叠（如相邻枚举常量共享分隔逗号）时
        # 本轮先跳过其中一个，由外层循环重新分析后再删除
        last_start: int | None = None
        for item in sorted(items, key=lambda entry: entry.start, reverse=True):
            if last_start is not None and item.end > last_start:
                continue
            text = text[: item.start] + text[item.end :]
            last_start = item.start
            applied.append(item)
        text = remove_empty_sections(text)
        write_text(path, text)
    return len(by_path), applied


def remove_empty_sections(text: str) -> str:
    """删除没有成员承接的空分类注释，保留归属明确的分类注释"""
    lines = text.splitlines(keepends=True)
    changed = True
    while changed:
        changed = False
        for index, raw in enumerate(lines):
            matched = SECTION_PATTERN.match(raw.rstrip("\r\n"))
            if not matched:
                continue
            indent = len(raw) - len(raw.lstrip(" \t"))
            lookup = index + 1
            while lookup < len(lines) and lines[lookup].strip() == "":
                lookup += 1
            empty = False
            if lookup >= len(lines):
                empty = True
            else:
                candidate = lines[lookup].rstrip("\r\n")
                candidate_indent = len(candidate) - len(candidate.lstrip(" \t"))
                next_section = SECTION_PATTERN.match(candidate)
                if (
                    next_section
                    and candidate_indent <= indent
                    or candidate.strip()
                    and candidate_indent < indent
                ):
                    empty = True
            if not empty:
                continue
            end = index + 1
            if end < len(lines) and lines[end].strip() == "":
                end += 1
            del lines[index:end]
            changed = True
            break
    return "".join(lines)


# ==================== Spring / Java ====================


def mask_java(source: str) -> str:
    """把注释与字符串字面量替换为空格，保留长度与换行"""
    out = [" "] * len(source)
    i = 0
    n = len(source)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            out[k] = "\n" if source[k] == "\n" else " "

    while i < n:
        char = source[i]
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            end = source.find("\n", i)
            end = n if end == -1 else end
            blank(i, end)
            i = end
        elif char == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            blank(i, end)
            i = end
        elif char == '"' and source.startswith('"""', i):
            end = source.find('"""', i + 3)
            end = n if end == -1 else end + 3
            blank(i, end)
            i = end
        elif char in ('"', "'"):
            quote = char
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == quote:
                    j += 1
                    break
                j += 1
            blank(i, j)
            i = j
        else:
            out[i] = char
            i += 1
    return "".join(out)


def match_brace(masked: str, open_idx: int) -> int:
    """从开括号找匹配的闭括号，找不到返回 -1"""
    depth = 0
    for index in range(open_idx, len(masked)):
        char = masked[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def java_doc_start(lines: list[str], decl_line_idx: int) -> int:
    """向上收集成员上方的 Javadoc 与注解行，遇到空行或分类注释停止"""
    start = decl_line_idx
    while start - 1 >= 0:
        raw = lines[start - 1]
        stripped = raw.strip()
        if not stripped:
            break
        if SECTION_PATTERN.match(raw.rstrip("\r\n")):
            break
        if stripped.startswith(("@", "//", "/*", "*", "*/")):
            start -= 1
            continue
        break
    return start


def java_enum_constants(
    path: Path, source: str, masked: str, cls: str, brace: int, body_close: int
) -> tuple[list[Member], int | None]:
    """解析枚举常量列表，返回成员与枚举常量区的结束字符位置"""
    depth = 0
    constants_end: int | None = None
    has_semicolon = False
    index = brace + 1
    while index <= body_close:
        char = masked[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0 and char == "}":
                constants_end = index
                break
            depth -= 1
        elif char == ";" and depth == 0:
            constants_end = index
            has_semicolon = True
            break
        index += 1
    if constants_end is None:
        return [], None

    lines = source.splitlines(keepends=True)
    masked.splitlines(keepends=True)
    members: list[Member] = []
    region_start = brace + 1
    segment_start = region_start
    position = region_start
    while position <= constants_end:
        char = masked[position] if position < len(masked) else ","
        if (char == "," and position < constants_end) or position == constants_end:
            segment_end = position
            segment = masked[segment_start:segment_end]
            name_match = re.search(r"[A-Za-z_]\w*", segment)
            if name_match:
                name = name_match.group(0)
                name_start = segment_start + name_match.start()
                expr_end = segment_end
                while expr_end > name_start and masked[expr_end - 1].isspace():
                    expr_end -= 1
                start_line_idx = line_index(source, name_start)
                end_line_idx = line_index(source, expr_end - 1)
                line_start_offset = sum(len(x) for x in lines[:start_line_idx])
                line_end_offset = sum(len(x) for x in lines[: end_line_idx + 1])
                before_ok = not masked[line_start_offset:name_start].strip()
                after_masked = masked[expr_end:line_end_offset]
                after_stripped = after_masked.strip()
                after_ok = after_stripped in ("", ",")
                if before_ok and after_ok:
                    doc_line_idx = start_line_idx
                    while doc_line_idx - 1 >= 0:
                        raw = lines[doc_line_idx - 1]
                        stripped = raw.strip()
                        if not stripped:
                            break
                        if SECTION_PATTERN.match(raw.rstrip("\r\n")):
                            break
                        if stripped.startswith(("//", "/*", "*", "*/")):
                            doc_line_idx -= 1
                            continue
                        break
                    members.append(
                        Member(
                            path=path,
                            name=name,
                            label=f"{cls}.{name}",
                            line=start_line_idx + 1,
                            start_line=doc_line_idx + 1,
                            end_line=end_line_idx + 1,
                            kind="enum",
                            extra="lines",
                        )
                    )
                else:
                    edit_start = name_start
                    edit_end = expr_end
                    look = expr_end
                    while look < constants_end and masked[look].isspace():
                        look += 1
                    if look < constants_end and masked[look] == ",":
                        edit_end = look + 1
                        while edit_end < constants_end and source[edit_end] in " \t":
                            edit_end += 1
                    else:
                        look = edit_start - 1
                        while look >= region_start and masked[look].isspace():
                            look -= 1
                        if look >= region_start and masked[look] == ",":
                            edit_start = look
                    members.append(
                        Member(
                            path=path,
                            name=name,
                            label=f"{cls}.{name}",
                            line=start_line_idx + 1,
                            start_line=edit_start,
                            end_line=edit_end,
                            kind="enum",
                            extra="chars",
                        )
                    )
            segment_start = position + 1
        position += 1
    return members, (constants_end if has_semicolon else None)


def parse_java_members(path: Path, source: str) -> list[Member]:
    """解析 Java 常量文件中的枚举常量、字段与方法"""
    masked = mask_java(source)
    lines = source.splitlines(keepends=True)
    lines_masked = masked.splitlines(keepends=True)
    members: list[Member] = []
    for type_match in JAVA_TYPE.finditer(masked):
        kind, cls = type_match.group(1), type_match.group(2)
        brace = masked.find("{", type_match.end())
        if brace == -1:
            continue
        body_close = match_brace(masked, brace)
        if body_close == -1:
            continue
        if kind == "enum":
            enum_members, constants_end = java_enum_constants(
                path, source, masked, cls, brace, body_close
            )
            members.extend(enum_members)
            if constants_end is None:
                continue
            cursor = line_index(masked, constants_end) + 1
        else:
            cursor = line_index(masked, brace) + 1
        close_line = line_index(masked, body_close)
        while cursor < close_line:
            raw_masked = lines_masked[cursor]
            stripped = raw_masked.strip()
            if not stripped:
                cursor += 1
                continue
            if stripped.startswith("@"):
                cursor += 1
                continue
            line_offset = sum(len(x) for x in lines[:cursor])
            first_code = line_offset + (len(raw_masked) - len(raw_masked.lstrip()))
            if masked[first_code] == "}":
                break
            end_idx = java_decl_end(masked, first_code, body_close)
            header_end = first_code
            depth = 0
            while header_end <= end_idx:
                char = masked[header_end]
                if char in "([{":
                    if char == "(" and depth == 0:
                        break
                    depth += 1
                elif char in ")]}":
                    depth -= 1
                elif depth == 0 and char in "=;{":
                    break
                header_end += 1
            delimiter = masked[header_end] if header_end <= end_idx else ";"
            header = masked[first_code:header_end]
            member_name: str | None = None
            member_kind: str | None = None
            if delimiter == "(":
                name_match = re.search(r"([A-Za-z_]\w*)\s*$", header)
                if name_match:
                    member_name = name_match.group(1)
                if (
                    re.search(r"\b(class|interface|enum|record)\b", header)
                    or member_name == cls
                ):
                    member_name = None
                else:
                    member_kind = "method"
            elif delimiter in ("=", ";"):
                name_match = re.search(r"([A-Za-z_]\w*)\s*$", header)
                if name_match:
                    member_name = name_match.group(1)
                    member_kind = "field"
            if member_name and member_kind:
                decl_line_idx = cursor
                end_line_idx = line_index(masked, end_idx)
                doc_line_idx = java_doc_start(lines, decl_line_idx)
                members.append(
                    Member(
                        path=path,
                        name=member_name,
                        label=f"{cls}.{member_name}",
                        line=decl_line_idx + 1,
                        start_line=doc_line_idx + 1,
                        end_line=end_line_idx + 1,
                        kind=member_kind,
                        extra="static" if re.search(r"\bstatic\b", header) else "",
                    )
                )
                cursor = end_line_idx + 1
            else:
                cursor = line_index(masked, end_idx) + 1
    return members


def java_decl_end(masked: str, start: int, limit: int) -> int:
    """从声明起始扫描到分号或方法/类型块闭合处"""
    paren = 0
    bracket = 0
    brace = 0
    seen_eq = False
    index = start
    while index <= limit:
        char = masked[index]
        if char == "(":
            paren += 1
        elif char == ")":
            paren -= 1
        elif char == "[":
            bracket += 1
        elif char == "]":
            bracket -= 1
        elif char == "=" and paren == 0 and bracket == 0 and brace == 0:
            seen_eq = True
        elif char == ";" and paren == 0 and bracket == 0 and brace == 0:
            return index
        elif char == "{":
            if seen_eq:
                brace += 1
            else:
                close = match_brace(masked, index)
                return close if close != -1 else limit
        elif char == "}" and brace > 0:
            brace -= 1
        index += 1
    return limit


def java_has_case_usage(all_code: str, name: str) -> bool:
    """检测枚举常量是否出现在 switch 的 case 标签中"""
    for match in re.finditer(r"\bcase\b", all_code):
        window = all_code[match.end() : match.end() + 200]
        stop = re.search(r"->|:|;", window)
        label = window[: stop.start()] if stop else window
        if re.search(
            r"(?<![A-Za-z0-9_$])" + re.escape(name) + r"(?![A-Za-z0-9_$])", label
        ):
            return True
    return False


def analyze_java(constant_files: list[Path], scan_root: Path) -> list[Finding]:
    """分析 Java 常量文件中未被引用的成员"""
    sources = {
        path: mask_java(read_text(path)) for path in iter_files(scan_root, ".java")
    }
    all_code = "\n".join(sources.values())
    findings: list[Finding] = []
    for path in constant_files:
        source = read_text(path)
        lines = source.splitlines(keepends=True)
        own_code = mask_java(source)
        for member in parse_java_members(path, source):
            class_name = member.label.rsplit(".", 1)[0]
            qualified = re.compile(
                r"(?<![A-Za-z0-9_$])"
                + re.escape(class_name)
                + r"\s*(?:\.|::)\s*"
                + re.escape(member.name)
                + r"(?![A-Za-z0-9_$])"
            )
            if qualified.search(all_code):
                continue
            token = re.compile(
                r"(?<![A-Za-z0-9_$])" + re.escape(member.name) + r"(?![A-Za-z0-9_$])"
            )
            if len(token.findall(own_code)) > 1:
                continue
            if member.kind == "enum" and java_has_case_usage(all_code, member.name):
                continue
            if member.kind == "method" and "static" not in member.extra:  # noqa: SIM102
                if re.search(r"\.\s*" + re.escape(member.name) + r"\s*\(", all_code):
                    continue
            decl_start = sum(len(x) for x in lines[: member.start_line - 1])
            decl_end = sum(len(x) for x in lines[: member.line])
            decl_text = source[decl_start:decl_end]
            if "@JsonValue" in decl_text or "@JsonProperty" in decl_text:
                continue
            if member.extra == "chars":
                findings.append(
                    Finding(
                        path=path,
                        line=member.line,
                        label=member.label,
                        start=member.start_line,
                        end=member.end_line,
                    )
                )
            else:
                start, end = span_for_lines(
                    source, lines, member.start_line, member.end_line
                )
                findings.append(
                    Finding(
                        path=path,
                        line=member.line,
                        label=member.label,
                        start=start,
                        end=end,
                    )
                )
    return findings


# ==================== GoZero / Go ====================


def mask_go(source: str) -> str:
    """把 Go 注释与字符串/字符字面量替换为空格，保留长度与换行"""
    out = [" "] * len(source)
    i = 0
    n = len(source)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            out[k] = "\n" if source[k] == "\n" else " "

    while i < n:
        char = source[i]
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            end = source.find("\n", i)
            end = n if end == -1 else end
            blank(i, end)
            i = end
        elif char == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            blank(i, end)
            i = end
        elif char == "`":
            end = source.find("`", i + 1)
            end = n if end == -1 else end + 1
            blank(i, end)
            i = end
        elif char in ('"', "'"):
            quote = char
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == quote or source[j] == "\n":
                    j += 1
                    break
                j += 1
            blank(i, j)
            i = j
        else:
            out[i] = char
            i += 1
    return "".join(out)


def go_doc_start(lines: list[str], decl_line_idx: int) -> int:
    """向上收集 Go 成员的连续 // 注释，遇到空行或分类注释停止"""
    start = decl_line_idx
    while start - 1 >= 0:
        raw = lines[start - 1]
        stripped = raw.strip()
        if not stripped.startswith("//"):
            break
        if SECTION_PATTERN.match(raw.rstrip("\r\n")):
            break
        start -= 1
    return start


def go_expr_end(source: str, start: int) -> int:
    """从赋值号后扫描表达式结束位置，返回结束字符下标（含最后字符）"""
    n = len(source)
    i = start
    depth = 0
    started = False
    while i < n:
        char = source[i]
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            end = source.find("\n", i)
            i = n if end == -1 else end
            continue
        if char == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if char == "`":
            end = source.find("`", i + 1)
            i = n - 1 if end == -1 else end
            started = True
            i += 1
            continue
        if char in ('"', "'"):
            quote = char
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == quote:
                    j += 1
                    break
                j += 1
            started = True
            i = j
            continue
        if char in "([{":
            depth += 1
            started = True
            i += 1
            continue
        if char in ")]}":
            depth -= 1
            i += 1
            continue
        if char == "\n" and depth == 0 and started:
            # 行尾是运算符或逗号时表达式仍继续
            previous = source[:i].rstrip()
            if previous and previous[-1] in "+-*/%,=|&!<>(":
                i += 1
                continue
            return i - 1
        if not char.isspace():
            started = True
        i += 1
    return n - 1


def go_block_end(masked: str, start: int) -> int:
    """从函数或类型声明的 { 匹配到闭合 }，返回闭合 } 下标"""
    brace = masked.find("{", start)
    if brace == -1:
        return start
    return match_brace(masked, brace)


def parse_go_members(path: Path, source: str) -> list[Member]:
    """解析 Go 常量文件中的所有顶层 const / var / func / type 声明"""
    masked = mask_go(source)
    code_lines = masked.splitlines(keepends=True)
    lines = source.splitlines(keepends=True)
    members: list[Member] = []
    index = 0
    while index < len(code_lines):
        raw_code = code_lines[index].rstrip("\r\n")
        block_match = GO_BLOCK_START.match(raw_code)
        if block_match:
            block_kind = block_match.group(1)
            close_index = index + 1
            while close_index < len(code_lines):
                if code_lines[close_index].strip() == ")":
                    break
                close_index += 1
            cursor = index + 1
            while cursor < close_index:
                spec_match = re.match(r"^\t([A-Za-z_]\w*)\b", code_lines[cursor])
                if not spec_match:
                    cursor += 1
                    continue
                name = spec_match.group(1)
                spec_line = cursor
                eq_index = masked.find("=", sum(len(x) for x in lines[:cursor]))
                end_idx = (
                    go_expr_end(source, eq_index + 1)
                    if eq_index != -1
                    else sum(len(x) for x in lines[:cursor]) + len(lines[cursor]) - 1
                )
                end_line = line_index(source, max(end_idx, 0))
                doc_line = go_doc_start(lines, spec_line)
                members.append(
                    Member(
                        path=path,
                        name=name,
                        label=name,
                        line=spec_line + 1,
                        start_line=doc_line + 1,
                        end_line=end_line + 1,
                        kind=block_kind,
                    )
                )
                cursor = end_line + 1
            index = close_index + 1
            continue
        single = GO_SINGLE.match(raw_code)
        if single:
            kind, name = single.group(1), single.group(2)
            start_idx = sum(len(x) for x in lines[:index])
            eq_index = masked.find("=", start_idx)
            end_idx = go_expr_end(source, eq_index + 1) if eq_index != -1 else start_idx
            end_line = line_index(source, max(end_idx, 0))
            doc_line = go_doc_start(lines, index)
            members.append(
                Member(
                    path=path,
                    name=name,
                    label=name,
                    line=index + 1,
                    start_line=doc_line + 1,
                    end_line=end_line + 1,
                    kind=kind,
                )
            )
            index = end_line + 1
            continue
        func = GO_FUNC.match(raw_code)
        if func:
            name = func.group(1)
            start_idx = sum(len(x) for x in lines[:index])
            end_idx = go_block_end(masked, start_idx)
            end_line = line_index(source, max(end_idx, 0))
            doc_line = go_doc_start(lines, index)
            members.append(
                Member(
                    path=path,
                    name=name,
                    label=name,
                    line=index + 1,
                    start_line=doc_line + 1,
                    end_line=end_line + 1,
                    kind="func",
                )
            )
            index = end_line + 1
            continue
        type_match = GO_TYPE.match(raw_code)
        if type_match:
            name = type_match.group(1)
            start_idx = sum(len(x) for x in lines[:index])
            brace = masked.find("{", start_idx)
            newline = masked.find("\n", start_idx)
            if brace != -1 and (newline == -1 or brace < newline):
                end_idx = match_brace(masked, brace)
            else:
                end_idx = newline - 1 if newline != -1 else len(source) - 1
            end_line = line_index(source, max(end_idx, start_idx))
            doc_line = go_doc_start(lines, index)
            members.append(
                Member(
                    path=path,
                    name=name,
                    label=name,
                    line=index + 1,
                    start_line=doc_line + 1,
                    end_line=end_line + 1,
                    kind="type",
                )
            )
            index = end_line + 1
            continue
        index += 1
    return members


def go_import_alias(source: str) -> list[str]:
    """解析文件中 app/common/constants 的导入别名"""
    aliases: list[str] = []
    pattern = re.compile(
        r'(?m)^\s*(?:import\s+)?(?:(?P<alias>[A-Za-z_.]\w*)\s+)?"app/common/constants"\s*$'
    )
    for match in pattern.finditer(source):
        aliases.append(match.group("alias") or "constants")
    # 单行带注释或尾随空白的写法兜底
    single = re.compile(
        r'(?m)^\s*import\s+(?:(?P<alias>[A-Za-z_.]\w*)\s+)?"app/common/constants"\b'
    )
    for match in single.finditer(source):
        alias = match.group("alias") or "constants"
        if alias not in aliases:
            aliases.append(alias)
    return aliases


def go_package_name(source: str) -> str:
    """取 Go 文件 package 名称"""
    matched = re.search(r"(?m)^\s*package\s+(\w+)", source)
    return matched.group(1) if matched else ""


def analyze_go(constant_files: list[Path], scan_root: Path) -> list[Finding]:
    """分析 Go 常量包中未被引用的顶层声明"""
    constants_dir = constant_files[0].resolve().parent if constant_files else Path(".")
    sources = {path: read_text(path) for path in iter_files(scan_root, ".go")}
    stripped = {path: mask_go(text) for path, text in sources.items()}
    package_names = {path: go_package_name(text) for path, text in sources.items()}
    aliases = {
        path: (go_import_alias(text) if path.resolve().parent != constants_dir else [])
        for path, text in sources.items()
    }
    findings: list[Finding] = []
    for path in constant_files:
        source = read_text(path)
        lines = source.splitlines(keepends=True)
        for member in parse_go_members(path, source):
            token = re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(member.name) + r"(?![A-Za-z0-9_])"
            )
            refs = 0
            for other_path, code in stripped.items():
                if other_path.resolve().parent == constants_dir:
                    same_package = package_names.get(other_path, "")
                    if not same_package:
                        continue
                    refs += len(token.findall(code))
                else:
                    for alias in aliases.get(other_path, []):
                        if alias == ".":
                            refs += len(token.findall(code))
                        else:
                            selector = re.compile(
                                r"(?<![A-Za-z0-9_])"
                                + re.escape(alias)
                                + r"\s*\.\s*"
                                + re.escape(member.name)
                                + r"(?![A-Za-z0-9_])"
                            )
                            refs += len(selector.findall(code))
            # 扣除成员自身声明处的一次出现，refs <= 1 即没有被其他位置引用
            if refs > 1:
                continue
            start, end = span_for_lines(
                source, lines, member.start_line, member.end_line
            )
            findings.append(
                Finding(
                    path=path,
                    line=member.line,
                    label=member.label,
                    start=start,
                    end=end,
                )
            )
    return findings


def cleanup_go_empty_blocks(text: str) -> str:
    """删除成员被清空后遗留的空 const / var 块"""
    lines = text.splitlines(keepends=True)
    masked = mask_go(text)
    protected = set()
    for match in re.finditer(r"(?m)^(?:const|var)\s*\([^)]*\)", masked):
        if any(line.strip() for line in match.group(0).splitlines()[1:-1]):
            continue
        start_line = line_index(text, match.start())
        end_line = line_index(text, match.end() - 1)
        for idx in range(start_line, end_line + 1):
            protected.add(idx)
    if not protected:
        return text
    result: list[str] = []
    index = 0
    while index < len(lines):
        if index in protected:
            while index in protected and index < len(lines):
                index += 1
            if index < len(lines) and lines[index].strip() == "":
                index += 1
            continue
        result.append(lines[index])
        index += 1
    return "".join(result)


def cleanup_go_unused_imports(text: str) -> str:
    """删除因常量清理而不再使用的标准库导入"""
    lines = text.splitlines(keepends=True)
    masked_lines = mask_go(text).splitlines(keepends=True)
    import_specs: list[tuple[int, str, str]] = []
    block_ranges: list[tuple[int, int]] = []
    index = 0
    while index < len(lines):
        line = lines[index].rstrip("\r\n")
        matched = re.match(
            r'^\s*import\s+(?:(?P<alias>[A-Za-z_.]\w*)\s+)?"(?P<path>[^"]+)"\s*$',
            line,
        )
        if matched and "." not in matched.group("path"):
            import_specs.append(
                (index, matched.group("alias") or "", matched.group("path"))
            )
            index += 1
            continue
        if re.match(r"^import\s*\(\s*$", masked_lines[index].rstrip("\r\n")):
            start = index
            index += 1
            while index < len(lines) and lines[index].strip() != ")":
                spec = re.match(
                    r'^\t(?:(?P<alias>[A-Za-z_.]\w*)\s+)?"(?P<path>[^"]+)"\s*(?://.*)?$',
                    lines[index].rstrip("\r\n"),
                )
                if spec and "." not in spec.group("path"):
                    import_specs.append(
                        (
                            index,
                            spec.group("alias") or "",
                            spec.group("path"),
                        )
                    )
                index += 1
            block_ranges.append((start, index))
        index += 1
    if not import_specs:
        return text
    body_lines = [
        line
        for idx, line in enumerate(lines)
        if not any(start <= idx <= end for start, end in block_ranges)
        and not re.match(r"^\s*import\b", line)
    ]
    body_code = mask_go("".join(body_lines))
    remove_lines: set[int] = set()
    for line_idx, alias, path in import_specs:
        if alias in (".", "_"):
            continue
        local = alias or path.rstrip("/").split("/")[-1]
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(local) + r"\s*\.", body_code):
            continue
        remove_lines.add(line_idx)
    if not remove_lines:
        return text
    for start, end in block_ranges:
        remaining = [idx for idx in range(start + 1, end) if idx not in remove_lines]
        if not remaining:
            remove_lines.update(range(start, end + 1))
    return "".join(line for idx, line in enumerate(lines) if idx not in remove_lines)


def fix_go(paths: set[Path]) -> None:
    """清理 Go 常量文件删除成员后遗留的空块与未使用导入"""
    for path in paths:
        text = read_text(path)
        updated = cleanup_go_empty_blocks(text)
        updated = cleanup_go_unused_imports(updated)
        if updated != text:
            write_text(path, updated)


def fix_ts(paths: set[Path]) -> None:
    """清理 TypeScript 常量文件删除成员后遗留的未使用导入"""
    for path in paths:
        text = read_text(path)
        updated = cleanup_ts_unused_imports(text)
        if updated != text:
            write_text(path, updated)


# ==================== NestJS / TypeScript ====================


def mask_ts(source: str) -> str:
    """把 TS 注释、字符串、模板与正则字面量替换为空格，保留长度与换行"""
    out = [" "] * len(source)
    i = 0
    n = len(source)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            out[k] = "\n" if source[k] == "\n" else " "

    def prev_significant(pos: int) -> str:
        k = pos - 1
        while k >= 0 and source[k].isspace():
            k -= 1
        return source[k] if k >= 0 else ""

    while i < n:
        char = source[i]
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            end = source.find("\n", i)
            end = n if end == -1 else end
            blank(i, end)
            i = end
        elif char == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            blank(i, end)
            i = end
        elif char in ('"', "'"):
            quote = char
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == quote or source[j] == "\n":
                    j += 1
                    break
                j += 1
            blank(i, j)
            i = j
        elif char == "`":
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == "`":
                    j += 1
                    break
                j += 1
            blank(i, j)
            i = j
        elif char == "/" and prev_significant(i) in "=(:,[!&|?{};":
            j = i + 1
            in_class = False
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == "[":
                    in_class = True
                elif source[j] == "]":
                    in_class = False
                elif source[j] == "/" and not in_class:
                    j += 1
                    while j < n and source[j].isalpha():
                        j += 1
                    break
                elif source[j] == "\n":
                    break
                j += 1
            blank(i, j)
            i = j
        else:
            out[i] = char
            i += 1
    return "".join(out)


def ts_member_end(masked: str, start: int, limit: int) -> int:
    """从 static 成员声明起始扫描到分号或方法体闭合处"""
    paren = bracket = brace = 0
    seen_eq = False
    index = start
    while index <= limit:
        char = masked[index]
        if char == "(":
            paren += 1
        elif char == ")":
            paren -= 1
        elif char == "[":
            bracket += 1
        elif char == "]":
            bracket -= 1
        elif char == "=" and paren == 0 and bracket == 0 and brace == 0:
            if index + 1 < len(masked) and masked[index + 1] in ("=", ">"):
                index += 1
            else:
                seen_eq = True
        elif char == ";" and paren == 0 and bracket == 0 and brace == 0:
            return index
        elif char == "{":
            if seen_eq:
                brace += 1
            else:
                close = match_brace(masked, index)
                return close if close != -1 else limit
        elif char == "}" and brace > 0:
            brace -= 1
        index += 1
    return limit


def parse_ts_members(path: Path, source: str) -> list[Member]:
    """解析 TypeScript 常量类的 static 成员"""
    masked = mask_ts(source)
    lines = source.splitlines(keepends=True)
    masked_lines = masked.splitlines(keepends=True)
    offsets = line_offsets(lines)
    members: list[Member] = []
    for class_match in TS_CLASS.finditer(masked):
        cls = class_match.group(1)
        brace = masked.find("{", class_match.end())
        if brace == -1:
            continue
        body_close = match_brace(masked, brace)
        if body_close == -1:
            continue
        open_line = line_index(masked, brace)
        close_line = line_index(masked, body_close)
        cursor = open_line + 1
        while cursor < close_line:
            raw_code = masked_lines[cursor].rstrip("\r\n")
            matched = re.match(
                r"^  (?:(?:public|private|protected)\s+)?static\s+"
                r"(?:readonly\s+)?(\w+)\b",
                raw_code,
            )
            if not matched:
                cursor += 1
                continue
            name = matched.group(1)
            start_idx = offsets[cursor] + (len(raw_code) - len(raw_code.lstrip()))
            end_idx = ts_member_end(masked, start_idx, len(masked) - 1)
            end_line = line_index(masked, max(start_idx, end_idx))
            doc_line = java_doc_start(lines, cursor)
            members.append(
                Member(
                    path=path,
                    name=name,
                    label=f"{cls}.{name}",
                    line=cursor + 1,
                    start_line=doc_line + 1,
                    end_line=end_line + 1,
                    kind="static",
                )
            )
            cursor = end_line + 1
    return members


def ts_reference_text(source: str) -> str:
    """保留字符串与模板内容，仅把注释替换为空格，用于匹配成员引用"""
    out = list(source)
    i = 0
    n = len(source)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            out[k] = "\n" if source[k] == "\n" else " "

    while i < n:
        char = source[i]
        if char == "/" and i + 1 < n and source[i + 1] == "/":
            end = source.find("\n", i)
            end = n if end == -1 else end
            blank(i, end)
            i = end
        elif char == "/" and i + 1 < n and source[i + 1] == "*":
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            blank(i, end)
            i = end
        elif char in ('"', "'"):
            quote = char
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == quote:
                    j += 1
                    break
                if source[j] == "\n":
                    break
                j += 1
            i = j
        elif char == "`":
            j = i + 1
            while j < n:
                if source[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if source[j] == "`":
                    j += 1
                    break
                j += 1
            i = j
        else:
            i += 1
    return "".join(out)


def ts_class_bounds(source: str, cls: str) -> tuple[int, int] | None:
    """返回指定类声明在源码中的字符区间"""
    masked = mask_ts(source)
    for matched in TS_CLASS.finditer(masked):
        if matched.group(1) != cls:
            continue
        brace = masked.find("{", matched.end())
        if brace == -1:
            return None
        close = match_brace(masked, brace)
        if close == -1:
            return None
        return matched.start(), close
    return None


def analyze_ts(constant_files: list[Path], scan_root: Path) -> list[Finding]:
    """分析 NestJS 常量类中未被引用的 static 成员"""
    reference_texts = {
        path: ts_reference_text(read_text(path))
        for path in iter_files(scan_root, ".ts")
    }
    all_text = "\n".join(reference_texts.values())
    findings: list[Finding] = []
    for path in constant_files:
        source = read_text(path)
        clean_source = ts_reference_text(source)
        lines = source.splitlines(keepends=True)
        for member in parse_ts_members(path, source):
            class_name = member.label.rsplit(".", 1)[0]
            qualified = re.compile(
                r"(?<![A-Za-z0-9_$])"
                + re.escape(class_name)
                + r"\s*\.\s*"
                + re.escape(member.name)
                + r"(?![A-Za-z0-9_$])"
            )
            if qualified.search(all_text):
                continue
            bounds = ts_class_bounds(source, class_name)
            if bounds is not None:
                body_text = clean_source[bounds[0] : bounds[1] + 1]
                this_use = re.compile(
                    r"\bthis\s*\.\s*" + re.escape(member.name) + r"(?![A-Za-z0-9_$])"
                )
                if this_use.search(body_text):
                    continue
            start, end = span_for_lines(
                source, lines, member.start_line, member.end_line
            )
            findings.append(
                Finding(
                    path=path,
                    line=member.line,
                    label=member.label,
                    start=start,
                    end=end,
                )
            )
    return findings


def cleanup_ts_unused_imports(text: str) -> str:
    """删除因常量清理而不再使用的具名导入"""
    pattern = re.compile(
        r"(?m)^import\s+(?P<type>type\s+)?\{(?P<names>[^}]*)\}\s+from\s+"
        r'(?P<quote>["\'])(?P<spec>[^"\']+)(?P=quote)(?P<semi>;?)'
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return text
    edits: list[tuple[int, int, str]] = []
    for matched in matches:
        raw = matched.group(0)
        if "//" in raw or "/*" in raw:
            continue
        rest = text[: matched.start()] + text[matched.end() :]
        rest_clean = ts_reference_text(rest)
        kept: list[str] = []
        changed = False
        for part in matched.group("names").split(","):
            stripped = part.strip()
            if not stripped:
                continue
            local = stripped.split(" as ")[-1].strip()
            if local.startswith("type "):
                local = local[len("type ") :].strip()
            if re.search(
                r"(?<![A-Za-z0-9_$])" + re.escape(local) + r"(?![A-Za-z0-9_$])",
                rest_clean,
            ):
                kept.append(stripped)
            else:
                changed = True
        if not changed:
            continue
        if not kept:
            edits.append((matched.start(), matched.end(), ""))
        else:
            prefix = matched.group("type") or ""
            quote = matched.group("quote")
            spec = matched.group("spec")
            edits.append(
                (
                    matched.start(),
                    matched.end(),
                    f"import {prefix}{{ {', '.join(kept)} }} from {quote}{spec}{quote};",
                )
            )
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


# ==================== FastAPI / Python ====================


def parse_python_members(path: Path, source: str) -> list[Member]:
    """解析 Python 常量类的成员与方法"""
    tree = ast.parse(source)
    members: list[Member] = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for position, item in enumerate(node.body):
            names: list[str] = []
            kind = ""
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [item.name]
                kind = "method"
                start_line = item.lineno
                for decorator in item.decorator_list:
                    start_line = min(start_line, decorator.lineno)
                end_line = item.end_lineno or item.lineno
            elif isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name):
                        names.append(target.id)
                kind = "constant"
                start_line = item.lineno
                end_line = item.end_lineno or item.lineno
                following = (
                    node.body[position + 1] if position + 1 < len(node.body) else None
                )
                if (
                    isinstance(following, ast.Expr)
                    and isinstance(following.value, ast.Constant)
                    and isinstance(following.value.value, str)
                    and following.lineno == end_line + 1
                ):
                    end_line = following.end_lineno or following.lineno
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                names = [item.target.id]
                kind = "constant"
                start_line = item.lineno
                end_line = item.end_lineno or item.lineno
                following = (
                    node.body[position + 1] if position + 1 < len(node.body) else None
                )
                if (
                    isinstance(following, ast.Expr)
                    and isinstance(following.value, ast.Constant)
                    and isinstance(following.value.value, str)
                    and following.lineno == end_line + 1
                ):
                    end_line = following.end_lineno or following.lineno
            else:
                continue
            for name in names:
                members.append(
                    Member(
                        path=path,
                        name=name,
                        label=f"{node.name}.{name}",
                        line=item.lineno,
                        start_line=start_line,
                        end_line=end_line,
                        kind=kind,
                    )
                )
    return members


def python_module_name(path: Path, scan_root: Path) -> str:
    """把常量文件转换为点分模块路径"""
    relative = path.resolve().relative_to(scan_root.resolve())
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def python_resolve_import(path: Path, scan_root: Path, node: ast.ImportFrom) -> str:
    """解析 from ... import 的完整模块路径"""
    relative = path.resolve().relative_to(scan_root.resolve())
    parts = list(relative.with_suffix("").parts)
    is_init = parts and parts[-1] == "__init__"
    if is_init:
        parts = parts[:-1]
    package = parts if is_init else parts[:-1]
    if node.level <= 0:
        return node.module or ""
    keep = len(package) - (node.level - 1)
    base = package[:keep] if keep > 0 else []
    if node.module:
        return ".".join([*base, node.module])
    return ".".join(base)


def analyze_python(constant_files: list[Path], scan_root: Path) -> list[Finding]:
    """分析 Python 常量类中未被引用的成员"""
    member_map: dict[str, dict[str, Member]] = {}
    module_classes: dict[str, set[str]] = {}
    class_source_file: dict[str, Path] = {}
    for path in constant_files:
        source = read_text(path)
        tree = ast.parse(source)
        module = python_module_name(path, scan_root)
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        module_classes[module] = classes
        for cls in classes:
            class_source_file[cls] = path.resolve()
        for member in parse_python_members(path, source):
            cls = member.label.rsplit(".", 1)[0]
            member_map.setdefault(cls, {})[member.name] = member

    known_classes = set(member_map)
    used: set[tuple[str, str]] = set()
    for path in iter_files(scan_root, ".py"):
        source = read_text(path)
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        alias: dict[str, str] = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in known_classes:  # noqa: SIM102
                if class_source_file.get(node.name) == path.resolve():
                    alias[node.name] = node.name
        star_classes: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = python_resolve_import(path, scan_root, node)
            target_classes = module_classes.get(module, set())
            if not target_classes and not (
                module == "app.core.constants"
                or module.startswith("app.core.constants.")
            ):
                continue
            if module == "app.core.constants":
                target_classes = known_classes
            for imported in node.names:
                if imported.name == "*":
                    star_classes.update(target_classes)
                    continue
                local_name = imported.asname or imported.name
                if imported.name in target_classes and imported.name in known_classes:
                    alias[local_name] = imported.name
                for cls in target_classes:
                    if imported.name in member_map.get(cls, {}):
                        used.add((cls, imported.name))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                cls = alias.get(node.value.id)
                if cls and cls in member_map and node.attr in member_map[cls]:
                    used.add((cls, node.attr))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                for cls in star_classes:
                    if node.id in member_map.get(cls, {}):
                        used.add((cls, node.id))
        for node in tree.body:
            if not isinstance(node, ast.ClassDef) or node.name not in known_classes:
                continue
            if class_source_file.get(node.name) != path.resolve():
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):  # noqa: SIM102
                    if child.id in member_map.get(node.name, {}):
                        used.add((node.name, child.id))

    findings: list[Finding] = []
    for path in constant_files:
        source = read_text(path)
        lines = source.splitlines(keepends=True)
        for member in parse_python_members(path, source):
            cls, name = member.label.rsplit(".", 1)
            if (cls, name) in used:
                continue
            start, end = span_for_lines(
                source, lines, member.start_line, member.end_line
            )
            findings.append(
                Finding(
                    path=path,
                    line=member.line,
                    label=member.label,
                    start=start,
                    end=end,
                )
            )
    return findings


# ==================== 入口 ====================


def analyze(constant_files: list[Path], suffix: str, scan_root: Path) -> list[Finding]:
    """按扩展名分发到对应语言的分析器"""
    if suffix == ".java":
        return analyze_java(constant_files, scan_root)
    if suffix == ".go":
        return analyze_go(constant_files, scan_root)
    if suffix == ".ts":
        return analyze_ts(constant_files, scan_root)
    return analyze_python(constant_files, scan_root)


def analyze_grouped(
    grouped: dict[str, list[Path]],
) -> list[Finding]:
    """按语言分组扫描全部常量文件"""
    findings: list[Finding] = []
    for suffix, group in grouped.items():
        root, _ = scan_root_for(group[0], suffix)
        findings.extend(analyze(group, suffix, root))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="常量成员引用检查与清理")
    parser.add_argument("--check", action="store_true", help="只检查不修改文件")
    parser.add_argument("--fix", action="store_true", help="删除未被引用的常量成员")
    parser.add_argument("paths", nargs="+", help="常量目录或常量文件")
    args = parser.parse_args()
    if not args.check and not args.fix:
        args.check = True
    if args.check and args.fix:
        print("[ERROR] --check 与 --fix 不能同时使用")
        return 1
    try:
        files = collect_constant_files(args.paths)
    except FileNotFoundError as error:
        print(f"[ERROR] 路径不存在: {error}")
        return 1
    if not files:
        print("[INFO] 未找到常量文件")
        return 0

    grouped: dict[str, list[Path]] = {}
    for path in files:
        grouped.setdefault(path.suffix, []).append(path)

    try:
        if args.check:
            findings = analyze_grouped(grouped)
            for item in findings:
                print(
                    f"[ERROR] {item.path}:{item.line} {item.label} 未被引用，"
                    "可执行 ./mix format 移除"
                )
            if findings:
                print(
                    f"[ERROR] 发现 {len(findings)} 个未被引用的常量成员，"
                    "可执行 ./mix format 自动清理"
                )
                return 1
            print("[INFO] 常量引用检查通过")
            return 0

        total = 0
        changed_files: set[Path] = set()
        for _ in range(50):
            findings = analyze_grouped(grouped)
            if not findings:
                break
            _, applied = apply_findings(findings)
            if not applied:
                break
            for item in applied:
                changed_files.add(item.path)
                print(f"[INFO] 移除未使用常量 {item.path}:{item.line} {item.label}")
            if any(item.path.suffix == ".go" for item in applied):
                fix_go({item.path for item in applied if item.path.suffix == ".go"})
            if any(item.path.suffix == ".ts" for item in applied):
                fix_ts({item.path for item in applied if item.path.suffix == ".ts"})
            total += len(applied)
        if total == 0:
            print("[INFO] 未发现未被引用的常量成员")
        else:
            print(
                f"[INFO] 已清理 {total} 个未使用常量，涉及 {len(changed_files)} 个文件"
            )
        return 0
    except (SyntaxError, UnicodeDecodeError) as error:
        print(f"[ERROR] 常量分析失败: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
