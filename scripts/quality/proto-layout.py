#!/usr/bin/env python3
"""检查 proto 契约与四服务生成产物的目录结构：共享 go_package 规则 + 各服务专属布局"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "codegen"))
import grpc_usage

PROTO_ROOT = ROOT / "proto"
GO_RPC_ROOT = ROOT / "gozero" / "app" / "internal" / "rpc"
PY_RPC_ROOT = ROOT / "fastapi" / "app" / "internal" / "rpc"
SPRING_GRPC_DIR = ROOT / "spring" / "src" / "main" / "resources" / "grpc"
NESTJS_DESCRIPTORS = ROOT / "nestjs" / "src" / "module" / "common" / "grpc" / "grpcDescriptors.ts"
NESTJS_DESCRIPTOR_MODULES_DIR = ROOT / "nestjs" / "src" / "module" / "common" / "grpc" / "grpcDescriptorModules"
PROVIDERS = {"spring", "gozero", "nestjs", "fastapi"}


def expected_go_package(rel_proto: Path) -> str:
    """按 proto/<provider>/<domain>/<domain>.proto 推导规范 go_package 路径"""
    provider, domain, _ = rel_proto.parts
    return f"app/internal/rpc/{provider}/{domain}pb;{domain}pb"


def parse_go_package(text: str) -> str | None:
    """读取 proto 文件中 option go_package 的字面量"""
    match = re.search(r'^\s*option\s+go_package\s*=\s*"([^"]+)"\s*;', text, re.M)
    return match.group(1) if match else None


def check_shared_proto_and_go_layout() -> tuple[list[str], list[Path]]:
    """返回共享契约（go_package / Go 生成目录）问题与规范 proto 相对路径列表"""
    issues: list[str] = []
    expected_go_files: set[Path] = set()
    rel_protos: list[Path] = []
    required_go_domains = set(grpc_usage.required_domains("gozero", ROOT))
    for proto in sorted(PROTO_ROOT.glob("*/*/*.proto")):
        rel = proto.relative_to(PROTO_ROOT)
        if len(rel.parts) != 3 or rel.parts[0] not in PROVIDERS or rel.parts[1] != rel.stem:
            issues.append(
                f"{rel.as_posix()} 目录/文件名不符合 proto/<provider>/<domain>/<domain>.proto"
            )
            continue
        rel_protos.append(rel)
        expected = expected_go_package(rel)
        actual = parse_go_package(proto.read_text(encoding="utf-8"))
        if actual != expected:
            issues.append(
                f"{rel.as_posix()}:5 go_package 应为 \"{expected}\"，实际为 \"{actual}\""
            )
        domain_key = f"{rel.parts[0]}/{rel.parts[1]}"
        if domain_key not in required_go_domains:
            continue
        pkg_dir = ROOT / "gozero" / expected.split(";")[0]
        domain = rel.stem
        expected_go_files.add((pkg_dir / f"{domain}.pb.go").resolve())
        expected_go_files.add((pkg_dir / f"{domain}_grpc.pb.go").resolve())
    for pb in sorted(GO_RPC_ROOT.rglob("*.pb.go")):
        if pb.resolve() not in expected_go_files:
            issues.append(
                f"{pb.relative_to(ROOT).as_posix()} 不在对应 proto/<provider>/<domain>pb 规范目录内或不在 GoZero 使用范围"
            )
    return issues, rel_protos


def check_fastapi_layout(rel_protos: list[Path]) -> list[str]:
    """校验 FastAPI 生成 *Pb2* 文件均位于对应 provider 子目录且命名一致"""
    issues: list[str] = []
    expected: set[Path] = set()
    required_fastapi_domains = set(grpc_usage.required_domains("fastapi", ROOT))
    for rel in rel_protos:
        provider, domain, _ = rel.parts
        if f"{provider}/{domain}" not in required_fastapi_domains:
            continue
        base = PY_RPC_ROOT if provider == "fastapi" else PY_RPC_ROOT / provider
        for suffix in ("Pb2.py", "Pb2.pyi", "Pb2Grpc.py"):
            expected.add((base / f"{domain}{suffix}").resolve())
    for pb in sorted(PY_RPC_ROOT.rglob("*Pb2*.py*")):
        if "__pycache__" in pb.parts:
            continue
        if pb.is_file() and pb.resolve() not in expected:
            issues.append(
                f"{pb.relative_to(ROOT).as_posix()} 不在对应 provider 目录内或不在 FastAPI 使用范围"
            )
    return issues


def check_spring_layout() -> list[str]:
    """校验 Spring 按 provider 拆分的描述符集与源码目录无复制的 .proto 文件"""
    issues: list[str] = []
    required_providers = sorted(
        {domain.split("/", 1)[0] for domain in grpc_usage.required_domains("spring", ROOT)}
    )
    expected = {f"{provider}.protoset" for provider in required_providers}
    for filename in sorted(expected):
        if not (SPRING_GRPC_DIR / filename).is_file():
            issues.append(
                f"{(SPRING_GRPC_DIR / filename).relative_to(ROOT).as_posix()} 缺失，需运行 gen-grpc.sh 生成"
            )
    for protoset in sorted(SPRING_GRPC_DIR.glob("*.protoset")):
        if protoset.name not in expected:
            issues.append(
                f"{protoset.relative_to(ROOT).as_posix()} 不在当前使用范围或为旧产物，请运行 gen-grpc.sh 清理"
            )
    for proto in sorted((SPRING_GRPC_DIR.parent.parent).rglob("*.proto")):
        issues.append(f"{proto.relative_to(ROOT).as_posix()} 不允许在业务源码目录复制 .proto，唯一契约源为根目录 proto/")
    return issues


def check_nestjs_layout() -> list[str]:
    """校验 NestJS 按 provider 拆分的描述符模块与源码目录无复制的 .proto 文件"""
    issues: list[str] = []
    if not NESTJS_DESCRIPTORS.is_file():
        issues.append(f"{NESTJS_DESCRIPTORS.relative_to(ROOT).as_posix()} 缺失，需运行 gen-grpc.sh 生成")
    required_providers = sorted(
        {domain.split("/", 1)[0] for domain in grpc_usage.required_domains("nestjs", ROOT)}
    )
    expected_modules = {f"{provider}.ts" for provider in required_providers}
    for filename in sorted(expected_modules):
        if not (NESTJS_DESCRIPTOR_MODULES_DIR / filename).is_file():
            issues.append(
                f"{(NESTJS_DESCRIPTOR_MODULES_DIR / filename).relative_to(ROOT).as_posix()} 缺失，需运行 gen-grpc.sh 生成"
            )
    for module_file in sorted(NESTJS_DESCRIPTOR_MODULES_DIR.glob("*.ts")):
        if module_file.name not in expected_modules:
            issues.append(
                f"{module_file.relative_to(ROOT).as_posix()} 不在当前使用范围或为旧产物，请运行 gen-grpc.sh 清理"
            )
    src_root = ROOT / "nestjs" / "src"
    for proto in sorted(src_root.rglob("*.proto")):
        issues.append(f"{proto.relative_to(ROOT).as_posix()} 不允许在业务源码目录复制 .proto，唯一契约源为根目录 proto/")
    return issues


def main() -> int:
    """命令行入口，只支持只读检查"""
    parser = argparse.ArgumentParser(description="检查 proto 契约与四服务生成产物目录结构")
    parser.add_argument("--check", required=True, choices=sorted(PROVIDERS), help="当前执行 lint 的服务")
    args = parser.parse_args()

    issues, rel_protos = check_shared_proto_and_go_layout()
    service_checks = {
        "spring": check_spring_layout,
        "gozero": lambda: [],
        "nestjs": check_nestjs_layout,
        "fastapi": lambda: check_fastapi_layout(rel_protos),
    }
    issues.extend(service_checks[args.check]())
    if issues:
        print(f"[ERROR] Proto 目录结构检查（{args.check}）发现 {len(issues)} 处问题")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    print(f"[INFO] Proto 目录结构检查通过（{args.check}）：{len(rel_protos)} 个 proto 的 go_package 与生成产物均符合规范")
    return 0


if __name__ == "__main__":
    sys.exit(main())
