package rpcserver

import (
	"context"
	"encoding/json"
	"fmt"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/rpcclient"
	"app/internal/logic/sqlTools"
	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/svc"
	"app/internal/types"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/proto"
)

// sqlToolsService 实现 GoZero SQL 工具内部 gRPC 服务，通过函数依赖便于单测注入替身
type sqlToolsService struct {
	sqltoolspb.UnimplementedSqlToolsInternalServiceServer
	getTablesFn func(context.Context, *types.SqlToolsGetTablesReq) (*types.SqlToolsGetTablesResp, error)
	queryFn     func(context.Context, *types.SqlToolsQueryReq) (*types.SqlToolsQueryResp, error)
}

// newSQLToolsService 创建连接生产 logic 的 SQL 工具 gRPC 服务实现
func newSQLToolsService(svcCtx *svc.ServiceContext) *sqlToolsService {
	return &sqlToolsService{
		getTablesFn: func(ctx context.Context, req *types.SqlToolsGetTablesReq) (*types.SqlToolsGetTablesResp, error) {
			return sqlTools.NewSqlToolsGetTablesLogic(ctx, svcCtx).SqlToolsGetTables(req)
		},
		queryFn: func(ctx context.Context, req *types.SqlToolsQueryReq) (*types.SqlToolsQueryResp, error) {
			return sqlTools.NewSqlToolsQueryLogic(ctx, svcCtx).SqlToolsQuery(req)
		},
	}
}

// GetTables 对应 GET /sql-tools/internal/tables，优先读取平铺的 table 查询参数，兼容旧调用方的 body.table，并按 json_name 填充强类型 data 列表
func (s *sqlToolsService) GetTables(ctx context.Context, rpcReq *sqltoolspb.GetTablesRequest) (*sqltoolspb.GetTablesResponse, error) {
	table := rpcReq.GetTable()
	if table == "" && rpcReq.GetBody() != nil {
		table = rpcReq.GetBody().GetTable()
	}
	req := types.SqlToolsGetTablesReq{Table: table}
	resp, err := s.getTablesFn(ctx, &req)
	if err != nil {
		return nil, toGRPCError(err)
	}
	var data any
	if resp != nil {
		data = resp.Data
	}
	out := &sqltoolspb.GetTablesResponse{}
	if err := fillProtoDataField(data, out); err != nil {
		return nil, toGRPCError(err)
	}
	return out, nil
}

// ExecuteQuery 对应 POST /sql-tools/internal/query，读取强类型 body 的 query 与 params
func (s *sqlToolsService) ExecuteQuery(ctx context.Context, rpcReq *sqltoolspb.ExecuteQueryRequest) (*sqltoolspb.ExecuteQueryResponse, error) {
	body := rpcReq.GetBody()
	params := make(map[string]interface{}, len(body.GetParams()))
	for key, value := range body.GetParams() {
		params[key] = value
	}
	req := types.SqlToolsQueryReq{
		Query:  body.GetQuery(),
		Params: params,
	}
	resp, err := s.queryFn(ctx, &req)
	if err != nil {
		return nil, toGRPCError(err)
	}
	var data any
	if resp != nil {
		data = resp.Data
	}
	out := &sqltoolspb.ExecuteQueryResponse{}
	if err := fillProtoDataField(data, out); err != nil {
		return nil, toGRPCError(err)
	}
	return out, nil
}

// fillProtoDataField 将 logic 返回的 data 结构经 JSON 键名转成 map 后按 json_name 填充到响应消息的 data 字段
func fillProtoDataField(data any, msg proto.Message) error {
	raw, err := json.Marshal(map[string]any{"data": data})
	if err != nil {
		return err
	}
	var payload map[string]any
	if err := json.Unmarshal(raw, &payload); err != nil {
		return err
	}
	return rpcclient.MapToProto(payload, msg)
}

// toGRPCError 把业务异常按 HTTP 状态码映射为 gRPC 状态与 [status] message 详情，未预期错误统一 INTERNAL
func toGRPCError(err error) error {
	if err == nil {
		return nil
	}
	if st, ok := status.FromError(err); ok {
		return status.Error(st.Code(), st.Message())
	}
	if be, ok := exceptions.IsBusinessError(err); ok {
		httpCode := be.BusinessCode()
		return status.Error(mapHTTPStatusToGRPC(httpCode), fmt.Sprintf(constants.GRPCStatusDetailFormat, httpCode, be.BusinessMessage()))
	}
	return status.Error(codes.Internal, fmt.Sprintf(constants.GRPCStatusDetailFormat, constants.HttpInternalServerError, constants.GRPCInternalErrorText))
}

// mapHTTPStatusToGRPC 按共享契约把原 HTTP 业务状态码映射为 gRPC 状态码，502 归 INTERNAL 避免误触发回退
func mapHTTPStatusToGRPC(httpCode int) codes.Code {
	switch httpCode {
	case constants.HttpBadRequest:
		return codes.InvalidArgument
	case constants.HttpUnauthorized:
		return codes.Unauthenticated
	case constants.HttpForbidden:
		return codes.PermissionDenied
	case 404:
		return codes.NotFound
	case constants.HttpConflict:
		return codes.AlreadyExists
	case 422:
		return codes.FailedPrecondition
	case constants.HttpTooManyRequests:
		return codes.ResourceExhausted
	case constants.HttpServiceUnavailable:
		return codes.Unavailable
	default:
		return codes.Internal
	}
}
