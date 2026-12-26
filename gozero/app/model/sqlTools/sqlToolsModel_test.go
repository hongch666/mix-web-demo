package sqlTools

import (
	"context"
	"testing"
)

// 验证空表列表直接返回空结果且缺少数据库连接时返回初始化错误
func TestGetTableSchemasHandlesEmptyListAndNilDB(t *testing.T) {
	model := &customSqlToolsModel{}
	schemas, err := model.GetTableSchemas(context.Background(), nil)
	if err != nil || len(schemas) != 0 {
		t.Fatalf("空表列表应返回空映射: %v, %v", schemas, err)
	}
	models := []SqlToolsModel{model, NewSqlToolsModel(nil)}
	for _, item := range models {
		if _, err := item.GetTableSchemas(context.Background(), []string{"chat_messages"}); err == nil {
			t.Fatal("缺少数据库连接时应返回错误")
		}
	}
}
