package fastapiClient

import (
	"context"

	"app/common/client"
	"app/model/search"
)

// enhanceGraphHTTP 通过原 HTTP 内部接口调用图谱增强作为兜底路径
func (c *FastapiClient) enhanceGraphHTTP(ctx context.Context, req *GraphEnhanceRequest) (client.Result, error) {
	sd := c.serviceDisc
	return sd.CallService(ctx, c.serviceName, "/graph-search/internal/enhance", client.RequestOptions{
		Method: "POST",
		BodyData: map[string]any{
			"user_id":           req.UserID,
			"keyword":           req.Keyword,
			"article_ids":       req.ArticleIDs,
			"category_name":     req.CategoryName,
			"sub_category_name": req.SubCategoryName,
			"tags":              req.Tags,
			"limit":             req.Limit,
			"mode":              req.Mode,
		},
	})
}

// enhanceVectorHTTP 通过原 HTTP 内部接口调用向量增强作为兜底路径
func (c *FastapiClient) enhanceVectorHTTP(ctx context.Context, req *VectorEnhanceRequest) (client.Result, error) {
	sd := c.serviceDisc
	return sd.CallService(ctx, c.serviceName, "/vector-search/internal/enhance", client.RequestOptions{
		Method: "POST",
		BodyData: map[string]any{
			"user_id":           req.UserID,
			"keyword":           req.Keyword,
			"article_ids":       req.ArticleIDs,
			"category_name":     req.CategoryName,
			"sub_category_name": req.SubCategoryName,
			"tags":              req.Tags,
			"limit":             req.Limit,
			"top_k":             req.TopK,
			"mode":              req.Mode,
		},
	})
}

// loadSearchWeightsHTTP 通过原 HTTP 接口拉取搜索权重作为兜底回源
func (c *FastapiClient) loadSearchWeightsHTTP(ctx context.Context) (search.SearchWeights, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/algorithm/internal/search/weights", client.RequestOptions{
		Method: "GET",
	})
	if err != nil {
		return search.SearchWeights{}, err
	}
	return parseSearchWeights(result.Data)
}

// loadSearchScriptHTTP 通过原 HTTP 接口拉取搜索脚本作为兜底回源
func (c *FastapiClient) loadSearchScriptHTTP(ctx context.Context) (search.SearchScript, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/algorithm/internal/search/script", client.RequestOptions{
		Method: "GET",
	})
	if err != nil {
		return search.SearchScript{}, err
	}
	return parseSearchScript(result.Data)
}

// loadSearchScriptParamsHTTP 通过原 HTTP 接口拉取脚本参数映射作为兜底回源
func (c *FastapiClient) loadSearchScriptParamsHTTP(ctx context.Context) (search.ScriptParamMapping, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/algorithm/internal/search/script-params", client.RequestOptions{
		Method: "GET",
	})
	if err != nil {
		return nil, err
	}
	return parseSearchScriptParams(result.Data)
}
