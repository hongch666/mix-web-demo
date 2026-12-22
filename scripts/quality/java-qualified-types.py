#!/usr/bin/env python3
"""检查 Spring Java 源码是否在导入声明之外使用全限定类型名"""

import argparse
import re
from pathlib import Path

# 保留行号，同时跳过 Java 注释、普通字面量与文本块
NON_CODE = re.compile(
    r'//[^\n]*|/\*[\s\S]*?\*/|"""(?:\\[\s\S]|(?!""")[\s\S])*"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
)
DECLARATION = re.compile(r"\b(?:import|package)\s+[^;]+;")
# 单段包名只识别项目使用的包，避免把对象的常量访问当作类型引用
QUALIFIED_TYPE = re.compile(
    r"(?<![\w$.])(?:(?!(?:this|super)\s*\.)(?:[a-z][\w$]*\s*\.\s*){2,}"
    r"|(?:lombok|reactor)\s*\.\s*)[A-Z][\w$]*(?![\w$])"
)


def mask(match):
    return re.sub(r"[^\n]", " ", match.group())


def violations(source):
    code = DECLARATION.sub(mask, NON_CODE.sub(mask, source))
    return QUALIFIED_TYPE.finditer(code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    for path in args.paths:
        if not path.exists():
            parser.error(f"路径不存在：{path}")
        files = sorted(path.rglob("*.java")) if path.is_dir() else [path]
        for file in files:
            source = file.read_text(encoding="utf-8-sig")
            for match in violations(source):
                line = source.count("\n", 0, match.start()) + 1
                name = re.sub(r"\s+", "", match.group())
                print(f"{file}:{line}: 请使用 import 导入类型 {name}")
                failed = True
    if not failed:
        print("[INFO] Spring Java 类型导入检查通过")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
