package utils

import (
	"net/http/httptest"
	"testing"
)

// TestResolveClientIPPrefersForwardedHeader 校验优先使用网关透传的最左客户端地址
func TestResolveClientIPPrefersForwardedHeader(t *testing.T) {
	req := httptest.NewRequest("GET", "/ws", nil)
	req.Header.Set("X-Forwarded-For", "203.0.113.5, 10.0.0.2")
	req.Header.Set("X-Real-IP", "198.51.100.9")
	req.RemoteAddr = "127.0.0.1:1234"
	if got := ResolveClientIP(req); got != "203.0.113.5" {
		t.Fatalf("应优先取 X-Forwarded-For 最左地址: %s", got)
	}
}

// TestResolveClientIPFallsBackToRemoteAddr 校验无转发头时回退到连接地址
func TestResolveClientIPFallsBackToRemoteAddr(t *testing.T) {
	req := httptest.NewRequest("GET", "/ws", nil)
	req.RemoteAddr = "127.0.0.1:1234"
	if got := ResolveClientIP(req); got != "127.0.0.1:1234" {
		t.Fatalf("无转发头时应回退 RemoteAddr: %s", got)
	}
	if got := ResolveClientIP(nil); got != "" {
		t.Fatalf("nil 请求应返回空字符串: %s", got)
	}
}
