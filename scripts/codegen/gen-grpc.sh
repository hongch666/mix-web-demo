#!/usr/bin/env bash
# 批量生成内部 gRPC 强类型契约产物：先从 OpenAPI 生成 proto，再按各服务源码实际使用状态自动裁剪输出：
#   Go pb、Python 驼峰 pb/pyi/grpc 桩、Spring 按 provider 拆分的 grpc/<provider>.protoset、NestJS 按 provider 拆分的描述符模块
#   Swagger gRPC 调试描述符仍保持全量 18 个 proto（调试面板需要展示全部内部接口）
# Python 生成模块统一转换为驼峰文件名与包内相对导入，并裁掉未使用的 grpc.experimental 包装类
# 用法：在仓库根目录执行 bash scripts/codegen/gen-grpc.sh [--service <provider>]
set -euo pipefail

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROTO_ROOT="$WORKDIR/proto"
PROTOC_VERSION="4.33.2"
GO_PLUGIN_VERSION="v1.36.11"
GO_GRPC_PLUGIN_VERSION="v1.5.1"
CACHE_ROOT="${XDG_CACHE_HOME:-$HOME/.cache}/mix-grpc-tools"

TARGET_PROVIDER=""
while [ $# -gt 0 ]; do
  case "$1" in
    --service)
      TARGET_PROVIDER="${2:-}"
      shift 2
      ;;
    -h|--help)
      echo "用法：bash scripts/codegen/gen-grpc.sh [--service <provider>]"
      exit 0
      ;;
    *)
      echo "未知参数：$1" >&2
      exit 1
      ;;
  esac
done

native_path() {
  if command -v cygpath >/dev/null 2>&1; then
    cygpath -m "$1"
  else
    printf '%s' "$1"
  fi
}

resolve_protoc() {
  if [ -n "${PROTOC:-}" ] && [ -x "${PROTOC}" ]; then
    printf '%s' "${PROTOC}"
    return 0
  fi
  if command -v protoc >/dev/null 2>&1; then
    command -v protoc
    return 0
  fi
  local uname_s uname_m maven_os maven_arch cache_dir protoc_bin url
  uname_s="$(uname -s)"
  uname_m="$(uname -m)"
  case "$uname_s" in
    MINGW*|MSYS*|CYGWIN*) maven_os="windows" ;;
    Darwin*) maven_os="osx" ;;
    Linux*) maven_os="linux" ;;
    *) echo "不支持的操作系统：$uname_s" >&2; exit 1 ;;
  esac
  case "$uname_m" in
    x86_64|amd64) maven_arch="x86_64" ;;
    arm64|aarch64) maven_arch="aarch_64" ;;
    *) echo "不支持的 CPU 架构：$uname_m" >&2; exit 1 ;;
  esac
  cache_dir="$CACHE_ROOT/protoc-$PROTOC_VERSION-$maven_os-$maven_arch"
  protoc_bin="$cache_dir/protoc.exe"
  if [ ! -x "$protoc_bin" ]; then
    mkdir -p "$cache_dir"
    url="https://repo.maven.apache.org/maven2/com/google/protobuf/protoc/$PROTOC_VERSION/protoc-$PROTOC_VERSION-$maven_os-$maven_arch.exe"
    echo "本机未找到 protoc，从 Maven Central 下载到缓存目录：$url" >&2
    curl -fsSL --retry 3 "$url" -o "$protoc_bin"
    chmod +x "$protoc_bin"
  fi
  printf '%s' "$protoc_bin"
}

resolve_go_plugin() {
  local name="$1" module="$2" version="$3"
  local cache_bin
  if command -v "$name" >/dev/null 2>&1; then
    command -v "$name"
    return 0
  fi
  if [ -x "$(go env GOPATH)/bin/$name" ] || [ -x "$(go env GOPATH)/bin/$name.exe" ]; then
    printf '%s' "$(go env GOPATH)/bin/$name"
    return 0
  fi
  cache_bin="$CACHE_ROOT/bin/$name"
  if [ ! -x "$cache_bin" ] && [ ! -x "$cache_bin.exe" ]; then
    mkdir -p "$CACHE_ROOT/bin"
    GOBIN="$CACHE_ROOT/bin" GOTOOLCHAIN=local go install "$module@$version"
  fi
  if [ -x "$cache_bin.exe" ]; then
    printf '%s' "$cache_bin.exe"
  else
    printf '%s' "$cache_bin"
  fi
}

resolve_python() {
  if [ -x "$WORKDIR/fastapi/.venv/Scripts/python.exe" ]; then
    printf '%s' "$WORKDIR/fastapi/.venv/Scripts/python.exe"
  elif [ -x "$WORKDIR/fastapi/.venv/bin/python" ]; then
    printf '%s' "$WORKDIR/fastapi/.venv/bin/python"
  else
    command -v python3 || command -v python
  fi
}

PROTOC_BIN="$(resolve_protoc)"
PY_BIN="$(resolve_python)"

# 0. 先根据路由表与四服务 OpenAPI schema 生成强类型 proto 源文件（唯一契约源）
"$PY_BIN" "$WORKDIR/scripts/codegen/gen-proto.py"

# 定位 grpc_tools 内置的 google/protobuf/*.proto WKT include 目录（引入 struct.proto 时必需）
GT_INCLUDE="$("$PY_BIN" -c "import grpc_tools, pathlib; print(pathlib.Path(grpc_tools.__file__).parent / '_proto')")"
GT_INCLUDE_NATIVE="$(native_path "$GT_INCLUDE")"

if [ -n "$TARGET_PROVIDER" ]; then
  PROTO_FILES=("$PROTO_ROOT/$TARGET_PROVIDER"/*/*.proto)
else
  PROTO_FILES=("$PROTO_ROOT"/*/*/*.proto)
fi

REL_PROTO_FILES=()
for p in "${PROTO_FILES[@]}"; do
  [ -f "$p" ] || continue
  REL_PROTO_FILES+=("${p#"$PROTO_ROOT"/}")
done
if [ "${#REL_PROTO_FILES[@]}" -eq 0 ]; then
  echo "未找到匹配的 proto 文件" >&2
  exit 1
fi

# 按各服务源码实际使用状态自动推导需要生成的 proto 域（自身 provider 全量 + 下游实际引用），不维护手工依赖表
mapfile -t GOZERO_REQUIRED < <("$PY_BIN" "$WORKDIR/scripts/codegen/grpc_usage.py" --service gozero | tr -d '\r')
mapfile -t FASTAPI_REQUIRED < <("$PY_BIN" "$WORKDIR/scripts/codegen/grpc_usage.py" --service fastapi | tr -d '\r')
mapfile -t SPRING_REQUIRED < <("$PY_BIN" "$WORKDIR/scripts/codegen/grpc_usage.py" --service spring | tr -d '\r')
mapfile -t NESTJS_REQUIRED < <("$PY_BIN" "$WORKDIR/scripts/codegen/grpc_usage.py" --service nestjs | tr -d '\r')

contains_domain() {
  local needle="$1"
  shift
  local item
  for item in "$@"; do
    if [ "$item" = "$needle" ]; then
      return 0
    fi
  done
  return 1
}

domain_of_rel_proto() {
  local rel="$1"
  local provider="${rel%%/*}"
  local rest="${rel#*/}"
  local domain="${rest%%/*}"
  printf '%s/%s' "$provider" "$domain"
}

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
mkdir -p "$TMP_DIR/go" "$TMP_DIR/py"

# 1. Go 生成产物：按 go_package 写入 gozero/app 对应包目录
GO_RPC_ROOT="$WORKDIR/gozero/app/internal/rpc"
if [ -z "$TARGET_PROVIDER" ]; then
  find "$GO_RPC_ROOT" -type f -name '*.pb.go' -delete 2>/dev/null || true
else
  find "$GO_RPC_ROOT/$TARGET_PROVIDER" -type f -name '*.pb.go' -delete 2>/dev/null || true
fi

PROTOC_GO_PLUGIN="$(resolve_go_plugin protoc-gen-go google.golang.org/protobuf/cmd/protoc-gen-go "$GO_PLUGIN_VERSION")"
PROTOC_GO_GRPC_PLUGIN="$(resolve_go_plugin protoc-gen-go-grpc google.golang.org/grpc/cmd/protoc-gen-go-grpc "$GO_GRPC_PLUGIN_VERSION")"
# 关闭 MSYS 对逗号分隔与盘符路径参数的自动转换，保证原生 protoc.exe 收到原样参数
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'
(cd "$PROTO_ROOT" && "$PROTOC_BIN" --proto_path="$(native_path "$PROTO_ROOT")" --proto_path="$GT_INCLUDE_NATIVE" \
  --plugin="protoc-gen-go=$(native_path "$PROTOC_GO_PLUGIN")" \
  --plugin="protoc-gen-go-grpc=$(native_path "$PROTOC_GO_GRPC_PLUGIN")" \
  "--go_out=paths=source_relative:$(native_path "$TMP_DIR/go")" \
  "--go-grpc_out=paths=source_relative:$(native_path "$TMP_DIR/go")" \
  "${REL_PROTO_FILES[@]}")

for rel in "${REL_PROTO_FILES[@]}"; do
  if ! contains_domain "$(domain_of_rel_proto "$rel")" "${GOZERO_REQUIRED[@]}"; then
    continue
  fi
  pkg_path="$(grep -E 'option[[:space:]]+go_package' "$PROTO_ROOT/$rel" | sed -E 's/.*"([^;]+);.*/\1/')"
  dest="$WORKDIR/gozero/$pkg_path"
  mkdir -p "$dest"
  base="$(basename "$rel" .proto)"
  domain_rel="$(dirname "$rel")"
  cp "$TMP_DIR/go/$domain_rel/${base}.pb.go" "$dest/${base}.pb.go"
  cp "$TMP_DIR/go/$domain_rel/${base}_grpc.pb.go" "$dest/${base}_grpc.pb.go"
done

# 2. Python 消息与类型存根用 protoc 33.2 生成（匹配 protobuf 6.33.x），gRPC 桩用 grpc_tools 生成
(cd "$PROTO_ROOT" && "$PROTOC_BIN" --proto_path="$(native_path "$PROTO_ROOT")" --proto_path="$GT_INCLUDE_NATIVE" \
  "--python_out=$(native_path "$TMP_DIR/py")" \
  "--pyi_out=$(native_path "$TMP_DIR/py")" \
  "${REL_PROTO_FILES[@]}")

(cd "$PROTO_ROOT" && "$PY_BIN" -m grpc_tools.protoc \
  "--proto_path=$(native_path "$PROTO_ROOT")" \
  "--grpc_python_out=$(native_path "$TMP_DIR/py")" \
  "${REL_PROTO_FILES[@]}")

GRPC_FASTAPI_REQUIRED="$(printf '%s\n' "${FASTAPI_REQUIRED[@]}")" \
"$PY_BIN" - "$(native_path "$WORKDIR")" "$(native_path "$TMP_DIR/py")" "$TARGET_PROVIDER" "${REL_PROTO_FILES[@]}" <<'PY'
import os
import pathlib
import re
import sys

workdir = pathlib.Path(sys.argv[1])
tmp_py = pathlib.Path(sys.argv[2])
target_provider = sys.argv[3]
rel_files = sys.argv[4:]
required = {line.strip() for line in os.environ.get("GRPC_FASTAPI_REQUIRED", "").splitlines() if line.strip()}
rpc_root = workdir / "fastapi" / "app" / "internal" / "rpc"
rpc_root.mkdir(parents=True, exist_ok=True)

for old in rpc_root.rglob("*"):
    if not old.is_file():
        continue
    name = old.name
    if not (name.endswith("Pb2.py") or name.endswith("Pb2.pyi") or name.endswith("Pb2Grpc.py")):
        continue
    rel_parent = old.parent.relative_to(rpc_root)
    provider_dir = rel_parent.parts[0] if rel_parent.parts else "fastapi"
    if not target_provider or target_provider == provider_dir:
        old.unlink()

for provider_dir in ("gozero", "nestjs", "spring"):
    if target_provider and target_provider != provider_dir:
        continue
    init_file = rpc_root / provider_dir / "__init__.py"
    if init_file.is_file():
        init_file.unlink()

all_stems = sorted(p.stem for p in (workdir / "proto").glob("*/*/*.proto"))
stem_to_pb = {
    s: f"{re.sub(r'_([a-z0-9])', lambda m: m.group(1).upper(), s)}Pb2"
    for s in all_stems
}

providers_touched = set()
for rel in rel_files:
    parts = pathlib.PurePosixPath(rel.replace("\\", "/")).parts
    provider = parts[0]
    stem = pathlib.Path(parts[2]).stem
    if f"{provider}/{stem}" not in required:
        continue
    camel = re.sub(r"_([a-z0-9])", lambda m: m.group(1).upper(), stem)
    pb_stem = f"{camel}Pb2"
    grpc_stem = f"{camel}Pb2Grpc"
    out_dir = rpc_root if provider == "fastapi" else rpc_root / provider
    out_dir.mkdir(parents=True, exist_ok=True)
    providers_touched.add((provider, out_dir))
    rel_stem_dir = pathlib.Path(rel).with_suffix("").parent

    pb_text = (tmp_py / rel_stem_dir / f"{stem}_pb2.py").read_text(encoding="utf-8")
    pb_text = pb_text.replace(f"{stem}_pb2", pb_stem)
    pb_text = re.sub(
        r"BuildTopDescriptorsAndMessages\((DESCRIPTOR),\s*'[^']*'",
        f"BuildTopDescriptorsAndMessages(\\1, '{pb_stem}'",
        pb_text,
    )
    (out_dir / f"{pb_stem}.py").write_text(pb_text.replace("\r\n", "\n").rstrip() + "\n", encoding="utf-8", newline="\n")
    pyi_text = (tmp_py / rel_stem_dir / f"{stem}_pb2.pyi").read_text(encoding="utf-8")
    pyi_text = pyi_text.replace(f"{stem}_pb2", pb_stem)
    (out_dir / f"{pb_stem}.pyi").write_text(pyi_text.replace("\r\n", "\n").rstrip() + "\n", encoding="utf-8", newline="\n")

    grpc_text = (tmp_py / rel_stem_dir / f"{stem}_pb2_grpc.py").read_text(encoding="utf-8")
    for raw_stem, mapped_pb in stem_to_pb.items():
        grpc_text = grpc_text.replace(f"{raw_stem}_pb2", mapped_pb)
    alias_map = {}
    for mapped_pb in stem_to_pb.values():
        pattern = rf"^(?:from [\w.]+\s+import|import)\s+{re.escape(mapped_pb)}\s+as\s+(\w+)$"

        def _replace_import(match: re.Match[str], target: str = mapped_pb) -> str:
            alias_map[match.group(1)] = target
            return f"from . import {target} as {target}"

        grpc_text = re.sub(pattern, _replace_import, grpc_text, flags=re.MULTILINE)
    for old_alias, new_name in alias_map.items():
        grpc_text = re.sub(rf"\b{re.escape(old_alias)}\b", new_name, grpc_text)
    grpc_text = re.sub(r"\n[ \t]*# This class is part of an EXPERIMENTAL API\..*$", "\n", grpc_text, flags=re.DOTALL)
    (out_dir / f"{grpc_stem}.py").write_text(grpc_text.replace("\r\n", "\n").rstrip() + "\n", encoding="utf-8", newline="\n")

for provider, out_dir in sorted(providers_touched):
    if provider == "fastapi":
        continue
    lines = ["# Code generated by gen-grpc.sh. DO NOT EDIT."]
    for init_file in sorted(out_dir.glob("*Pb2.py")):
        mod = init_file.stem
        lines.append(f"from . import {mod} as {mod}")
        grpc_mod = f"{mod}Grpc"
        if (out_dir / f"{grpc_mod}.py").exists():
            lines.append(f"from . import {grpc_mod} as {grpc_mod}")
    (out_dir / "__init__.py").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
PY

# 3. 全量临时描述符集（含 WKT 依赖，仅写临时目录）：用于 NestJS 字段表与 Swagger 全量 gRPC 描述符
ALL_REL_PROTO_FILES=()
while IFS= read -r p; do ALL_REL_PROTO_FILES+=("$p"); done < <(cd "$PROTO_ROOT" && find . -mindepth 3 -maxdepth 3 -name '*.proto' | sed 's|^\./||' | sort)
(cd "$PROTO_ROOT" && "$PROTOC_BIN" --proto_path="$(native_path "$PROTO_ROOT")" --proto_path="$GT_INCLUDE_NATIVE" \
  --include_imports \
  "--descriptor_set_out=$(native_path "$TMP_DIR/internal.protoset")" \
  "${ALL_REL_PROTO_FILES[@]}")

# 4. 清理旧的 NestJS .proto 镜像（不再在业务源码目录复制 .proto 文件）
LEGACY_NEST_PROTO_DIR="$WORKDIR/nestjs/src/grpc"
if [ -d "$LEGACY_NEST_PROTO_DIR" ]; then
  if [ "$(find "$LEGACY_NEST_PROTO_DIR" -type f ! -name '*.proto' | wc -l)" -ne 0 ]; then
    echo "检测到 $LEGACY_NEST_PROTO_DIR 下存在非镜像 proto 文件，拒绝自动清理，请人工检查" >&2
    exit 1
  fi
  find "$LEGACY_NEST_PROTO_DIR" -type f -name '*.proto' -delete
  find "$LEGACY_NEST_PROTO_DIR" -depth -type d -empty -delete
fi

# 5. Swagger UI gRPC 调试面板描述符：保持全量 18 个 proto（面板需要展示全部内部接口）
# 用 Node 的 protobufjs .proto 解析器生成 Root JSON（protobufjs 的 Root.fromDescriptor 二进制导入不支持 map，不能直接用）
node - "$(native_path "$WORKDIR")" "$(native_path "$TMP_DIR/root.json")" <<'JS'
const fs = require("fs");
const path = require("path");
const { createRequire } = require("module");
const workdir = process.argv[2];
const outFile = process.argv[3];
const requireFromNest = createRequire(path.join(workdir, "nestjs/package.json"));
const utilLoader = requireFromNest("@grpc/proto-loader/build/src/util");
const protoRoot = path.join(workdir, "proto");
const files = [];
function walk(dir) {
  for (const entry of fs.readdirSync(dir)) {
    const full = path.join(dir, entry);
    if (fs.statSync(full).isDirectory()) walk(full);
    else if (entry.endsWith(".proto")) files.push(full);
  }
}
walk(protoRoot);
const root = utilLoader.loadProtosWithOptionsSync(files.sort(), {
  includeDirs: [protoRoot],
  keepCase: true,
  longs: Number,
  enums: String,
  defaults: true,
  oneofs: true,
});
fs.writeFileSync(outFile, JSON.stringify(root.toJSON()), "utf8");
console.log("NestJS proto Root JSON 已生成，字节数：", fs.statSync(outFile).size);
JS
cp "$TMP_DIR/root.json" "$WORKDIR/gateway/swagger-ui/grpc-descriptors.json"

# 6. Spring 描述符集：按 Spring 实际使用的 provider/域拆分为 grpc/<provider>.protoset
SPRING_GRPC_DIR="$WORKDIR/spring/src/main/resources/grpc"
mkdir -p "$SPRING_GRPC_DIR"
if [ -z "$TARGET_PROVIDER" ]; then
  rm -f "$SPRING_GRPC_DIR"/*.protoset
else
  rm -f "$SPRING_GRPC_DIR/$TARGET_PROVIDER.protoset"
fi
"$PY_BIN" - "$TMP_DIR/spring-plan.json" "${SPRING_REQUIRED[@]}" <<'PY'
import json
import pathlib
import sys
out = pathlib.Path(sys.argv[1])
plan = {}
for key in sys.argv[2:]:
    provider, domain = key.split("/", 1)
    plan.setdefault(provider, []).append(domain)
out.write_text(json.dumps({p: sorted(ds) for p, ds in sorted(plan.items())}, ensure_ascii=False), encoding="utf-8")
PY
while IFS=$'\t' read -r provider domains_csv; do
  [ -n "$provider" ] || continue
  if [ -n "$TARGET_PROVIDER" ] && [ "$provider" != "$TARGET_PROVIDER" ]; then
    continue
  fi
  IFS=',' read -ra domains <<< "$domains_csv"
  files=()
  for domain in "${domains[@]}"; do
    files+=("$provider/$domain/$domain.proto")
  done
  (cd "$PROTO_ROOT" && "$PROTOC_BIN" --proto_path="$(native_path "$PROTO_ROOT")" --proto_path="$GT_INCLUDE_NATIVE" \
    --include_imports \
    "--descriptor_set_out=$(native_path "$SPRING_GRPC_DIR/$provider.protoset")" \
    "${files[@]}")
done < <("$PY_BIN" - "$TMP_DIR/spring-plan.json" <<'PY' | tr -d '\r'
import json
import pathlib
import sys
plan = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
for provider, domains in plan.items():
    print(f"{provider}\t{','.join(domains)}")
PY
)

# 7. NestJS 描述符模块：按 provider 拆分生成，仅包含 NestJS 实际使用的 proto 域
NEST_DESC_DIR="$WORKDIR/nestjs/src/module/common/grpc/grpcDescriptorModules"
mkdir -p "$TMP_DIR/nestjs-roots"
"$PY_BIN" - "$TMP_DIR/nestjs-plan.json" "${NESTJS_REQUIRED[@]}" <<'PY'
import json
import pathlib
import sys
out = pathlib.Path(sys.argv[1])
plan = {}
for key in sys.argv[2:]:
    provider, domain = key.split("/", 1)
    plan.setdefault(provider, []).append(domain)
out.write_text(json.dumps({p: sorted(ds) for p, ds in sorted(plan.items())}, ensure_ascii=False), encoding="utf-8")
PY
node - "$(native_path "$WORKDIR")" "$(native_path "$TMP_DIR/nestjs-plan.json")" "$(native_path "$TMP_DIR/nestjs-roots")" <<'JS'
const fs = require("fs");
const path = require("path");
const { createRequire } = require("module");
const workdir = process.argv[2];
const planFile = process.argv[3];
const outDir = process.argv[4];
const requireFromNest = createRequire(path.join(workdir, "nestjs/package.json"));
const utilLoader = requireFromNest("@grpc/proto-loader/build/src/util");
const protoRoot = path.join(workdir, "proto");
const plan = JSON.parse(fs.readFileSync(planFile, "utf8"));
for (const provider of Object.keys(plan).sort()) {
  const files = plan[provider]
    .map((domain) => path.join(protoRoot, provider, domain, `${domain}.proto`))
    .filter((file) => fs.existsSync(file));
  if (files.length === 0) continue;
  const root = utilLoader.loadProtosWithOptionsSync(files.sort(), {
    includeDirs: [protoRoot],
    keepCase: true,
    longs: Number,
    enums: String,
    defaults: true,
    oneofs: true,
  });
  fs.writeFileSync(path.join(outDir, `${provider}.json`), JSON.stringify(root.toJSON()), "utf8");
}
JS
"$PY_BIN" - "$(native_path "$TMP_DIR/internal.protoset")" "$(native_path "$TMP_DIR/nestjs-plan.json")" "$(native_path "$TMP_DIR/nestjs-roots")" "$(native_path "$NEST_DESC_DIR")" "$(native_path "$WORKDIR/nestjs/src/module/common/grpc/grpcDescriptors.ts")" "$TARGET_PROVIDER" <<'PY'
import base64
import json
import pathlib
import re
import sys
from google.protobuf import descriptor_pb2

protoset_path = pathlib.Path(sys.argv[1])
plan = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
roots_dir = pathlib.Path(sys.argv[3])
modules_dir = pathlib.Path(sys.argv[4])
aggregator_path = pathlib.Path(sys.argv[5])
target_provider = sys.argv[6]

fds = descriptor_pb2.FileDescriptorSet()
fds.ParseFromString(protoset_path.read_bytes())

all_msgs: dict[str, object] = {}
msg_owner: dict[str, str] = {}
def collect_msgs(pkg: str, msgs, owner: str):
    for m in msgs:
        full = f"{pkg}.{m.name}" if pkg else m.name
        all_msgs[full] = m
        msg_owner[full] = owner
        collect_msgs(full, m.nested_type, owner)

for f in fds.file:
    parts = f.name.split("/")
    owner = f"{parts[0]}/{parts[1]}" if len(parts) >= 3 else ""
    collect_msgs(f.package, f.message_type, owner)

PRIM = {
    descriptor_pb2.FieldDescriptorProto.TYPE_STRING: "string",
    descriptor_pb2.FieldDescriptorProto.TYPE_INT64: "int",
    descriptor_pb2.FieldDescriptorProto.TYPE_INT32: "int",
    descriptor_pb2.FieldDescriptorProto.TYPE_UINT64: "int",
    descriptor_pb2.FieldDescriptorProto.TYPE_UINT32: "int",
    descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE: "double",
    descriptor_pb2.FieldDescriptorProto.TYPE_FLOAT: "double",
    descriptor_pb2.FieldDescriptorProto.TYPE_BOOL: "bool",
}

def field_kind(f) -> list[str]:
    tmap = descriptor_pb2.FieldDescriptorProto
    if f.label == tmap.LABEL_REPEATED and f.type == tmap.TYPE_MESSAGE and f.type_name.lstrip(".") in all_msgs and all_msgs[f.type_name.lstrip(".")].options.map_entry:
        val_f = all_msgs[f.type_name.lstrip(".")].field[1]
        if val_f.type == tmap.TYPE_MESSAGE and val_f.type_name.lstrip(".") == "google.protobuf.Value":
            return ["mpv", "", f.json_name]
        return ["mps", PRIM.get(val_f.type, "string"), f.json_name]
    if f.type == tmap.TYPE_MESSAGE:
        target = f.type_name.lstrip(".")
        if target == "google.protobuf.Value":
            return ["rv" if f.label == tmap.LABEL_REPEATED else "v", "", f.json_name]
        if target == "google.protobuf.ListValue":
            return ["rlv" if f.label == tmap.LABEL_REPEATED else "lv", "", f.json_name]
        return ["rm" if f.label == tmap.LABEL_REPEATED else "m", target, f.json_name]
    prim = PRIM.get(f.type, "string")
    return ["rs" if f.label == tmap.LABEL_REPEATED else "s", prim, f.json_name]

def field_lines(field_types: dict[str, dict[str, list[str]]]) -> list[str]:
    lines: list[str] = []
    for full in sorted(field_types.keys()):
        if not field_types[full]:
            lines.append(f"  {json.dumps(full, ensure_ascii=False)}: {{}},")
            continue
        lines.append(f"  {json.dumps(full, ensure_ascii=False)}: {{")
        for fname in sorted(field_types[full].keys()):
            kind, arg, jn = field_types[full][fname]
            key_str = fname if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", fname) else json.dumps(fname, ensure_ascii=False)
            val_tuple = json.dumps([kind, arg, jn], ensure_ascii=False)
            lines.append(f"    {key_str}: {val_tuple},")
        lines.append("  },")
    return lines

modules_dir.mkdir(parents=True, exist_ok=True)
if not target_provider:
    for old in modules_dir.glob("*.ts"):
        old.unlink()
elif (modules_dir / f"{target_provider}.ts").exists():
    (modules_dir / f"{target_provider}.ts").unlink()

module_providers = sorted(plan.keys())
for provider in module_providers:
    if target_provider and provider != target_provider:
        continue
    wanted = set(plan[provider])
    field_types: dict[str, dict[str, list[str]]] = {}
    for full, m in sorted(all_msgs.items()):
        if full.startswith("google.protobuf.") or full.startswith("fastapi.search."):
            continue
        owner = msg_owner.get(full, "")
        owner_provider, _, owner_domain = owner.partition("/")
        if owner_provider != provider or owner_domain not in wanted:
            continue
        field_types[full] = {f.name: field_kind(f) for f in sorted(m.field, key=lambda x: x.name)}
    root_json_text = (roots_dir / f"{provider}.json").read_text(encoding="utf-8").strip()
    b64_text = base64.b64encode(root_json_text.encode("utf-8")).decode("ascii")
    lines = [
        "// Code generated by scripts/codegen/gen-grpc.sh. DO NOT EDIT.",
        "",
        f"export const GRPC_PROTO_ROOT_JSON_BASE64 = `{b64_text}`;",
        "",
        "export const GRPC_FIELD_TYPES: Record<string, Record<string, readonly [string, string, string]>> = {",
    ]
    lines += field_lines(field_types)
    lines += ["};", ""]
    (modules_dir / f"{provider}.ts").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"NestJS 描述符模块已生成：provider={provider} domains={len(wanted)} 消息类型={len(field_types)}")

agg = [
    "// Code generated by scripts/codegen/gen-grpc.sh. DO NOT EDIT.",
    "",
]
for provider in module_providers:
    const_prefix = provider.upper()
    agg += [
        "import {",
        f"  GRPC_PROTO_ROOT_JSON_BASE64 as {const_prefix}_PROTO_ROOT_JSON_BASE64,",
        f"  GRPC_FIELD_TYPES as {const_prefix}_FIELD_TYPES,",
        f'}} from "./grpcDescriptorModules/{provider}";',
    ]
agg += [
    "",
    "/** 字段编解码描述元组：[类型种类, 参数或嵌套消息全名, 原 HTTP json_name] */",
    "export type GrpcFieldSpec = readonly [string, string, string];",
    "",
    "/** 消息全名到字段描述表的索引类型 */",
    "export type GrpcFieldTypeTable = Record<string, Record<string, GrpcFieldSpec>>;",
    "",
    "/** 按各服务实际使用状态裁剪后按 provider 拆分的描述符模块 */",
    "export const GRPC_DESCRIPTOR_MODULES: ReadonlyArray<{",
    "  provider: string;",
    "  protoRootJsonBase64: string;",
    "  fieldTypes: GrpcFieldTypeTable;",
    "}> = [",
]
for provider in module_providers:
    const_prefix = provider.upper()
    agg += [
        "  {",
        f'    provider: "{provider}",',
        f"    protoRootJsonBase64: {const_prefix}_PROTO_ROOT_JSON_BASE64,",
        f"    fieldTypes: {const_prefix}_FIELD_TYPES,",
        "  },",
    ]
agg += ["];", "", "export const GRPC_FIELD_TYPES: GrpcFieldTypeTable = {"]
for provider in module_providers:
    agg.append(f"  ...{provider.upper()}_FIELD_TYPES,")
agg += ["};", ""]
aggregator_path.write_text("\n".join(agg), encoding="utf-8", newline="\n")
PY

# 用仓库锁定的 Prettier 定向格式化生成的 TS 文件，保证生成物天然满足 Prettier 检查且字节级幂等
if [ -f "$WORKDIR/nestjs/node_modules/.bin/prettier" ]; then
  (cd "$WORKDIR/nestjs" && ./node_modules/.bin/prettier --write "src/module/common/grpc/grpcDescriptors.ts" "src/module/common/grpc/grpcDescriptorModules/*.ts" >/dev/null)
fi

# 5. 若本机安装 buf 则自动执行契约 lint
if command -v buf >/dev/null 2>&1; then
  (cd "$WORKDIR" && buf lint)
fi

echo "gRPC 代码生成完成：处理 ${#REL_PROTO_FILES[@]} 个 proto 文件"