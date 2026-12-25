#!/usr/bin/env python3
"""检查 proto 的 go_package 与 GoZero 生成产物目录严格符合 internal/rpc/<provider>/<domain>pb 结构"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTO_ROOT = ROOT / "proto"
GO_RPC_ROOT = ROOT / "gozero" / "app" / "internal" / "rpc"
PROVIDERS = {"spring", "gozero", "nestjs", "fastapi"}


def expected_go_package(rel_proto: Path) -> str:
    """按 proto/<provider>/<domain>/<domain>.proto 推导规范 go_package 路径"""
    provider, domain, _ = rel_proto.parts
    return f"app/internal/rpc/{provider}/{domain}pb;{domain}pb"


def parse_go_package(text: str) -> str | None:
    """读取 proto 文件中 option go_package 的字面量"""
    match = re.search(r'^\s*option\s+go_package\s*=\s*"([^"]+)"\s*;', text, re.M)
    return match.group(1) if match else None


def check_layout() -> list[str]:
    """返回所有 go_package 与 Go 生成产物目录不合规范的问题列表"""
    issues: list[str] = []
    expected_files: set[Path] = set()
    proto_files = sorted(PROTO_ROOT.glob("*/*/*.proto"))
    for proto in proto_files:
        rel = proto.relative_to(PROTO_ROOT)
        if len(rel.parts) != 3 or rel.parts[0] not in PROVIDERS or rel.parts[1] != rel.stem:
            issues.append(
                f"{rel.as_posix()} 目录/文件名不符合 proto/<provider>/<domain>/<domain>.proto"
            )
            continue
        expected = expected_go_package(rel)
        actual = parse_go_package(proto.read_text(encoding="utf-8"))
        if actual != expected:
            issues.append(
                f"{rel.as_posix()}:5 go_package 应为 \"{expected}\"，实际为 \"{actual}\""
            )
        pkg_dir = ROOT / "gozero" / expected.split(";")[0]
        domain = rel.stem
        expected_files.add((pkg_dir / f"{domain}.pb.go").resolve())
        expected_files.add((pkg_dir / f"{domain}_grpc.pb.go").resolve())
    for pb in sorted(GO_RPC_ROOT.rglob("*.pb.go")):
        if pb.resolve() not in expected_files:
            issues.append(
                f"{pb.relative_to(ROOT).as_posix()} 不在对应 proto/<provider>/<domain>pb 规范目录内或为孤立产物"
            )
    return issues


def main() -> int:
    """命令行入口，只支持只读检查"""
    issues = check_layout()
    if issues:
        print(f"[ERROR] Go proto 目录结构检查发现 {len(issues)} 处问题")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    count = len(list(PROTO_ROOT.glob("*/*/*.proto")))
    print(f"[INFO] Go proto 目录结构检查通过：{count} 个 proto 的 go_package 与生成产物均位于对应服务目录下")
    return 0


if __name__ == "__main__":
    sys.exit(main())
