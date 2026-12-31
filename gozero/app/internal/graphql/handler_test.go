package graphql

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"app/common/utils"
	"app/internal/middleware"
)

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
