package graphql

import (
	"context"
	"encoding/json"
	"net/http"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/keys"
	"app/common/utils"
	"app/common/validation"
	"app/internal/svc"

	"github.com/99designs/gqlgen/graphql"
	"github.com/99designs/gqlgen/graphql/handler"
	"github.com/99designs/gqlgen/graphql/handler/transport"
	"github.com/vektah/gqlparser/v2/gqlerror"
	"go.opentelemetry.io/otel/trace"
)

// NewHandler 注册 HTTP POST 子图执行器与内部令牌校验
func NewHandler(services *svc.ServiceContext, tokens *utils.InternalTokenUtil, validator *validation.RequestValidator) http.HandlerFunc {
	server := handler.New(NewExecutableSchema(Config{Resolvers: &Resolver{services: services, validator: validator}}))
	server.AddTransport(transport.POST{})
	server.SetErrorPresenter(func(ctx context.Context, err error) *gqlerror.Error {
		result := graphql.DefaultErrorPresenter(ctx, err)
		status := http.StatusBadRequest
		code := "BAD_USER_INPUT"
		message := constants.GRAPHQL_ARGUMENTS_INVALID
		if business, ok := exceptions.IsBusinessError(err); ok {
			status, code, message = business.Code, "BUSINESS_ERROR", business.Message
		} else if len(result.Path) != 0 {
			status, code = http.StatusInternalServerError, "INTERNAL_SERVER_ERROR"
		}
		if status >= 500 {
			services.Logger.WithContext(ctx).Errorf(constants.GRAPHQL_FIELD_EXECUTION_FAILED, result.Path, err)
			message = constants.GRAPHQL_SERVICE_BUSY
		}
		result.Message = message
		result.Extensions = map[string]any{
			"httpStatus": status, "code": code, "errorId": code, "msg": message, "service": "gozero",
		}
		span := trace.SpanContextFromContext(ctx)
		if span.IsValid() {
			result.Extensions["traceId"] = span.TraceID().String()
		}
		return result
	})
	return func(w http.ResponseWriter, req *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		ctx := req.Context()
		token, _ := ctx.Value(keys.InternalTokenKey).(string)
		claims, err := tokens.ValidateInternalToken(token)
		id := viewerID(ctx)
		if id <= 0 {
			id = -1
		}
		if err != nil || claims.ExpiresAt == nil || claims.TokenType != constants.InternalTokenType ||
			claims.ServiceName != "graphql-gateway" || claims.UserID != id {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusUnauthorized)
			_ = json.NewEncoder(w).Encode(graphql.Response{
				Errors: gqlerror.List{{Message: constants.INTERNAL_TOKEN_INVALID,
					Extensions: map[string]any{"httpStatus": http.StatusUnauthorized, "code": "UNAUTHENTICATED"}}},
			})
			return
		}
		server.ServeHTTP(w, req)
	}
}
