#!/bin/bash

# 脚本说明：
# 将根目录 proto/ 下的 gRPC proto 契约以 Apifox 原生 gRPC 类型导入 Apifox（rpc-modules / rpc-services / rpc-methods）
# 与 apifox-sync.sh（HTTP OpenAPI 通道）完全独立，不会修改或覆盖项目内已有的 HTTP 接口与数据模型
# 实际逻辑在 apifox-grpc-sync.mjs（依赖 Node >= 20 与 nestjs/node_modules 中的 protobufjs）
# 用法：./scripts/docs/apifox-grpc-sync.sh [service...] [--dry-run] [--no-prune] [--project <id>]
#   service 可选值：gozero、spring、nestjs、fastapi，不指定时同步全部 22 个 proto（107 个 RPC）
# 令牌与项目 ID 从根目录 .env 读取（APIFOX_ACCESS_TOKEN、APIFOX_PROJECT_ID），分支默认取主分支

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

if ! command -v node >/dev/null 2>&1; then
    echo "[ERROR] 未找到 node，请先安装 Node.js >= 20" >&2
    exit 1
fi

exec node "$WORKDIR/scripts/docs/apifox-grpc-sync.mjs" "$@"
