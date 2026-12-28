#!/bin/bash

# 脚本说明：
# 这个脚本用于对四个服务执行代码检查（只读，不修改文件）
# 用法：./scripts/quality/lint.sh [service...]
#   service 可选值：spring、gozero、nestjs、fastapi，不指定时检查全部服务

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

# 常量文件规范检查（四个服务共用：成员注释、分类注释、函数成员在前），python 缺失时跳过
lint_constants() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/constants.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/constants.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过常量文件规范检查"
    return 0
}

# 未使用常量检查（四个服务共用：常量成员必须在服务代码中被引用），python 缺失时跳过
lint_unused_constants() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/unused-constants.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/unused-constants.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过未使用常量检查"
    return 0
}

# Agent 规则单一真源检查（AGENTS.md 为唯一入口，防止各工具规则文件复制正文漂移）
lint_agent_rules() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/agent-rules.py"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/agent-rules.py"
        return
    fi
    print_warn "未检测到 python，跳过 Agent 规则检查"
    return 0
}

# Proto 契约与四服务生成产物目录结构检查（共享契约源，四个服务 lint 均执行）
lint_proto_layout() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/proto-layout.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/proto-layout.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过 Proto 目录结构检查"
    return 0
}

# 控制器返回类型检查（spring）：禁止匿名 Map，确需动态结构时须显式豁免，python 缺失时跳过
lint_controller_vo() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/controller-vo.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/controller-vo.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过控制器返回类型检查"
    return 0
}

# 未使用方法检查（四服务共用）：源码与测试代码中声明的方法必须在服务代码中被引用，python 缺失时跳过
lint_unused_methods() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/unused-methods.py" --check "$@"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/unused-methods.py" --check "$@"
        return
    fi
    print_warn "未检测到 python，跳过未使用方法检查"
    return 0
}

# 方法可见性顺序检查（spring）：public/protected 方法在前、private 方法在后，python 缺失时跳过
lint_method_order() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/java-method-order.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/java-method-order.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过方法可见性顺序检查"
    return 0
}

# Spring 生产和测试源码统一使用类型导入
lint_java_type_imports() {
    local python_command
    for python_command in python python3; do
        if command -v "$python_command" >/dev/null 2>&1; then
            PYTHONIOENCODING=utf-8 "$python_command" "$WORKDIR/scripts/quality/java-qualified-types.py" --check "$@"
            return
        fi
    done
    print_error "未检测到 Python，无法检查 Java 类型导入"
    return 1
}

# 包导入规范检查（fastapi）：目标目录有 __init__.py 导出时须从包导入，python 缺失时跳过
lint_package_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/package-imports.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/package-imports.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过包导入规范检查"
    return 0
}

# 包导入规范检查（nestjs）：目标目录有 index.ts 导出时须从目录入口导入，python 缺失时跳过
lint_ts_package_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/ts-package-imports.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/ts-package-imports.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过 NestJS 包导入规范检查"
    return 0
}

# 模块级导入检查（fastapi）：import 必须在文件顶部，延迟导入须带 lazy-import 标记，python 缺失时跳过
lint_local_imports() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/local-imports.py" --check "$@"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/local-imports.py" --check "$@"
        return
    fi
    print_warn "未检测到 python，跳过模块级导入检查"
    return 0
}

# 依赖别名规范检查（fastapi）：装配函数写在前面、依赖别名集中到文件末尾，python 缺失时跳过
lint_dependency_aliases() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/dependency-aliases.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/dependency-aliases.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过依赖别名规范检查"
    return 0
}

# 接口日志标注检查（四个服务）：Controller/Router/handler 必须有日志标注，内部接口须跳过 MQ，python 缺失时跳过
lint_api_log_annotation() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/api-log-annotation.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/api-log-annotation.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过接口日志标注检查"
    return 0
}

# 内部 Client 与下游 OpenAPI 的路径/方法契约检查（四服务共用，python 缺失时跳过）
lint_internal_client_contracts() {
    if command -v python >/dev/null 2>&1; then
        python "$WORKDIR/scripts/quality/internal-client-contracts.py" --check
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKDIR/scripts/quality/internal-client-contracts.py" --check
        return
    fi
    print_warn "未检测到 python，跳过内部 Client 契约检查"
    return 0
}

# YAML 注释规范检查（四个服务）：段标题、段间空行、行内注释格式、中文标点与中英文空格，python 缺失时跳过
lint_yaml_comments() {
    if command -v python >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python "$WORKDIR/scripts/quality/yaml-comments.py" --check "$1"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        PYTHONIOENCODING=utf-8 python3 "$WORKDIR/scripts/quality/yaml-comments.py" --check "$1"
        return
    fi
    print_warn "未检测到 python，跳过 YAML 注释规范检查"
    return 0
}

# API 文件格式检查（gozero）：goctl api format 没有只读校验模式，
# 把 .api 复制到临时目录执行格式化后与仓库文件比对，仓库文件只读不修改，goctl 缺失时跳过
lint_api_format() {
    if ! command -v goctl >/dev/null 2>&1; then
        print_warn "未检测到 goctl，跳过 API 文件格式检查"
        return 0
    fi

    local api_dir="$WORKDIR/gozero/api"
    [ -d "$api_dir" ] || return 0

    local work_dir check_dir
    work_dir="$(mktemp -d)"
    check_dir="$work_dir/api"
    mkdir -p "$check_dir"
    cp -r "$api_dir/." "$check_dir/"

    # goctl 是原生程序，Windows 下无法识别 /c/... 这类 POSIX 路径，需要转成本机原生路径
    if command -v cygpath >/dev/null 2>&1; then
        check_dir="$(cygpath -w "$check_dir")"
    fi

    # 在临时目录内执行：goctl 模块识别异常时会以调用者当前目录为基准回退执行 go mod init / go work use，
    # 留在仓库目录会污染根目录的 go.mod 与 go.work
    if ! (cd "$work_dir" && goctl api format -dir "$check_dir" >/dev/null 2>&1); then
        rm -rf "$work_dir"
        print_error "goctl api format 执行失败，请检查 .api 文件语法"
        return 1
    fi

    local diff_rc=0
    diff -r --strip-trailing-cr "$api_dir" "$work_dir/api" >/dev/null 2>&1 || diff_rc=1
    if [ "$diff_rc" -ne 0 ]; then
        print_error "API 文件未通过 goctl api format 格式检查："
        diff -r --strip-trailing-cr "$api_dir" "$work_dir/api" | sed -n '1,60p'
        rm -rf "$work_dir"
        return 1
    fi
    rm -rf "$work_dir"
    return 0
}

# 未指定服务时检查全部服务
if [ $# -gt 0 ]; then
    SERVICES="$*"
else
    SERVICES="spring gozero nestjs fastapi"
fi

# ==================== 各服务检查 ====================
# 返回码约定：0 表示通过，2 表示跳过（工具未安装），其它表示检查未通过

lint_spring() {
    print_info "检查内部 Client 与 OpenAPI 路径/方法契约..."
    lint_internal_client_contracts || return 1
    print_info "检查 Agent 规则单一真源..."
    lint_agent_rules || return 1
    print_info "检查 Proto 契约与生成产物目录结构..."
    lint_proto_layout spring || return 1
    print_info "检查 Spring YAML 注释规范（段标题、行内注释格式、中文标点）..."
    lint_yaml_comments spring || return 1
    print_info "检查 Spring 控制器返回类型（禁止匿名 Map）..."
    lint_controller_vo "$WORKDIR/spring/src/main/java/com/hcsy/spring/web/controller" || return 1
    print_info "检查 Spring 接口日志标注（@ApiLog 与 skipMq）..."
    lint_api_log_annotation spring || return 1
    print_info "检查 Spring 常量文件规范（成员注释与分类注释）..."
    lint_constants "$WORKDIR/spring/src/main/java/com/hcsy/spring/common/constants" || return 1
    print_info "检查 Spring 未使用常量（成员引用）..."
    lint_unused_constants "$WORKDIR/spring/src/main/java/com/hcsy/spring/common/constants" || return 1
    print_info "检查 Spring 未使用方法（含测试源码）..."
    lint_unused_methods "$WORKDIR/spring/src" || return 1
    print_info "检查 Spring 方法可见性顺序（public/protected 在前、private 在后）..."
    lint_method_order "$WORKDIR/spring/src/main/java" || return 1
    print_info "检查 Spring Java 类型导入（含测试源码）..."
    lint_java_type_imports "$WORKDIR/spring/src/main/java" "$WORKDIR/spring/src/test/java" || return 1
    command -v mvn >/dev/null 2>&1 || return 2
    print_info "检查 Spring 代码格式（Spotless）..."
    (cd "$WORKDIR/spring" && mvn -q spotless:check)
}

lint_gozero() {
    print_info "检查内部 Client 与 OpenAPI 路径/方法契约..."
    lint_internal_client_contracts || return 1
    print_info "检查 Agent 规则单一真源..."
    lint_agent_rules || return 1
    print_info "检查 Proto 契约与生成产物目录结构..."
    lint_proto_layout gozero || return 1
    print_info "检查 GoZero YAML 注释规范（段标题、行内注释格式、中文标点）..."
    lint_yaml_comments gozero || return 1
    print_info "检查 Proto go_package 与 GoZero 生成产物目录结构..."
    print_info "检查 GoZero 常量文件规范（成员注释与分类注释）..."
    lint_constants "$WORKDIR/gozero/app/common/constants" || return 1
    print_info "检查 GoZero 未使用常量（成员引用）..."
    lint_unused_constants "$WORKDIR/gozero/app/common/constants" || return 1
    print_info "检查 GoZero 未使用方法（含测试源码）..."
    lint_unused_methods "$WORKDIR/gozero/app" || return 1
    print_info "检查 GoZero 接口日志标注（ApplyApiLog 与 SkipMq）..."
    lint_api_log_annotation gozero || return 1
    command -v golangci-lint >/dev/null 2>&1 || return 2
    print_info "检查 GoZero 代码（golangci-lint）..."
    (cd "$WORKDIR/gozero/app" && golangci-lint run) || return 1

    # 校验 .api 文件是否符合 goctl api format 规范
    print_info "检查 GoZero API 文件格式（goctl api format）..."
    lint_api_format || return 1

    # 校验 goctl 生成产物：不允许修改的文件按模板重新生成后比对，允许编辑的文件只校验首行标记注释
    print_info "校验 GoZero 生成产物与 gozero/template 是否一致..."
    bash "$WORKDIR/gozero/script/goctl/checkGenerated.sh" || return 1
}

lint_nestjs() {
    print_info "检查内部 Client 与 OpenAPI 路径/方法契约..."
    lint_internal_client_contracts || return 1
    print_info "检查 Agent 规则单一真源..."
    lint_agent_rules || return 1
    print_info "检查 Proto 契约与生成产物目录结构..."
    lint_proto_layout nestjs || return 1
    print_info "检查 NestJS YAML 注释规范（段标题、行内注释格式、中文标点）..."
    lint_yaml_comments nestjs || return 1
    command -v npm >/dev/null 2>&1 || return 2
    print_info "检查 NestJS 代码（ESLint + Prettier）..."
    (cd "$WORKDIR/nestjs" && npm run lint && npm run format:check) || return 1

    # TypeScript 编译类型检查（含 spec，ts-jest 走单文件转译后不再做类型检查）
    print_info "检查 NestJS 类型（tsc --noEmit）..."
    (cd "$WORKDIR/nestjs" && ./node_modules/.bin/tsc --noEmit -p tsconfig.json) || return 1

    print_info "检查 NestJS 包导入规范（index.ts 目录入口）..."
    lint_ts_package_imports "$WORKDIR/nestjs" || return 1

    print_info "检查 NestJS 接口日志标注（@ApiLog 与 skipMq）..."
    lint_api_log_annotation nestjs || return 1

    print_info "检查 NestJS 常量文件规范（成员注释、分类注释、函数成员在前）..."
    lint_constants "$WORKDIR/nestjs/src/common/constants" || return 1
    print_info "检查 NestJS 未使用常量（成员引用）..."
    lint_unused_constants "$WORKDIR/nestjs/src/common/constants" || return 1
    print_info "检查 NestJS 未使用方法（含测试源码）..."
    lint_unused_methods "$WORKDIR/nestjs/src" || return 1
}

lint_fastapi() {
    print_info "检查内部 Client 与 OpenAPI 路径/方法契约..."
    lint_internal_client_contracts || return 1
    print_info "检查 Agent 规则单一真源..."
    lint_agent_rules || return 1
    print_info "检查 Proto 契约与生成产物目录结构..."
    lint_proto_layout fastapi || return 1
    print_info "检查 FastAPI YAML 注释规范（段标题、行内注释格式、中文标点）..."
    lint_yaml_comments fastapi || return 1
    command -v ruff >/dev/null 2>&1 || return 2
    print_info "检查 FastAPI 代码（Ruff）..."
    (cd "$WORKDIR/fastapi" && ruff check .) || return 1

    # pyright 类型检查
    if command -v pyright >/dev/null 2>&1; then
        print_info "检查 FastAPI 类型标注（pyright）..."
        (cd "$WORKDIR/fastapi" && pyright) || return 1
    elif [ -f "$WORKDIR/fastapi/.venv/Scripts/python.exe" ]; then
        print_info "检查 FastAPI 类型标注（pyright via venv）..."
        (cd "$WORKDIR/fastapi" && .venv/Scripts/python.exe -m pyright) || return 1
    else
        print_warn "pyright 未安装，跳过类型检查"
    fi

    print_info "检查 FastAPI 常量文件规范（成员注释、分类注释、函数成员在前）..."
    lint_constants "$WORKDIR/fastapi/app/core/constants" || return 1
    print_info "检查 FastAPI 未使用常量（成员引用）..."
    lint_unused_constants "$WORKDIR/fastapi/app/core/constants" || return 1
    print_info "检查 FastAPI 未使用方法（含测试源码）..."
    lint_unused_methods "$WORKDIR/fastapi/app" "$WORKDIR/fastapi/main.py" || return 1
    print_info "检查 FastAPI 接口日志标注（@log 与 skip_mq）..."
    lint_api_log_annotation fastapi || return 1
    print_info "检查 FastAPI 包导入规范..."
    lint_package_imports "$WORKDIR/fastapi" || return 1
    print_info "检查 FastAPI 模块级导入规范（import 写在文件顶部）..."
    lint_local_imports "$WORKDIR/fastapi/app" "$WORKDIR/fastapi/main.py" || return 1
    print_info "检查 FastAPI 依赖别名规范（装配函数在前、别名集中在末尾）..."
    lint_dependency_aliases "$WORKDIR/fastapi/app"
}

# ==================== 执行检查 ====================

FAILED_SERVICES=""

for SERVICE in $SERVICES; do
    echo ""
    case "$SERVICE" in
        spring) lint_spring; STATUS=$? ;;
        gozero) lint_gozero; STATUS=$? ;;
        nestjs) lint_nestjs; STATUS=$? ;;
        fastapi) lint_fastapi; STATUS=$? ;;
        gateway)
            print_warn "gateway 为 APISIX 配置，无需代码检查，已跳过"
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
            print_info "$SERVICE 检查通过"
            ;;
        2)
            # CI_STRICT=1（CI 环境）时工具缺失视为失败，避免门禁假绿
            if [ "${CI_STRICT:-0}" = "1" ]; then
                print_error "$SERVICE 检查未通过（对应工具未安装，CI_STRICT=1 不允许降级为跳过）"
                FAILED_SERVICES="$FAILED_SERVICES $SERVICE"
            else
                print_warn "$SERVICE 已跳过（对应工具未安装）"
            fi
            ;;
        *)
            print_error "$SERVICE 检查未通过"
            FAILED_SERVICES="$FAILED_SERVICES $SERVICE"
            ;;
    esac
done

echo ""
if [ -n "$FAILED_SERVICES" ]; then
    print_error "以下服务检查未通过:$FAILED_SERVICES"
    print_info "可先执行 ./mix format 自动格式化后重试"
    exit 1
fi

print_info "代码检查完成"
