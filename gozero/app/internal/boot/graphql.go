package boot

import (
	"net/http"

	"app/common/utils"
	"app/common/validation"
	"app/internal/config"
	"app/internal/graphql"
	"app/internal/middleware"
	"app/internal/svc"

	"github.com/zeromicro/go-zero/rest"
)

func registerGraphqlRoute(server *rest.Server, c config.Config, services *svc.ServiceContext) {
	tokens, err := utils.NewInternalTokenUtil(c.InternalToken.Secret, c.InternalToken.Expiration)
	if err != nil {
		panic(err)
	}
	validator, err := validation.NewRequestValidator()
	if err != nil {
		panic(err)
	}
	execute := middleware.NewUserContextMiddleware().Handle(graphql.NewHandler(services, tokens, validator))
	route := func(w http.ResponseWriter, req *http.Request) {
		origin := req.Header.Get("Origin")
		allowed := origin == "http://localhost:8080" || origin == "http://127.0.0.1:8080"
		if allowed {
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Add("Vary", "Origin")
		}
		if req.Method == http.MethodOptions {
			if !allowed {
				w.WriteHeader(http.StatusMethodNotAllowed)
				return
			}
			w.Header().Set("Access-Control-Allow-Methods", http.MethodPost)
			w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type, X-User-Id, X-Internal-Token")
			w.WriteHeader(http.StatusNoContent)
			return
		}
		execute(w, req)
	}
	server.AddRoutes([]rest.Route{
		{Method: http.MethodPost, Path: "/_graphql", Handler: route},
		{Method: http.MethodOptions, Path: "/_graphql", Handler: route},
	})
}
