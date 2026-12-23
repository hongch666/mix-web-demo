package middleware

import (
	"context"
	"errors"
	"io"
	"io/fs"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	"app/common/keys"
	"app/common/utils"

	"github.com/stretchr/testify/assert"
	"github.com/zeromicro/go-zero/rest/pathvar"
)

// 验证该测试场景的预期行为

func TestApiLogMiddlewarePassesRequestBodyToHandler(t *testing.T) {
	body := `{"name":"test"}`
	request := httptest.NewRequest(http.MethodPost, "/items?page=1", strings.NewReader(body))
	recorder := httptest.NewRecorder()

	handler := NewApiLogMiddleware("测试接口", nil, nil, false).Handle(func(w http.ResponseWriter, r *http.Request) {
		restored, err := io.ReadAll(r.Body)
		if err != nil {
			t.Fatalf("读取请求体失败: %v", err)
		}
		if string(restored) != body {
			t.Fatalf("handler 收到的请求体 = %q, want %q", string(restored), body)
		}
		w.WriteHeader(http.StatusCreated)
	})
	handler(recorder, request)
	if recorder.Code != http.StatusCreated {
		t.Fatalf("状态码 = %d, want %d", recorder.Code, http.StatusCreated)
	}
}

// 验证 skipMq 为 true 时中间件仍正常放行请求，只是不再投递 MQ

func TestApiLogMiddlewareSkipMqStillPassesRequest(t *testing.T) {
	middleware := NewApiLogMiddleware("内部接口", nil, nil, true)
	assert.True(t, middleware.skipMq)

	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/internal", strings.NewReader(`{"name":"test"}`))

	middleware.Handle(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	})(recorder, request)

	assert.Equal(t, http.StatusOK, recorder.Code)
}

// 验证 ApplyApiLogSkipMq 包装后的 handler 仍按原样处理并输出响应

func TestApplyApiLogSkipMqKeepsHandlerResponse(t *testing.T) {
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/test/gozero", nil)

	handler := ApplyApiLogSkipMq(nil, nil, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	}, "测试接口")
	handler(recorder, request)

	assert.Equal(t, http.StatusNoContent, recorder.Code)
}

// 验证路径参数被回填为参数名占位，避免同一接口按实际参数值拆成多条日志

func TestNormalizeApiLogPath(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/search/history/3003", nil)
	request = pathvar.WithVars(request, map[string]string{"user_id": "3003"})

	path, pathParams := normalizeApiLogPath(request.URL.Path, request)

	assert.Equal(t, "/search/history/:user_id", path)
	assert.Equal(t, map[string]any{"user_id": "3003"}, pathParams)
}

// 验证没有路径参数时原样返回且不产生路径参数记录

func TestNormalizeApiLogPathWithoutVars(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/search", nil)

	path, pathParams := normalizeApiLogPath(request.URL.Path, request)

	assert.Equal(t, "/search", path)
	assert.Nil(t, pathParams)
}

// 验证该测试场景的预期行为

func TestExtractQueryParams(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/items?page=1&tag=a&tag=b", nil)
	want := map[string]any{"page": "1", "tag": []string{"a", "b"}}
	if got := extractQueryParams(request); !reflect.DeepEqual(got, want) {
		t.Fatalf("查询参数 = %#v, want %#v", got, want)
	}
}

// 验证该测试场景的预期行为

func TestExtractRequestBody(t *testing.T) {
	tests := []struct {
		name string
		body string
		want any
	}{
		{name: "JSON", body: `{"name":"test"}`, want: map[string]any{"name": "test"}},
		{name: "表单", body: "name=test&tag=a&tag=b", want: map[string]any{"name": "test", "tag": []string{"a", "b"}}},
		{name: "原始文本", body: "%invalid", want: "%invalid"},
		{name: "空请求体", want: nil},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			request := httptest.NewRequest(http.MethodPost, "/items", strings.NewReader(test.body))
			got := extractRequestBody(request)
			if !reflect.DeepEqual(got, test.want) {
				t.Fatalf("请求体 = %#v, want %#v", got, test.want)
			}
			restored, err := io.ReadAll(request.Body)
			if err != nil {
				t.Fatalf("读取恢复后的请求体失败: %v", err)
			}
			if string(restored) != test.body {
				t.Fatalf("恢复后的请求体 = %q, want %q", string(restored), test.body)
			}
		})
	}
}

// 验证该测试场景的预期行为

func TestParseFormData(t *testing.T) {
	got, err := parseFormData("name=test&tag=a&tag=b")
	if err != nil {
		t.Fatalf("parseFormData() error = %v", err)
	}
	want := map[string]any{"name": "test", "tag": []string{"a", "b"}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("表单 = %#v, want %#v", got, want)
	}
}

// 验证请求体按排除字段脱敏，且嵌套、切片与非字符串值都得到正确处理

func TestSanitizeBodyWithExcludeFields(t *testing.T) {
	tests := []struct {
		name          string
		input         any
		excludeFields []string
		expected      any
	}{
		{
			name: "should mask simple sensitive fields in map",
			input: map[string]any{
				"username": "john",
				"password": "secret123",
				"email":    "john@example.com",
			},
			excludeFields: []string{"password"},
			expected: map[string]any{
				"username": "john",
				"password": "******",
				"email":    "john@example.com",
			},
		},
		{
			name: "should mask multiple sensitive fields",
			input: map[string]any{
				"username": "john",
				"password": "secret123",
				"captcha":  "654321",
				"token":    "abc123xyz",
			},
			excludeFields: []string{"password", "captcha", "token"},
			expected: map[string]any{
				"username": "john",
				"password": "******",
				"captcha":  "******",
				"token":    "******",
			},
		},
		{
			name: "should be case insensitive for field names",
			input: map[string]any{
				"Username": "john",
				"PASSWORD": "secret123",
				"Email":    "john@example.com",
			},
			excludeFields: []string{"password"},
			expected: map[string]any{
				"Username": "john",
				"PASSWORD": "******",
				"Email":    "john@example.com",
			},
		},
		{
			name: "should handle nested map structures",
			input: map[string]any{
				"user": map[string]any{
					"username": "john",
					"password": "secret123",
					"profile": map[string]any{
						"email":   "john@example.com",
						"api_key": "key123",
					},
				},
			},
			excludeFields: []string{"password", "api_key"},
			expected: map[string]any{
				"user": map[string]any{
					"username": "john",
					"password": "******",
					"profile": map[string]any{
						"email":   "john@example.com",
						"api_key": "******",
					},
				},
			},
		},
		{
			name: "should handle slice with map elements",
			input: map[string]any{
				"users": []any{
					map[string]any{
						"username": "john",
						"password": "secret123",
					},
					map[string]any{
						"username": "jane",
						"password": "secret456",
					},
				},
			},
			excludeFields: []string{"password"},
			expected: map[string]any{
				"users": []any{
					map[string]any{
						"username": "john",
						"password": "******",
					},
					map[string]any{
						"username": "jane",
						"password": "******",
					},
				},
			},
		},
		{
			name: "should return unchanged when excludeFields is empty",
			input: map[string]any{
				"username": "john",
				"password": "secret123",
			},
			excludeFields: []string{},
			expected: map[string]any{
				"username": "john",
				"password": "secret123",
			},
		},
		{
			name:          "should return unchanged when data is nil",
			input:         nil,
			excludeFields: []string{"password"},
			expected:      nil,
		},
		{
			name: "should preserve primitive types",
			input: map[string]any{
				"count":    42,
				"active":   true,
				"score":    3.14,
				"message":  "hello",
				"password": "secret123",
			},
			excludeFields: []string{"password"},
			expected: map[string]any{
				"count":    42,
				"active":   true,
				"score":    3.14,
				"message":  "hello",
				"password": "******",
			},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			result := sanitizeBody(tt.input, tt.excludeFields)
			assert.Equal(t, tt.expected, result)
		})
	}
}

// 验证查询参数按排除字段脱敏

func TestSanitizeQueryParams(t *testing.T) {
	tests := []struct {
		name          string
		input         map[string]any
		excludeFields []string
		expected      map[string]any
	}{
		{
			name: "should mask sensitive query params",
			input: map[string]any{
				"page":   "1",
				"search": "test",
				"token":  "abc123xyz",
			},
			excludeFields: []string{"token"},
			expected: map[string]any{
				"page":   "1",
				"search": "test",
				"token":  "******",
			},
		},
		{
			name: "should mask multiple sensitive params",
			input: map[string]any{
				"page":  "1",
				"token": "abc123xyz",
				"code":  "654321",
			},
			excludeFields: []string{"token", "code"},
			expected: map[string]any{
				"page":  "1",
				"token": "******",
				"code":  "******",
			},
		},
		{
			name: "should be case insensitive for param names",
			input: map[string]any{
				"Page":   "1",
				"TOKEN":  "abc123xyz",
				"Search": "test",
			},
			excludeFields: []string{"token"},
			expected: map[string]any{
				"Page":   "1",
				"TOKEN":  "******",
				"Search": "test",
			},
		},
		{
			name:          "should handle empty params",
			input:         map[string]any{},
			excludeFields: []string{"token"},
			expected:      map[string]any{},
		},
		{
			name:          "should return unchanged when excludeFields is empty",
			input:         map[string]any{"token": "abc123"},
			excludeFields: []string{},
			expected:      map[string]any{"token": "abc123"},
		},
		{
			name:          "should return unchanged when params is nil",
			input:         nil,
			excludeFields: []string{"token"},
			expected:      nil,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			result := sanitizeQueryParams(tt.input, tt.excludeFields)
			assert.Equal(t, tt.expected, result)
		})
	}
}

// 验证递归脱敏覆盖深层嵌套、数组的数组与非容器值

func TestDoSanitizeRecursive(t *testing.T) {
	excludeSet := map[string]struct{}{
		"password": {},
		"token":    {},
	}

	t.Run("should handle deeply nested structures", func(t *testing.T) {
		input := map[string]any{
			"level1": map[string]any{
				"level2": map[string]any{
					"level3": map[string]any{
						"password": "secret",
						"username": "john",
					},
				},
			},
		}

		result := doSanitize(input, excludeSet)

		expected := map[string]any{
			"level1": map[string]any{
				"level2": map[string]any{
					"level3": map[string]any{
						"password": "******",
						"username": "john",
					},
				},
			},
		}

		assert.Equal(t, expected, result)
	})

	t.Run("should handle array of arrays", func(t *testing.T) {
		input := []any{
			[]any{
				map[string]any{
					"password": "secret1",
				},
				map[string]any{
					"password": "secret2",
				},
			},
		}

		result := doSanitize(input, excludeSet)

		expected := []any{
			[]any{
				map[string]any{
					"password": "******",
				},
				map[string]any{
					"password": "******",
				},
			},
		}

		assert.Equal(t, expected, result)
	})

	t.Run("should preserve non-string, non-map, non-slice values", func(t *testing.T) {
		input := []any{42, true, 3.14, nil, "string"}
		result := doSanitize(input, excludeSet)
		assert.Equal(t, input, result)
	})
}

// 验证脱敏的边界输入：空数据、排除字段缺失、嵌套中的 nil

func TestSanitizeBodyEdgeCases(t *testing.T) {
	t.Run("should handle empty map", func(t *testing.T) {
		result := sanitizeBody(map[string]any{}, []string{"password"})
		assert.Equal(t, map[string]any{}, result)
	})

	t.Run("should handle map with only excluded fields", func(t *testing.T) {
		input := map[string]any{
			"password": "secret123",
			"token":    "abc123xyz",
		}
		result := sanitizeBody(input, []string{"password", "token"})

		expected := map[string]any{
			"password": "******",
			"token":    "******",
		}
		assert.Equal(t, expected, result)
	})

	t.Run("should handle empty exclude fields with non-empty data", func(t *testing.T) {
		input := map[string]any{
			"username": "john",
			"email":    "john@example.com",
		}
		result := sanitizeBody(input, []string{})
		assert.Equal(t, input, result)
	})

	t.Run("should handle exclude fields not present in data", func(t *testing.T) {
		input := map[string]any{
			"username": "john",
			"email":    "john@example.com",
		}
		result := sanitizeBody(input, []string{"password", "token", "api_key"})
		assert.Equal(t, input, result)
	})

	t.Run("should preserve nil values in nested structures", func(t *testing.T) {
		input := map[string]any{
			"data": nil,
			"user": map[string]any{
				"password": "secret",
				"extra":    nil,
			},
		}
		result := sanitizeBody(input, []string{"password"})

		expected := map[string]any{
			"data": nil,
			"user": map[string]any{
				"password": "******",
				"extra":    nil,
			},
		}
		assert.Equal(t, expected, result)
	})
}

// failingRequestBody 读取时固定返回错误的请求体替身
type failingRequestBody struct{}

// Read 返回固定读取错误
func (failingRequestBody) Read([]byte) (int, error) { return 0, errors.New("read failed") }

// Close 关闭请求体返回成功
func (failingRequestBody) Close() error { return nil }

// waitForApiLogContains 轮询日志目录直到出现指定内容，用于等待异步队列投递日志落盘
func waitForApiLogContains(t *testing.T, dir, substr string) {
	t.Helper()
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		found := false
		_ = filepath.WalkDir(dir, func(path string, entry fs.DirEntry, err error) error {
			if err != nil || entry.IsDir() || found {
				return nil
			}
			data, readErr := os.ReadFile(path)
			if readErr == nil && strings.Contains(string(data), substr) {
				found = true
			}
			return nil
		})
		if found {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("日志目录 %s 未出现内容: %s", dir, substr)
}

// TestApiLogMiddlewareWithLoggerQueuesSanitizedLog 覆盖登录用户、脱敏请求体、查询参数与异步投递失败日志
func TestApiLogMiddlewareWithLoggerQueuesSanitizedLog(t *testing.T) {
	logDir := t.TempDir()
	logger, err := utils.NewZeroLogger(logDir)
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	request := httptest.NewRequest(http.MethodPost, "/items/3003?page=1&token=secret", strings.NewReader(`{"name":"test","password":"secret"}`))
	request = pathvar.WithVars(request, map[string]string{"id": "3003"})
	ctx := context.WithValue(request.Context(), keys.UserIDKey, int64(7))
	ctx = context.WithValue(ctx, keys.UsernameKey, "alice")
	ctx = context.WithValue(ctx, keys.SessionIDKey, "session-1")
	request = request.WithContext(ctx)
	recorder := httptest.NewRecorder()

	handler := NewApiLogMiddleware("测试接口", nil, logger, false, "password", "token").Handle(func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(r.Body)
		if err != nil || !strings.Contains(string(body), "secret") {
			t.Errorf("handler 应读取到原始请求体: %s err=%v", body, err)
		}
		w.WriteHeader(http.StatusCreated)
	})
	handler(recorder, request)

	assert.Equal(t, http.StatusCreated, recorder.Code)
	waitForApiLogContains(t, logDir, "发送 API 日志到队列失败")
	waitForApiLogContains(t, logDir, constants.SENSITIVE_FIELD_MASK)
	if err := logger.Close(); err != nil {
		t.Fatalf("关闭日志实例失败: %v", err)
	}
}

// TestApiLogMiddlewareAnonymousFallbackPath 覆盖匿名用户、空路径回退 RequestURI 与无日志实例分支
func TestApiLogMiddlewareAnonymousFallbackPath(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/fallback?page=1", nil)
	request.URL.Path = ""
	recorder := httptest.NewRecorder()
	called := false
	handler := NewApiLogMiddleware("匿名接口", nil, nil, true).Handle(func(w http.ResponseWriter, r *http.Request) {
		called = true
		w.WriteHeader(http.StatusNoContent)
	})
	handler(recorder, request)
	if !called || recorder.Code != http.StatusNoContent {
		t.Fatalf("匿名请求应正常放行: called=%v code=%d", called, recorder.Code)
	}
}

// TestApiLogFormattingAndBodyEdgeBranches 覆盖日志格式化、空请求体、读取失败、超长截断与路径参数空值分支
func TestApiLogFormattingAndBodyEdgeBranches(t *testing.T) {
	withDetails := formatLogMessage(http.MethodPost, "/items", "描述", 7, "alice", map[string]any{
		constants.API_LOG_QUERY_PARAMS_FIELD: map[string]any{"page": "1"},
		constants.API_LOG_REQUEST_BODY_FIELD: map[string]any{"name": "test"},
	})
	if !strings.Contains(withDetails, "用户7:alice") || !strings.Contains(withDetails, "page") || !strings.Contains(withDetails, "name") {
		t.Fatalf("带详情日志格式不正确: %s", withDetails)
	}
	withoutDetails := formatLogMessage(http.MethodGet, "/items", "描述", 0, "unknown", map[string]any{})
	if !strings.Contains(withoutDetails, "匿名用户") || strings.Contains(withoutDetails, "\n") {
		t.Fatalf("无详情日志格式不正确: %s", withoutDetails)
	}

	if extractRequestBody(&http.Request{}) != nil {
		t.Fatal("空 Body 应返回 nil")
	}
	if extractRequestBody(&http.Request{Body: failingRequestBody{}}) != nil {
		t.Fatal("读取失败应返回 nil")
	}
	longRaw := "%zz" + strings.Repeat("a", 1500)
	longBody := extractRequestBody(&http.Request{Body: io.NopCloser(strings.NewReader(longRaw))})
	text, ok := longBody.(string)
	if !ok || !strings.HasSuffix(text, constants.LOG_TRUNCATED_SUFFIX) || len(text) <= 1000 {
		t.Fatalf("超长原始请求体应被截断: %q", longBody)
	}
	if _, err := parseFormData("%zz"); err == nil {
		t.Fatal("非法表单应返回错误")
	}

	emptyVarsRequest := httptest.NewRequest(http.MethodGet, "/items/3003", nil)
	emptyVarsRequest = pathvar.WithVars(emptyVarsRequest, map[string]string{"id": ""})
	normalized, pathParams := normalizeApiLogPath(emptyVarsRequest.URL.Path, emptyVarsRequest)
	if normalized != "/items/3003" || pathParams != nil {
		t.Fatalf("路径参数为空时应原样返回: path=%s params=%v", normalized, pathParams)
	}

	sendApiLogToQueue(nil, nil, 0, "unknown", http.MethodGet, "/items", nil, "描述", nil, nil, 1)
	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	sendApiLogToQueue(logger, nil, 7, "alice", http.MethodGet, "/items", nil, "描述", nil, nil, 1)
	if err := logger.Close(); err != nil {
		t.Fatalf("关闭日志实例失败: %v", err)
	}
}

// TestApplyApiLogWrapperPassesRequest 覆盖 ApplyApiLog 包装函数与中间件链调用
func TestApplyApiLogWrapperPassesRequest(t *testing.T) {
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/items", nil)
	handler := ApplyApiLog(nil, nil, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}, "测试接口")
	handler(recorder, request)
	if recorder.Code != http.StatusOK {
		t.Fatalf("包装后的 handler 状态码不正确: %d", recorder.Code)
	}
}
