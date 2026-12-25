#!/bin/bash

# 脚本说明：
# 这个脚本用于对四个服务执行代码格式化（会修改文件）
# 用法：./scripts/quality/format.sh [service...]
#   service 可选值：spring、gozero、nestjs、fastapi，不指定时格式化全部服务

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# 颜色输出
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 包导入整理（fastapi）：合并同目标的重复导入、按字典序排列，python 缺失时跳过
format_package_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/package-imports.py" --fix "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/package-imports.py" --fix "$1"
        return
    fi
    print_warn "未检测到 python，跳过包导入整理"
    return 0
}

# 包导入整理（nestjs）：把具体文件导入改为 index.ts 入口并合并重复导入，python 缺失时跳过
format_ts_package_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/ts-package-imports.py" --fix "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/ts-package-imports.py" --fix "$1"
        return
    fi
    print_warn "未检测到 python，跳过 NestJS 包导入整理"
    return 0
}

# 模块级导入整理（fastapi）：把函数体或类体里的导入提升到文件顶部，python 缺失时跳过
format_local_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/local-imports.py" --fix "$@"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/local-imports.py" --fix "$@"
        return
    fi
    print_warn "未检测到 python，跳过模块级导入整理"
    return 0
}

# 依赖别名整理（fastapi）：装配函数写在前面、依赖别名集中到文件末尾，python 缺失时跳过
format_dependency_aliases() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/dependency-aliases.py" --fix "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/dependency-aliases.py" --fix "$1"
        return
    fi
    print_warn "未检测到 python，跳过依赖别名整理"
    return 0
}

# 方法可见性顺序整理（spring）：把 private 方法移到 public/protected 之后，python 缺失时跳过
format_method_order() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/java-method-order.py" --fix "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/java-method-order.py" --fix "$1"
        return
    fi
    print_warn "未检测到 python，跳过方法可见性顺序整理"
    return 0
}

# 未使用方法清理（四服务共用）：删除源码与测试代码中未被引用的方法，python 缺失时跳过
format_unused_methods() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/unused-methods.py" --fix "$@"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/unused-methods.py" --fix "$@"
        return
    fi
    print_warn "未检测到 python，跳过未使用方法清理"
    return 0
}

# 未使用常量清理（四个服务共用）：删除服务代码中未被引用的常量成员，python 缺失时跳过
format_unused_constants() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/unused-constants.py" --fix "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/unused-constants.py" --fix "$1"
        return
    fi
    print_warn "未检测到 python，跳过未使用常量清理"
    return 0
}

# API 文件格式化（gozero）：与 genApi.sh 生成流程使用同一命令，goctl 缺失时跳过
format_api_files() {
    if command -v goctl >/dev/null 2>&1; then
        (cd "$WORKDIR/gozero/api" && goctl api format -dir .)
        return
    fi
    print_warn "未检测到 goctl，跳过 API 文件格式化"
    return 0
}

# 未指定服务时格式化全部服务
if [ $# -gt 0 ]; then
    SERVICES="$*"
else
    SERVICES="spring gozero nestjs fastapi"
fi

# ==================== 各服务格式化 ====================
# 返回码约定：0 表示成功，2 表示跳过（工具未安装），其它表示格式化失败

format_spring() {
    print_info "清理 Spring 未使用方法（含测试源码）..."
    format_unused_methods "$WORKDIR/spring/src" || return 1
    print_info "整理 Spring 方法可见性顺序（private 方法移到 public/protected 之后）..."
    format_method_order "$WORKDIR/spring/src/main/java" || return 1
    print_info "清理 Spring 未使用常量..."
    format_unused_constants "$WORKDIR/spring/src/main/java/com/hcsy/spring/common/constants" || return 1
    command -v mvn >/dev/null 2>&1 || return 2
    print_info "格式化 Spring 代码（Spotless）..."
    (cd "$WORKDIR/spring" && mvn -q spotless:apply) || return 1
}

format_gozero() {
    command -v golangci-lint >/dev/null 2>&1 || return 2
    print_info "清理 GoZero 未使用方法（含测试源码）..."
    format_unused_methods "$WORKDIR/gozero/app" || return 1
    print_info "清理 GoZero 未使用常量..."
    format_unused_constants "$WORKDIR/gozero/app/common/constants" || return 1
    print_info "格式化 GoZero 代码（golangci-lint fmt）..."
    (cd "$WORKDIR/gozero/app" && golangci-lint fmt) || return 1
    print_info "格式化 GoZero API 文件（goctl api format）..."
    format_api_files || return 1
}

format_nestjs() {
    command -v npm >/dev/null 2>&1 || return 2
    print_info "清理 NestJS 未使用方法（含测试源码）..."
    format_unused_methods "$WORKDIR/nestjs/src" || return 1
    print_info "清理 NestJS 未使用常量..."
    format_unused_constants "$WORKDIR/nestjs/src/common/constants" || return 1
    print_info "格式化 NestJS 代码（Prettier + ESLint --fix）..."
    # 先由 Prettier 统一排版，再用 ESLint --fix 修复可自动处理的问题
    (cd "$WORKDIR/nestjs" && npm run format && npm run lint:fix) || return 1
    print_info "整理 NestJS 包导入（index.ts 入口与重复导入合并）..."
    format_ts_package_imports "$WORKDIR/nestjs" || return 1
}

format_fastapi() {
    command -v ruff >/dev/null 2>&1 || return 2
    print_info "清理 FastAPI 未使用方法（含测试源码）..."
    format_unused_methods "$WORKDIR/fastapi/app" "$WORKDIR/fastapi/main.py" || return 1
    print_info "清理 FastAPI 未使用常量..."
    format_unused_constants "$WORKDIR/fastapi/app/core/constants" || return 1
    # 先上移函数体内的导入，再交给 ruff 统一排版与修复
    print_info "整理 FastAPI 模块级导入（提升到文件顶部）..."
    format_local_imports "$WORKDIR/fastapi/app" "$WORKDIR/fastapi/main.py" || return 1
    print_info "格式化 FastAPI 代码（Ruff）..."
    # 先统一排版，再修复可自动处理的检查项
    (cd "$WORKDIR/fastapi" && ruff format . && ruff check --fix .) || return 1
    print_info "整理 FastAPI 包导入（合并重复导入、按字典序排列）..."
    format_package_imports "$WORKDIR/fastapi" || return 1
    print_info "整理 FastAPI 依赖别名（集中到文件末尾）..."
    format_dependency_aliases "$WORKDIR/fastapi/app" || return 1
}

# ==================== 执行格式化 ====================

FAILED_SERVICES=""

for SERVICE in $SERVICES; do
    echo ""
    case "$SERVICE" in
        spring) format_spring; STATUS=$? ;;
        gozero) format_gozero; STATUS=$? ;;
        nestjs) format_nestjs; STATUS=$? ;;
        fastapi) format_fastapi; STATUS=$? ;;
        gateway)
            print_warn "gateway 为 APISIX 配置，无需代码格式化，已跳过"
            continue
            ;;
        *)
            print_error "未知服务: $SERVICE"
            echo "可选服务: spring、gozero、nestjs、fastapi"
            exit 1
            ;;
    esac

    case $STATUS in
        0)
            print_info "$SERVICE 格式化完成"
            ;;
        2)
            print_warn "$SERVICE 已跳过（对应工具未安装）"
            ;;
        *)
            print_error "$SERVICE 格式化失败"
            FAILED_SERVICES="$FAILED_SERVICES $SERVICE"
            ;;
    esac
done

echo ""
if [ -n "$FAILED_SERVICES" ]; then
    print_error "以下服务格式化失败:$FAILED_SERVICES"
    exit 1
fi

print_info "代码格式化完成"
