#!/bin/bash

# 脚本说明：
# 这个脚本用于对四个服务执行单元测试并生成覆盖率报告，再校验覆盖率门禁
# 用法：./scripts/quality/coverage.sh [service...]
#   service 可选值：spring、gozero、nestjs、fastapi，不指定时统计全部服务
# 门禁阈值：默认行/语句覆盖率 >= 80%、分支覆盖率 >= 70%，可通过 COVERAGE_MIN_LINE / COVERAGE_MIN_BRANCH 调整
# GoZero 语句覆盖率来自 go cover，分支覆盖率来自第三方工具 go-bcov（需 go install github.com/alx99/go-bcov@v1.0.4）
# 可选增量门禁：设置 COVERAGE_DIFF_BASE（如 origin/prod）时在全仓门禁通过后额外运行 diff-cover（需本地已安装）
# 脚本整体返回码：0 全部通过，1 测试失败或覆盖率未达标，2 部分或全部服务因工具缺失跳过（CI_STRICT=1 时跳过按 1 处理）

WORKDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# 查找可用的 Python 解释器（覆盖率门禁脚本需要）
find_python() {
    if command -v python >/dev/null 2>&1; then
        echo "python"
        return 0
    fi
    if command -v python3 >/dev/null 2>&1; then
        echo "python3"
        return 0
    fi
    return 1
}

# 未指定服务时统计全部服务
if [ $# -gt 0 ]; then
    SERVICES="$*"
else
    SERVICES="spring gozero nestjs fastapi"
fi

run_spring_coverage() {
    command -v mvn >/dev/null 2>&1 || return 2
    echo "统计 Spring 覆盖率（JaCoCo，mvn test）..."
    (cd "$WORKDIR/spring" && mvn test) || return $?
    echo "Spring 覆盖率报告: spring/target/site/jacoco/index.html（XML: spring/target/site/jacoco/jacoco.xml）"
}

run_gozero_coverage() {
    command -v go >/dev/null 2>&1 || return 2
    if ! command -v go-bcov >/dev/null 2>&1; then
        echo "GoZero 分支覆盖率工具 go-bcov 未安装，请执行: go install github.com/alx99/go-bcov@v1.0.4"
        return 2
    fi
    local PYTHON_BIN
    PYTHON_BIN="$(find_python)" || {
        echo "GoZero 分支覆盖率统计需要 Python"
        return 2
    }
    echo "统计 GoZero 覆盖率（go test -coverpkg）..."
    (
        cd "$WORKDIR/gozero/app" &&
            mkdir -p coverage &&
            go test ./... -count=1 -coverpkg=./... -coverprofile=coverage/coverage.out -covermode=atomic &&
            go tool cover -html=coverage/coverage.out -o coverage/index.html
    ) || return $?
    echo "统计 GoZero 分支覆盖率（go-bcov）与 Cobertura 行覆盖报告..."
    (
        cd "$WORKDIR/gozero/app" &&
            "$PYTHON_BIN" "$WORKDIR/scripts/quality/coverage-gate.py" --filter-go-profile coverage/coverage.out coverage/coverage-branch.out &&
            GOMAXPROCS=2 go-bcov -format sonar-cover-report < coverage/coverage-branch.out > coverage/coverage-branch.xml &&
            "$PYTHON_BIN" "$WORKDIR/scripts/quality/coverage-gate.py" --go-cobertura coverage/coverage.out coverage/coverage.xml
    ) || return $?
    rm -f "$WORKDIR/gozero/app/coverage/coverage-branch.out"
    echo "GoZero 覆盖率报告: gozero/app/coverage/index.html（目录: gozero/app/coverage/，含 index.html、coverage.out、coverage-branch.xml、coverage.xml）"
}

run_nestjs_coverage() {
    local JEST_ARGS="--coverage --runInBand --coverageReporters=text-summary --coverageReporters=html --coverageReporters=lcov --coverageReporters=cobertura"
    if command -v bun >/dev/null 2>&1; then
        echo "统计 NestJS 覆盖率（Jest/Istanbul）..."
        (cd "$WORKDIR/nestjs" && bun run test -- $JEST_ARGS) || return $?
        echo "NestJS 覆盖率报告: nestjs/coverage/index.html（XML: nestjs/coverage/cobertura-coverage.xml）"
        return
    fi
    command -v npm >/dev/null 2>&1 || return 2
    echo "统计 NestJS 覆盖率（Jest/Istanbul）..."
    (cd "$WORKDIR/nestjs" && npm test -- $JEST_ARGS) || return $?
    echo "NestJS 覆盖率报告: nestjs/coverage/index.html（XML: nestjs/coverage/cobertura-coverage.xml）"
}

# jieba 两个数据字典模块各数万行，coverage tracing 下导入会从约 1 秒膨胀到数分钟，在 pytest-cov 启动前预加载
FASTAPI_COVERAGE_RUNNER='
import sys
import pytest

for module_name in ("jieba", "jieba.analyse", "jieba.posseg", "jieba.finalseg"):
    __import__(module_name)

sys.exit(pytest.main(sys.argv[1:]))
'

run_fastapi_coverage() {
    export PYTHONPATH="$WORKDIR/fastapi${PYTHONPATH:+:$PYTHONPATH}"
    # 覆盖率产物统一写到 fastapi/coverage/，本地门禁通过后整目录清理
    mkdir -p "$WORKDIR/fastapi/coverage"
    local -x COVERAGE_FILE="coverage/.coverage"
    local PYTEST_ARGS="-q --cov=app --cov-branch --cov-report=term-missing --cov-report=html:coverage --cov-report=xml:coverage/coverage.xml"
    if command -v uv >/dev/null 2>&1; then
        echo "统计 FastAPI 覆盖率（pytest-cov）..."
        (cd "$WORKDIR/fastapi" && uv run python -c "$FASTAPI_COVERAGE_RUNNER" $PYTEST_ARGS) || return $?
        echo "FastAPI 覆盖率报告: fastapi/coverage/index.html（XML: fastapi/coverage/coverage.xml）"
        return
    fi
    if [ -x "$WORKDIR/fastapi/.venv/Scripts/python.exe" ]; then
        echo "统计 FastAPI 覆盖率（pytest-cov）..."
        (cd "$WORKDIR/fastapi" && .venv/Scripts/python.exe -c "$FASTAPI_COVERAGE_RUNNER" $PYTEST_ARGS) || return $?
        echo "FastAPI 覆盖率报告: fastapi/coverage/index.html（XML: fastapi/coverage/coverage.xml）"
        return
    fi
    if [ -x "$WORKDIR/fastapi/.venv/bin/python" ]; then
        echo "统计 FastAPI 覆盖率（pytest-cov）..."
        (cd "$WORKDIR/fastapi" && .venv/bin/python -c "$FASTAPI_COVERAGE_RUNNER" $PYTEST_ARGS) || return $?
        echo "FastAPI 覆盖率报告: fastapi/coverage/index.html（XML: fastapi/coverage/coverage.xml）"
        return
    fi
    if command -v python3 >/dev/null 2>&1; then
        echo "统计 FastAPI 覆盖率（pytest-cov）..."
        (cd "$WORKDIR/fastapi" && python3 -c "$FASTAPI_COVERAGE_RUNNER" $PYTEST_ARGS) || return $?
        echo "FastAPI 覆盖率报告: fastapi/coverage/index.html（XML: fastapi/coverage/coverage.xml）"
        return
    fi
    if command -v python >/dev/null 2>&1; then
        echo "统计 FastAPI 覆盖率（pytest-cov）..."
        (cd "$WORKDIR/fastapi" && python -c "$FASTAPI_COVERAGE_RUNNER" $PYTEST_ARGS) || return $?
        echo "FastAPI 覆盖率报告: fastapi/coverage/index.html（XML: fastapi/coverage/coverage.xml）"
        return
    fi
    return 2
}

# 清理指定服务的覆盖率产物目录，仅针对下面明确列出的生成文件与目录
clean_coverage_reports() {
    local service="$1"
    local target_dir=""
    case "$service" in
        spring)
            rm -f "$WORKDIR/spring/target/jacoco.exec"
            target_dir="$WORKDIR/spring/target/site/jacoco"
            ;;
        gozero)
            rm -f "$WORKDIR/gozero/app/coverage.out" "$WORKDIR/gozero/app/coverage.html" \
                "$WORKDIR/gozero/app/coverage-branch.out" "$WORKDIR/gozero/app/coverage-branch.xml" \
                "$WORKDIR/gozero/app/coverage.xml"
            target_dir="$WORKDIR/gozero/app/coverage"
            ;;
        nestjs) target_dir="$WORKDIR/nestjs/coverage" ;;
        fastapi)
            rm -f "$WORKDIR/fastapi/.coverage" "$WORKDIR/fastapi/coverage.xml"
            if [ -d "$WORKDIR/fastapi/htmlcov" ]; then
                rm -rf "$WORKDIR/fastapi/htmlcov"
            fi
            target_dir="$WORKDIR/fastapi/coverage" ;;
        *) return 0 ;;
    esac
    if [ -d "$target_dir" ]; then
        rm -rf "$target_dir"
        echo "Coverage report cleaned: $target_dir"
    fi
}

FAILED_SERVICES=""
SKIPPED_SERVICES=""

for SERVICE in $SERVICES; do
    echo ""
    case "$SERVICE" in
        spring) run_spring_coverage; STATUS=$? ;;
        gozero) run_gozero_coverage; STATUS=$? ;;
        nestjs) run_nestjs_coverage; STATUS=$? ;;
        fastapi) run_fastapi_coverage; STATUS=$? ;;
        gateway)
            echo "Skipping gateway: no test coverage command."
            continue
            ;;
        *)
            echo "Unknown service: $SERVICE"
            echo "Available services: spring gozero nestjs fastapi"
            exit 1
            ;;
    esac

    # 单元测试与报告生成成功后校验覆盖率门禁
    if [ $STATUS -eq 0 ]; then
        if PYTHON_BIN="$(find_python)"; then
            "$PYTHON_BIN" "$WORKDIR/scripts/quality/coverage-gate.py" "$SERVICE" || STATUS=1
        else
            echo "Coverage gate skipped: $SERVICE (python not found)"
            STATUS=2
        fi
    fi

    # 本地运行四个服务都在算完覆盖率后统一清理报告目录（每次都会重新生成）；CI 保留给 upload-artifact
    if [ "${COVERAGE_KEEP_REPORT:-0}" != "1" ] && [ "${CI_STRICT:-0}" != "1" ] && [ "${CI:-false}" != "true" ]; then
        clean_coverage_reports "$SERVICE"
    fi

    case $STATUS in
        0) echo "Coverage passed: $SERVICE" ;;
        2)
            # CI_STRICT=1（CI 环境）时工具缺失视为失败，避免门禁假绿
            if [ "${CI_STRICT:-0}" = "1" ]; then
                echo "Coverage failed: $SERVICE (required tool not installed, CI_STRICT=1)"
                FAILED_SERVICES="$FAILED_SERVICES $SERVICE"
            else
                echo "Coverage skipped: $SERVICE (required tool not installed)"
                SKIPPED_SERVICES="$SKIPPED_SERVICES $SERVICE"
            fi
            ;;
        *)
            echo "Coverage failed: $SERVICE"
            FAILED_SERVICES="$FAILED_SERVICES $SERVICE"
            ;;
    esac
done

if [ -n "$FAILED_SERVICES" ]; then
    echo "Failed services:$FAILED_SERVICES"
    exit 1
fi

if [ -n "$SKIPPED_SERVICES" ]; then
    echo "Skipped services (coverage not verified):$SKIPPED_SERVICES"
    exit 2
fi

exit 0
