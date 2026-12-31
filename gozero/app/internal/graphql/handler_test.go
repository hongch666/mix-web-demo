package graphql

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	"app/common/utils"
	"app/common/validation"
	"app/internal/middleware"
	"app/internal/svc"
	"app/internal/testkit"
	"app/model/userNotifications"
)

// graphqlHTTPResponse 解析 gqlgen HTTP 响应中的 data 与 errors 基础结构
type graphqlHTTPResponse struct {
	Data   map[string]any `json:"data"`
	Errors []struct {
		Message    string         `json:"message"`
		Path       []any          `json:"path"`
		Extensions map[string]any `json:"extensions"`
	} `json:"errors"`
}

// newTestGraphQLRoute 组装带用户上下文中间件与真实校验器的内部子图处理器
func newTestGraphQLRoute(t *testing.T, services *svc.ServiceContext) (http.HandlerFunc, *utils.InternalTokenUtil) {
	t.Helper()
	tokens, err := utils.NewInternalTokenUtil("unit-test-secret", 60000)
	if err != nil {
		t.Fatal(err)
	}
	validator, err := validation.NewRequestValidator()
	if err != nil {
		t.Fatal(err)
	}
	return middleware.NewUserContextMiddleware().Handle(NewHandler(services, tokens, validator)), tokens
}

// postGraphQL 发起带内部令牌与登录用户头的 GraphQL POST 请求
func postGraphQL(route http.HandlerFunc, viewer, token, query string) *httptest.ResponseRecorder {
	requestBody, err := json.Marshal(map[string]any{"query": query})
	if err != nil {
		panic(err)
	}
	req := httptest.NewRequest(http.MethodPost, "/_graphql", strings.NewReader(string(requestBody)))
	req.Header.Set("Content-Type", "application/json")
	if token != "" {
		req.Header.Set("X-Internal-Token", "Bearer "+token)
	}
	if viewer != "" {
		req.Header.Set("X-User-Id", viewer)
	}
	response := httptest.NewRecorder()
	route(response, req)
	return response
}

func TestHandlerRequiresSignedViewer(t *testing.T) {
	tokens, err := utils.NewInternalTokenUtil("unit-test-secret", 60000)
	if err != nil {
		t.Fatal(err)
	}
	token, err := tokens.GenerateInternalToken(12, "graphql-gateway")
	if err != nil {
		t.Fatal(err)
	}

	route := middleware.NewUserContextMiddleware().Handle(NewHandler(nil, tokens, nil))
	for _, test := range []struct {
		viewer string
		status int
	}{
		{"12", http.StatusOK},
		{"13", http.StatusUnauthorized},
	} {
		req := httptest.NewRequest(http.MethodPost, "/_graphql", strings.NewReader(
			`{"query":"{ searchContext { __typename } }"}`,
		))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-Internal-Token", "Bearer "+token)
		req.Header.Set("X-User-Id", test.viewer)
		response := httptest.NewRecorder()
		route(response, req)
		if response.Code != test.status {
			t.Fatalf("viewer %s: got HTTP %d, want %d: %s", test.viewer, response.Code, test.status, response.Body)
		}
	}
}

// TestHandlerRejectsMissingAndWrongGatewayToken 校验缺失令牌、错误服务名与用户不匹配均返回 401
func TestHandlerRejectsMissingAndWrongGatewayToken(t *testing.T) {
	route, tokens := newTestGraphQLRoute(t, nil)
	validToken, err := tokens.GenerateInternalToken(12, "graphql-gateway")
	if err != nil {
		t.Fatal(err)
	}
	wrongServiceToken, err := tokens.GenerateInternalToken(12, "spring")
	if err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct {
		name   string
		viewer string
		token  string
	}{
		{name: "缺少内部令牌", viewer: "12", token: ""},
		{name: "服务名不是 graphql-gateway", viewer: "12", token: wrongServiceToken},
		{name: "令牌用户与请求头不一致", viewer: "13", token: validToken},
	} {
		response := postGraphQL(route, test.viewer, test.token, "{ searchContext { __typename } }")
		if response.Code != http.StatusUnauthorized {
			t.Fatalf("%s: got HTTP %d, want 401: %s", test.name, response.Code, response.Body)
		}
		var body graphqlHTTPResponse
		if err := json.Unmarshal(response.Body.Bytes(), &body); err != nil {
			t.Fatalf("%s: 解析响应失败: %v", test.name, err)
		}
		if len(body.Errors) != 1 || body.Errors[0].Message != constants.INTERNAL_TOKEN_INVALID {
			t.Fatalf("%s: 错误消息不正确: %s", test.name, response.Body)
		}
		if body.Errors[0].Extensions["httpStatus"] != float64(http.StatusUnauthorized) ||
			body.Errors[0].Extensions["code"] != "UNAUTHENTICATED" {
			t.Fatalf("%s: 错误扩展不正确: %+v", test.name, body.Errors[0].Extensions)
		}
	}
}

// TestHandlerExecutesNotificationsAndFormatsErrors 校验子图正常查询返回与业务/系统错误格式化
func TestHandlerExecutesNotificationsAndFormatsErrors(t *testing.T) {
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
	route, tokens := newTestGraphQLRoute(t, testkit.NewNotificationTestContext(t, model))
	token, err := tokens.GenerateInternalToken(12, "graphql-gateway")
	if err != nil {
		t.Fatal(err)
	}

	successResponse := postGraphQL(route, "12", token, `query {
		notifications(limit: 2) {
			hasMore nextBeforeSeq unreadCount
			items { id seq type title authorId authorName author { id } sender { id } isRead }
		}
	}`)
	if successResponse.Code != http.StatusOK {
		t.Fatalf("正常查询失败: HTTP %d %s", successResponse.Code, successResponse.Body)
	}
	var successBody graphqlHTTPResponse
	if unmarshalErr := json.Unmarshal(successResponse.Body.Bytes(), &successBody); unmarshalErr != nil {
		t.Fatalf("解析成功响应失败: %v", unmarshalErr)
	}
	if len(successBody.Errors) != 0 {
		t.Fatalf("正常查询不应返回错误: %+v", successBody.Errors)
	}
	notifications := successBody.Data["notifications"].(map[string]any)
	if notifications["hasMore"] != true || notifications["nextBeforeSeq"] != "5" ||
		notifications["unreadCount"] != float64(3) {
		t.Fatalf("分页元数据错误: %+v", notifications)
	}
	items := notifications["items"].([]any)
	if len(items) != 1 {
		t.Fatalf("通知列表数量错误: %+v", items)
	}
	item := items[0].(map[string]any)
	if item["id"] != "1" || item["type"] != constants.NotificationArticlePublishedType ||
		item["title"] != "新文章" || item["authorId"] != "5" ||
		item["authorName"] != "作者" || item["isRead"] != true {
		t.Fatalf("通知列表字段错误: %+v", item)
	}
	if author := item["author"].(map[string]any); author["id"] != "5" {
		t.Fatalf("作者实体映射错误: %+v", author)
	}
	if sender := item["sender"].(map[string]any); sender["id"] != "5" {
		t.Fatalf("发送者实体映射错误: %+v", sender)
	}

	validationResponse := postGraphQL(route, "12", token, `query {
		notifications(beforeSeq: "abc", limit: 20) { unreadCount }
	}`)
	var validationBody graphqlHTTPResponse
	if unmarshalErr := json.Unmarshal(validationResponse.Body.Bytes(), &validationBody); unmarshalErr != nil {
		t.Fatalf("解析校验错误响应失败: %v", unmarshalErr)
	}
	if len(validationBody.Errors) != 1 {
		t.Fatalf("非法游标应返回一个 GraphQL 错误: %s", validationResponse.Body)
	}
	ext := validationBody.Errors[0].Extensions
	if ext["httpStatus"] != float64(http.StatusBadRequest) || ext["code"] != "BUSINESS_ERROR" ||
		ext["service"] != "gozero" || ext["msg"] != constants.PARAM_ERR {
		t.Fatalf("校验错误扩展不正确: %+v", ext)
	}

	unavailableRoute, unavailableTokens := newTestGraphQLRoute(t, testkit.NewNotificationTestContext(t, nil))
	unavailableToken, err := unavailableTokens.GenerateInternalToken(12, "graphql-gateway")
	if err != nil {
		t.Fatal(err)
	}
	unavailableResponse := postGraphQL(unavailableRoute, "12", unavailableToken, `query {
		notifications(limit: 20) { unreadCount }
	}`)
	var unavailableBody graphqlHTTPResponse
	if err := json.Unmarshal(unavailableResponse.Body.Bytes(), &unavailableBody); err != nil {
		t.Fatalf("解析服务异常响应失败: %v", err)
	}
	if len(unavailableBody.Errors) != 1 {
		t.Fatalf("服务异常应返回一个 GraphQL 错误: %s", unavailableResponse.Body)
	}
	ext = unavailableBody.Errors[0].Extensions
	if ext["httpStatus"] != float64(http.StatusInternalServerError) || ext["code"] != "BUSINESS_ERROR" ||
		ext["msg"] != constants.GRAPHQL_SERVICE_BUSY || ext["service"] != "gozero" {
		t.Fatalf("服务异常错误扩展不正确: %+v", ext)
	}
}
