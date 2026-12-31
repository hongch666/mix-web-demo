#!/usr/bin/env python3
"""四服务未使用方法检查与清理

规范：各服务源码与测试代码中声明的方法必须在所属服务内被引用，未被引用的方法属于死代码。
方法声明处的同名文本不计入引用；注释不计入引用；字符串字面量中的同名文本计入引用，
以兼容按方法名反射调用或框架按名称装配的场景。

按文件后缀分派到对应服务与语言分析器：
- .java -> spring/（Java）
- .go   -> gozero/app/（Go，排除生成代码）
- .ts   -> nestjs/（TypeScript，排除 .d.ts 与生成代码）
- .py   -> fastapi/（Python，排除 Pb2 生成代码）

排除范围（由框架或运行时隐式调用，不算未使用）：
- main、init、生命周期钩子与常见函数式/序列化接口回调
- @Override、接口签名、抽象方法、带路由/调度/DI/测试等装饰器的成员
- 常见 JVM、NestJS、Go 标准接口回调与 pytest 测试函数

用法：
  python scripts/quality/unused-methods.py --check <路径...>
  python scripts/quality/unused-methods.py --fix <路径...>

路径可以是文件或目录，目录下递归收集对应语言的源码文件
退出码：0 通过，1 存在未被引用的方法或处理失败
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
SKIP_DIRS = {
    ".git",
    ".gradle",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "target",
}
GENERATED_MARKERS = ("Code generated", "DO NOT EDIT")
TOKEN_RE = re.compile(r"\b[A-Za-z_$][\w$]*\b")
ANNOTATION_RE = re.compile(r"@([A-Za-z_]\w*)")

# 每种语言的方法文件后缀、引用扫描根与参与引用统计的文件后缀
LANG_CONFIG: dict[str, dict] = {
    ".java": {
        "root": WORKSPACE / "spring",
        "ref_suffixes": {".java", ".json", ".properties", ".sh", ".sql", ".xml", ".yaml", ".yml"},
    },
    ".go": {
        "root": WORKSPACE / "gozero/app",
        "ref_suffixes": {".go", ".api", ".json", ".proto", ".sh", ".sql", ".yaml", ".yml"},
    },
    ".ts": {
        "root": WORKSPACE / "nestjs",
        "ref_suffixes": {".js", ".json", ".proto", ".sh", ".ts", ".yaml", ".yml"},
    },
    ".py": {
        "root": WORKSPACE / "fastapi",
        "ref_suffixes": {".json", ".proto", ".py", ".sh", ".toml", ".yaml", ".yml"},
    },
}

# Java 方法声明：可见性修饰符开头，含返回类型与参数列表，以方法体 { 或声明结束 ; 收尾
JAVA_METHOD_DECL = re.compile(
    r"^[ \t]*(?P<vis>public|protected|private)\s+"
    r"(?:(?:static|final|abstract|default|synchronized|native|strictfp)\s+)*"
    r"(?P<ret>(?:<[^>]*>\s+)?[\w.$<>\[\], ?]+?)\s+"
    r"(?P<name>\w+)\s*\((?P<params>[^)]*)\)\s*"
    r"(?:throws\s+[\w.,\s]+)?\s*(?P<brace>[{;])",
    re.MULTILINE,
)

# Go 函数与方法声明
GO_FUNC_DECL = re.compile(
    r"^[ \t]*func[ \t]+(?:\([^)]*\)[ \t]+)?(?P<name>[A-Za-z_]\w*)[ \t]*\(",
    re.MULTILINE,
)

# TypeScript 类方法声明与顶层函数声明
TS_METHOD_DECL = re.compile(
    r"^[ \t]*(?:(?:public|protected|private|static|readonly|async|override|abstract|get|set)[ \t]+)*"
    r"(?P<name>[A-Za-z_$][\w$]*)[ \t]*(?:<[^>]*>)?[ \t]*\([^)]*\)[ \t]*"
    r"(?::[^{;]+)?[ \t]*\{",
    re.MULTILINE,
)
TS_FUNC_DECL = re.compile(
    r"^(?:export[ \t]+)?(?:async[ \t]+)?function[ \t]+(?P<name>[A-Za-z_$][\w$]*)[ \t]*",
    re.MULTILINE,
)
TS_CONTROL_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "function", "return", "constructor",
    "with", "do", "else", "try", "finally",
}

# 常见 JVM / 函数式 / 标准库回调名称
ALWAYS_KEEP_NAMES = {
    "main", "init", "run", "call", "apply", "accept", "test", "get", "set",
    "toString", "equals", "hashCode", "compareTo", "close", "handle",
    "lifespan", "create_app", "get_app", "setup", "teardown",
}

# Go 标准接口与序列化框架的隐式回调方法
GO_INTERFACE_METHODS = {
    "String", "Error", "Close", "Read", "Write", "Flush", "Seek", "ServeHTTP",
    "MarshalJSON", "UnmarshalJSON", "MarshalYAML", "UnmarshalYAML",
    "MarshalText", "UnmarshalText", "MarshalBinary", "UnmarshalBinary",
    "Scan", "Value", "Len", "Less", "Swap", "Reset", "ProtoMessage", "Descriptor",
    "Unwrap", "GRPCStatus", "Is", "As", "Cause",
}

# Python 标准库与 ORM 的隐式回调方法（logging.Handler 等）
PY_INTERFACE_METHODS = {"emit", "handle", "handleError", "format", "filter"}

# NestJS 生命周期、DI 与常见框架回调方法
TS_LIFECYCLE_NAMES = {
    "onModuleInit", "onModuleDestroy", "onApplicationBootstrap",
    "onApplicationShutdown", "beforeApplicationShutdown", "configure",
    "register", "canActivate", "intercept", "transform", "handleException",
    "onGatewayInit", "onGatewayConnection", "onGatewayDisconnect",
    "handleConnection", "handleDisconnect", "use", "setHeader",
    "constructor", "ngOnInit", "ngOnDestroy",
}

# 框架生命周期、路由、定时任务、AOP、测试等回调注解
FRAMEWORK_ANNOTATIONS = {
    "GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping",
    "QueryMapping", "SchemaMapping", "EntityMapping", "BatchMapping",
    "GraphQlExceptionHandler", "Query", "ResolveField", "ResolveReference",
    "strawberry",
    "RequestMapping", "Scheduled", "Bean", "EventListener", "ExceptionHandler",
    "Around", "Before", "After", "AfterReturning", "AfterThrowing", "Pointcut",
    "PostConstruct", "PreDestroy", "Test", "ParameterizedTest", "RepeatedTest",
    "TestFactory", "TestTemplate", "MethodSource", "ValueSource", "CsvSource",
    "JsonSource", "EnumSource", "NullSource", "EmptySource", "NullAndEmptySource",
    "BeforeEach", "AfterEach", "BeforeAll", "AfterAll", "Order",
}

# 序列化与参数校验等反射回调注解
REFLECTION_ANNOTATIONS = {
    "JsonCreator", "JsonGetter", "JsonSetter", "JsonIgnore", "JsonProperty",
    "JsonInclude", "JsonFormat", "JsonSerialize", "JsonDeserialize",
    "JsonAnyGetter", "JsonAnySetter", "Schema", "ApiModelProperty",
    "Email", "Pattern", "Size", "NotBlank", "NotEmpty", "NotNull", "Null",
    "Min", "Max", "Positive", "Negative", "Length", "Range", "Valid", "Validated",
    "AssertTrue", "AssertFalse", "Past", "Future", "Digits", "URL",
}


@dataclass(frozen=True)
class Finding:
    """一处未使用方法及其删除行区间（1-based，含 end_line）"""

    path: Path
    line: int
    label: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class MethodBlock:
    """一个具有方法体的语言方法声明"""

    name: str
    line: int
    start_line: int
    end_line: int
    annotations: frozenset[str] = frozenset()
    is_abstract: bool = False
    has_decorator: bool = False


def code_and_ref_text(source: str) -> tuple[str, str]:
    """生成等长两份文本：code 清空注释与字面量，refs 仅清空注释并保留字面量"""
    n = len(source)
    code = [" "] * n
    refs = [" "] * n
    i = 0
    while i < n:
        char = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if char == "/" and nxt == "/":
            end = source.find("\n", i)
            end = n if end == -1 else end
            for pos in range(i, end):
                if source[pos] == "\n":
                    code[pos] = refs[pos] = "\n"
            i = end
        elif char == "/" and nxt == "*":
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            for pos in range(i, end):
                if source[pos] == "\n":
                    code[pos] = refs[pos] = "\n"
            i = end
        elif char == "#":
            end = source.find("\n", i)
            end = n if end == -1 else end
            for pos in range(i, end):
                if source[pos] == "\n":
                    code[pos] = refs[pos] = "\n"
            i = end
        elif char in ('"', "'", "`"):
            quote = char * 3 if source[i:i + 3] in ('"""', "'''") else char
            start = i
            i += len(quote)
            while i < n:
                if quote != "`" and source[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if source.startswith(quote, i):
                    i += len(quote)
                    break
                i += 1
            for pos in range(start, i):
                if source[pos] == "\n":
                    code[pos] = refs[pos] = "\n"
                else:
                    refs[pos] = source[pos]
        else:
            code[i] = refs[i] = char
            i += 1
    return "".join(code), "".join(refs)


def is_generated(path: Path) -> bool:
    """判断是否为生成代码，生成代码不参与方法清理"""
    if path.suffix == ".py" and "Pb2" in path.name:
        return True
    if path.name.endswith(".d.ts"):
        return True
    try:
        with path.open("r", encoding="utf-8") as handle:
            lines = [handle.readline() for _ in range(6)]
    except (OSError, UnicodeDecodeError):
        return False
    head = "".join(lines[:3])
    if any(marker in head for marker in GENERATED_MARKERS):
        return True
    # gqlgen 将 resolver 生成标记写在 package 声明和说明注释之后
    return path.suffix == ".go" and any(
        line.startswith("// Code generated by github.com/99designs/gqlgen ")
        for line in lines[3:]
    )


def iter_target_files(paths: list[str]) -> list[Path]:
    """展开命令行路径，递归收集四语言源码文件并跳过生成代码"""
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(raw)
        candidates = [path] if path.is_file() else [
            item for item in sorted(path.rglob("*")) if item.is_file()
        ]
        for item in candidates:
            if item.suffix not in LANG_CONFIG:
                continue
            if any(part in SKIP_DIRS for part in item.parts):
                continue
            if is_generated(item):
                continue
            files.append(item)
    return sorted(set(files))


def iter_ref_files(root: Path, suffixes: set[str]) -> list[Path]:
    """收集服务下全部源码与配置文件作为引用范围"""
    files: list[Path] = []
    for item in sorted(root.rglob("*")):
        if not item.is_file() or item.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        files.append(item)
    return files


def collect_token_counts(root: Path, suffixes: set[str]) -> Counter:
    """统计服务内去掉注释后的标识符出现次数"""
    counts: Counter = Counter()
    for path in iter_ref_files(root, suffixes):
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        _, refs = code_and_ref_text(source)
        counts.update(TOKEN_RE.findall(refs))
    return counts


def line_starts(source: str) -> list[int]:
    """返回每行起始字符索引"""
    starts = [0]
    for index, char in enumerate(source):
        if char == "\n":
            starts.append(index + 1)
    return starts


def line_of(starts: list[int], idx: int) -> int:
    """字符索引转 0-based 行号"""
    low, high = 0, len(starts) - 1
    while low < high:
        mid = (low + high + 1) // 2
        if starts[mid] <= idx:
            low = mid
        else:
            high = mid - 1
    return low


def find_matching_brace(code: str, open_idx: int) -> int:
    """从 { 开始做花括号配对，返回匹配的 } 索引，失败返回 -1"""
    depth = 0
    for pos in range(open_idx, len(code)):
        if code[pos] == "{":
            depth += 1
        elif code[pos] == "}":
            depth -= 1
            if depth == 0:
                return pos
    return -1


def header_start_line(code_lines: list[str], lines: list[str], decl_line: int,
                      header_prefixes: tuple[str, ...]) -> int:
    """向上找到最近的代码边界行，返回当前方法前置注释/装饰器首行"""
    boundary = -1
    for idx in range(decl_line - 1, -1, -1):
        stripped = code_lines[idx].strip()
        if stripped and not stripped.startswith(header_prefixes):
            boundary = idx
            break
    return next(
        (idx for idx in range(boundary + 1, decl_line) if lines[idx].strip()),
        decl_line,
    )


def parse_java(source: str) -> list[MethodBlock]:
    """解析 Java 方法块及其前置注释与注解区间"""
    code, _ = code_and_ref_text(source)
    lines = source.splitlines(keepends=True)
    code_lines = code.splitlines()
    starts = line_starts(source)
    blocks: list[MethodBlock] = []
    for match in JAVA_METHOD_DECL.finditer(code):
        decl_line = line_of(starts, match.start())
        if match.group("brace") != "{":
            continue
        open_idx = code.find("{", match.start("name"))
        if open_idx == -1:
            continue
        close_idx = find_matching_brace(code, open_idx)
        if close_idx == -1:
            continue
        start_line = header_start_line(code_lines, lines, decl_line, ("@", "//", "/*", "*"))
        annotation_line = "".join(lines[idx] for idx in range(start_line, decl_line + 1))
        blocks.append(
            MethodBlock(
                name=match.group("name"),
                line=decl_line + 1,
                start_line=start_line,
                end_line=line_of(starts, close_idx),
                annotations=frozenset(ANNOTATION_RE.findall(annotation_line)),
                is_abstract=bool(re.search(r"\babstract\b", match.group(0))),
            )
        )
    return blocks


def parse_go(source: str) -> list[MethodBlock]:
    """解析 Go 函数与方法及其前置文档注释"""
    code, _ = code_and_ref_text(source)
    lines = source.splitlines(keepends=True)
    code_lines = code.splitlines()
    starts = line_starts(source)
    blocks: list[MethodBlock] = []
    for match in GO_FUNC_DECL.finditer(code):
        decl_line = line_of(starts, match.start())
        open_idx = code.find("{", match.end())
        if open_idx == -1:
            continue
        close_idx = find_matching_brace(code, open_idx)
        if close_idx == -1:
            continue
        start_line = header_start_line(code_lines, lines, decl_line, ("//", "/*", "*"))
        header = "".join(lines[idx] for idx in range(start_line, decl_line))
        blocks.append(
            MethodBlock(
                name=match.group("name"),
                line=decl_line + 1,
                start_line=start_line,
                end_line=line_of(starts, close_idx),
                annotations=frozenset(ANNOTATION_RE.findall(header)),
            )
        )
    return blocks


def parse_ts(source: str) -> list[MethodBlock]:
    """解析 TypeScript 类方法与顶层函数及其前置注释与装饰器"""
    code, _ = code_and_ref_text(source)
    lines = source.splitlines(keepends=True)
    code_lines = code.splitlines()
    starts = line_starts(source)
    blocks: list[MethodBlock] = []
    for matcher in (TS_METHOD_DECL, TS_FUNC_DECL):
        for match in matcher.finditer(code):
            decl_line = line_of(starts, match.start())
            name = match.group("name")
            if name in TS_CONTROL_KEYWORDS:
                continue
            open_idx = code.find("{", match.end())
            if open_idx == -1:
                continue
            close_idx = find_matching_brace(code, open_idx)
            if close_idx == -1:
                continue
            start_line = header_start_line(code_lines, lines, decl_line, ("@", "//", "/*", "*"))
            header = "".join(lines[idx] for idx in range(start_line, decl_line))
            blocks.append(
                MethodBlock(
                    name=name,
                    line=decl_line + 1,
                    start_line=start_line,
                    end_line=line_of(starts, close_idx),
                    annotations=frozenset(ANNOTATION_RE.findall(header)),
                    has_decorator=any(lines[idx].lstrip().startswith("@")
                                      for idx in range(start_line, decl_line)),
                )
            )
    return blocks


def parse_python(source: str) -> list[MethodBlock]:
    """基于 AST 解析 Python 函数与方法及其前置注释与装饰器"""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    lines = source.splitlines(keepends=True)
    blocks: list[MethodBlock] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start_line = min([node.lineno - 1] + [d.lineno - 1 for d in node.decorator_list])
        end_line = (node.end_lineno or node.lineno) - 1
        # 向上收集紧邻的 # 注释行
        idx = start_line - 1
        while idx >= 0 and lines[idx].lstrip().startswith("#"):
            start_line = idx
            idx -= 1
        annotations = frozenset(
            ANNOTATION_RE.findall("".join(lines[d.lineno - 1] for d in node.decorator_list))
        )
        blocks.append(
            MethodBlock(
                name=node.name,
                line=node.lineno,
                start_line=start_line,
                end_line=end_line,
                annotations=annotations,
                is_abstract=any(isinstance(d, ast.Name) and d.id == "abstractmethod"
                                for d in node.decorator_list),
                has_decorator=bool(node.decorator_list),
            )
        )
    return blocks


PARSERS = {
    ".java": parse_java,
    ".go": parse_go,
    ".ts": parse_ts,
    ".py": parse_python,
}


def is_excluded(block: MethodBlock, suffix: str, path: Path) -> bool:
    """判断是否属于框架/运行时回调或无法静态判定的方法"""
    if block.name in ALWAYS_KEEP_NAMES or block.is_abstract:
        return True
    if suffix == ".java":
        return (
            "Override" in block.annotations
            or not block.annotations.isdisjoint(FRAMEWORK_ANNOTATIONS)
            or not block.annotations.isdisjoint(REFLECTION_ANNOTATIONS)
        )
    if suffix == ".go":
        return (
            block.name in GO_INTERFACE_METHODS
            or (
                path.name.endswith("_test.go")
                and bool(re.match(r"^(Test|Benchmark|Example|Fuzz)[A-Z0-9_]", block.name))
            )
        )
    if suffix == ".ts":
        return block.name in TS_LIFECYCLE_NAMES or block.has_decorator
    if suffix == ".py":
        return (
            block.has_decorator
            or block.name in PY_INTERFACE_METHODS
            or block.name.startswith("__")
            or block.name.startswith("test_")
        )
    return False


def analyze_group(files: list[Path], suffix: str) -> list[Finding]:
    """按语言分组分析未被引用的方法"""
    config = LANG_CONFIG[suffix]
    tokens = collect_token_counts(config["root"], config["ref_suffixes"])
    parsed: list[tuple[Path, list[MethodBlock]]] = []
    decl_counts: Counter = Counter()
    for path in files:
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        blocks = PARSERS[suffix](source)
        parsed.append((path, blocks))
        decl_counts.update(block.name for block in blocks)

    findings: list[Finding] = []
    for path, blocks in parsed:
        for block in blocks:
            if is_excluded(block, suffix, path):
                continue
            if tokens[block.name] <= decl_counts[block.name]:
                findings.append(
                    Finding(
                        path=path,
                        line=block.line,
                        label=f"{path.stem}.{block.name}",
                        start_line=block.start_line + 1,
                        end_line=block.end_line + 1,
                    )
                )
    return findings


def analyze(files: list[Path]) -> list[Finding]:
    """找出所有未被任何代码、测试或配置引用的方法"""
    grouped: dict[str, list[Path]] = defaultdict(list)
    for path in files:
        grouped[path.suffix].append(path)
    findings: list[Finding] = []
    for suffix, group in grouped.items():
        findings.extend(analyze_group(group, suffix))
    return sorted(findings, key=lambda item: (str(item.path), item.line))


def apply_findings(findings: list[Finding]) -> None:
    """按文件从后往前删除未使用方法，避免行号偏移"""
    by_file: dict[Path, list[Finding]] = {}
    for item in findings:
        by_file.setdefault(item.path, []).append(item)
    for path, items in by_file.items():
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for item in sorted(items, key=lambda entry: entry.start_line, reverse=True):
            start = item.start_line - 1
            end = item.end_line
            if end < len(lines) and lines[end].strip() == "":
                end += 1
            del lines[start:end]
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser(description="四服务未使用方法检查与清理")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="只检查不修改文件")
    group.add_argument("--fix", action="store_true", help="删除未被引用的方法")
    parser.add_argument("paths", nargs="+", help="待检查或清理的文件与目录")
    args = parser.parse_args()

    try:
        files = iter_target_files(args.paths)
    except FileNotFoundError as error:
        print(f"[ERROR] 路径不存在: {error}")
        return 1
    if not files:
        print("[INFO] 未找到待检查的源码文件")
        return 0

    findings = analyze(files)
    if args.check:
        for item in findings:
            print(
                f"[ERROR] {item.path}:{item.line} {item.label} 未被引用，"
                "可执行 ./mix format 移除"
            )
        if findings:
            print(
                f"[ERROR] 发现 {len(findings)} 个未被引用的方法，"
                "可执行 ./mix format 自动清理"
            )
            return 1
        print("[INFO] 未使用方法检查通过")
        return 0

    if not findings:
        print("[INFO] 未发现未被引用的方法")
        return 0
    for item in findings:
        print(f"[INFO] 移除未使用方法 {item.path}:{item.line} {item.label}")
    apply_findings(findings)
    print(f"[INFO] 已清理 {len(findings)} 个未使用方法，涉及 {len({f.path for f in findings})} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
