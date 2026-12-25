package rpcclient

import (
	"encoding/json"
	"math"
	"testing"

	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/rpc/nestjs/logpb"
	springarticlepb "app/internal/rpc/spring/articlepb"
	springuserpb "app/internal/rpc/spring/userpb"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/reflect/protodesc"
	"google.golang.org/protobuf/reflect/protoreflect"
	"google.golang.org/protobuf/reflect/protoregistry"
	"google.golang.org/protobuf/types/descriptorpb"
	"google.golang.org/protobuf/types/dynamicpb"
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

func TestScalarConversionsTableDrivenBranches(t *testing.T) {
	// toBool 覆盖布尔、字符串解析与错误类型
	b, err := toBool(true)
	assert.NoError(t, err)
	assert.True(t, b)
	b, err = toBool("false")
	assert.NoError(t, err)
	assert.False(t, b)
	_, err = toBool("not-bool")
	assert.Error(t, err)
	_, err = toBool(1)
	assert.Error(t, err)

	// toInt64 覆盖全部数值宽度、json.Number、字符串与溢出
	intCases := []struct {
		in      any
		want    int64
		wantErr bool
	}{
		{int(-3), -3, false}, {int8(-4), -4, false}, {int16(5), 5, false}, {int32(6), 6, false}, {int64(7), 7, false},
		{uint(8), 8, false}, {uint8(9), 9, false}, {uint16(10), 10, false}, {uint32(11), 11, false}, {uint64(12), 12, false},
		{uint64(math.MaxInt64) + 1, 0, true}, {float32(3.5), 3, false}, {float64(4.5), 4, false},
		{json.Number("99"), 99, false}, {json.Number("12.5"), 12, false}, {json.Number("abc"), 0, true},
		{"123", 123, false}, {"xyz", 0, true}, {true, 0, true},
	}
	for _, tc := range intCases {
		got, convErr := toInt64(tc.in)
		assert.Equal(t, tc.wantErr, convErr != nil, "toInt64(%v) err=%v", tc.in, convErr)
		if !tc.wantErr {
			assert.Equal(t, tc.want, got)
		}
	}

	u, err := toUint64(42)
	assert.NoError(t, err)
	assert.Equal(t, uint64(42), u)
	_, err = toUint64(-1)
	assert.Error(t, err)
	_, err = toUint64("bad")
	assert.Error(t, err)

	f, err := toFloat64(float64(1.25))
	assert.NoError(t, err)
	assert.Equal(t, 1.25, f)
	f, err = toFloat64(float32(2.5))
	assert.NoError(t, err)
	assert.Equal(t, 2.5, f)
	f, err = toFloat64(json.Number("3.25"))
	assert.NoError(t, err)
	assert.Equal(t, 3.25, f)
	_, err = toFloat64(json.Number("bad"))
	assert.Error(t, err)
	f, err = toFloat64("6.5")
	assert.NoError(t, err)
	assert.Equal(t, 6.5, f)
	_, err = toFloat64("bad")
	assert.Error(t, err)
	f, err = toFloat64(int32(7))
	assert.NoError(t, err)
	assert.Equal(t, float64(7), f)
	_, err = toFloat64(true)
	assert.Error(t, err)

	// scalarToReflect 各 Kind 分支
	strV, err := scalarToReflect(protoreflect.StringKind, "s")
	assert.NoError(t, err)
	assert.Equal(t, "s", strV.String())
	strV, err = scalarToReflect(protoreflect.StringKind, 123)
	assert.NoError(t, err)
	assert.Equal(t, "123", strV.String())
	boolV, err := scalarToReflect(protoreflect.BoolKind, "true")
	assert.NoError(t, err)
	assert.True(t, boolV.Bool())
	_, err = scalarToReflect(protoreflect.BoolKind, 1)
	assert.Error(t, err)
	i32V, err := scalarToReflect(protoreflect.Int32Kind, 9)
	assert.NoError(t, err)
	assert.Equal(t, int64(9), i32V.Int())
	_, err = scalarToReflect(protoreflect.Int32Kind, "bad")
	assert.Error(t, err)
	i64V, err := scalarToReflect(protoreflect.Sint64Kind, "99")
	assert.NoError(t, err)
	assert.Equal(t, int64(99), i64V.Int())
	u32V, err := scalarToReflect(protoreflect.Uint32Kind, 8)
	assert.NoError(t, err)
	assert.Equal(t, uint64(8), u32V.Uint())
	_, err = scalarToReflect(protoreflect.Fixed32Kind, "bad")
	assert.Error(t, err)
	u64V, err := scalarToReflect(protoreflect.Fixed64Kind, 7)
	assert.NoError(t, err)
	assert.Equal(t, uint64(7), u64V.Uint())
	f32V, err := scalarToReflect(protoreflect.FloatKind, "1.5")
	assert.NoError(t, err)
	assert.Equal(t, float32(1.5), float32(f32V.Float()))
	_, err = scalarToReflect(protoreflect.FloatKind, true)
	assert.Error(t, err)
	f64V, err := scalarToReflect(protoreflect.DoubleKind, 2.25)
	assert.NoError(t, err)
	assert.Equal(t, 2.25, f64V.Float())
	_, err = scalarToReflect(protoreflect.DoubleKind, true)
	assert.Error(t, err)
	enumV, err := scalarToReflect(protoreflect.EnumKind, int32(3))
	assert.NoError(t, err)
	assert.Equal(t, protoreflect.EnumNumber(3), enumV.Enum())
	_, err = scalarToReflect(protoreflect.EnumKind, "bad")
	assert.Error(t, err)
	_, err = scalarToReflect(protoreflect.BytesKind, []byte("x"))
	assert.Error(t, err)
}

func buildTestMsgDesc(t *testing.T, fileName, msgName string, fields []*descriptorpb.FieldDescriptorProto, deps ...string) protoreflect.MessageDescriptor {
	t.Helper()
	fd, err := protodesc.NewFile(&descriptorpb.FileDescriptorProto{
		Name:       proto.String(fileName),
		Package:    proto.String("dyn"),
		Syntax:     proto.String("proto3"),
		Dependency: deps,
		MessageType: []*descriptorpb.DescriptorProto{{
			Name:  proto.String(msgName),
			Field: fields,
		}},
	}, protoregistry.GlobalFiles)
	require.NoError(t, err)
	return fd.Messages().ByName(protoreflect.Name(msgName))
}

func scalarField(name string, num int32, typ descriptorpb.FieldDescriptorProto_Type) *descriptorpb.FieldDescriptorProto {
	return &descriptorpb.FieldDescriptorProto{
		Name: proto.String(name), JsonName: proto.String(name), Number: proto.Int32(num),
		Label: descriptorpb.FieldDescriptorProto_LABEL_OPTIONAL.Enum(), Type: typ.Enum(),
	}
}

func TestSingleReflectAndResponseItemCountAllKinds(t *testing.T) {
	sf := buildTestMsgDesc(t, "scalars_dyn_test.proto", "Scalars", []*descriptorpb.FieldDescriptorProto{
		scalarField("f_bool", 1, descriptorpb.FieldDescriptorProto_TYPE_BOOL),
		scalarField("f_str", 2, descriptorpb.FieldDescriptorProto_TYPE_STRING),
		scalarField("f_i64", 3, descriptorpb.FieldDescriptorProto_TYPE_INT64),
		scalarField("f_u64", 4, descriptorpb.FieldDescriptorProto_TYPE_UINT64),
		scalarField("f_f64", 5, descriptorpb.FieldDescriptorProto_TYPE_DOUBLE),
		{
			Name: proto.String("f_msg"), JsonName: proto.String("fMsg"), Number: proto.Int32(6),
			Label: descriptorpb.FieldDescriptorProto_LABEL_OPTIONAL.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_MESSAGE.Enum(),
			TypeName: proto.String(".google.protobuf.Value"),
		},
	}, "google/protobuf/struct.proto").Fields()

	assert.Equal(t, true, singleReflectToAny(sf.ByNumber(1), protoreflect.ValueOfBool(true)))
	assert.Equal(t, "abc", singleReflectToAny(sf.ByNumber(2), protoreflect.ValueOfString("abc")))
	assert.Equal(t, int64(-5), singleReflectToAny(sf.ByNumber(3), protoreflect.ValueOfInt64(-5)))
	assert.Equal(t, uint64(5), singleReflectToAny(sf.ByNumber(4), protoreflect.ValueOfUint64(5)))
	assert.Equal(t, float64(1.5), singleReflectToAny(sf.ByNumber(5), protoreflect.ValueOfFloat64(1.5)))

	msgFd := sf.ByNumber(6)
	assert.Equal(t, "ok", singleReflectToAny(msgFd, protoreflect.ValueOfMessage(structpb.NewStringValue("ok").ProtoReflect())))
	lv, err := structpb.NewList([]any{"a"})
	require.NoError(t, err)
	assert.Equal(t, []any{"a"}, singleReflectToAny(msgFd, protoreflect.ValueOfMessage(structpb.NewListValue(lv).ProtoReflect())))
	stMsg, err := structpb.NewStruct(map[string]any{"k": "v"})
	require.NoError(t, err)
	st := structpb.NewStructValue(stMsg)
	assert.Equal(t, map[string]any{"k": "v"}, singleReflectToAny(msgFd, protoreflect.ValueOfMessage(st.ProtoReflect())))
	plainMsg := &sqltoolspb.GetTablesResponse{Data: []*sqltoolspb.GetTablesDataItem{{Table: "t"}}}
	assert.Contains(t, singleReflectToAny(msgFd, protoreflect.ValueOfMessage(plainMsg.ProtoReflect())), "data")

	// 子消息字段名不含下划线时 ProtoToMap 直接输出 table 键，单独验证 map 结构分支
	subFd := buildTestMsgDesc(t, "submsg_dyn_test.proto", "Sub", []*descriptorpb.FieldDescriptorProto{
		scalarField("name", 1, descriptorpb.FieldDescriptorProto_TYPE_STRING),
	})
	subDyn := dynamicpb.NewMessage(subFd)
	subDyn.Set(subFd.Fields().ByName("name"), protoreflect.ValueOfString("n1"))
	assert.Equal(t, map[string]any{"name": "n1"}, singleReflectToAny(msgFd, protoreflect.ValueOfMessage(subDyn.ProtoReflect())))

	// normalizeComposite 各类型分支：map[string]any、[]any、字符串键 typed map、非字符串键 map、slice、[]byte 与标量
	assert.Nil(t, normalizeComposite(nil))
	m := normalizeComposite(map[string]any{"x": []any{"a", "b"}}).(map[string]any)
	assert.Equal(t, []any{"a", "b"}, m["x"])
	assert.Equal(t, map[string]any{"k": int(1)}, normalizeComposite(map[string]int{"k": 1}))
	nonStrKey := map[int]string{1: "v"}
	assert.Equal(t, nonStrKey, normalizeComposite(nonStrKey))
	assert.Equal(t, []any{1, 2}, normalizeComposite([]int{1, 2}))
	b := []byte("raw")
	assert.Equal(t, b, normalizeComposite(b))
	assert.Equal(t, "plain", normalizeComposite("plain"))

	// listValueToAny 与 structFieldsToMap 的 nil 边界
	assert.Equal(t, []any{}, listValueToAny(nil))
	assert.Equal(t, map[string]any{}, structFieldsToMap(nil))
	assert.Nil(t, structValueToAny(nil))

	// ResponseItemCount 覆盖 data 列表、data 子消息列表、无列表子消息、标量 data 与顶层列表
	listData := dynamicpb.NewMessage(buildTestMsgDesc(t, "resp_list_data.proto", "ListData", []*descriptorpb.FieldDescriptorProto{
		{
			Name: proto.String("data"), JsonName: proto.String("data"), Number: proto.Int32(1),
			Label: descriptorpb.FieldDescriptorProto_LABEL_REPEATED.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_STRING.Enum(),
		},
	}))
	listFd := listData.Descriptor().Fields().ByName("data")
	listData.Mutable(listFd).List().Append(protoreflect.ValueOfString("a"))
	assert.Equal(t, 1, ResponseItemCount(listData))

	fd, err := protodesc.NewFile(&descriptorpb.FileDescriptorProto{
		Name: proto.String("resp_pair_test.proto"), Package: proto.String("dyn"), Syntax: proto.String("proto3"),
		MessageType: []*descriptorpb.DescriptorProto{
			{
				Name: proto.String("SubList"),
				Field: []*descriptorpb.FieldDescriptorProto{{
					Name: proto.String("items"), JsonName: proto.String("items"), Number: proto.Int32(1),
					Label: descriptorpb.FieldDescriptorProto_LABEL_REPEATED.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_STRING.Enum(),
				}},
			},
			{
				Name: proto.String("SubScalar"),
				Field: []*descriptorpb.FieldDescriptorProto{
					scalarField("name", 1, descriptorpb.FieldDescriptorProto_TYPE_STRING),
				},
			},
			{
				Name: proto.String("RespList"),
				Field: []*descriptorpb.FieldDescriptorProto{{
					Name: proto.String("data"), JsonName: proto.String("data"), Number: proto.Int32(1),
					Label: descriptorpb.FieldDescriptorProto_LABEL_OPTIONAL.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_MESSAGE.Enum(),
					TypeName: proto.String(".dyn.SubList"),
				}},
			},
			{
				Name: proto.String("RespScalar"),
				Field: []*descriptorpb.FieldDescriptorProto{{
					Name: proto.String("data"), JsonName: proto.String("data"), Number: proto.Int32(1),
					Label: descriptorpb.FieldDescriptorProto_LABEL_OPTIONAL.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_MESSAGE.Enum(),
					TypeName: proto.String(".dyn.SubScalar"),
				}},
			},
		},
	}, protoregistry.GlobalFiles)
	require.NoError(t, err)

	subListDesc := fd.Messages().ByName("SubList")
	subListMsg := dynamicpb.NewMessage(subListDesc)
	subListMsg.Mutable(subListDesc.Fields().ByName("items")).List().Append(protoreflect.ValueOfString("x"))

	respListDesc := fd.Messages().ByName("RespList")
	respWithList := dynamicpb.NewMessage(respListDesc)
	respWithList.Set(respListDesc.Fields().ByName("data"), protoreflect.ValueOfMessage(subListMsg.ProtoReflect()))
	assert.Equal(t, 1, ResponseItemCount(respWithList))
	assert.Equal(t, 0, ResponseItemCount(dynamicpb.NewMessage(respListDesc)), "未设置 presence 消息 data 返回 0")

	scalarSubDesc := fd.Messages().ByName("SubScalar")
	scalarSubMsg := dynamicpb.NewMessage(scalarSubDesc)
	scalarSubMsg.Set(scalarSubDesc.Fields().ByName("name"), protoreflect.ValueOfString("v"))
	scalarSubRespDesc := fd.Messages().ByName("RespScalar")
	scalarSubResp := dynamicpb.NewMessage(scalarSubRespDesc)
	scalarSubResp.Set(scalarSubRespDesc.Fields().ByName("data"), protoreflect.ValueOfMessage(scalarSubMsg.ProtoReflect()))
	assert.Equal(t, 1, ResponseItemCount(scalarSubResp), "无列表字段的 data 子消息返回 1")

	scalarData := dynamicpb.NewMessage(buildTestMsgDesc(t, "resp_scalar_data.proto", "ScalarData", []*descriptorpb.FieldDescriptorProto{
		scalarField("data", 1, descriptorpb.FieldDescriptorProto_TYPE_STRING),
	}))
	assert.Equal(t, 1, ResponseItemCount(scalarData))

	topList := dynamicpb.NewMessage(buildTestMsgDesc(t, "resp_top_list.proto", "TopList", []*descriptorpb.FieldDescriptorProto{
		{
			Name: proto.String("rows"), JsonName: proto.String("rows"), Number: proto.Int32(1),
			Label: descriptorpb.FieldDescriptorProto_LABEL_REPEATED.Enum(), Type: descriptorpb.FieldDescriptorProto_TYPE_STRING.Enum(),
		},
	}))
	topList.Mutable(topList.Descriptor().Fields().ByName("rows")).List().Append(protoreflect.ValueOfString("r"))
	assert.Equal(t, 1, ResponseItemCount(topList))
}
