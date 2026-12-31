package graphql

import (
	"context"
	"errors"
	"testing"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/exceptions"
	"app/common/keys"
	"app/common/validation"
	"app/internal/testkit"
	"app/internal/types"
	"app/model/userNotifications"
)

// fakeSearchHistoryClient 搜索历史远程客户端替身，返回预置响应或错误
type fakeSearchHistoryClient struct {
	result     client.Result
	err        error
	lastUserID int64
}

// GetSearchHistory 记录查询用户并返回预置结果
func (f *fakeSearchHistoryClient) GetSearchHistory(_ context.Context, userID int64) (client.Result, error) {
	f.lastUserID = userID
	return f.result, f.err
}

// viewerContext 构造携带网关透传登录用户的请求上下文
func viewerContext(userID int64) context.Context {
	return context.WithValue(context.Background(), keys.UserIDKey, userID)
}

// TestNotificationsResolverReturnsMappedPageAndPassesQuery 校验通知列表解析成功并正确透传分页条件
func TestNotificationsResolverReturnsMappedPageAndPassesQuery(t *testing.T) {
	createdAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	model := &testkit.NotificationModelFake{
		Rows: []*userNotifications.UserNotifications{{
			Id: 1, UserId: 12, UserSeq: 5,
			Type:    constants.NotificationArticlePublishedType,
			Payload: `{"article_id":11,"author_id":5,"author_name":"作者","title":"新文章","published_at":"2026-12-19T10:00:00"}`,
			IsRead:  1, CreatedAt: createdAt,
		}},
		HasMore: true,
		Unread:  3,
	}
	ctx := testkit.NewNotificationTestContext(t, model)
	validator, err := validation.NewRequestValidator()
	if err != nil {
		t.Fatal(err)
	}
	resolver := &queryResolver{&Resolver{services: ctx, validator: validator}}

	page, err := resolver.Notifications(viewerContext(12), stringPtr("5"), 2)
	if err != nil {
		t.Fatalf("通知列表查询失败: %v", err)
	}
	if model.ListUserID != 12 || model.ListBeforeSeq == nil || *model.ListBeforeSeq != 5 || model.ListLimit != 2 {
		t.Fatalf("分页参数未正确透传: user=%d before=%v limit=%d", model.ListUserID, model.ListBeforeSeq, model.ListLimit)
	}
	if model.UnreadUserID != 12 {
		t.Fatalf("未读数查询用户错误: %d", model.UnreadUserID)
	}
	if len(page.Items) != 1 || page.Items[0].ID != "1" || page.Items[0].Seq != "5" ||
		page.Items[0].Type != constants.NotificationArticlePublishedType ||
		page.Items[0].Title != "新文章" || page.Items[0].AuthorName != "作者" ||
		page.Items[0].AuthorID == nil || *page.Items[0].AuthorID != "5" ||
		page.Items[0].Author == nil || page.Items[0].Author.ID != "5" ||
		page.Items[0].Sender == nil || page.Items[0].Sender.ID != "5" ||
		!page.Items[0].IsRead || page.Items[0].CreatedAt != createdAt.Format(constants.DateTimeFormat) {
		t.Fatalf("通知列表项映射错误: %+v", page.Items[0])
	}
	if !page.HasMore || page.NextBeforeSeq == nil || *page.NextBeforeSeq != "5" || page.UnreadCount != 3 {
		t.Fatalf("分页响应错误: %+v", page)
	}
}

// TestNotificationsResolverRejectsInvalidParamsAndMissingViewer 校验非法游标、越界条数与未登录错误
func TestNotificationsResolverRejectsInvalidParamsAndMissingViewer(t *testing.T) {
	model := &testkit.NotificationModelFake{}
	ctx := testkit.NewNotificationTestContext(t, model)
	validator, err := validation.NewRequestValidator()
	if err != nil {
		t.Fatal(err)
	}
	resolver := &queryResolver{&Resolver{services: ctx, validator: validator}}

	_, err = resolver.Notifications(viewerContext(12), stringPtr("not-a-number"), 20)
	business, ok := exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpBadRequest {
		t.Fatalf("非法游标应返回 400 业务错误，实际: %v", err)
	}

	_, err = resolver.Notifications(viewerContext(12), nil, 0)
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpBadRequest {
		t.Fatalf("越界条数应返回 400 业务错误，实际: %v", err)
	}

	_, err = resolver.Notifications(context.Background(), nil, 20)
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpUnauthorized {
		t.Fatalf("未登录应返回 401 业务错误，实际: %v", err)
	}
}

// TestNotificationUnreadCountResolverChecksViewerAndTarget 校验未读数查询的本人与越权规则
func TestNotificationUnreadCountResolverChecksViewerAndTarget(t *testing.T) {
	model := &testkit.NotificationModelFake{Unread: 7}
	ctx := &queryResolver{&Resolver{services: testkit.NewNotificationTestContext(t, model)}}

	count, err := ctx.NotificationUnreadCount(viewerContext(12), nil)
	if err != nil || count == nil || *count != 7 {
		t.Fatalf("本人未读数查询失败: count=%v err=%v", count, err)
	}

	_, err = ctx.NotificationUnreadCount(viewerContext(12), stringPtr("13"))
	business, ok := exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpForbidden {
		t.Fatalf("查询他人未读数应返回 403 业务错误，实际: %v", err)
	}

	_, err = ctx.NotificationUnreadCount(context.Background(), nil)
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpUnauthorized {
		t.Fatalf("未登录应返回 401 业务错误，实际: %v", err)
	}
}

// TestSearchHistoryResolverChecksScopeAndClientOutcome 校验搜索历史鉴权、成功与失败降级
func TestSearchHistoryResolverChecksScopeAndClientOutcome(t *testing.T) {
	ctxSvc := testkit.NewNotificationTestContext(t, nil)
	clientFake := &fakeSearchHistoryClient{
		result: client.Result{Data: map[string]any{"keywords": []any{"graphql", "gozero"}}},
	}
	ctxSvc.ClientContext.NestjsClient = clientFake
	resolver := &searchContextResolver{&Resolver{services: ctxSvc}}

	searchCtx, err := (&queryResolver{resolver.Resolver}).SearchContext(viewerContext(12))
	if err != nil || searchCtx == nil || searchCtx.UserID != "12" {
		t.Fatalf("搜索上下文查询失败: %+v err=%v", searchCtx, err)
	}

	keywords, err := resolver.SearchHistory(viewerContext(12), &SearchContext{UserID: "12"})
	if err != nil {
		t.Fatalf("本人搜索历史查询失败: %v", err)
	}
	if clientFake.lastUserID != 12 || len(keywords) != 2 || keywords[0] != "graphql" || keywords[1] != "gozero" {
		t.Fatalf("搜索历史结果错误: %v user=%d", keywords, clientFake.lastUserID)
	}

	_, err = resolver.SearchHistory(viewerContext(12), &SearchContext{UserID: "13"})
	business, ok := exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpForbidden {
		t.Fatalf("查询他人搜索历史应返回 403，实际: %v", err)
	}

	clientFake.result = client.Result{Data: map[string]any{"unexpected": true}}
	keywords, err = resolver.SearchHistory(viewerContext(12), &SearchContext{UserID: "12"})
	if err != nil || len(keywords) != 0 {
		t.Fatalf("响应结构异常应降级为空历史: keywords=%v err=%v", keywords, err)
	}

	clientFake.err = errors.New("nestjs unavailable")
	_, err = resolver.SearchHistory(viewerContext(12), &SearchContext{UserID: "12"})
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpInternalServerError {
		t.Fatalf("远程查询失败应返回 500 业务错误，实际: %v", err)
	}

	_, err = resolver.SearchHistory(context.Background(), &SearchContext{UserID: "12"})
	business, ok = exceptions.IsBusinessError(err)
	if !ok || business.Code != constants.HttpUnauthorized {
		t.Fatalf("未登录查询搜索历史应返回 401，实际: %v", err)
	}
}

// stringPtr 返回字符串指针，用于构造 GraphQL 字符串参数
func stringPtr(value string) *string {
	return &value
}

// TestNotificationPageItemTypeMatchesPayloadFields 校验列表项字段覆盖全部通知载荷字段
func TestNotificationPageItemTypeMatchesPayloadFields(t *testing.T) {
	item := toNotification(types.NotificationListItem{
		Id: 2, Seq: 3, Type: constants.NotificationChatMessageType,
		Title: "聊天", SenderId: 7, SenderName: "发送者", MessageId: 9,
		Content: "你好", CreatedAt: "2026-12-19 10:00:00",
	})
	if item.Author != nil || item.AuthorID != nil {
		t.Fatalf("无作者字段的通知不应生成作者实体: %+v", item)
	}
	if item.Sender == nil || item.Sender.ID != "7" || item.SenderID == nil || *item.SenderID != "7" {
		t.Fatalf("聊天通知发送者映射错误: %+v", item)
	}
}
