#!/usr/bin/env bash
# 生成 gRPC 双语言代码并写入各服务源码目录（提交进仓库，Docker 与 CI 构建无需 protoc）
# Python 生成文件统一转换为驼峰模块名并去除未使用的实验性包装类
# 用法：在仓库根目录执行 bash scripts/codegen/gen-grpc.sh
set -euo pipefail

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROTO_DIR="$WORKDIR/proto/fastapi/search"
PROTO_FILE="search_internal.proto"
GO_OUT="$WORKDIR/gozero/app/internal/rpc/searchpb"
PY_OUT="$WORKDIR/fastapi/app/internal/rpc"
GOPATH_BIN="$(go env GOPATH)/bin"

command -v protoc >/dev/null 2>&1 || { echo "缺少 protoc" >&2; exit 1; }
[ -f "$PROTO_DIR/$PROTO_FILE" ] || { echo "缺少 proto 文件: $PROTO_DIR/$PROTO_FILE" >&2; exit 1; }

TOOL_DIR="$(mktemp -d)"
trap 'rm -rf "$TOOL_DIR"' EXIT

resolve_go_plugin() {
    local name="$1"
    local pkg="$2"
    local version="$3"
    if command -v "$name" >/dev/null 2>&1; then
        command -v "$name"
    elif [ -x "$GOPATH_BIN/$name" ] || [ -x "$GOPATH_BIN/$name.exe" ]; then
        ls "$GOPATH_BIN/$name"* | head -n 1
    else
        echo "临时构建 $name ($pkg@$version) 到临时目录..." >&2
        GOBIN="$TOOL_DIR" GOTOOLCHAIN=local go install "$pkg@$version"
        ls "$TOOL_DIR/$name"*
    fi
}

GO_PLUGIN="$(resolve_go_plugin protoc-gen-go google.golang.org/protobuf/cmd/protoc-gen-go v1.36.11)"
GRPC_PLUGIN="$(resolve_go_plugin protoc-gen-go-grpc google.golang.org/grpc/cmd/protoc-gen-go-grpc v1.5.1)"

PY_BIN=""
if [ -x "$WORKDIR/fastapi/.venv/Scripts/python.exe" ]; then
    PY_BIN="$WORKDIR/fastapi/.venv/Scripts/python.exe"
elif [ -x "$WORKDIR/fastapi/.venv/bin/python" ]; then
    PY_BIN="$WORKDIR/fastapi/.venv/bin/python"
else
    PY_BIN="python3"
fi

mkdir -p "$GO_OUT" "$PY_OUT"
rm -f "$GO_OUT"/*.pb.go "$PY_OUT"/*_pb2.py "$PY_OUT"/*_pb2_grpc.py "$PY_OUT"/*_pb2.pyi "$PY_OUT"/*Pb2*.py "$PY_OUT"/*Pb2*.pyi

TMP_GEN="$TOOL_DIR/out"
mkdir -p "$TMP_GEN/go" "$TMP_GEN/py"

(
    cd "$PROTO_DIR"
    protoc --proto_path=. \
        --plugin=protoc-gen-go="$GO_PLUGIN" \
        --plugin=protoc-gen-go-grpc="$GRPC_PLUGIN" \
        --go_out=paths=source_relative:"$TMP_GEN/go" \
        --go-grpc_out=paths=source_relative:"$TMP_GEN/go" \
        "$PROTO_FILE"

    # 消息描述文件与类型存根用 protoc 生成以匹配 protobuf 6.33.x 运行时版本
    protoc --proto_path=. --python_out="$TMP_GEN/py" --pyi_out="$TMP_GEN/py" "$PROTO_FILE"
)

# 仅 gRPC 桩代码用 grpc_tools 生成（不含 protobuf 消息版本描述符）
"$PY_BIN" -m grpc_tools.protoc --proto_path="$PROTO_DIR" --grpc_python_out="$TMP_GEN/py" "$PROTO_DIR/$PROTO_FILE"

# Go 生成文件保持 protoc 标准 *.pb.go 文件名与标准生成头
cp "$TMP_GEN/go"/*.pb.go "$GO_OUT/"

# Python 生成文件转驼峰模块名、修正包内相对引用，并删除未使用的实验性包装类
"$PY_BIN" - "$TMP_GEN/py" "$PY_OUT" "$PROTO_FILE" <<'EOF'
import pathlib
import re
import sys

src = pathlib.Path(sys.argv[1])
dst = pathlib.Path(sys.argv[2])
stem = pathlib.Path(sys.argv[3]).stem
camel = re.sub(r"_([a-z0-9])", lambda m: m.group(1).upper(), stem)
pb_stem = f"{camel}Pb2"
grpc_stem = f"{camel}Pb2Grpc"
alias = pb_stem

src.joinpath(f"{stem}_pb2.py")
dst.joinpath(f"{pb_stem}.py").write_bytes(src.joinpath(f"{stem}_pb2.py").read_bytes())
dst.joinpath(f"{pb_stem}.pyi").write_bytes(src.joinpath(f"{stem}_pb2.pyi").read_bytes())

grpc_text = src.joinpath(f"{stem}_pb2_grpc.py").read_text(encoding="utf-8")
m = re.search(r"^import (\w+_pb2) as (\w+)$", grpc_text, flags=re.MULTILINE)
if m:
    old_alias = m.group(2)
    grpc_text = re.sub(
        r"^import \w+_pb2 as \w+$",
        f"from . import {pb_stem} as {alias}",
        grpc_text,
        flags=re.MULTILINE,
    )
    grpc_text = re.sub(r"\b" + re.escape(old_alias) + r"\b", alias, grpc_text)
grpc_text = re.sub(
    r"\n[ \t]*# This class is part of an EXPERIMENTAL API\..*$",
    "",
    grpc_text,
    flags=re.DOTALL,
)
dst.joinpath(f"{grpc_stem}.py").write_text(grpc_text.rstrip() + "\n", encoding="utf-8", newline="\n")
EOF

if command -v buf >/dev/null 2>&1; then
    (cd "$WORKDIR" && buf lint)
fi

echo "gRPC 代码生成完成: $GO_OUT, $PY_OUT"
