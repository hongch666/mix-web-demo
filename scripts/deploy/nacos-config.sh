#!/bin/bash

# 四个业务服务的运行配置统一存放在 Nacos，最小目录本身不含任何真实配置
# 启动前由本脚本从 Nacos 导出临时 env 文件，compose 启动流程结束后立即删除
# 数据模型：命名空间取 NACOS_CONFIG_NAMESPACE（public 必须留空，不要填 public），分组取 NACOS_CONFIG_GROUP
# dataId 与最小目录的 env 文件名一致，形如 spring.env.docker
#
# 用法：
#   nacos-config.sh export [服务...]      从 Nacos 导出到根目录的 <服务>.env.docker
#   nacos-config.sh ensure [服务...]      文件缺失时才导出，已存在则跳过
#   nacos-config.sh clean  [服务...]      删除导出的临时文件
#   nacos-config.sh import <服务> <文件>  把本地文件发布到 Nacos（首次接入与配置变更用）
#   nacos-config.sh status                查看 Nacos 中各服务配置是否存在

set -uo pipefail

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SERVICES="spring gozero nestjs fastapi"

show_help() {
    sed -n '3,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

# 优先读取部署注入的变量，缺失时依次读取本地配置和默认值
setting() {
    local key="$1" default="${2:-}" val=""
    val="${!key:-}"
    if [ -n "$val" ]; then
        printf '%s' "$val"
        return
    fi
    if [ -f "$WORKDIR/.env" ]; then
        val="$(grep -E "^${key}=" "$WORKDIR/.env" | tail -n 1 | cut -d= -f2-)" || true
    fi
    if [ -z "$val" ] && [ -f "$WORKDIR/.env.example" ]; then
        val="$(grep -E "^${key}=" "$WORKDIR/.env.example" | tail -n 1 | cut -d= -f2-)" || true
    fi
    [ -n "$val" ] || val="$default"
    printf '%s' "$val"
}

nacos_base_url() {
    local url
    url="$(setting NACOS_CONFIG_URL)"
    [ -n "$url" ] || url="$(setting NACOS_URL)"
    if [ -z "$url" ]; then
        local server
        server="$(setting NACOS_SERVER)"
        [ -n "$server" ] || server="127.0.0.1:8848"
        case "$server" in
            http://* | https://*) url="$server" ;;
            *) url="http://$server" ;;
        esac
    fi
    printf '%s' "${url%/}"
}

NACOS_CONFIG_URL="$(nacos_base_url)"
NACOS_CONFIG_GROUP="$(setting NACOS_CONFIG_GROUP DEFAULT_GROUP)"
NACOS_CONFIG_NAMESPACE="$(setting NACOS_CONFIG_NAMESPACE)"
# public 命名空间的真实 ID 是空字符串，填 public 会写到同名的幽灵命名空间
[ "$NACOS_CONFIG_NAMESPACE" = "public" ] && NACOS_CONFIG_NAMESPACE=""
if [ "${1:-}" != "clean" ] && [ -n "${NACOS_CONFIG_USERNAME:-}${NACOS_CONFIG_PASSWORD:-}" ] &&
    { [ -z "${NACOS_CONFIG_USERNAME:-}" ] || [ -z "${NACOS_CONFIG_PASSWORD:-}" ]; }; then
    echo "错误: 环境变量中的 Nacos 用户名和密码必须成对配置" >&2
    exit 1
fi
NACOS_CONFIG_USERNAME="$(setting NACOS_CONFIG_USERNAME)"
NACOS_CONFIG_PASSWORD="$(setting NACOS_CONFIG_PASSWORD)"
NACOS_CONFIG_DATA_ID_PREFIX="$(setting NACOS_CONFIG_DATA_ID_PREFIX)"
NACOS_CONFIG_TIMEOUT="$(setting NACOS_CONFIG_TIMEOUT 10)"
NACOS_TOKEN=""

# 开启鉴权的 Nacos 需要先换 accessToken，未配置账号时直接跳过
nacos_login() {
    [ -n "$NACOS_CONFIG_USERNAME" ] || return 0
    local resp
    resp="$(curl --noproxy '*' -sS --max-time "$NACOS_CONFIG_TIMEOUT" -X POST \
        "$NACOS_CONFIG_URL/nacos/v1/auth/login" \
        --data-urlencode "username=$NACOS_CONFIG_USERNAME" \
        --data-urlencode "password=$NACOS_CONFIG_PASSWORD" 2>/dev/null || true)"
    NACOS_TOKEN="$(printf '%s' "$resp" | sed -n 's/.*"accessToken":"\([^"]*\)".*/\1/p')"
    if [ -z "$NACOS_TOKEN" ]; then
        echo "错误: Nacos 登录失败，请检查 NACOS_CONFIG_USERNAME / NACOS_CONFIG_PASSWORD"
        return 1
    fi
}

# 拼接查询串，命名空间留空时不带 tenant，等价于 public
# 开启鉴权时同时把 accessToken 放进查询串，兼容只接受查询参数的接口形态
nacos_query() {
    local data_id="$1" query=""
    query="dataId=$data_id&group=$NACOS_CONFIG_GROUP"
    [ -n "$NACOS_CONFIG_NAMESPACE" ] && query="$query&tenant=$NACOS_CONFIG_NAMESPACE"
    [ -n "$NACOS_TOKEN" ] && query="$query&accessToken=$NACOS_TOKEN"
    printf '%s' "$query"
}

auth_args() {
    if [ -n "$NACOS_TOKEN" ]; then
        printf '%s\n' "-H" "Authorization: Bearer $NACOS_TOKEN"
    fi
}

data_id_of() {
    printf '%s%s.env.docker' "$NACOS_CONFIG_DATA_ID_PREFIX" "$1"
}

target_of() {
    printf '%s/%s.env.docker' "$WORKDIR" "$1"
}

check_services() {
    local svc
    for svc in "$@"; do
        case " $SERVICES " in
            *" $svc "*) ;;
            *)
                echo "错误: 未知服务 $svc（可选: $SERVICES）"
                return 1
                ;;
        esac
    done
}

# 从 Nacos 拉取单个服务的配置，写入根目录临时文件并收紧权限
fetch_config() {
    local svc="$1" data_id target tmp code
    data_id="$(data_id_of "$svc")"
    target="$(target_of "$svc")"
    tmp="$(mktemp)"

    local auth=()
    mapfile -t auth < <(auth_args)
    code="$(curl --noproxy '*' -sS --max-time "$NACOS_CONFIG_TIMEOUT" -o "$tmp" -w '%{http_code}' \
        "${auth[@]}" "$NACOS_CONFIG_URL/nacos/v1/cs/configs?$(nacos_query "$data_id")" 2>/dev/null || true)"

    if [ "$code" != "200" ] || [ ! -s "$tmp" ]; then
        rm -f "$tmp"
        echo "错误: 从 Nacos 读取 $data_id 失败（namespace=${NACOS_CONFIG_NAMESPACE:-public} group=$NACOS_CONFIG_GROUP HTTP ${code:-无响应}）"
        echo "      首次接入请执行: $0 import $svc <本地 env 文件>"
        return 1
    fi

    install -m 600 "$tmp" "$target"
    rm -f "$tmp"
    echo "已导出 $target（来源 Nacos $data_id）"
}

# 计算配置文件 MD5：Nacos 发布缺少该参数时只写库、不刷新服务端缓存
config_md5() {
    local file="$1"
    if command -v md5sum >/dev/null 2>&1; then
        md5sum "$file" | cut -d' ' -f1
    elif command -v md5 >/dev/null 2>&1; then
        md5 -q "$file"
    else
        openssl dgst -md5 "$file" | sed 's/.*= //'
    fi
}

import_config() {
    local svc="$1" src="$2" data_id resp content_md5
    data_id="$(data_id_of "$svc")"
    if [ ! -f "$src" ]; then
        echo "错误: 文件不存在: $src"
        return 1
    fi
    if [ ! -s "$src" ]; then
        echo "错误: 文件为空，拒绝发布: $src"
        return 1
    fi
    content_md5="$(config_md5 "$src")"

    local auth=() tenant=()
    mapfile -t auth < <(auth_args)
    [ -n "$NACOS_CONFIG_NAMESPACE" ] && tenant=(--data-urlencode "tenant=$NACOS_CONFIG_NAMESPACE")

    resp="$(curl --noproxy '*' -sS --max-time "$NACOS_CONFIG_TIMEOUT" -X POST \
        "${auth[@]}" "$NACOS_CONFIG_URL/nacos/v1/cs/configs" \
        --data-urlencode "dataId=$data_id" \
        --data-urlencode "group=$NACOS_CONFIG_GROUP" \
        "${tenant[@]}" \
        --data-urlencode "accessToken=$NACOS_TOKEN" \
        --data-urlencode "type=properties" \
        --data-urlencode "md5=$content_md5" \
        --data-urlencode "content@$src" 2>&1)"

    if [ "$resp" != "true" ]; then
        echo "错误: 发布 $data_id 到 Nacos 失败: $resp"
        return 1
    fi
    echo "已发布 $data_id（namespace=${NACOS_CONFIG_NAMESPACE:-public} group=$NACOS_CONFIG_GROUP）"
}

cmd_export() {
    local svc rc=0
    for svc in "$@"; do
        fetch_config "$svc" || rc=1
    done
    return $rc
}

cmd_ensure() {
    local svc rc=0
    for svc in "$@"; do
        if [ -s "$(target_of "$svc")" ]; then
            continue
        fi
        fetch_config "$svc" || rc=1
    done
    return $rc
}

cmd_clean() {
    local svc
    for svc in "$@"; do
        rm -f "$(target_of "$svc")" || return 1
    done
    echo "已删除临时配置: $*"
}

cmd_status() {
    local svc data_id code size auth
    for svc in "$@"; do
        data_id="$(data_id_of "$svc")"
        local auth=()
        mapfile -t auth < <(auth_args)
        code="$(curl --noproxy '*' -sS --max-time "$NACOS_CONFIG_TIMEOUT" -o /dev/null -w '%{http_code}' \
            "${auth[@]}" "$NACOS_CONFIG_URL/nacos/v1/cs/configs?$(nacos_query "$data_id")" 2>/dev/null || true)"
        if [ "$code" = "200" ]; then
            size="$(curl --noproxy '*' -sS --max-time "$NACOS_CONFIG_TIMEOUT" "${auth[@]}" \
                "$NACOS_CONFIG_URL/nacos/v1/cs/configs?$(nacos_query "$data_id")" 2>/dev/null | wc -c)"
            printf '  %-10s %-24s 已存在 %s 字节\n' "$svc" "$data_id" "$size"
        else
            printf '  %-10s %-24s 缺失（HTTP %s）\n' "$svc" "$data_id" "${code:-无响应}"
        fi
    done
}

[ $# -ge 1 ] || {
    show_help
    exit 1
}

COMMAND="$1"
shift

case "$COMMAND" in
    export | ensure | clean | status)
        if [ $# -gt 0 ]; then
            check_services "$@" || exit 1
            TARGETS="$*"
        else
            TARGETS="$SERVICES"
        fi
        if [ "$COMMAND" != "clean" ]; then nacos_login || exit 1; fi
        case "$COMMAND" in
            export) cmd_export $TARGETS ;;
            ensure) cmd_ensure $TARGETS ;;
            clean) cmd_clean $TARGETS ;;
            status) cmd_status $TARGETS ;;
        esac
        ;;
    import)
        if [ $# -lt 2 ]; then
            echo "用法: $0 import <服务> <本地 env 文件>"
            exit 1
        fi
        check_services "$1" || exit 1
        nacos_login || exit 1
        import_config "$1" "$2"
        ;;
    help | -h | --help)
        show_help
        ;;
    *)
        echo "未知命令: $COMMAND"
        show_help
        exit 1
        ;;
esac
