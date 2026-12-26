#!/bin/sh

set -eu

case "${APISIX_OTEL_ENABLED:-false}" in
    true)
        otel_sampler="always_on"
        ;;
    false)
        otel_sampler="always_off"
        ;;
    *)
        echo "APISIX_OTEL_ENABLED 仅支持 true 或 false" >&2
        exit 1
        ;;
esac

sed "s/__APISIX_OTEL_SAMPLER__/$otel_sampler/" \
    /usr/local/apisix/conf/apisix.yaml.template \
    > /usr/local/apisix/conf/apisix.yaml

# Nacos 服务地址：开启鉴权后需要 http://用户名:密码@主机:端口 形式，APISIX 会自行换取 accessToken
# 凭据不进配置仓库，由部署机 .env 经 compose 环境变量传入，缺省为匿名地址
nacos_discovery_host="${NACOS_DISCOVERY_HOST:-http://nacos:8848}"
case "$nacos_discovery_host" in
    http://* | https://*) ;;
    *)
        echo "NACOS_DISCOVERY_HOST 必须以 http:// 或 https:// 开头，当前: $nacos_discovery_host" >&2
        exit 1
        ;;
esac
nacos_discovery_host_escaped="$(printf '%s' "$nacos_discovery_host" | sed -e 's/[\\&|]/\\&/g')"

# 网关运行模式：dev=业务服务在宿主机（./mix dev seq），compose=业务服务在容器网络（CICD 部署）
# 写入 Swagger 页面响应的 X-Gateway-Mode 头，页面据此在内部接口调试中只启用对应一条链路
gateway_mode="${GATEWAY_MODE:-compose}"
case "$gateway_mode" in
    dev | compose) ;;
    *)
        echo "GATEWAY_MODE 仅支持 dev 或 compose，当前: $gateway_mode" >&2
        exit 1
        ;;
esac
gateway_mode_escaped="$(printf '%s' "$gateway_mode" | sed -e 's/[\\&|]/\\&/g')"

sed -e "s|__NACOS_DISCOVERY_HOST__|$nacos_discovery_host_escaped|" \
    -e "s|__GATEWAY_MODE__|$gateway_mode_escaped|g" \
    /usr/local/apisix/conf/config.yaml.template \
    > /usr/local/apisix/conf/config.yaml

exec /docker-entrypoint.sh docker-start
