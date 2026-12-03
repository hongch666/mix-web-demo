jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import { OAuth2Service } from "./oauth2.service";

const config = {
  clientId: "unit-client",
  clientSecret: "unit-secret",
  redirectUri: "http://localhost:8080/google/callback",
  scope: "openid email profile",
  authorizeUrl: "https://example.org/authorize",
  accessTokenUrl: "https://example.org/token",
  userApiUrl: "https://example.org/userinfo",
  frontendSuccessUrl: "http://localhost:5173",
  frontendFailureUrl: "http://localhost:5173/login",
  frontendBindUrl: "http://localhost:5173/account/security",
};

function setup(userId?: number) {
  const redis = { set: jest.fn(), get: jest.fn(), del: jest.fn() };
  const spring = {
    bindOAuthAccount: jest.fn(),
    createGoogleTokenTicket: jest.fn(),
  };
  const service = new OAuth2Service(
    {
      get: (key: string) => (key === "google" ? { oauth: config } : undefined),
    } as never,
    { getClient: () => redis } as never,
    spring as never,
    { error: jest.fn() } as never,
    "google",
    {
      get: (key: string) => (key === "userId" ? userId : userId && "session"),
    } as never,
  );
  return { service, redis, spring };
}

it("拒绝匿名发起绑定", async () => {
  const { service, redis } = setup();
  await expect(service.buildAuthorizeUrl({ intent: "bind" })).rejects.toThrow();
  expect(redis.set).not.toHaveBeenCalled();
});

it("使用认证上下文保存 Google 绑定用户", async () => {
  const { service, redis } = setup(23);
  const authorization = await service.buildAuthorizeUrl({ intent: "bind" });
  expect(redis.set).toHaveBeenCalledWith(
    "oauth:google:state:" + authorization.state,
    JSON.stringify({ redirect: "/", userId: 23 }),
    "EX",
    600,
  );
  expect(
    new URL(authorization.authorizeUrl).searchParams.get("response_type"),
  ).toBe("code");
});

it("取消 Google 绑定时返回安全页且不签票", async () => {
  const { service, redis, spring } = setup();
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/", userId: 23 }));
  const url = new URL(
    await service.handleCallback({ state: "state", error: "access_denied" }),
  );
  expect(url.pathname).toBe("/account/security");
  expect(url.searchParams.get("bind_error")).toBe("google");
  expect(url.searchParams.get("reason")).toBe("cancelled");
  expect(spring.createGoogleTokenTicket).not.toHaveBeenCalled();
  expect(redis.del).toHaveBeenCalledWith("oauth:google:state:state");
});
