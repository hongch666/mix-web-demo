package rpcserver

import (
	"context"
	"errors"
	"strconv"
	"testing"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/rpcclient"
	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/types"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

func TestSQLToolsServiceGetTablesAndExecuteQueryContract(t *testing.T) {
	var gotTableReq *types.SqlToolsGetTablesReq
	var gotQueryReq *types.SqlToolsQueryReq
	svcImpl := &sqlToolsService{
		getTablesFn: func(ctx context.Context, req *types.SqlToolsGetTablesReq) (*types.SqlToolsGetTablesResp, error) {
			gotTableReq = req
			return &types.SqlToolsGetTablesResp{Data: []types.SqlToolsTableInfo{{
				Table:    req.Table,
				RowCount: 2,
				Columns:  []types.SqlToolsColumnInfo{{Name: "id", Type: "bigint", Key: "PRI", Comment: "主键"}},
			}}}, nil
		},
		queryFn: func(ctx context.Context, req *types.SqlToolsQueryReq) (*types.SqlToolsQueryResp, error) {
			gotQueryReq = req
			if req.Query == "BAD_QUERY" {
				return nil, exceptions.NewBadRequestErrorSame("非法查询")
			}
			return &types.SqlToolsQueryResp{Data: types.SqlToolsQueryResult{
				Columns:  []string{"n"},
				Rows:     [][]string{{"1"}},
				RowCount: 1,
			}}, nil
		},
	}

	// GetTables 优先读取平铺的 table 查询参数，并直出含 row_count 与 columns 的 typed data 列表
	tableName := "chat_messages"
	resp, err := svcImpl.GetTables(context.Background(), &sqltoolspb.GetTablesRequest{Table: &tableName})
	assert.NoError(t, err)
	assert.Equal(t, "chat_messages", gotTableReq.Table)
	require.Len(t, resp.Data, 1)
	assert.Equal(t, "chat_messages", resp.Data[0].Table)
	assert.Equal(t, int64(2), resp.Data[0].RowCount)
	require.Len(t, resp.Data[0].Columns, 1)
	assert.Equal(t, "id", resp.Data[0].Columns[0].Name)
	assert.Equal(t, "PRI", resp.Data[0].Columns[0].Key)
	tablesM := rpcclient.ProtoToMap(resp)["data"].([]any)
	assert.Len(t, tablesM, 1)
	assert.Equal(t, "chat_messages", tablesM[0].(map[string]any)["table"])
	assert.Equal(t, int64(2), tablesM[0].(map[string]any)["row_count"])
	_, hasNestedData := tablesM[0].(map[string]any)["data"]
	assert.False(t, hasNestedData)

	// 兼容旧调用方：未传平铺 table 时回退读取 body.table
	resp, err = svcImpl.GetTables(context.Background(), &sqltoolspb.GetTablesRequest{
		Body: &sqltoolspb.GozeroSqlToolsInternalTablesGetRequest{Table: &tableName},
	})
	assert.NoError(t, err)
	assert.Equal(t, "chat_messages", gotTableReq.Table)
	assert.Len(t, resp.Data, 1)

	// 空请求视为表名为空交原 logic 处理，不报错
	_, err = svcImpl.GetTables(context.Background(), &sqltoolspb.GetTablesRequest{})
	assert.NoError(t, err)
	assert.Empty(t, gotTableReq.Table)

	// ExecuteQuery 直接读取强类型 body 的 query 与 params，typed data 的 RowCount 映射自 json_name rowCount
	qResp, err := svcImpl.ExecuteQuery(context.Background(), &sqltoolspb.ExecuteQueryRequest{
		Body: &sqltoolspb.GozeroSqlToolsInternalQueryPostRequest{
			Query: "SELECT :a", Params: map[string]string{"a": "7"},
		},
	})
	assert.NoError(t, err)
	assert.Equal(t, "SELECT :a", gotQueryReq.Query)
	assert.Equal(t, map[string]interface{}{"a": "7"}, gotQueryReq.Params)
	require.NotNil(t, qResp.Data)
	assert.Equal(t, int64(1), qResp.Data.RowCount)
	assert.Equal(t, int64(1), rpcclient.ProtoToMap(qResp)["data"].(map[string]any)["rowCount"])
	require.Len(t, qResp.Data.Rows, 1)
	assert.Equal(t, "1", qResp.Data.Rows[0].Values[0].GetStringValue())

	// 空 body 与 logic 业务错误保持原 toGRPCError 错误映射
	_, err = svcImpl.ExecuteQuery(context.Background(), &sqltoolspb.ExecuteQueryRequest{})
	assert.NoError(t, err)
	assert.Equal(t, "", gotQueryReq.Query)

	_, err = svcImpl.ExecuteQuery(context.Background(), &sqltoolspb.ExecuteQueryRequest{
		Body: &sqltoolspb.GozeroSqlToolsInternalQueryPostRequest{Query: "BAD_QUERY"},
	})
	assert.Equal(t, codes.InvalidArgument, status.Code(err))
	assert.Contains(t, status.Convert(err).Message(), "[400]")
}

func TestGRPCErrorMappingAndNoInternalLeak(t *testing.T) {
	cases := []struct {
		httpStatus int
		wantCode   codes.Code
	}{
		{400, codes.InvalidArgument},
		{401, codes.Unauthenticated},
		{403, codes.PermissionDenied},
		{404, codes.NotFound},
		{409, codes.AlreadyExists},
		{422, codes.FailedPrecondition},
		{429, codes.ResourceExhausted},
		{503, codes.Unavailable},
		{502, codes.Internal},
		{500, codes.Internal},
	}
	for _, tc := range cases {
		be := exceptions.NewBusinessError(tc.httpStatus, "业务提示", "internal sensitive detail")
		err := toGRPCError(be)
		assert.Equal(t, tc.wantCode, status.Code(err))
		assert.Contains(t, status.Convert(err).Message(), "["+strconv.Itoa(tc.httpStatus)+"] ")
		assert.NotContains(t, status.Convert(err).Message(), "internal sensitive detail")
	}

	// 未预期错误不泄露内部 SQL 或密钥细节
	err := toGRPCError(errors.New("pq: password authentication failed for user root"))
	assert.Equal(t, codes.Internal, status.Code(err))
	assert.Equal(t, "[500] "+constants.GRPCInternalErrorText, status.Convert(err).Message())

	// 已是 gRPC status 错误直接保留
	rawStatus := status.Error(codes.DeadlineExceeded, "slow")
	assert.Equal(t, codes.DeadlineExceeded, status.Code(toGRPCError(rawStatus)))
	assert.NoError(t, toGRPCError(nil))
}
