// Code scaffolded by goctl. Safe to edit.

package sqlTools

import (
	"context"
	"fmt"
	"sort"
	"strings"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/types"
	sqlToolsModel "app/model/sqlTools"
)

// SqlToolsGetTablesLogic 处理获取表结构信息接口请求的逻辑对象
type SqlToolsGetTablesLogic struct {
	ctx         context.Context
	svcCtx      *svc.ServiceContext
	schemaModel sqlToolsModel.SqlToolsModel
	*utils.ZeroLogger
}

// 获取表结构信息
func NewSqlToolsGetTablesLogic(ctx context.Context, svcCtx *svc.ServiceContext) *SqlToolsGetTablesLogic {
	logic := &SqlToolsGetTablesLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
	if svcCtx != nil && svcCtx.ModelContext != nil {
		logic.schemaModel = svcCtx.SqlToolsModel
	}
	return logic
}

// SqlToolsGetTables 处理获取表结构信息接口请求，指定表名时返回单表结构，否则返回全部白名单表
func (l *SqlToolsGetTablesLogic) SqlToolsGetTables(req *types.SqlToolsGetTablesReq) (resp *types.SqlToolsGetTablesResp, err error) {
	tableName := strings.TrimSpace(req.Table)

	if tableName != "" {
		return l.getSingleTableSchema(tableName)
	}

	tableNames := make([]string, 0, len(constants.SqlToolsTableWhitelist))
	for tableName := range constants.SqlToolsTableWhitelist {
		tableNames = append(tableNames, tableName)
	}
	sort.Strings(tableNames)
	schemas, err := l.queryTableSchemas(l.ctx, tableNames)
	if err != nil {
		return nil, err
	}

	// 返回所有白名单表
	tables := make([]types.SqlToolsTableInfo, 0, len(tableNames))
	for _, tableName := range tableNames {
		columns := convertColumnInfo(schemas[tableName])
		if columns == nil {
			columns = []types.SqlToolsColumnInfo{}
		}
		tables = append(tables, types.SqlToolsTableInfo{
			Table:   tableName,
			Columns: columns,
		})
	}
	return &types.SqlToolsGetTablesResp{Data: tables}, nil
}

// getSingleTableSchema 校验表名在白名单内并返回单张表的列结构
func (l *SqlToolsGetTablesLogic) getSingleTableSchema(tableName string) (*types.SqlToolsGetTablesResp, error) {
	tableName = strings.ToLower(tableName)
	if !constants.SqlToolsTableWhitelist[tableName] {
		return nil, exceptions.NewBadRequestErrorSame(
			fmt.Sprintf(constants.SQL_TOOLS_TABLE_NOT_ALLOWED, tableName),
		)
	}

	schemas, err := l.queryTableSchemas(l.ctx, []string{tableName})
	if err != nil {
		return nil, err
	}
	columns := convertColumnInfo(schemas[tableName])
	if columns == nil {
		columns = []types.SqlToolsColumnInfo{}
	}
	return &types.SqlToolsGetTablesResp{
		Data: []types.SqlToolsTableInfo{
			{
				Table:   tableName,
				Columns: columns,
			},
		},
	}, nil
}

// queryTableSchemas 通过模型查询白名单表的动态表结构并记录查询异常
func (l *SqlToolsGetTablesLogic) queryTableSchemas(ctx context.Context, tableNames []string) (map[string][]constants.SqlToolsColumnInfo, error) {
	model := l.schemaModel
	if model == nil && l.svcCtx != nil && l.svcCtx.ModelContext != nil {
		model = l.svcCtx.SqlToolsModel
	}
	if model == nil {
		return nil, exceptions.NewInternalServerError(constants.SQL_TOOLS_SCHEMA_QUERY_FAILED, constants.SQL_TOOLS_MYSQL_UNINITIALIZED)
	}
	schemas, err := model.GetTableSchemas(ctx, tableNames)
	if err != nil {
		if l.ZeroLogger != nil {
			l.Errorf("%s: %v", constants.SQL_TOOLS_SCHEMA_QUERY_FAILED, err)
		}
		return nil, exceptions.NewInternalServerError(constants.SQL_TOOLS_SCHEMA_QUERY_FAILED, err.Error())
	}
	return schemas, nil
}

// convertColumnInfo 将 constants.SqlToolsColumnInfo 转换为 types.SqlToolsColumnInfo
func convertColumnInfo(constantsColumns []constants.SqlToolsColumnInfo) []types.SqlToolsColumnInfo {
	if constantsColumns == nil {
		return nil
	}
	result := make([]types.SqlToolsColumnInfo, len(constantsColumns))
	for i, col := range constantsColumns {
		result[i] = types.SqlToolsColumnInfo{
			Name:    col.Name,
			Type:    col.Type,
			Key:     col.Key,
			Comment: col.Comment,
		}
	}
	return result
}
