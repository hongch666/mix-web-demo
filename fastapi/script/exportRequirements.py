"""从 pyproject.toml 与 uv.lock 同步导出精确锁版本的生产依赖清单 requirements.txt

requirements.txt：仅生产依赖（供 Docker builder 安装与发布包回退安装，不含 pytest/ruff/pyright 等开发依赖）
开发依赖统一声明在 pyproject.toml 的 [dependency-groups].dev，由本地与 CI 的 uv sync 安装

用法（任意工作目录均可，脚本固定以 fastapi 根目录为工作目录）：
    python script/exportRequirements.py

只执行 uv lock 与 uv export，不运行 uv sync / uv run，不改动本地 .venv
"""

import shutil
import subprocess
import sys
from pathlib import Path

FASTAPI_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_FILE = "requirements.txt"
FORBIDDEN_DEV_PACKAGES = ("pytest", "pytest-cov", "ruff", "pyright", "grpcio-tools")


def run_uv(args: list[str]) -> None:
    """在 FastAPI 根目录执行 uv 子命令，失败时抛出带返回码的异常"""
    uv_bin = shutil.which("uv")
    if not uv_bin:
        raise SystemExit("未找到 uv，请先安装 uv 后重试")
    # 仅执行本脚本内写死的 uv lock / export 参数，参数不来自外部输入
    result = subprocess.run(  # noqa: S603
        [uv_bin, *args],
        cwd=FASTAPI_ROOT,
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(
            result.stderr.strip() or f"uv 命令执行失败，返回码 {result.returncode}"
        )


def normalize_lf(path: Path) -> None:
    """把导出文件统一为 LF 行尾，避免 Windows 上生成 CRLF 导致跨平台 diff"""
    content = path.read_bytes().replace(b"\r\n", b"\n")
    path.write_bytes(content)


def validate_requirements(prod_text: str) -> None:
    """校验生产清单所有依赖行均精确锁定版本且不含开发工具包"""
    prod_names = set()
    for line in prod_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("--"):
            continue
        if "==" not in stripped or "==" not in stripped.split()[0]:
            raise SystemExit(f"生产清单存在未锁定版本的依赖行: {stripped}")
        prod_names.add(stripped.split("==")[0].strip().lower().replace("-", "_"))

    for forbidden in FORBIDDEN_DEV_PACKAGES:
        if forbidden in prod_names:
            raise SystemExit(f"生产清单不应包含开发依赖包: {forbidden}")


def main() -> int:
    """依次更新 uv.lock 并导出生产锁定依赖清单，校验通过即完成同步"""
    run_uv(["lock"])
    run_uv(
        [
            "export",
            "--frozen",
            "--no-dev",
            "--no-hashes",
            "--no-emit-project",
            "--no-emit-workspace",
            "-o",
            REQUIREMENTS_FILE,
        ]
    )

    prod_path = FASTAPI_ROOT / REQUIREMENTS_FILE
    normalize_lf(prod_path)
    prod_text = prod_path.read_text(encoding="utf-8")
    validate_requirements(prod_text)

    prod_count = sum(
        1
        for line in prod_text.splitlines()
        if line.strip() and not line.strip().startswith(("#", "--"))
    )
    print(f"已生成 {REQUIREMENTS_FILE}（生产依赖 {prod_count} 个，全部精确锁定版本）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
