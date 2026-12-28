#!/usr/bin/env python3
"""检查 AGENTS.md 是 Agent 规则与技能路由的唯一真源，防止多工具配置文件复制正文造成漂移"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CANONICAL = ROOT / "AGENTS.md"
FORBIDDEN_FILES = (
    ".github/copilot-instructions.md",
    "CLAUDE.local.md",
)
MDC_RULES_DIR = ROOT / ".codebuddy" / "rules"


def body_of(text: str) -> str:
    """剥离可选 YAML frontmatter，返回规则正文"""
    if text.startswith("---") and text.count("---") >= 2:
        return text.split("---", 2)[2].strip()
    return text.strip()


def check_agent_rules() -> list[str]:
    """返回所有违反单一真源规则的问题列表"""
    issues: list[str] = []
    if not CANONICAL.is_file():
        issues.append("缺少根目录 AGENTS.md，Agent 规则必须有唯一真源")
        return issues
    canonical_body = CANONICAL.read_text(encoding="utf-8").strip()
    if not canonical_body:
        issues.append("根目录 AGENTS.md 内容为空")
    for rel in FORBIDDEN_FILES:
        if (ROOT / rel).exists():
            issues.append(f"{rel} 不允许存在，Agent 规则统一收敛到 AGENTS.md")
    shim = ROOT / "CLAUDE.md"
    if shim.exists():
        content = shim.read_text(encoding="utf-8").strip()
        if content != "@AGENTS.md":
            issues.append("CLAUDE.md 只允许作为 1 行 '@AGENTS.md' 的 shim，不得复制规则正文")
    if MDC_RULES_DIR.is_dir():
        for p in sorted(MDC_RULES_DIR.glob("*.mdc")):
            body = body_of(p.read_text(encoding="utf-8"))
            if p.name == "代码规范.mdc" or body == canonical_body:
                issues.append(
                    f"{p.relative_to(ROOT).as_posix()} 复制了 AGENTS.md 规则正文，CodeBuddy/Cursor 原生读取 AGENTS.md"
                )
    return issues


def main() -> int:
    """命令行入口，只支持只读检查"""
    issues = check_agent_rules()
    if issues:
        print(f"[ERROR] Agent 规则单一真源检查发现 {len(issues)} 处问题")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    print("[INFO] Agent 规则单一真源检查通过：仅维护 AGENTS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
