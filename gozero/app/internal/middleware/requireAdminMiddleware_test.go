package middleware

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"

	"app/common/keys"
)

type stubAdminChecker struct {
	isAdmin bool
	err     error
	called  bool
}

func (s *stubAdminChecker) IsAdminUser(context.Context, int64) (bool, error) {
	s.called = true
	return s.isAdmin, s.err
}

func TestRequireAdminRoleBranches(t *testing.T) {
	if err := requireAdminRole(context.Background(), &stubAdminChecker{isAdmin: true}); err == nil {
		t.Fatal("缺少用户 ID 时应返回未登录错误")
	}

	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(7))
	c1 := &stubAdminChecker{isAdmin: false}
	if err := requireAdminRole(ctx, c1); err == nil || !c1.called {
		t.Fatal("非管理员应返回权限拒绝错误且查询了管理员身份")
	}

	c2 := &stubAdminChecker{isAdmin: true}
	if err := requireAdminRole(ctx, c2); err != nil {
		t.Fatalf("管理员访问不应报错: %v", err)
	}

	if err := requireAdminRole(ctx, nil); err == nil {
		t.Fatal("adminChecker 为空时应拒绝访问")
	}

	c3 := &stubAdminChecker{err: errors.New("downstream unavailable")}
	if err := requireAdminRole(ctx, c3); err == nil {
		t.Fatal("管理员查询下游异常时应返回错误而不是放行")
	}
}

func TestRequireAdminMiddlewareHTTPStatuses(t *testing.T) {
	mw := NewRequireAdminMiddleware(&stubAdminChecker{isAdmin: true}, nil)
	called := false
	handler := mw.Handle(func(w http.ResponseWriter, r *http.Request) {
		called = true
		w.WriteHeader(http.StatusOK)
	})

	reqUnlogin := httptest.NewRequest(http.MethodPost, "/task/syncer", nil)
	recUnlogin := httptest.NewRecorder()
	handler(recUnlogin, reqUnlogin)
	if recUnlogin.Code != http.StatusUnauthorized || called {
		t.Fatalf("未登录应返回 401 且不调用下游 handler，实际 %d called=%v", recUnlogin.Code, called)
	}

	reqOK := httptest.NewRequest(http.MethodPost, "/task/syncer", nil).WithContext(
		context.WithValue(context.Background(), keys.UserIDKey, int64(1)),
	)
	recOK := httptest.NewRecorder()
	handler(recOK, reqOK)
	if recOK.Code != http.StatusOK || !called {
		t.Fatalf("管理员应返回 200 并调用下游 handler，实际 %d", recOK.Code)
	}
}
