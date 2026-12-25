package fastapiClient

import (
	"context"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/internal/rpc/fastapi/searchpb"
	"app/model/search"
)

// GRPCConfig gRPC 客户端开关、超时、访问日志与回退参数
type GRPCConfig struct {
	Enabled        bool
	FallbackHTTP   bool
	Timeout        time.Duration
	AccessLog      bool
	MaxMessageSize int
}

// ConfigureGRPC 设置 FastAPI 客户端的 gRPC 调用参数，默认不调用本方法时保持纯 HTTP
func (c *FastapiClient) ConfigureGRPC(cfg GRPCConfig) {
	if c == nil {
		return
	}
	if c.rpcClient == nil {
		c.rpcClient = rpcclient.NewClient(rpcclient.Config{
			Discovery:         c.namingClient,
			Logger:            c.logger,
			ServiceName:       constants.InternalTokenServiceName,
			TargetServiceName: c.serviceName,
		})
	}
	c.rpcClient.Configure(rpcclient.Config{
		Enabled:        cfg.Enabled,
		FallbackHTTP:   cfg.FallbackHTTP,
		Timeout:        cfg.Timeout,
		AccessLog:      cfg.AccessLog,
		MaxMessageSize: cfg.MaxMessageSize,
	})
}

// enhanceGraphGRPC 通过 gRPC 调用图谱增强并组装与原 HTTP 相同的 Data 结构
func (c *FastapiClient) enhanceGraphGRPC(ctx context.Context, req *GraphEnhanceRequest) (client.Result, error) {
	var resp searchpb.EnhanceGraphResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, searchpb.SearchInternalService_EnhanceGraph_FullMethodName, &searchpb.EnhanceGraphRequest{
		UserId:          req.UserID,
		Keyword:         req.Keyword,
		ArticleIds:      req.ArticleIDs,
		CategoryName:    req.CategoryName,
		SubCategoryName: req.SubCategoryName,
		Tags:            req.Tags,
		Limit:           int32(req.Limit),
		Mode:            req.Mode,
	}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return client.Result{}, err
	}
	items := make([]any, 0, len(resp.Items))
	for _, it := range resp.Items {
		relations := make([]any, 0, len(it.Relations))
		for _, rel := range it.Relations {
			relations = append(relations, map[string]any{
				"type":   rel.Type,
				"name":   rel.Name,
				"score":  rel.Score,
				"reason": rel.Reason,
			})
		}
		items = append(items, map[string]any{
			"article_id":    it.ArticleId,
			"graph_score":   it.GraphScore,
			"reason":        it.Reason,
			"relations":     relations,
			"matched_tags":  stringsToAnySlice(it.MatchedTags),
			"matched_paths": stringsToAnySlice(it.MatchedPaths),
		})
	}
	return client.Result{Code: 200, Msg: constants.RESULT_SUCCESS, Data: map[string]any{"items": items}}, nil
}

// enhanceVectorGRPC 通过 gRPC 调用向量增强并组装与原 HTTP 相同的 Data 结构
func (c *FastapiClient) enhanceVectorGRPC(ctx context.Context, req *VectorEnhanceRequest) (client.Result, error) {
	var resp searchpb.EnhanceVectorResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, searchpb.SearchInternalService_EnhanceVector_FullMethodName, &searchpb.EnhanceVectorRequest{
		UserId:          req.UserID,
		Keyword:         req.Keyword,
		ArticleIds:      req.ArticleIDs,
		CategoryName:    req.CategoryName,
		SubCategoryName: req.SubCategoryName,
		Tags:            req.Tags,
		Limit:           int32(req.Limit),
		TopK:            int32(req.TopK),
		Mode:            req.Mode,
	}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return client.Result{}, err
	}
	items := make([]any, 0, len(resp.Items))
	for _, it := range resp.Items {
		chunks := make([]any, 0, len(it.MatchedChunks))
		for _, chunk := range it.MatchedChunks {
			chunks = append(chunks, map[string]any{
				"article_id":  chunk.ArticleId,
				"title":       chunk.Title,
				"chunk_index": int64(chunk.ChunkIndex),
				"score":       chunk.Score,
				"content":     chunk.Content,
			})
		}
		items = append(items, map[string]any{
			"article_id":     it.ArticleId,
			"vector_score":   it.VectorScore,
			"reason":         it.Reason,
			"matched_chunks": chunks,
		})
	}
	return client.Result{Code: 200, Msg: constants.RESULT_SUCCESS, Data: map[string]any{"items": items}}, nil
}

// stringsToAnySlice 将字符串列表转成 []any 以对齐 JSON 反序列化后的元素容器类型
func stringsToAnySlice(values []string) []any {
	out := make([]any, 0, len(values))
	for _, v := range values {
		out = append(out, v)
	}
	return out
}

// searchWeightsGRPC 通过 gRPC 拉取搜索权重并复用原解析校验逻辑
func (c *FastapiClient) searchWeightsGRPC(ctx context.Context) (search.SearchWeights, error) {
	var resp searchpb.GetSearchWeightsResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, searchpb.SearchInternalService_GetSearchWeights_FullMethodName, &searchpb.GetSearchWeightsRequest{}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return search.SearchWeights{}, err
	}
	items := make([]any, 0, len(resp.Weights))
	for _, w := range resp.Weights {
		items = append(items, map[string]any{
			"key":         w.Key,
			"value":       w.Value,
			"description": w.Description,
		})
	}
	return parseSearchWeights(map[string]any{"weights": items})
}

// searchScriptGRPC 通过 gRPC 拉取 ES 搜索脚本并复用原解析校验逻辑
func (c *FastapiClient) searchScriptGRPC(ctx context.Context) (search.SearchScript, error) {
	var resp searchpb.GetSearchScriptResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, searchpb.SearchInternalService_GetSearchScript_FullMethodName, &searchpb.GetSearchScriptRequest{}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return search.SearchScript{}, err
	}
	return parseSearchScript(map[string]any{"es_script": resp.EsScript})
}

// searchScriptParamsGRPC 通过 gRPC 拉取脚本参数映射并复用原解析校验逻辑
func (c *FastapiClient) searchScriptParamsGRPC(ctx context.Context) (search.ScriptParamMapping, error) {
	var resp searchpb.GetSearchScriptParamsResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, searchpb.SearchInternalService_GetSearchScriptParams_FullMethodName, &searchpb.GetSearchScriptParamsRequest{}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return nil, err
	}
	items := make([]any, 0, len(resp.ScriptParams))
	for _, p := range resp.ScriptParams {
		items = append(items, map[string]any{
			"weight_key":  p.WeightKey,
			"param_name":  p.ParamName,
			"description": p.Description,
		})
	}
	return parseSearchScriptParams(map[string]any{"script_params": items})
}
