#!/usr/bin/env python3
"""检查四个服务 YAML 配置的注释规范，只读不修改文件"""

import argparse
import re
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]

SERVICE_LABELS = {
    "spring": "Spring",
    "gozero": "GoZero",
    "nestjs": "NestJS",
    "fastapi": "FastAPI",
}

# 各服务的业务配置文件，bootstrap 这类只做注册发现的文件同样纳入
SERVICE_FILES = {
    "spring": [
        "spring/src/main/resources/application.yaml",
        "spring/src/main/resources/bootstrap.yaml",
    ],
    "gozero": ["gozero/app/etc/application.yaml"],
    "nestjs": ["nestjs/src/config/application.yaml"],
    "fastapi": ["fastapi/application.yaml"],
}

# 这两个服务先对 YAML 文本做占位符替换再解析，注释里的 ${ 会被替换掉
TEXT_EXPAND_SERVICES = {"fastapi", "gozero"}

TOP_LEVEL_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):")
CJK = re.compile(r"[\u4e00-\u9fa5]")
TOKEN_NEIGHBOR = re.compile(r"[\u4e00-\u9fa5][A-Za-z0-9]|[A-Za-z0-9][\u4e00-\u9fa5]")


def rel(path: Path) -> str:
    """输出相对仓库根目录的路径"""

    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


class Checker:
    """按行收集 YAML 注释问题，保持文件与行号可定位"""

    def __init__(self, service: str, path: Path) -> None:
        """记录待检查的服务、文件与问题清单"""

        self.service = service
        self.path = path
        self.issues: list[str] = []
        self.sections = 0

    def add(self, lineno: int, reason: str) -> None:
        """登记一处问题"""

        self.issues.append(f"{rel(self.path)}:{lineno}: {reason}")

    def check_comment_text(self, lineno: int, note: str) -> None:
        """检查注释正文的标点、空格与占位符"""

        if not note:
            return
        if CJK.search(note):
            if "(" in note or ")" in note:
                self.add(lineno, "中文注释使用半角括号，应改为全角括号")
            if note.endswith("。"):
                self.add(lineno, "注释结尾不要写中文句号")
            if TOKEN_NEIGHBOR.search(note):
                self.add(lineno, "中文与英文或数字之间需要空格")
        if self.service in TEXT_EXPAND_SERVICES and "${" in note:
            self.add(lineno, "注释中禁止出现 ${ 占位符，加载时会被替换")

    def check_inline_format(self, lineno: int, line: str, index: int) -> None:
        """检查行内注释的 `值 # 说明` 格式"""

        before = line[index - 1] if index > 0 else ""
        after = line[index + 1] if index + 1 < len(line) else ""
        if before != " ":
            self.add(lineno, "行内注释的 # 前需要一个空格")
        elif index >= 2 and line[index - 2] == " ":
            self.add(lineno, "行内注释的 # 前只保留一个空格")
        if after not in ("", " "):
            self.add(lineno, "行内注释的 # 后需要一个空格")

    def run(self) -> int:
        """逐行执行检查并返回退出码"""

        lines = self.path.read_text(encoding="utf-8").splitlines()
        group_note_active = False
        note_start = 0
        for lineno, line in enumerate(lines, 1):
            stripped = line.lstrip()
            if not stripped:
                group_note_active = False
                note_start = 0
                continue
            if stripped.startswith("#"):
                if not group_note_active:
                    note_start = lineno
                group_note_active = True
                self.check_comment_text(lineno, stripped[1:].strip())
                continue
            if TOP_LEVEL_KEY.match(line):
                self.sections += 1
                if not group_note_active:
                    self.add(lineno, "顶层配置段缺少段标题注释")
                else:
                    previous = note_start - 2
                    if previous >= 0 and lines[previous].strip():
                        self.add(lineno, "顶层配置段之间需要空行分隔")
            index = line.find("#")
            if index == -1:
                continue
            self.check_inline_format(lineno, line, index)
            self.check_comment_text(lineno, line[index + 1 :].strip())
        for issue in self.issues:
            print(f"[ERROR] {issue}")
        return 1 if self.issues else 0


def check_service(service: str) -> int:
    """检查单个服务的全部配置文件"""

    total_sections = 0
    total_issues = 0
    for name in SERVICE_FILES[service]:
        path = ROOT / name
        if not path.exists():
            print(f"[ERROR] 配置文件不存在: {name}")
            total_issues += 1
            continue
        checker = Checker(service, path)
        if checker.run() != 0:
            total_issues += len(checker.issues)
        total_sections += checker.sections
    if total_issues:
        print(
            f"[ERROR] {SERVICE_LABELS[service]} YAML 注释规范检查未通过，共 {total_issues} 处问题"
        )
        return 1
    print(
        f"[INFO] {SERVICE_LABELS[service]} YAML 注释规范检查通过，共 {total_sections} 个配置段"
    )
    return 0


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """解析命令行参数"""

    parser = argparse.ArgumentParser(description="检查服务 YAML 配置的注释规范")
    parser.add_argument(
        "--check",
        required=True,
        choices=["spring", "gozero", "nestjs", "fastapi", "all"],
        help="待检查的服务，all 表示四个服务全部检查",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    """按服务依次检查并合并退出码"""

    args = parse_args(argv)
    services = list(SERVICE_FILES) if args.check == "all" else [args.check]
    status = 0
    for service in services:
        if check_service(service) != 0:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
