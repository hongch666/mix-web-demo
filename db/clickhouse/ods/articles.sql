-- ODS 层：文章明细表 ods_articles
-- 与 MySQL articles 表保持同构（含正文），清洗与裁剪在 DWD 层完成
CREATE TABLE IF NOT EXISTS ods_articles (
    id Int64,
    title String,
    content String,
    user_id Int64,
    sub_category_id Int64,
    tags String,
    status Int8,
    views Int32,
    create_at DateTime,
    update_at DateTime
) ENGINE = ReplacingMergeTree (update_at)
ORDER BY id;
