#!/usr/bin/env python3
"""按各服务源码实际使用状态推导需要的 proto 域，不维护手工依赖表

规则：
  - 服务端自身域固定全量保留（spring/gozero/nestjs/fastapi 各自 provider 下全部 proto）
  - 下游依赖从源码静态扫描得出：
    - GoZero：gozero/app 下 Go 源码（排除内部生成目录）import 的 app/internal/rpc/<provider>/<domain>pb
    - FastAPI：fastapi/app 与 fastapi/tests 下 Python 源码对 app.internal.rpc[.<provider>] 的 import
    - Spring：spring/src 下 Java 源码中的 <provider>.<domain>. 服务/消息全名字面量
    - NestJS：nestjs/src 下 TypeScript 源码中的 <provider>.<domain>. 消息/服务字面量
  - swagger 调试面板需要全量描述符，返回全部 18 个域

用法：
  python scripts/codegen/grpc_usage.py --service gozero|fastapi|spring|nestjs|swagger [--json]
输出：逐行打印 `provider/domain`
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROVIDERS = ("fastapi", "gozero", "nestjs", "spring")

_GO_IMPORT_RE = re.compile(r"app/internal/rpc/([a-z]+)/([a-z0-9_]+)pb\b")
_PY_IMPORT_RE = re.compile(
    r"from\s+app\.internal\.rpc(?:\.([a-z0-9_]+))?\s+import\s+(?:\(([^)]*)\)|([^\n]+))",
    re.DOTALL,
)
_JAVA_PROTO_RE = re.compile(r"\b(fastapi|gozero|nestjs)\.([a-z0-9_]+)\.")
_TS_PROTO_RE = re.compile(r"\b(fastapi|gozero|nestjs|spring)\.([a-z0-9_]+)\.")


def all_domains(root: Path = ROOT) -> list[str]:
    """列出 proto/<provider>/<domain>/<domain>.proto 的全部域键"""
    domains: list[str] = []
    for proto in sorted((root / "proto").glob("*/*/*.proto")):
        rel = proto.relative_to(root / "proto")
        if len(rel.parts) == 3 and rel.parts[0] in PROVIDERS and rel.parts[1] == proto.stem:
            domains.append(f"{rel.parts[0]}/{proto.stem}")
    return domains


def _camel(domain: str) -> str:
    return re.sub(r"_([a-z0-9])", lambda match: match.group(1).upper(), domain)


def _scan_gozero(root: Path, domains: set[str]) -> set[str]:
    found: set[str] = set()
    app_dir = root / "gozero" / "app"
    for path in sorted(app_dir.rglob("*.go")):
        rel = path.relative_to(app_dir).as_posix()
        if rel.startswith("internal/rpc/"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for provider, domain in _GO_IMPORT_RE.findall(text):
            key = f"{provider}/{domain}"
            if key in domains:
                found.add(key)
    return found


def _scan_fastapi(root: Path, domains: set[str]) -> set[str]:
    provider_modules: dict[str, dict[str, str]] = {provider: {} for provider in PROVIDERS}
    for key in domains:
        provider, domain = key.split("/", 1)
        base = f"{_camel(domain)}Pb2"
        provider_modules[provider][base] = domain
        provider_modules[provider][f"{base}Grpc"] = domain

    found: set[str] = set()
    for base_dir in (root / "fastapi" / "app", root / "fastapi" / "tests"):
        if not base_dir.is_dir():
            continue
        for path in sorted(base_dir.rglob("*.py")):
            rel = path.relative_to(root / "fastapi").as_posix()
            if rel.startswith("app/internal/rpc/"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for match in _PY_IMPORT_RE.finditer(text):
                provider = match.group(1) or "fastapi"
                names_text = match.group(2) or match.group(3) or ""
                for part in names_text.split(","):
                    module = part.strip().split()[0] if part.strip() else ""
                    if not module or module.startswith("("):
                        continue
                    domain = provider_modules.get(provider, {}).get(module)
                    if domain:
                        found.add(f"{provider}/{domain}")
    return found


def _scan_spring(root: Path, domains: set[str]) -> set[str]:
    found: set[str] = set()
    for base_dir in (root / "spring" / "src" / "main" / "java", root / "spring" / "src" / "test" / "java"):
        if not base_dir.is_dir():
            continue
        for path in sorted(base_dir.rglob("*.java")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for provider, domain in _JAVA_PROTO_RE.findall(text):
                key = f"{provider}/{domain}"
                if key in domains:
                    found.add(key)
    return found


def _scan_nestjs(root: Path, domains: set[str]) -> set[str]:
    found: set[str] = set()
    src_dir = root / "nestjs" / "src"
    for path in sorted(src_dir.rglob("*.ts")):
        rel = path.relative_to(src_dir).as_posix()
        if rel in ("module/common/grpc/grpcDescriptors.ts",):
            continue
        if rel.startswith("module/common/grpc/grpcDescriptorModules/"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for provider, domain in _TS_PROTO_RE.findall(text):
            key = f"{provider}/{domain}"
            if key in domains:
                found.add(key)
    return found


def required_domains(service: str, root: Path = ROOT) -> list[str]:
    """返回指定服务/用途需要保留的 proto 域键列表（provider/domain）"""
    domains_list = all_domains(root)
    domains = set(domains_list)
    if service == "swagger":
        return domains_list
    if service not in PROVIDERS:
        raise ValueError(f"未知服务: {service}")

    required = {key for key in domains if key.startswith(f"{service}/")}
    if service == "gozero":
        required |= _scan_gozero(root, domains)
    elif service == "fastapi":
        required |= _scan_fastapi(root, domains)
    elif service == "spring":
        required |= _scan_spring(root, domains)
    elif service == "nestjs":
        required |= _scan_nestjs(root, domains)
    return sorted(required)


def main() -> int:
    parser = argparse.ArgumentParser(description="按源码使用状态推导服务需要的 proto 域")
    parser.add_argument("--service", required=True, choices=(*PROVIDERS, "swagger"))
    parser.add_argument("--json", action="store_true", help="以 JSON 数组输出")
    args = parser.parse_args()
    domains = required_domains(args.service)
    if args.json:
        print(json.dumps(domains, ensure_ascii=False))
    else:
        for domain in domains:
            print(domain)
    return 0


if __name__ == "__main__":
    sys.exit(main())
