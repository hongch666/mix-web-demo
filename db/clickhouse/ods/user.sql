-- ODS 层：用户明细表 ods_user
-- 与 MySQL user 表保持同构，仅排除 password（凭据材料不入仓），清洗与裁剪在 DIM/DWD 层完成
CREATE TABLE IF NOT EXISTS ods_user (
    id Int64,
    github_id Int64,
    github_login String,
    github_url String,
    name String,
    email String,
    phone String,
    age Int32,
    role String,
    img String,
    signature String,
    auth_provider String,
    last_login_at DateTime,
    create_at DateTime,
    update_at DateTime
) ENGINE = ReplacingMergeTree (update_at)
ORDER BY id;
