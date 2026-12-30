#!/bin/bash

# 生成仅含配置的最小可运行目录，供服务器脱离源码单独启动 compose 栈

set -euo pipefail

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET=""
FORCE=false
SOURCE_COMMIT=""
IMAGE_TAG=""
CHANGED_SERVICES=""
CHANGED_CONFIG=""
ENV_SOURCE_ARG=""

show_help() {
    cat << 'EOF'
用法: ./mix skeleton [目标目录] [--force] [清单参数]

生成仅保留 compose 配置、网关与观测配置、部署脚本的最小目录
运行配置由 Nacos 管理，生成目录里只有占位 env 文件且在 .gitignore 中被排除
不含业务源码、服务目录、yaml 配置、DDL 备份、开发用 .env 与 logs 目录

参数:
  目标目录               默认 ../mix-web-demo-minimal
  --force              目标目录非空时先清空，默认拒绝覆盖
  --source-commit SHA  写入 deploy-manifest.txt 的源码提交，缺省取当前仓库 HEAD
  --image-tag TAG      写入清单的镜像 tag，缺省取源码提交的短 sha
  --changed-services S 本次重建镜像的服务，none 表示纯配置变更，缺省为四个业务服务全量
  --changed-config S   本次变更的配置目录，缺省为空
  --env-source FILE    生成用的变量来源，缺省根目录 .env，缺失时回退 .env.example

生成后启动:
  cd <目标目录>
  ./mix compose up
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --force)
            FORCE=true
            shift
            ;;
        --source-commit)
            SOURCE_COMMIT="${2:-}"
            shift 2
            ;;
        --image-tag)
            IMAGE_TAG="${2:-}"
            shift 2
            ;;
        --changed-services)
            CHANGED_SERVICES="${2:-}"
            shift 2
            ;;
        --changed-config)
            CHANGED_CONFIG="${2:-}"
            shift 2
            ;;
        --env-source)
            ENV_SOURCE_ARG="${2:-}"
            shift 2
            ;;
        -h|--help)
            show_help
            exit 0
            ;;
        *)
            if [ -n "$TARGET" ]; then
                echo "错误: 只能指定一个目标目录"
                exit 1
            fi
            TARGET="$1"
            shift
            ;;
    esac
done

[ -z "$TARGET" ] && TARGET="$WORKDIR/../mix-web-demo-minimal"

if [[ "$TARGET" != /* ]]; then
    TARGET="$(pwd)/$TARGET"
fi
if [ -d "$TARGET" ]; then
    TARGET="$(cd "$TARGET" && pwd)"
else
    TARGET_PARENT="$(dirname "$TARGET")"
    TARGET_NAME="$(basename "$TARGET")"
    if [ -d "$TARGET_PARENT" ]; then
        TARGET="$(cd "$TARGET_PARENT" && pwd)/$TARGET_NAME"
    fi
fi

if [ "$TARGET" = "$WORKDIR" ]; then
    echo "错误: 目标目录不能是源码仓库根目录"
    exit 1
fi
case "$WORKDIR/" in
    "$TARGET"/*)
        echo "错误: 目标目录不能是源码仓库的父目录"
        exit 1
        ;;
esac
if [ -d "$TARGET" ]; then
    for name in spring gozero nestjs fastapi gateway db observability scripts docs skills static logs dist .git .github .codebuddy; do
        if [ "$TARGET" = "$WORKDIR/$name" ]; then
            echo "错误: 目标目录不能占用仓库已有目录: $TARGET"
            exit 1
        fi
    done
fi

if [ -d "$TARGET" ] && [ -n "$(ls -A "$TARGET")" ]; then
    if [ "$FORCE" != true ]; then
        echo "错误: 目标目录非空: $TARGET，确认清空请追加 --force"
        exit 1
    fi
    find "$TARGET" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
fi
mkdir -p "$TARGET"

copy_file() {
    local src="$1" dst="$2"
    [ -f "$src" ] || return 0
    mkdir -p "$(dirname "$dst")"
    cp "$src" "$dst"
}

copy_dir() {
    local src="$1" dst="$2"
    [ -d "$src" ] || return 0
    mkdir -p "$(dirname "$dst")"
    cp -R "$src" "$dst"
}

write_slim_mix() {
    cat > "$TARGET/mix" << 'MIX_EOF'
#!/bin/bash

# 精简启动器：仅保留 compose 相关命令

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DIR="$WORKDIR/scripts"
NACOS_CONFIG_SCRIPT="$SCRIPTS_DIR/deploy/nacos-config.sh"

show_help() {
    cat << 'EOF'
===============================
Mix Web Demo - Compose Launcher
===============================

Usage: ./mix <COMMAND> [ARGS] ...

Commands:
  compose up                  - 导出 Nacos 配置并启动整套服务，启动完成后删除临时配置
  compose down [services...]  - 停止并移除服务，默认保留数据卷
  compose status              - 查看服务状态
  compose logs <service>      - 查看指定服务日志
  config export [services...] - 从 Nacos 导出四个服务的临时 env 文件
  config clean [services...]  - 删除临时 env 文件
  config status               - 查看 Nacos 中各服务配置是否存在
  help                        - 显示帮助

Examples:
  ./mix compose up
  ./mix compose status
  ./mix compose logs spring
  ./mix compose down
  ./mix config status
EOF
}

if [ $# -lt 1 ]; then
    show_help
    exit 0
fi

COMMAND="$1"

# 四个服务的 env 文件平时不存在，compose 的任意子命令都要求它存在，执行前先按需导出
ensure_config() {
    [ -f "$NACOS_CONFIG_SCRIPT" ] || return 0
    bash "$NACOS_CONFIG_SCRIPT" ensure || exit 1
}

case "$COMMAND" in
    compose)
        if [ $# -lt 2 ]; then
            echo "用法: ./mix compose <up|down|status|logs> [service]"
            exit 1
        fi

        if command -v docker-compose >/dev/null 2>&1; then
            COMPOSE_CMD="docker-compose"
        elif command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
            COMPOSE_CMD="docker compose"
        else
            echo "Error: docker-compose 或 Docker Compose CLI 未安装"
            exit 1
        fi

        case "$2" in
            up)
                bash "$SCRIPTS_DIR/docker/docker-compose-up.sh"
                ;;
            down)
                ensure_config
                bash "$SCRIPTS_DIR/docker/docker-compose-down.sh" "${@:3}"
                ;;
            status)
                ensure_config
                $COMPOSE_CMD -f "$WORKDIR/docker-compose.yml" ps
                ;;
            logs)
                if [ $# -le 2 ]; then
                    echo "Error: compose logs requires a service name"
                    exit 1
                fi
                ensure_config
                $COMPOSE_CMD -f "$WORKDIR/docker-compose.yml" logs -f "$3"
                ;;
            help|--help|-h)
                echo "docker-compose help: 使用 up/down/status/logs"
                ;;
            *)
                echo "Unknown compose command: $2"
                exit 1
                ;;
        esac
        ;;
    config)
        if [ ! -f "$NACOS_CONFIG_SCRIPT" ]; then
            echo "Error: 缺少 $NACOS_CONFIG_SCRIPT"
            exit 1
        fi
        if [ $# -lt 2 ]; then
            echo "用法: ./mix config <export|clean|status> [services...]"
            exit 1
        fi
        bash "$NACOS_CONFIG_SCRIPT" "${@:2}"
        ;;
    help|--help|-h)
        show_help
        ;;
    *)
        echo "Unknown command: $COMMAND"
        echo ""
        show_help
        exit 1
        ;;
esac
MIX_EOF
}

copy_file "$WORKDIR/docker-compose.yml" "$TARGET/docker-compose.yml"
write_slim_mix
for d in gateway observability; do
    copy_dir "$WORKDIR/$d" "$TARGET/$d"
done
copy_file "$WORKDIR/scripts/docker/docker-compose-up.sh" "$TARGET/scripts/docker/docker-compose-up.sh"
copy_file "$WORKDIR/scripts/docker/docker-compose-down.sh" "$TARGET/scripts/docker/docker-compose-down.sh"
copy_file "$WORKDIR/scripts/docker/prepull-images.sh" "$TARGET/scripts/docker/prepull-images.sh"
copy_file "$WORKDIR/scripts/gateway/gateway-cleanup.sh" "$TARGET/scripts/gateway/gateway-cleanup.sh"
copy_file "$WORKDIR/scripts/observability/loki-control.sh" "$TARGET/scripts/observability/loki-control.sh"
copy_file "$WORKDIR/scripts/deploy/nacos-config.sh" "$TARGET/scripts/deploy/nacos-config.sh"
# 最小部署目录无需本地开发凭证：生成的 .env.example 只保留普通部署需要的变量
write_slim_env_example() {
    cat > "$TARGET/.env.example" << 'ENV_EXAMPLE_EOF'
# 最小部署目录变量示例
# 部署仅通过 CI/CD 触发：Nacos 配置与密钥由 GitHub 变量/Secret 注入，无需在部署机维护 .env
# 服务运行配置由 Nacos 导出为临时 <service>.env.docker，启动完成后删除

# 部署机/CI 访问 Nacos 配置中心的地址（CI 由 vars.NACOS_CONFIG_URL 覆盖）
NACOS_CONFIG_URL=http://127.0.0.1:8848

# 配置中心与注册中心为同一个 Nacos，CI 由现有 Nacos 账号密码自动推导容器网络服务发现地址，无需配置
# NACOS_DISCOVERY_HOST=http://nacos:8848

# 网关服务发现命名空间，CI 由 vars.NACOS_NAMESPACE 注入，未配置时默认为 public
# NACOS_NAMESPACE=public

# 命名空间留空表示 public；分组默认 DEFAULT_GROUP（CI 由 vars 覆盖）
# NACOS_CONFIG_NAMESPACE=
# NACOS_CONFIG_GROUP=DEFAULT_GROUP
ENV_EXAMPLE_EOF
}
write_slim_env_example

mkdir -p "$TARGET/static/pic" "$TARGET/static/excel" "$TARGET/static/upload" "$TARGET/static/word"

# 运行配置由 Nacos 导出、启动后即删，任何情况下都不入库
# logs 与 static 是容器写入的运行期数据，配置仓库反复替换时保留在宿主机
write_gitignore() {
    cat > "$TARGET/.gitignore" << 'GITIGNORE_EOF'
# 真实运行配置由 Nacos 导出为临时文件，启动完成后删除，禁止入库
.env
*.env.docker
/observability/alertmanager/runtime.json
/observability/alertmanager/.runtime-*

# 运行期数据：容器日志与上传文件，目录被反复替换时仍需保留
logs/
static/

# 编辑器与系统附带产物
.DS_Store
*.swp
GITIGNORE_EOF
}

# 配置仓库的换行符约定：Windows 上生成的分支也必须存成 LF，否则服务器上的 .sh 直接执行失败
write_gitattributes() {
    cat > "$TARGET/.gitattributes" << 'GITATTRIBUTES_EOF'
# 统一文本文件换行符为 LF，避免在 Windows 上生成时把 CRLF 推给 Linux 部署机
* text=auto eol=lf

# 二进制文件不做换行符转换
*.png binary
*.jpg binary
*.jpeg binary
*.gif binary
*.ico binary
*.svg binary
GITATTRIBUTES_EOF
}

# 生成目录里的脚本与配置文件统一去掉 CR，保证不依赖 git 的换行符转换也直接可用
normalize_line_endings() {
    find "$TARGET" -type f \
        \( -name '*.sh' -o -name '*.yml' -o -name '*.yaml' -o -name '*.js' -o -name '*.json' \
        -o -name '*.txt' -o -name '*.md' -o -name 'mix' -o -name '.gitignore' \
        -o -name '.gitattributes' -o -name '.env.example' -o -name 'deploy-manifest.txt' \) \
        -exec sed -i 's/\r$//' {} +
}

# 部署清单：记录这批配置对应的源码提交与镜像 tag，部署机据此决定拉哪个版本的镜像
write_manifest() {
    local commit="${SOURCE_COMMIT}"
    local tag="${IMAGE_TAG}"
    local services="${CHANGED_SERVICES}"
    local config="${CHANGED_CONFIG}"

    if [ -z "$commit" ] && [ -d "$WORKDIR/.git" ]; then
        commit="$(git -C "$WORKDIR" rev-parse HEAD 2>/dev/null || true)"
    fi
    [ -n "$tag" ] || tag="${commit:0:7}"
    [ -n "$tag" ] || tag="latest"
    # 未指定变更服务时按四个业务服务全量处理，避免部署机拿不到可运行的版本
    # 显式传 none 表示纯配置变更、没有任何服务重建镜像
    if [ -z "$CHANGED_SERVICES" ]; then
        services="spring gozero nestjs fastapi"
    elif [ "$CHANGED_SERVICES" = "none" ]; then
        services=""
    fi
    if [ "$config" = "none" ]; then
        config=""
    fi

    cat > "$TARGET/deploy-manifest.txt" << MANIFEST_EOF
# 由 mix skeleton 生成，部署机读取本文件决定拉取的镜像与需要重启的配置组件
source_commit=${commit:-unknown}
image_tag=${tag}
changed_services=${services}
changed_config=${config}
generated_at=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
generator=mix skeleton
MANIFEST_EOF
}

# 生成用的变量来源：显式指定优先，其次根目录 .env，最后回退 .env.example
# CI 没有 .env，用 .env.example 的默认值即可，镜像前缀与占位密码不进版本库
ENV_SOURCE="$WORKDIR/.env"
[ -n "$ENV_SOURCE_ARG" ] && ENV_SOURCE="$ENV_SOURCE_ARG"
[ -f "$ENV_SOURCE" ] || ENV_SOURCE="$WORKDIR/.env.example"
case "$ENV_SOURCE" in
    /*) ;;
    *) ENV_SOURCE="$WORKDIR/$ENV_SOURCE" ;;
esac
[ -f "$ENV_SOURCE" ] || {
    echo "错误: 变量来源文件不存在: $ENV_SOURCE_ARG"
    exit 1
}
set +u
set -a
. "$ENV_SOURCE"
set +a
set -u

IMAGE_PREFIX_VALUE="${DOCKER_IMAGE_PREFIX:-}"
if [ -z "$IMAGE_PREFIX_VALUE" ]; then
    IMAGE_PREFIX_VALUE="$(grep -E '^DOCKER_IMAGE_PREFIX=' "$WORKDIR/.env.example" | tail -n 1 | cut -d= -f2-)" || true
fi

MYSQL_PW_VALUE="${MYSQL_ROOT_PASSWORD:-${DB_PASSWORD:-123456}}"
POSTGRES_PW_VALUE="${POSTGRES_PASSWORD:-${DB_PASSWORD:-123456}}"
REDIS_PW_VALUE="${REDIS_PASSWORD:-123456}"
RABBITMQ_USER_VALUE="${RABBITMQ_USER:-hcsy}"
RABBITMQ_PW_VALUE="${RABBITMQ_PASSWORD:-123456}"
CLICKHOUSE_USER_VALUE="${CLICKHOUSE_USER:-hcsy}"
CLICKHOUSE_PW_VALUE="${CLICKHOUSE_PASSWORD:-123456}"
ES_PW_VALUE="${ES_PASSWORD:-123456}"
MONGO_USER_VALUE="${MONGO_USER:-root}"
MONGO_PW_VALUE="${MONGO_PASSWORD:-123456}"
NEO4J_PW_VALUE="${NEO4J_PASSWORD:-12345678}"
INTERNAL_SECRET_VALUE="${INTERNAL_TOKEN_SECRET:-change_me_internal_token_secret}"

escape_replacement() {
    printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'
}

apply_docker_env() {
    local file="$1" svc="$2"
    [ -f "$file" ] || return 0
    local otel_endpoint="http://otel-collector:4318"
    local nacos_server="nacos:8848"
    [ "$svc" = "gozero" ] && otel_endpoint="otel-collector:4318"
    [ "$svc" = "nestjs" ] && nacos_server="nacos"

    local mysql_pw postgres_pw redis_pw mq_user mq_pw ch_user ch_pw neo4j_pw internal_secret
    mysql_pw="$(escape_replacement "$MYSQL_PW_VALUE")"
    postgres_pw="$(escape_replacement "$POSTGRES_PW_VALUE")"
    redis_pw="$(escape_replacement "$REDIS_PW_VALUE")"
    mq_user="$(escape_replacement "$RABBITMQ_USER_VALUE")"
    mq_pw="$(escape_replacement "$RABBITMQ_PW_VALUE")"
    ch_user="$(escape_replacement "$CLICKHOUSE_USER_VALUE")"
    ch_pw="$(escape_replacement "$CLICKHOUSE_PW_VALUE")"
    neo4j_pw="$(escape_replacement "$NEO4J_PW_VALUE")"
    internal_secret="$(escape_replacement "$INTERNAL_SECRET_VALUE")"

    sed -i \
        -e 's|^DB_MYSQL_HOST=.*|DB_MYSQL_HOST=mysql|' \
        -e 's|^DB_POSTGRES_HOST=.*|DB_POSTGRES_HOST=pgvector-db|' \
        -e 's|^DB_CLICKHOUSE_HOST=.*|DB_CLICKHOUSE_HOST=clickhouse|' \
        -e 's|^DB_REDIS_HOST=.*|DB_REDIS_HOST=redis|' \
        -e 's|^DB_ES_HOST=.*|DB_ES_HOST=es|' \
        -e 's|^DB_MONGODB_HOST=.*|DB_MONGODB_HOST=mongodb|' \
        -e 's|^DB_NEO4J_URI=.*|DB_NEO4J_URI=bolt://neo4j:7687|' \
        -e "s|^NACOS_SERVER=.*|NACOS_SERVER=$nacos_server|" \
        -e 's|^NACOS_IP=.*|NACOS_IP=nacos|' \
        -e 's|^PROMETHEUS_HOST=.*|PROMETHEUS_HOST=0.0.0.0|' \
        -e 's|^RABBITMQ_HOST=.*|RABBITMQ_HOST=mq|' \
        -e 's|^RABBITMQ_VHOST=.*|RABBITMQ_VHOST=/|' \
        -e "s|^OTEL_EXPORTER_OTLP_ENDPOINT=.*|OTEL_EXPORTER_OTLP_ENDPOINT=$otel_endpoint|" \
        -e 's|^OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=.*|OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://otel-collector:4318/v1/traces|' \
        -e 's|^LOGGING_PATH=.*|LOGGING_PATH=/app/logs/spring|' \
        -e "s|^LOGS_PATH=.*|LOGS_PATH=/app/logs/$svc|" \
        -e 's|^FILES_PIC_PATH=.*|FILES_PIC_PATH=/app/static/pic|' \
        -e 's|^FILES_EXCEL_PATH=.*|FILES_EXCEL_PATH=/app/static/excel|' \
        -e 's|^FILES_WORD_PATH=.*|FILES_WORD_PATH=/app/static/word|' \
        -e 's|^FILES_UPLOAD_PATH=.*|FILES_UPLOAD_PATH=/app/static/upload|' \
        -e "s|your_mysql_password|$mysql_pw|g" \
        -e "s|your_postgres_password|$postgres_pw|g" \
        -e "s|your_rabbitmq_username|$mq_user|g" \
        -e "s|your_rabbitmq_password|$mq_pw|g" \
        -e "s|your_clickhouse_username|$ch_user|g" \
        -e "s|your_clickhouse_password|$ch_pw|g" \
        -e "s|your_neo4j_password|$neo4j_pw|g" \
        -e "s|your_internal_token_secret|$internal_secret|g" \
        -e "s|^# DB_REDIS_PASSWORD=.*|DB_REDIS_PASSWORD=$redis_pw|" \
        "$file"

    case "$svc" in
        gozero)
            printf '\n# 容器环境补充\nDB_ES_USERNAME=elastic\nDB_ES_PASSWORD=%s\n' "$ES_PW_VALUE" >> "$file"
            ;;
        nestjs)
            printf '\n# 容器环境补充\nDB_MONGODB_USERNAME=%s\nDB_MONGODB_PASSWORD=%s\n' "$MONGO_USER_VALUE" "$MONGO_PW_VALUE" >> "$file"
            ;;
    esac
}

apply_compose_paths() {
    local file="$TARGET/docker-compose.yml"
    sed -i \
        -e 's|\./spring/\.env\.docker|./spring.env.docker|g' \
        -e 's|\./gozero/app/\.env\.docker|./gozero.env.docker|g' \
        -e 's|\./nestjs/\.env\.docker|./nestjs.env.docker|g' \
        -e 's|\./fastapi/\.env\.docker|./fastapi.env.docker|g' \
        -e '/^[[:space:]]*- \.\/spring\/src\/main\/resources\/application\.yaml:/d' \
        -e '/^[[:space:]]*- \.\/gozero\/app\/etc:/d' \
        -e '/^[[:space:]]*- \.\/nestjs\/src\/config\/application\.yaml:/d' \
        -e '/^[[:space:]]*- \.\/fastapi\/application\.yaml:/d' \
        "$file"

    if [ -n "$IMAGE_PREFIX_VALUE" ]; then
        prefix_escaped="$(escape_replacement "$IMAGE_PREFIX_VALUE")"
        sed -i 's|\${DOCKER_IMAGE_PREFIX:-}|'"$prefix_escaped"'|g' "$file"
        sed -i 's|（根目录 .env，取值以 / 结尾，例如 docker.io/yourname/）|（已写入实际值，修改请直接编辑本文件）|' "$file"
        sed -i "/^set -e$/a DOCKER_IMAGE_PREFIX=\"\${DOCKER_IMAGE_PREFIX:-$prefix_escaped}\"" "$TARGET/scripts/docker/docker-compose-up.sh"
        sed -i 's|^echo "请先通过 ./scripts/docker/docker-services.sh 启动.*$|echo "基础中间件请提前启动"|' "$TARGET/scripts/docker/docker-compose-up.sh"
    fi
}
apply_compose_paths

for svc in spring gozero nestjs fastapi; do
    case "$svc" in
        spring) svc_dir="spring" ;;
        gozero) svc_dir="gozero/app" ;;
        nestjs) svc_dir="nestjs" ;;
        fastapi) svc_dir="fastapi" ;;
    esac

    env_dst="$TARGET/$svc.env.docker"
    if [ -f "$WORKDIR/$svc_dir/.env.docker" ]; then
        copy_file "$WORKDIR/$svc_dir/.env.docker" "$env_dst"
    else
        copy_file "$WORKDIR/$svc_dir/.env.example" "$env_dst"
        apply_docker_env "$env_dst" "$svc"
    fi
done

chmod +x "$TARGET/mix" "$TARGET/scripts/docker/"*.sh "$TARGET/scripts/gateway/"*.sh \
    "$TARGET/scripts/observability/"*.sh "$TARGET/scripts/deploy/"*.sh 2>/dev/null || true

# 生成目录里的 env 文件含真实凭证时收紧权限，Nacos 导出的文件同样按 600 落盘
chmod 600 "$TARGET/spring.env.docker" "$TARGET/gozero.env.docker" \
    "$TARGET/nestjs.env.docker" "$TARGET/fastapi.env.docker" 2>/dev/null || true

write_gitignore
write_gitattributes
write_manifest
normalize_line_endings

echo "最小可运行目录已生成: $TARGET"
echo "保留: 编排配置、网关与观测配置、compose 与配置导出脚本、deploy-manifest.txt、占位 env 文件"
echo "剔除: 业务源码、服务目录、yaml 配置、DDL 备份、开发用 .env、git 配置与 logs 目录"
echo "配置: 真实运行配置由 Nacos 管理（见 scripts/deploy/nacos-config.sh），.gitignore 已排除 .env 与 *.env.docker"
echo "启动: cd $TARGET && ./mix compose up（先从 Nacos 导出临时配置，启动完成后自动删除）"
echo "注意: JWT / OSS / OAuth / API Key 等占位值需写入 Nacos，镜像前缀已写入 compose"
