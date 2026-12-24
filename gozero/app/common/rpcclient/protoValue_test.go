package rpcclient

import (
	"encoding/json"
	"testing"

	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/rpc/nestjs/logpb"
	springarticlepb "app/internal/rpc/spring/articlepb"
	springuserpb "app/internal/rpc/spring/userpb"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/types/known/structpb"
)

func TestProtoValueExecuteQueryRowCountAndListValueRoundTrip(t *testing.T) {
	bigRowCount := int64(9007199254740993)
	input := map[string]any{
		"data": map[string]any{
			"columns":  []string{"id", "name"},
			"rowCount": bigRowCount,
			"rows":     [][]string{{"1", "go"}, {"2", "grpc"}},
		},
	}
	resp := &sqltoolspb.ExecuteQueryResponse{}
	require.NoError(t, MapToProto(input, resp))
	require.NotNil(t, resp.Data)
	assert.Equal(t, bigRowCount, resp.Data.RowCount)
	require.Len(t, resp.Data.Rows, 2)
	assert.Equal(t, "1", resp.Data.Rows[0].Values[0].GetStringValue())
	assert.Equal(t, "grpc", resp.Data.Rows[1].Values[1].GetStringValue())
}

func TestProtoValueWKTAndRowsContent(t *testing.T) {
	input := map[string]any{
		"data": map[string]any{
			"columns":  []any{"id", "name"},
			"rowCount": int64(2),
			"rows":     []any{[]any{"1", "go"}, []any{"2", "grpc"}},
		},
	}
	resp := &sqltoolspb.ExecuteQueryResponse{}
	require.NoError(t, MapToProto(input, resp))
	require.NotNil(t, resp.Data)
	assert.Equal(t, int64(2), resp.Data.RowCount)
	assert.Equal(t, []string{"id", "name"}, resp.Data.Columns)
	require.Len(t, resp.Data.Rows, 2)
	require.Len(t, resp.Data.Rows[0].Values, 2)
	assert.Equal(t, "1", resp.Data.Rows[0].Values[0].GetStringValue())
	assert.Equal(t, "grpc", resp.Data.Rows[1].Values[1].GetStringValue())

	out := ProtoToMap(resp)
	dataMap, ok := out["data"].(map[string]any)
	require.True(t, ok)
	_, hasSnake := dataMap["row_count"]
	assert.False(t, hasSnake, "输出 map 键必须使用 json_name rowCount")
	_, ok = dataMap["rowCount"].(int64)
	assert.True(t, ok, "int64 标量转换后必须保持 int64 类型")
	assert.Equal(t, int64(2), dataMap["rowCount"])
	rows, ok := dataMap["rows"].([]any)
	require.True(t, ok)
	assert.Len(t, rows, 2)
	row0 := rows[0].([]any)
	assert.Equal(t, "go", row0[1])

	// proto 字段名 row_count 作为输入键也应回退命中
	byProtoName := &sqltoolspb.ExecuteQueryResponse{}
	require.NoError(t, MapToProto(map[string]any{
		"data": map[string]any{"row_count": 7},
	}, byProtoName))
	assert.Equal(t, int64(7), byProtoName.Data.RowCount)
}

func TestProtoValueLargeInt64PrecisionPreserved(t *testing.T) {
	largeID := int64(9007199254740993)
	msg := &springarticlepb.Article{Id: &largeID}
	m := ProtoToMap(msg)
	got, ok := m["id"].(int64)
	require.True(t, ok)
	assert.Equal(t, largeID, got)

	raw, err := json.Marshal(m)
	require.NoError(t, err)
	var decoded struct {
		ID int64 `json:"id"`
	}
	require.NoError(t, json.Unmarshal(raw, &decoded))
	assert.Equal(t, largeID, decoded.ID)
}

func TestProtoValueMapStringStringAndOptionalPresence(t *testing.T) {
	msg := &sqltoolspb.GozeroSqlToolsInternalQueryPostRequest{}
	require.NoError(t, MapToProto(map[string]any{
		"query":  "SELECT * FROM t WHERE a = :a",
		"params": map[string]string{"a": "7", "b": "8"},
	}, msg))
	assert.Equal(t, map[string]string{"a": "7", "b": "8"}, msg.Params)
	out := ProtoToMap(msg)
	paramsOut := out["params"].(map[string]any)
	assert.Equal(t, "7", paramsOut["a"])

	// optional string 指针 presence：显式空串与未设置区分
	body := &sqltoolspb.GozeroSqlToolsInternalTablesGetRequest{}
	require.NoError(t, MapToProto(map[string]any{"table": nil}, body))
	assert.Nil(t, body.Table)
	assert.NotContains(t, ProtoToMap(body), "table")

	require.NoError(t, MapToProto(map[string]any{"table": ""}, body))
	require.NotNil(t, body.Table)
	assert.Equal(t, "", *body.Table)
	emptyOut := ProtoToMap(body)
	v, has := emptyOut["table"]
	assert.True(t, has)
	assert.Equal(t, "", v)

	page := int64(0)
	req := &springarticlepb.GetPublishedArticlesRequest{}
	require.NoError(t, MapToProto(map[string]any{"page": page, "size": int64(10)}, req))
	require.NotNil(t, req.Page)
	assert.Equal(t, int64(0), *req.Page)
	require.NotNil(t, req.Size)
	_, hasSize := ProtoToMap(req)["size"]
	assert.True(t, hasSize)

	unsetPage := &springarticlepb.GetPublishedArticlesRequest{}
	assert.NotContains(t, ProtoToMap(unsetPage), "page")

	// optional bool 显式 false 不能被误判为未设置
	adminFalse := false
	adminResp := &springuserpb.IsAdminUserResponse{Data: &adminFalse}
	adminOut := ProtoToMap(adminResp)
	av, has := adminOut["data"]
	assert.True(t, has)
	assert.Equal(t, false, av)
	emptyAdmin := ProtoToMap(&springuserpb.IsAdminUserResponse{})
	assert.NotContains(t, emptyAdmin, "data")
}

func TestProtoValueMapStringValueNestedTypesRoundTrip(t *testing.T) {
	content := map[string]any{
		"nil_val":    nil,
		"bool_val":   true,
		"str_val":    "hello",
		"int_val":    int64(123456),
		"float_val":  3.25,
		"nested_map": map[string]any{"k1": []any{int64(1), nil, "two"}, "k2": false},
		"nested_lst": [][]string{{"a", "b"}, {"c"}},
	}
	// 通过 JSON 往返模拟序列化后的通用 map 输入
	rawJSON, err := json.Marshal(map[string]any{"content": content, "_id": "mongo-1", "action": "insert"})
	require.NoError(t, err)
	var generic map[string]any
	require.NoError(t, json.Unmarshal(rawJSON, &generic))

	item := &logpb.SyncArticleLogsDataListItem{}
	require.NoError(t, MapToProto(generic, item))
	require.Len(t, item.Content, len(content))
	require.NotNil(t, item.Content["nil_val"])
	assert.EqualValues(t, 0, item.Content["nil_val"].GetNullValue())
	assert.True(t, item.Content["bool_val"].GetBoolValue())
	assert.Equal(t, "hello", item.Content["str_val"].GetStringValue())
	assert.Equal(t, float64(123456), item.Content["int_val"].GetNumberValue())
	require.NotNil(t, item.MongoId)
	assert.Equal(t, "mongo-1", *item.MongoId)

	out := ProtoToMap(item)
	assert.Equal(t, "mongo-1", out["_id"], "json_name=_id 必须优先作为输出键")
	_, hasMongoField := out["mongo_id"]
	assert.False(t, hasMongoField)
	outContent, ok := out["content"].(map[string]any)
	require.True(t, ok)
	assert.Contains(t, outContent, "nil_val")
	assert.Nil(t, outContent["nil_val"])
	assert.Equal(t, true, outContent["bool_val"])
	assert.Equal(t, "hello", outContent["str_val"])
	assert.Equal(t, int64(123456), outContent["int_val"])
	assert.Equal(t, 3.25, outContent["float_val"])
	nm := outContent["nested_map"].(map[string]any)
	nl := nm["k1"].([]any)
	assert.Equal(t, int64(1), nl[0])
	assert.Nil(t, nl[1])
	assert.Equal(t, false, nm["k2"])
	assert.Equal(t, []any{[]any{"a", "b"}, []any{"c"}}, outContent["nested_lst"])

	// proto 字段名 mongo_id 输入回退兼容
	byFieldName := &logpb.SyncArticleLogsDataListItem{}
	require.NoError(t, MapToProto(map[string]any{"mongo_id": "id-2"}, byFieldName))
	require.NotNil(t, byFieldName.MongoId)
	assert.Equal(t, "id-2", *byFieldName.MongoId)
}

func TestProtoValueNestedMessagesAndRepeated(t *testing.T) {
	// 嵌套 message Body + repeated int64 与 repeated message 及内联 message
	req := &springuserpb.GetUsersByIdsRequest{}
	require.NoError(t, MapToProto(map[string]any{"body": map[string]any{"ids": []int64{5, 6}}}, req))
	require.NotNil(t, req.Body)
	assert.Equal(t, []int64{5, 6}, req.Body.Ids)
	out := ProtoToMap(req)
	idsOut := out["body"].(map[string]any)["ids"].([]any)
	assert.Equal(t, []any{int64(5), int64(6)}, idsOut)

	tables := &sqltoolspb.GetTablesResponse{}
	require.NoError(t, MapToProto(map[string]any{
		"data": []any{
			map[string]any{
				"table": "chat_messages",
				"columns": []any{
					map[string]any{"name": "id", "type": "bigint", "comment": "主键", "key": "PRI"},
				},
			},
		},
	}, tables))
	require.Len(t, tables.Data, 1)
	assert.Equal(t, "chat_messages", tables.Data[0].Table)
	require.Len(t, tables.Data[0].Columns, 1)
	assert.Equal(t, "bigint", tables.Data[0].Columns[0].Type)
	tOut := ProtoToMap(tables)
	dataList := tOut["data"].([]any)
	require.Len(t, dataList, 1)
	assert.Equal(t, "chat_messages", dataList[0].(map[string]any)["table"])
	assert.Equal(t, 1, ResponseItemCount(tables))
	assert.Equal(t, 0, ResponseItemCount(&sqltoolspb.GetTablesResponse{}))

	// 空 repeated 字段输出非 nil []any 而非缺失或 nil
	emptyTables := ProtoToMap(&sqltoolspb.GetTablesResponse{})
	et, ok := emptyTables["data"].([]any)
	require.True(t, ok)
	assert.NotNil(t, et)
	assert.Len(t, et, 0)
}

func TestProtoValueWellKnownTypesDirectFillAndErrors(t *testing.T) {
	v := &structpb.Value{}
	require.NoError(t, fillMessageFromAny(v.ProtoReflect(), map[string]any{"a": []string{"x", "y"}, "b": int32(2)}))
	assert.Equal(t, "x", v.AsInterface().(map[string]any)["a"].([]any)[0])
	assert.Equal(t, float64(2), v.AsInterface().(map[string]any)["b"])
	assert.Equal(t, int64(2), structValueToAny(v.GetStructValue().Fields["b"]))

	lv := &structpb.ListValue{}
	require.NoError(t, fillMessageFromAny(lv.ProtoReflect(), [][]string{{"r1"}, {"r2", "c2"}}))
	assert.Len(t, lv.Values, 2)
	assert.Equal(t, "c2", lv.Values[1].GetListValue().Values[1].GetStringValue())

	st := &structpb.Struct{}
	require.NoError(t, fillMessageFromAny(st.ProtoReflect(), map[string]any{"n": 1.5, "nil": nil}))
	assert.Equal(t, float64(1.5), st.Fields["n"].GetNumberValue())
	assert.NotNil(t, st.Fields["nil"])

	// 错误分支：类型不匹配与非 slice 传入 repeated 字段返回错误
	require.Error(t, MapToProto(map[string]any{"params": "bad"}, &sqltoolspb.GozeroSqlToolsInternalQueryPostRequest{}))
	require.Error(t, MapToProto(map[string]any{"columns": "bad"}, &sqltoolspb.ExecuteQueryData{}))
	require.Error(t, MapToProto(map[string]any{"rowCount": "bad"}, &sqltoolspb.ExecuteQueryData{}))
	assert.Nil(t, ProtoToMap(nil))
	require.NoError(t, MapToProto(nil, nil))
	var _ proto.Message = v
}
