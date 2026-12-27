package sqlTools

import (
	"context"
	"errors"
	"testing"

	"app/common/constants"
	"app/internal/types"
)

type fakeSqlToolsModel struct {
	schemas   map[string][]constants.SqlToolsColumnInfo
	rowCounts map[string]int64
	countErr  error
	err       error
	gotTables []string
	gotCounts []string
}

// GetTableSchemas 记录查询表名并返回预置表结构或错误
func (f *fakeSqlToolsModel) GetTableSchemas(_ context.Context, tableNames []string) (map[string][]constants.SqlToolsColumnInfo, error) {
	f.gotTables = append([]string(nil), tableNames...)
	if f.err != nil {
		return nil, f.err
	}
	if f.schemas == nil {
		return map[string][]constants.SqlToolsColumnInfo{}, nil
	}
	return f.schemas, nil
}

// CountRows 记录统计表名并返回预置表行数或错误
func (f *fakeSqlToolsModel) CountRows(_ context.Context, tableNames []string) (map[string]int64, error) {
	f.gotCounts = append([]string(nil), tableNames...)
	if f.countErr != nil {
		return nil, f.countErr
	}
	if f.rowCounts == nil {
		return map[string]int64{}, nil
	}
	return f.rowCounts, nil
}

// 验证单表结构从模型动态读取并忽略表名大小写
func TestGetSingleTableSchemaUsesDynamicSchemaModel(t *testing.T) {
	model := &fakeSqlToolsModel{
		schemas: map[string][]constants.SqlToolsColumnInfo{
			"chat_messages": {
				{Name: "client_msg_id", Type: "varchar(64)", Comment: "客户端消息幂等键"},
				{Name: "receiver_seq", Type: "bigint unsigned", Comment: "接收者聊天补发序号"},
			},
		},
		rowCounts: map[string]int64{"chat_messages": 7},
	}
	logic := &SqlToolsGetTablesLogic{schemaModel: model}

	resp, err := logic.getSingleTableSchema("CHAT_MESSAGES")
	if err != nil || len(resp.Data) != 1 || resp.Data[0].Table != "chat_messages" {
		t.Fatalf("单表结构结果不正确: %+v, %v", resp, err)
	}
	if resp.Data[0].RowCount != 7 {
		t.Fatalf("单表行数不正确: %+v", resp.Data[0])
	}
	if len(resp.Data[0].Columns) != 2 || resp.Data[0].Columns[0].Name != "client_msg_id" {
		t.Fatalf("动态表结构列不正确: %+v", resp.Data[0].Columns)
	}
	if len(model.gotTables) != 1 || model.gotTables[0] != "chat_messages" {
		t.Fatalf("模型查询表名不正确: %v", model.gotTables)
	}
	if len(model.gotCounts) != 1 || model.gotCounts[0] != "chat_messages" {
		t.Fatalf("模型统计表名不正确: %v", model.gotCounts)
	}
}

// 验证表结构查询拒绝非白名单表
func TestGetSingleTableSchemaRejectsForbiddenTable(t *testing.T) {
	logic := &SqlToolsGetTablesLogic{schemaModel: &fakeSqlToolsModel{}}
	if _, err := logic.getSingleTableSchema("forbidden"); err == nil {
		t.Fatal("非白名单表应被拒绝")
	}
}

// 验证全部表结构按白名单表名排序返回且包含行数与列信息
func TestSqlToolsGetTablesReturnsSortedWhitelist(t *testing.T) {
	logic := &SqlToolsGetTablesLogic{schemaModel: &fakeSqlToolsModel{
		rowCounts: map[string]int64{"chat_messages": 3},
	}}
	resp, err := logic.SqlToolsGetTables(&types.SqlToolsGetTablesReq{})
	if err != nil {
		t.Fatalf("查询全部表结构失败: %v", err)
	}
	if len(resp.Data) != len(constants.SqlToolsTableWhitelist) {
		t.Fatalf("白名单表数量不正确: %d", len(resp.Data))
	}
	wantOrder := []string{"chat_messages", "realtime_connections", "realtime_user_cursors", "user_notifications"}
	for i, want := range wantOrder {
		if resp.Data[i].Table != want {
			t.Fatalf("第 %d 个表名应为 %s，实际 %s", i, want, resp.Data[i].Table)
		}
		if resp.Data[i].Columns == nil {
			t.Fatalf("第 %d 个表列信息不应为 nil", i)
		}
	}
	if resp.Data[0].RowCount != 3 {
		t.Fatalf("chat_messages 行数应为 3，实际 %d", resp.Data[0].RowCount)
	}
}

// 验证行数统计失败时降级为 -1 且仍返回表结构
func TestSqlToolsGetTablesDegradesRowCountFailure(t *testing.T) {
	logic := &SqlToolsGetTablesLogic{schemaModel: &fakeSqlToolsModel{countErr: errors.New("count down")}}
	resp, err := logic.SqlToolsGetTables(&types.SqlToolsGetTablesReq{Table: "chat_messages"})
	if err != nil {
		t.Fatalf("行数统计失败不应阻断表结构查询: %v", err)
	}
	if len(resp.Data) != 1 || resp.Data[0].RowCount != -1 {
		t.Fatalf("行数统计失败应返回 -1: %+v", resp.Data)
	}
}

// 验证模型查询失败时返回内部错误
func TestGetSingleTableSchemaWrapsModelError(t *testing.T) {
	model := &fakeSqlToolsModel{err: errors.New("mysql down")}
	logic := &SqlToolsGetTablesLogic{schemaModel: model}
	if _, err := logic.getSingleTableSchema("chat_messages"); err == nil {
		t.Fatal("模型查询失败应返回错误")
	}
}
