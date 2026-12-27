package sqlTools

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strings"

	"app/common/constants"
)

// SqlToolsModel SQL 工具表结构元数据访问接口
type SqlToolsModel interface {
	GetTableSchemas(ctx context.Context, tableNames []string) (map[string][]constants.SqlToolsColumnInfo, error)
	CountRows(ctx context.Context, tableNames []string) (map[string]int64, error)
}

// customSqlToolsModel 基于标准库 MySQL 连接查询 information_schema 的模型实现
type customSqlToolsModel struct {
	db *sql.DB
}

// NewSqlToolsModel 创建 SQL 工具表结构模型实例
func NewSqlToolsModel(db *sql.DB) SqlToolsModel {
	return &customSqlToolsModel{db: db}
}

// GetTableSchemas 按表名批量查询当前库的列结构并按表聚合，表名来自白名单并全部使用占位符绑定
func (m *customSqlToolsModel) GetTableSchemas(ctx context.Context, tableNames []string) (map[string][]constants.SqlToolsColumnInfo, error) {
	result := make(map[string][]constants.SqlToolsColumnInfo, len(tableNames))
	if len(tableNames) == 0 {
		return result, nil
	}
	if m == nil || m.db == nil {
		return nil, errors.New(constants.SQL_TOOLS_MYSQL_UNINITIALIZED)
	}
	placeholders := make([]string, len(tableNames))
	args := make([]any, len(tableNames))
	for i, tableName := range tableNames {
		placeholders[i] = "?"
		args[i] = tableName
		result[strings.ToLower(tableName)] = []constants.SqlToolsColumnInfo{}
	}
	query := fmt.Sprintf(constants.SqlToolsSchemaQueryTemplate, strings.Join(placeholders, ","))
	rows, err := m.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		var tableName, name, columnType, columnKey, comment sql.NullString
		if err := rows.Scan(&tableName, &name, &columnType, &columnKey, &comment); err != nil {
			return nil, err
		}
		key := strings.ToLower(tableName.String)
		result[key] = append(result[key], constants.SqlToolsColumnInfo{
			Name:    name.String,
			Type:    columnType.String,
			Key:     columnKey.String,
			Comment: comment.String,
		})
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return result, nil
}

// CountRows 按白名单逐表统计行数，单表查询失败时该表行数记为 -1
func (m *customSqlToolsModel) CountRows(ctx context.Context, tableNames []string) (map[string]int64, error) {
	result := make(map[string]int64, len(tableNames))
	if len(tableNames) == 0 {
		return result, nil
	}
	if m == nil || m.db == nil {
		return nil, errors.New(constants.SQL_TOOLS_MYSQL_UNINITIALIZED)
	}
	for _, tableName := range tableNames {
		normalized := strings.ToLower(tableName)
		if !constants.SqlToolsTableWhitelist[normalized] {
			continue
		}
		result[normalized] = -1
		query := fmt.Sprintf(constants.SqlToolsCountRowsTemplate, normalized)
		var count int64
		if err := m.db.QueryRowContext(ctx, query).Scan(&count); err != nil {
			continue
		}
		result[normalized] = count
	}
	return result, nil
}
