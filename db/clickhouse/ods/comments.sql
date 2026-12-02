-- ODS 层：评论明细表 ods_comments
-- 与 MySQL comments 表保持同构（含评论正文），清洗与裁剪在 DWD 层完成
CREATE TABLE IF NOT EXISTS ods_comments (
    id Int64,
    user_id Int64,
    article_id Int64,
    star Float64,
    content String,
    create_time DateTime,
    update_time DateTime
) ENGINE = ReplacingMergeTree (update_time)
ORDER BY id;
