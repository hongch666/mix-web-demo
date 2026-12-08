import { OAuth2Service } from "./oauth2.service";
import type { OAuthProvider } from "./oauth2.types";

function setup(userId?: number) {
  const redis = { set: jest.fn(), get: jest.fn(), del: jest.fn() };
  const logger = { error: jest.fn() };
  const buildAuthorizeUrl = jest
    .fn()
    .mockResolvedValue("https://example.org/authorize?response_type=code");
  const createTicket = jest
    .fn()
    .mockResolvedValue({ code: 200, data: { ticket: "ticket-1" } });
  const provider: OAuthProvider = {
    name: "google",
    frontend: {
      successUrl: "http://localhost:5173",
      failureUrl: "http://localhost:5173/login",
      bindUrl: "http://localhost:5173/account/security",
    },
    successParams: { provider: "google" },
    validateConfig: jest.fn(),
    buildAuthorizeUrl,
    fetchIdentity: jest.fn(),
    findOrCreateUser: jest.fn(),
    bindAccount: jest.fn(),
    createTicket,
    failureMessage: jest.fn().mockReturnValue("oauth failed"),
  };
  const service = new OAuth2Service(
    { getClient: () => redis } as never,
    logger as never,
    provider,
    {
      get: (key: string) => (key === "userId" ? userId : userId && "session"),
    } as never,
  );
  return { service, redis, logger, buildAuthorizeUrl, createTicket };
}

it("拒绝匿名发起绑定", async () => {
  const { service, redis } = setup();
  await expect(service.buildAuthorizeUrl({ intent: "bind" })).rejects.toThrow();
  expect(redis.set).not.toHaveBeenCalled();
});

it("使用认证上下文保存 Google 绑定用户", async () => {
  const { service, redis, buildAuthorizeUrl } = setup(23);
  const authorization = await service.buildAuthorizeUrl({ intent: "bind" });
  expect(redis.set).toHaveBeenCalledWith(
    "oauth:google:state:" + authorization.state,
    JSON.stringify({ redirect: "/", userId: 23 }),
    "EX",
    600,
  );
  expect(buildAuthorizeUrl).toHaveBeenCalledWith(authorization.state);
});

it("取消 Google 绑定时返回安全页且不签票", async () => {
  const { service, redis, createTicket } = setup();
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/", userId: 23 }));
  const url = new URL(
    await service.handleCallback({ state: "state", error: "access_denied" }),
  );
  expect(url.pathname).toBe("/account/security");
  expect(url.searchParams.get("bind_error")).toBe("google");
  expect(url.searchParams.get("reason")).toBe("cancelled");
  expect(createTicket).not.toHaveBeenCalled();
  expect(redis.del).toHaveBeenCalledWith("oauth:google:state:state");
});
