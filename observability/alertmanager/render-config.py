"""生成 Alertmanager 的部署机配置，凭证仅保存在权限受限的文件中"""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def main() -> None:
    """根据部署参数生成邮件路由，未启用时使用空接收器"""
    host = os.environ.get("MAIL_HOST", "").strip()
    recipients = os.environ.get("MAIL_TO", "").strip()
    config = {"route": {"receiver": "disabled"}, "receivers": [{"name": "disabled"}]}
    if host and recipients:
        username = os.environ.get("MAIL_USERNAME", "")
        password = os.environ.get("MAIL_PASSWORD", "")
        if not username or not password:
            raise SystemExit("启用告警邮件必须配置 MAIL_USERNAME 和 MAIL_PASSWORD")
        port = int(os.environ.get("MAIL_PORT") or "465")
        secure = os.environ.get("MAIL_SECURE", "").lower()
        config = {
            # 中文邮件模板随 observability/alertmanager 目录挂载到 /etc/alertmanager
            "templates": ["/etc/alertmanager/templates/*.tmpl"],
            "global": {
                "smtp_smarthost": f"{host}:{port}",
                "smtp_from": os.environ.get("MAIL_FROM") or username,
                "smtp_auth_username": username,
                "smtp_auth_password": password,
                "smtp_require_tls": True,
                "smtp_force_implicit_tls": secure == "true" if secure else port == 465,
            },
            "route": {
                "receiver": "email",
                "group_by": ["alertname", "service"],
                "group_wait": "30s",
                "group_interval": "5m",
                "repeat_interval": "4h",
            },
            "receivers": [
                {"name": "email", "email_configs": [
                    {"to": recipients, "send_resolved": True}
                ]}
            ],
        }
    directory = Path(__file__).resolve().parent
    output = NamedTemporaryFile(mode="w", dir=directory, prefix=".runtime-", delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump(config, output)
        os.replace(temporary, directory / "runtime.json")
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
