import { OAuth2Service } from "./oauth2.service";
import type { OAuthProvider } from "./oauth2.types";

function setup(userId?: number, oauth2Repository?: { insert: jest.Mock }) {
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
    oauth2Repository as never,
  );
  return {
    service,
    redis,
    logger,
    buildAuthorizeUrl,
    createTicket,
    provider,
    oauth2Repository,
  };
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
  const oauth2Repository = { insert: jest.fn().mockResolvedValue(undefined) };
  const { service, redis, createTicket } = setup(undefined, oauth2Repository);
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/", userId: 23 }));
  const url = new URL(
    await service.handleCallback({ state: "state", error: "access_denied" }),
  );
  expect(url.pathname).toBe("/account/security");
  expect(url.searchParams.get("bind_error")).toBe("google");
  expect(url.searchParams.get("reason")).toBe("cancelled");
  expect(createTicket).not.toHaveBeenCalled();
  expect(redis.del).toHaveBeenCalledWith("oauth:google:state:state");
  expect(oauth2Repository.insert).toHaveBeenCalledWith({
    provider: "google",
    intent: "bind",
    user_id: "23",
    success: 0,
    reason: "cancelled",
  });
});

// 验证登录成功时记录用户与成功原因
it("登录回调成功时写入成功记录", async () => {
  const oauth2Repository = { insert: jest.fn().mockResolvedValue(undefined) };
  const { service, redis, provider } = setup(undefined, oauth2Repository);
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/" }));
  (provider.fetchIdentity as jest.Mock).mockResolvedValue({
    provider_user_id: "p1",
  });
  (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
    code: 200,
    data: { id: 5, name: "alice" },
  });

  await service.handleCallback({ state: "state", code: "code-1" });

  expect(oauth2Repository.insert).toHaveBeenCalledWith({
    provider: "google",
    intent: "login",
    user_id: "5",
    success: 1,
    reason: "success",
  });
});

// 验证身份换取失败时记录失败原因且不影响失败重定向
it("登录回调失败时写入失败记录", async () => {
  const oauth2Repository = { insert: jest.fn().mockResolvedValue(undefined) };
  const { service, redis, provider } = setup(undefined, oauth2Repository);
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/" }));
  (provider.fetchIdentity as jest.Mock).mockRejectedValue(
    new Error("bad code"),
  );

  const url = new URL(
    await service.handleCallback({ state: "state", code: "code-1" }),
  );

  expect(url.searchParams.get("oauth_error")).toBe("google");
  expect(oauth2Repository.insert).toHaveBeenCalledWith({
    provider: "google",
    intent: "login",
    user_id: null,
    success: 0,
    reason: "oauth_failed",
  });
});

// 验证回调记录写入异常时仍正常返回重定向地址
it("回调记录写入失败时不影响登录重定向", async () => {
  const oauth2Repository = {
    insert: jest.fn().mockRejectedValue(new Error("db down")),
  };
  const { service, redis, provider } = setup(undefined, oauth2Repository);
  redis.get.mockResolvedValue(JSON.stringify({ redirect: "/" }));
  (provider.fetchIdentity as jest.Mock).mockResolvedValue({
    provider_user_id: "p1",
  });
  (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
    code: 200,
    data: { id: 5, name: "alice" },
  });

  const url = new URL(
    await service.handleCallback({ state: "state", code: "code-1" }),
  );

  expect(url.searchParams.get("ticket")).toBe("ticket-1");
});
