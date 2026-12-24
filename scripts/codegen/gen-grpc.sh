#!/usr/bin/env bash
# 批量生成内部 gRPC 强类型契约产物：先从 OpenAPI 生成 proto，再产出 Go pb、Python 驼峰 pb/pyi/grpc 桩、
# Spring 合并描述符集（含 WKT 依赖）与 NestJS 单文件描述符 TS 模块（不复制 .proto 文件到业务源码目录）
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

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
mkdir -p "$TMP_DIR/go" "$TMP_DIR/py"

# 1. Go 生成产物：按 go_package 写入 gozero/app 对应包目录
GO_RPC_ROOT="$WORKDIR/gozero/app/internal/rpc"
if [ -z "$TARGET_PROVIDER" ]; then
  find "$GO_RPC_ROOT" -type f -name '*.pb.go' -delete 2>/dev/null || true
elif [ "$TARGET_PROVIDER" = "fastapi" ]; then
  find "$GO_RPC_ROOT/fastapi" -type f -name '*.pb.go' -delete 2>/dev/null || true
  rm -f "$GO_RPC_ROOT/searchpb/"*.pb.go 2>/dev/null || true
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

"$PY_BIN" - "$(native_path "$WORKDIR")" "$(native_path "$TMP_DIR/py")" "$TARGET_PROVIDER" "${REL_PROTO_FILES[@]}" <<'PY'
import pathlib
import re
import sys

workdir = pathlib.Path(sys.argv[1])
tmp_py = pathlib.Path(sys.argv[2])
target_provider = sys.argv[3]
rel_files = sys.argv[4:]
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

# 3. 合并描述符集（含 struct.proto 等 WKT 依赖，protoc 输出拓扑排序）供 Spring DynamicMessage 与 NestJS 加载
ALL_REL_PROTO_FILES=()
while IFS= read -r p; do ALL_REL_PROTO_FILES+=("$p"); done < <(cd "$PROTO_ROOT" && find . -mindepth 3 -maxdepth 3 -name '*.proto' | sed 's|^\./||' | sort)
(cd "$PROTO_ROOT" && "$PROTOC_BIN" --proto_path="$(native_path "$PROTO_ROOT")" --proto_path="$GT_INCLUDE_NATIVE" \
  --include_imports \
  "--descriptor_set_out=$(native_path "$TMP_DIR/internal.protoset")" \
  "${ALL_REL_PROTO_FILES[@]}")
mkdir -p "$WORKDIR/spring/src/main/resources/grpc"
cp "$TMP_DIR/internal.protoset" "$WORKDIR/spring/src/main/resources/grpc/internal.protoset"

# 4. 清理旧的 NestJS .proto 镜像，改为生成单个内嵌描述符的 TS 模块（避免在源码目录重复放一份 .proto）
LEGACY_NEST_PROTO_DIR="$WORKDIR/nestjs/src/grpc"
if [ -d "$LEGACY_NEST_PROTO_DIR" ]; then
  if [ "$(find "$LEGACY_NEST_PROTO_DIR" -type f ! -name '*.proto' | wc -l)" -ne 0 ]; then
    echo "检测到 $LEGACY_NEST_PROTO_DIR 下存在非镜像 proto 文件，拒绝自动清理，请人工检查" >&2
    exit 1
  fi
  find "$LEGACY_NEST_PROTO_DIR" -type f -name '*.proto' -delete
  find "$LEGACY_NEST_PROTO_DIR" -depth -type d -empty -delete
fi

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

"$PY_BIN" - "$(native_path "$TMP_DIR/internal.protoset")" "$(native_path "$TMP_DIR/root.json")" "$(native_path "$WORKDIR/nestjs/src/module/common/grpc/grpcDescriptors.ts")" <<'PY'
import json
import pathlib
import sys
from google.protobuf import descriptor_pb2

protoset_path = pathlib.Path(sys.argv[1])
root_json_path = pathlib.Path(sys.argv[2])
out_ts = pathlib.Path(sys.argv[3])
fds = descriptor_pb2.FileDescriptorSet()
fds.ParseFromString(protoset_path.read_bytes())

all_msgs: dict[str, object] = {}
def collect_msgs(pkg: str, msgs):
    for m in msgs:
        full = f"{pkg}.{m.name}" if pkg else m.name
        all_msgs[full] = m
        collect_msgs(full, m.nested_type)

for f in fds.file:
    collect_msgs(f.package, f.message_type)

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

field_types: dict[str, dict[str, list[str]]] = {}
for full, m in sorted(all_msgs.items()):
    if full.startswith("google.protobuf.") or full.startswith("fastapi.search."):
        continue
    field_types[full] = {f.name: field_kind(f) for f in sorted(m.field, key=lambda x: x.name)}

import base64
import re

root_json_text = root_json_path.read_text(encoding="utf-8").strip()
b64_text = base64.b64encode(root_json_text.encode("utf-8")).decode("ascii")

lines = [
    "// Code generated by scripts/codegen/gen-grpc.sh. DO NOT EDIT.",
    "",
    "/** 根 proto/ 解析后的 protobufjs Root JSON 的 base64 文本（保留 map keyType，模板字面量不受 Prettier 重排影响） */",
    f"export const GRPC_PROTO_ROOT_JSON_BASE64 = `{b64_text}`;",
    "",
    "/** 字段编解码描述元组：[类型种类, 参数或嵌套消息全名, 原 HTTP json_name] */",
    "export type GrpcFieldSpec = readonly [string, string, string];",
    "",
    "/** 非搜索强类型消息全名到字段描述表的索引类型 */",
    "export type GrpcFieldTypeTable = Record<string, Record<string, GrpcFieldSpec>>;",
    "",
    "export const GRPC_FIELD_TYPES: GrpcFieldTypeTable = {",
]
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
lines += ["};", ""]
text = "\n".join(lines)

out_ts.parent.mkdir(parents=True, exist_ok=True)
out_ts.write_text(text, encoding="utf-8", newline="\n")
print(f"NestJS 描述符 TS 模块已生成，消息类型索引数：{len(field_types)}")
PY

# 用仓库锁定的 Prettier 定向格式化这一个生成的 TS 文件，保证生成物天然满足 Prettier 检查且字节级幂等
if [ -f "$WORKDIR/nestjs/node_modules/.bin/prettier" ]; then
  (cd "$WORKDIR/nestjs" && ./node_modules/.bin/prettier --write "src/module/common/grpc/grpcDescriptors.ts" >/dev/null)
fi

# 5. 若本机安装 buf 则自动执行契约 lint
if command -v buf >/dev/null 2>&1; then
  (cd "$WORKDIR" && buf lint)
fi

echo "gRPC 代码生成完成：处理 ${#REL_PROTO_FILES[@]} 个 proto 文件"
