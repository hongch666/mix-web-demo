package graphql

import (
	"context"
	"testing"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/keys"
)

// TestFindSearchContextByUserIDChecksViewerScope 校验联邦搜索上下文实体仅允许当前登录用户解析
func TestFindSearchContextByUserIDChecksViewerScope(t *testing.T) {
	resolver := &entityResolver{Resolver: &Resolver{}}
	viewerCtx := context.WithValue(context.Background(), keys.UserIDKey, int64(12))

	matched, err := resolver.FindSearchContextByUserID(viewerCtx, "12")
	if err != nil {
		t.Fatalf("本人解析搜索上下文失败: %v", err)
	}
	if matched == nil || matched.UserID != "12" {
		t.Fatalf("搜索上下文实体解析结果错误: %+v", matched)
	}

	_, err = resolver.FindSearchContextByUserID(viewerCtx, "13")
	business, ok := exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpForbidden {
		t.Fatalf("跨用户解析应返回 403 业务错误，实际: %v", err)
	}

	anonymous := context.Background()
	_, err = resolver.FindSearchContextByUserID(anonymous, "12")
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpForbidden {
		t.Fatalf("未登录解析应返回 403 业务错误，实际: %v", err)
	}
}
