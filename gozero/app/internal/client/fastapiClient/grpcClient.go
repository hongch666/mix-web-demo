package fastapiClient

import (
	"context"
	"errors"
	"fmt"
	"net"
	"strconv"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/keys"
	"app/common/utils"
	"app/internal/rpc/searchpb"
	"app/model/search"

	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
)

const defaultGRPCTimeout = 3 * time.Second

// GRPCConfig gRPC 客户端开关、超时与回退参数
type GRPCConfig struct {
	Enabled      bool
	FallbackHTTP bool
	Timeout      time.Duration
}

// ConfigureGRPC 设置 FastAPI 客户端的 gRPC 调用参数，默认不调用本方法时保持纯 HTTP
func (c *FastapiClient) ConfigureGRPC(cfg GRPCConfig) {
	if c == nil {
		return
	}
	c.grpcMu.Lock()
	c.grpcCfg = cfg
	c.grpcMu.Unlock()
}

// closeGRPCConns 关闭缓存的全部 gRPC 长连接
func (c *FastapiClient) closeGRPCConns() {
	if c == nil {
		return
	}
	c.grpcMu.Lock()
	defer c.grpcMu.Unlock()
	for target, conn := range c.grpcConns {
		_ = conn.Close()
		delete(c.grpcConns, target)
	}
}

// getGRPCSettings 读取当前 gRPC 配置快照
func (c *FastapiClient) getGRPCSettings() GRPCConfig {
	c.grpcMu.Lock()
	defer c.grpcMu.Unlock()
	return c.grpcCfg
}

// callWithGRPCFallback 按开关优先执行 gRPC 只读调用，开启回退时失败自动降级到原 HTTP 接口
func callWithGRPCFallback[T any](ctx context.Context, cfg GRPCConfig, logger *utils.ZeroLogger, rpcName string, grpcFn func(context.Context) (T, error), httpFn func(context.Context) (T, error)) (T, error) {
	if !cfg.Enabled {
		return httpFn(ctx)
	}
	result, err := grpcFn(ctx)
	if err == nil {
		return result, nil
	}
	if !cfg.FallbackHTTP {
		var zero T
		return zero, err
	}
	if logger != nil {
		logger.Warningf("gRPC 调用 %s 失败，回退原 HTTP 接口: %v", rpcName, err)
	}
	return httpFn(ctx)
}

// callSearchGRPC 完成 Nacos gRPC 地址选择、连接复用、内部令牌注入与超时控制并执行一次 RPC
func callSearchGRPC[T any](ctx context.Context, c *FastapiClient, fn func(context.Context, searchpb.SearchInternalServiceClient) (T, error)) (T, error) {
	var zero T
	if c.namingClient == nil {
		return zero, errors.New("naming client is nil")
	}
	target, err := c.pickGRPCTarget()
	if err != nil {
		return zero, err
	}
	conn, err := c.getGRPCConn(target)
	if err != nil {
		return zero, err
	}
	callCtx := c.withInternalTokenMetadata(ctx)
	timeout := c.getGRPCSettings().Timeout
	if timeout <= 0 {
		timeout = c.defaultGRPCTimeout
	}
	if timeout <= 0 {
		timeout = defaultGRPCTimeout
	}
	timeoutCtx, cancel := context.WithTimeout(callCtx, timeout)
	defer cancel()
	return fn(timeoutCtx, searchpb.NewSearchInternalServiceClient(conn))
}

// pickGRPCTarget 从 Nacos 健康实例中筛选带 grpc_port 元数据的实例并按轮询挑一个 gRPC 地址
func (c *FastapiClient) pickGRPCTarget() (string, error) {
	instances, err := c.namingClient.SelectInstances(vo.SelectInstancesParam{
		ServiceName: c.serviceName,
		GroupName:   "DEFAULT_GROUP",
		HealthyOnly: true,
	})
	if err != nil {
		return "", fmt.Errorf("查询 Nacos gRPC 实例失败: %w", err)
	}
	targets := make([]string, 0, len(instances))
	seen := make(map[string]struct{}, len(instances))
	for _, inst := range instances {
		if !inst.Enable || !inst.Healthy || inst.Metadata == nil {
			continue
		}
		portText, ok := inst.Metadata[constants.GRPCInstanceMetadataPortKey]
		if !ok || portText == "" {
			continue
		}
		port, convErr := strconv.Atoi(portText)
		if convErr != nil || port <= 0 || port > 65535 {
			continue
		}
		addr := net.JoinHostPort(inst.Ip, portText)
		if _, exists := seen[addr]; exists {
			continue
		}
		seen[addr] = struct{}{}
		targets = append(targets, addr)
	}
	if len(targets) == 0 {
		return "", errors.New("Nacos 中没有可用的 gRPC 服务实例")
	}
	idx := int(c.grpcRR.Add(1)-1) % len(targets)
	return targets[idx], nil
}

// getGRPCConn 获取或创建指向目标地址的复用 gRPC 长连接
func (c *FastapiClient) getGRPCConn(target string) (*grpc.ClientConn, error) {
	c.grpcMu.Lock()
	defer c.grpcMu.Unlock()
	if conn, ok := c.grpcConns[target]; ok && conn != nil {
		return conn, nil
	}
	conn, err := grpc.NewClient(target, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return nil, fmt.Errorf("创建 gRPC 连接失败: %w", err)
	}
	if c.grpcConns == nil {
		c.grpcConns = make(map[string]*grpc.ClientConn)
	}
	c.grpcConns[target] = conn
	return conn, nil
}

// withInternalTokenMetadata 把内部服务令牌写入出站 gRPC metadata，规则与原 HTTP 请求头注入一致
func (c *FastapiClient) withInternalTokenMetadata(ctx context.Context) context.Context {
	if c.tokenUtil == nil {
		return ctx
	}
	userID, _ := ctx.Value(keys.UserIDKey).(int64)
	if userID <= 0 {
		userID = -1
	}
	token, err := c.tokenUtil.GenerateInternalToken(userID, constants.InternalTokenServiceName)
	if err != nil {
		return ctx
	}
	return metadata.AppendToOutgoingContext(ctx, constants.GRPCMetadataInternalToken, constants.BearerPrefix+token)
}

// enhanceGraphGRPC 通过 gRPC 调用图谱增强并组装与原 HTTP 相同的 Data 结构
func (c *FastapiClient) enhanceGraphGRPC(ctx context.Context, req *GraphEnhanceRequest) (client.Result, error) {
	resp, err := callSearchGRPC(ctx, c, func(callCtx context.Context, cli searchpb.SearchInternalServiceClient) (*searchpb.EnhanceGraphResponse, error) {
		return cli.EnhanceGraph(callCtx, &searchpb.EnhanceGraphRequest{
			UserId:          req.UserID,
			Keyword:         req.Keyword,
			ArticleIds:      req.ArticleIDs,
			CategoryName:    req.CategoryName,
			SubCategoryName: req.SubCategoryName,
			Tags:            req.Tags,
			Limit:           int32(req.Limit),
			Mode:            req.Mode,
		})
	})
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
	return client.Result{Code: 200, Msg: "success", Data: map[string]any{"items": items}}, nil
}

// enhanceVectorGRPC 通过 gRPC 调用向量增强并组装与原 HTTP 相同的 Data 结构
func (c *FastapiClient) enhanceVectorGRPC(ctx context.Context, req *VectorEnhanceRequest) (client.Result, error) {
	resp, err := callSearchGRPC(ctx, c, func(callCtx context.Context, cli searchpb.SearchInternalServiceClient) (*searchpb.EnhanceVectorResponse, error) {
		return cli.EnhanceVector(callCtx, &searchpb.EnhanceVectorRequest{
			UserId:          req.UserID,
			Keyword:         req.Keyword,
			ArticleIds:      req.ArticleIDs,
			CategoryName:    req.CategoryName,
			SubCategoryName: req.SubCategoryName,
			Tags:            req.Tags,
			Limit:           int32(req.Limit),
			TopK:            int32(req.TopK),
			Mode:            req.Mode,
		})
	})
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
	return client.Result{Code: 200, Msg: "success", Data: map[string]any{"items": items}}, nil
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
	resp, err := callSearchGRPC(ctx, c, func(callCtx context.Context, cli searchpb.SearchInternalServiceClient) (*searchpb.GetSearchWeightsResponse, error) {
		return cli.GetSearchWeights(callCtx, &searchpb.GetSearchWeightsRequest{})
	})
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
	resp, err := callSearchGRPC(ctx, c, func(callCtx context.Context, cli searchpb.SearchInternalServiceClient) (*searchpb.GetSearchScriptResponse, error) {
		return cli.GetSearchScript(callCtx, &searchpb.GetSearchScriptRequest{})
	})
	if err != nil {
		return search.SearchScript{}, err
	}
	return parseSearchScript(map[string]any{"es_script": resp.EsScript})
}

// searchScriptParamsGRPC 通过 gRPC 拉取脚本参数映射并复用原解析校验逻辑
func (c *FastapiClient) searchScriptParamsGRPC(ctx context.Context) (search.ScriptParamMapping, error) {
	resp, err := callSearchGRPC(ctx, c, func(callCtx context.Context, cli searchpb.SearchInternalServiceClient) (*searchpb.GetSearchScriptParamsResponse, error) {
		return cli.GetSearchScriptParams(callCtx, &searchpb.GetSearchScriptParamsRequest{})
	})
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
