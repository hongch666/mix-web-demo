package constants

import (
	"regexp"
)

// ===== SQL 工具常量 — 表名白名单、只读前缀白名单、正则、查询限制等 =====

// SqlToolsTableWhitelist SQL 工具允许查询的表名白名单
var SqlToolsTableWhitelist = map[string]bool{
	"chat_messages":         true,
	"user_notifications":    true,
	"realtime_connections":  true,
	"realtime_user_cursors": true,
}

// SqlToolsSchemaQueryTemplate 按白名单表名批量查询 information_schema.COLUMNS 的 SQL 模板，表名占位符由模型按白名单数量拼接
const SqlToolsSchemaQueryTemplate = "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, COLUMN_KEY, COLUMN_COMMENT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s) ORDER BY TABLE_NAME, ORDINAL_POSITION"

// SqlToolsCountRowsTemplate 统计单张白名单表行数的 SQL 模板，表名经白名单校验后填入占位符
const SqlToolsCountRowsTemplate = "SELECT COUNT(*) FROM `%s`"

// SqlToolsAllowedPrefixes SQL 工具只读语句前缀白名单
var SqlToolsAllowedPrefixes = []string{
	"SELECT", "WITH", "SHOW", "DESC", "DESCRIBE", "EXPLAIN",
}

// 表名匹配正则（FROM / JOIN 后跟表名）
var SqlToolsTableNameRegex = regexp.MustCompile(`(?i)\b(?:FROM|JOIN)\s+` + "`?" + `(\w+)` + "`?")

// LIMIT 匹配正则
var SqlToolsLimitRegex = regexp.MustCompile(`(?i)\bLIMIT\s+(\d+)`)

// 命名参数匹配正则
var SqlToolsNamedParamRegex = regexp.MustCompile(`:(\w+)`)

// 用于移除 SQL 字符串字面量，避免字符串内的 ; 被误判
var SqlToolsStringLiteralRegex = regexp.MustCompile(`'[^']*'|"[^"]*"`)

// 用于移除末尾分号
var SqlToolsTrailingSemicolonRegex = regexp.MustCompile(`;\s*$`)

// 空白字符标准化
var SqlToolsWhitespaceRegex = regexp.MustCompile(`\s+`)

// SqlToolsMaxLimit SQL 查询最大返回行数（LIMIT 上限）
const SqlToolsMaxLimit = 100

// ===== 表结构信息 =====

// SqlToolsColumnInfo 表列信息
type SqlToolsColumnInfo struct {
	Name    string
	Type    string
	Key     string
	Comment string
}
