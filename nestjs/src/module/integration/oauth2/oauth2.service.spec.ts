import { OAuth2Service } from "./oauth2.service";
import type { OAuthProvider } from "./oauth2.types";

function setup(userId?: number, oauth2Repository?: { insert: jest.Mock }) {
  const redis = {
    set: jest.fn(),
    getdel: jest.fn(),
    del: jest.fn(),
    eval: jest.fn(),
  };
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
  redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/", userId: 23 }));
  const url = new URL(
    await service.handleCallback({ state: "state", error: "access_denied" }),
  );
  expect(url.pathname).toBe("/account/security");
  expect(url.searchParams.get("bind_error")).toBe("google");
  expect(url.searchParams.get("reason")).toBe("cancelled");
  expect(createTicket).not.toHaveBeenCalled();
  expect(redis.getdel).toHaveBeenCalledWith("oauth:google:state:state");
  expect(redis.del).not.toHaveBeenCalled();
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
  redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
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
  redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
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
  redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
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

describe("OAuth2Service 补充分支", () => {
  // 验证 Redis 不可用时授权与回调都降级
  it("Redis 客户端缺失时授权返回 503 回调返回失败页", async () => {
    const redis = {
      set: jest.fn(),
      getdel: jest.fn(),
      del: jest.fn(),
      eval: jest.fn(),
    };
    const provider = setup().provider;
    const service = new OAuth2Service(
      { getClient: () => null } as never,
      { error: jest.fn() } as never,
      provider,
    );

    await expect(
      service.buildAuthorizeUrl({ redirect: "/profile" }),
    ).rejects.toMatchObject({ status: 503 });

    const url = new URL(
      await service.handleCallback({ state: "s1", code: "c1" }),
    );
    expect(url.searchParams.get("oauth_error")).toBe("google");
    expect(redis.set).not.toHaveBeenCalled();
  });

  // 验证绑定缺少会话、绑定地址非法与配置校验失败均被拒绝
  it("绑定缺少会话或绑定地址非法时拒绝", async () => {
    const { service, provider, redis } = setup(23);
    (service as unknown as { cls?: { get: (key: string) => unknown } }).cls = {
      get: (key: string) => (key === "userId" ? 23 : undefined),
    };
    await expect(
      service.buildAuthorizeUrl({ intent: "bind" }),
    ).rejects.toMatchObject({ status: 401 });
    expect(redis.set).not.toHaveBeenCalled();

    provider.frontend.bindUrl = "javascript:alert(1)";
    const withSession = setup(23);
    withSession.provider.frontend.bindUrl = "javascript:alert(1)";
    (
      withSession.service as unknown as {
        cls: { get: (key: string) => unknown };
      }
    ).cls = { get: (key: string) => (key === "userId" ? 23 : "session-1") };
    await expect(
      withSession.service.buildAuthorizeUrl({ intent: "bind" }),
    ).rejects.toMatchObject({ status: 503 });

    (provider.validateConfig as jest.Mock).mockImplementationOnce(() => {
      throw new Error("config invalid");
    });
    await expect(service.buildAuthorizeUrl({ redirect: "/x" })).rejects.toThrow(
      "config invalid",
    );
  });

  // 验证跳转地址规范化规则
  it("规范化跳转路径并拒绝外链", async () => {
    const cases: Array<[string | undefined, string]> = [
      [undefined, "/"],
      ["   ", "/"],
      ["https://evil.example.com", "/"],
      ["http://evil.example.com", "/"],
      ["//evil.example.com", "/"],
      ["profile", "/profile"],
      ["/profile", "/profile"],
    ];
    for (const [redirect, expected] of cases) {
      const { service, redis } = setup();
      redis.set.mockResolvedValue("OK");

      await service.buildAuthorizeUrl({ redirect });

      const payload = JSON.parse(redis.set.mock.calls[0][1] as string);
      expect(payload).toEqual({ redirect: expected });
    }
  });

  // 验证 state 缺失、过期、格式非法与缺少 code 的错误原因
  it("回调按失败原因返回错误页", async () => {
    const cases: Array<{
      query: { state?: string; code?: string; error?: string };
      stored?: string | null;
      reason: string;
    }> = [
      { query: {}, reason: "missing_state" },
      {
        query: { state: "s1", code: "c1" },
        stored: null,
        reason: "oauth_failed",
      },
      {
        query: { state: "s1", code: "c1" },
        stored: "{bad-json",
        reason: "oauth_failed",
      },
      {
        query: { state: "s1" },
        stored: JSON.stringify({ redirect: "/" }),
        reason: "missing_code",
      },
    ];
    for (const item of cases) {
      const repo = { insert: jest.fn().mockResolvedValue(undefined) };
      const { service, redis } = setup(undefined, repo);
      if (item.stored !== undefined) {
        redis.getdel.mockResolvedValue(item.stored);
      }
      const url = new URL(await service.handleCallback(item.query));
      expect(url.searchParams.get("oauth_error")).toBe("google");
      expect(repo.insert).toHaveBeenCalledWith(
        expect.objectContaining({ success: 0, reason: item.reason }),
      );
    }
  });

  // 验证登录回调被用户取消与授权服务报错时都记录失败
  it("登录回调 error 参数区分取消与异常", async () => {
    for (const [error, expected] of [
      ["access_denied", "cancelled"],
      ["server_error", "oauth_failed"],
    ]) {
      const oauth2Repository = {
        insert: jest.fn().mockResolvedValue(undefined),
      };
      const { service, redis } = setup(undefined, oauth2Repository);
      redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));

      const url = new URL(await service.handleCallback({ state: "s1", error }));

      expect(url.searchParams.get("oauth_error")).toBe("google");
      expect(oauth2Repository.insert).toHaveBeenCalledWith(
        expect.objectContaining({
          intent: "login",
          user_id: null,
          success: 0,
          reason: expected,
        }),
      );
    }
  });

  // 验证绑定成功、冲突与其他失败返回对应原因
  it("绑定回调按 Spring 返回码跳转并记录", async () => {
    const cases: Array<[number, string | null, string]> = [
      [200, null, "success"],
      [409, "conflict", "conflict"],
      [500, "oauth_failed", "oauth_failed"],
    ];
    for (const [code, reason, savedReason] of cases) {
      const oauth2Repository = {
        insert: jest.fn().mockResolvedValue(undefined),
      };
      const { service, redis, provider } = setup(undefined, oauth2Repository);
      redis.getdel.mockResolvedValue(
        JSON.stringify({ redirect: "/", userId: 23 }),
      );
      (provider.fetchIdentity as jest.Mock).mockResolvedValue({
        provider_user_id: "p1",
      });
      (provider.bindAccount as jest.Mock).mockResolvedValue({
        code,
        data: undefined,
      });

      const url = new URL(
        await service.handleCallback({ state: "s1", code: "c1" }),
      );

      expect(url.searchParams.get("bound")).toBe(
        reason === null ? "google" : null,
      );
      expect(url.searchParams.get("reason")).toBe(reason);
      expect(oauth2Repository.insert).toHaveBeenCalledWith({
        provider: "google",
        intent: "bind",
        user_id: "23",
        success: code === 200 ? 1 : 0,
        reason: savedReason,
      });
    }
  });

  // 验证登录回调邮箱冲突、缺少用户与票据异常
  it("登录回调按 Spring 响应处理冲突与失败", async () => {
    const conflictRepo = { insert: jest.fn().mockResolvedValue(undefined) };
    const conflict = setup(undefined, conflictRepo);
    conflict.redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
    (conflict.provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (conflict.provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 409,
    });
    const conflictUrl = new URL(
      await conflict.service.handleCallback({ state: "s1", code: "c1" }),
    );
    expect(conflictUrl.searchParams.get("reason")).toBe("email_conflict");
    expect(conflictRepo.insert).toHaveBeenCalledWith(
      expect.objectContaining({ success: 0, reason: "email_conflict" }),
    );

    const noUserRepo = { insert: jest.fn().mockResolvedValue(undefined) };
    const noUser = setup(undefined, noUserRepo);
    noUser.redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
    (noUser.provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (noUser.provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: {},
    });
    const noUserUrl = new URL(
      await noUser.service.handleCallback({ state: "s1", code: "c1" }),
    );
    expect(noUserUrl.searchParams.get("oauth_error")).toBe("google");
    expect(noUserRepo.insert).toHaveBeenCalledWith(
      expect.objectContaining({ success: 0, reason: "ticket_failed" }),
    );
    expect((noUser.provider.createTicket as jest.Mock).mock.calls).toHaveLength(
      0,
    );

    for (const ticketResult of [
      { code: 500, data: {} },
      { code: 200, data: {} },
      { code: 200, data: null },
    ]) {
      const repo = { insert: jest.fn().mockResolvedValue(undefined) };
      const { service, redis, provider } = setup(undefined, repo);
      redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
      (provider.fetchIdentity as jest.Mock).mockResolvedValue({
        provider_user_id: "p1",
      });
      (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
        code: 200,
        data: { id: 5, name: "alice" },
      });
      (provider.createTicket as jest.Mock).mockResolvedValue(ticketResult);
      const url = new URL(
        await service.handleCallback({ state: "s1", code: "c1" }),
      );
      expect(url.searchParams.get("oauth_error")).toBe("google");
      expect(repo.insert).toHaveBeenCalledWith(
        expect.objectContaining({
          intent: "login",
          user_id: "5",
          success: 0,
        }),
      );
    }
  });

  // 验证登录成功时携带成功参数并回退失败页默认地址
  it("登录成功拼接成功参数与回退失败页默认地址", async () => {
    const { service, redis, provider } = setup();
    provider.frontend.failureUrl = "";
    redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/articles" }));
    (provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: { id: 5, name: "alice" },
    });

    const success = new URL(
      await service.handleCallback({ state: "s1", code: "c1" }),
    );
    expect(success.searchParams.get("ticket")).toBe("ticket-1");
    expect(success.searchParams.get("provider")).toBe("google");
    expect(success.searchParams.get("redirect")).toBe("/articles");

    (provider.fetchIdentity as jest.Mock).mockRejectedValue("string-error");
    const failure = new URL(
      await service.handleCallback({ state: "s1", code: "c1" }),
    );
    expect(failure.origin).toBe("http://localhost:5173");
    expect(failure.pathname).toBe("/login");
    expect(failure.searchParams.get("oauth_error")).toBe("google");
  });

  // 验证绑定身份阶段异常时落库并跳回安全页
  it("绑定身份异常时记录失败并跳回安全页", async () => {
    const repo = { insert: jest.fn().mockRejectedValue("db-string-error") };
    const { service, redis, provider, logger } = setup(undefined, repo);
    redis.getdel.mockResolvedValue(
      JSON.stringify({ redirect: "/", userId: 23 }),
    );
    (provider.fetchIdentity as jest.Mock).mockRejectedValue(
      new Error("identity failed"),
    );

    const url = new URL(
      await service.handleCallback({ state: "s1", code: "c1" }),
    );

    expect(url.pathname).toBe("/account/security");
    expect(url.searchParams.get("bind_error")).toBe("google");
    expect(url.searchParams.get("reason")).toBe("oauth_failed");
    expect(repo.insert).toHaveBeenCalledWith({
      provider: "google",
      intent: "bind",
      user_id: "23",
      success: 0,
      reason: "oauth_failed",
    });
    expect(logger.error).toHaveBeenCalled();
  });

  // 验证 state 通过原子 GETDEL 消费，不再单独调用 DEL
  it("回调通过原子 GETDEL 消费 state", async () => {
    const { service, redis, provider } = setup();
    redis.getdel.mockResolvedValue(JSON.stringify({ redirect: "/" }));
    (provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: { id: 5, name: "alice" },
    });

    await service.handleCallback({ state: "s1", code: "c1" });

    expect(redis.getdel).toHaveBeenCalledTimes(1);
    expect(redis.getdel).toHaveBeenCalledWith("oauth:google:state:s1");
    expect(redis.del).not.toHaveBeenCalled();
  });

  // 并发重放同一 state 时仅一次消费成功，另一次被拒绝
  it("并发重放同一 state 时仅一次成功", async () => {
    const store = new Map<string, string>([
      ["oauth:google:state:replay", JSON.stringify({ redirect: "/" })],
    ]);
    const redis = {
      set: jest.fn(),
      getdel: jest.fn(async (key: string): Promise<string | null> => {
        const value = store.get(key) ?? null;
        store.delete(key);
        return value;
      }),
      del: jest.fn(),
    };
    const base = setup();
    const provider = base.provider;
    (provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: { id: 5, name: "alice" },
    });
    const service = new OAuth2Service(
      { getClient: () => redis } as never,
      base.logger as never,
      provider,
    );

    const [first, second] = await Promise.all([
      service.handleCallback({ state: "replay", code: "c1" }),
      service.handleCallback({ state: "replay", code: "c1" }),
    ]);
    const firstUrl = new URL(first);
    const secondUrl = new URL(second);

    expect(redis.getdel).toHaveBeenCalledTimes(2);
    expect(
      [firstUrl, secondUrl].filter((url) => url.searchParams.has("ticket")),
    ).toHaveLength(1);
    expect(
      [firstUrl, secondUrl].filter((url) =>
        url.searchParams.has("oauth_error"),
      ),
    ).toHaveLength(1);
    expect(store.size).toBe(0);
  });

  // ioredis 不支持 getdel 时降级为 Lua 原子读取并删除
  it("无 getdel 方法时降级为 Lua 脚本原子消费 state", async () => {
    const redis = {
      set: jest.fn(),
      eval: jest.fn().mockResolvedValue(JSON.stringify({ redirect: "/home" })),
      del: jest.fn(),
    };
    const base = setup();
    const provider = base.provider;
    (provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: { id: 5, name: "alice" },
    });
    const service = new OAuth2Service(
      { getClient: () => redis } as never,
      base.logger as never,
      provider,
    );

    const url = new URL(
      await service.handleCallback({ state: "lua", code: "c1" }),
    );

    expect(url.searchParams.get("redirect")).toBe("/home");
    expect(redis.eval).toHaveBeenCalledWith(
      expect.stringContaining('redis.call("del"'),
      1,
      "oauth:google:state:lua",
    );
    expect(redis.del).not.toHaveBeenCalled();
  });

  // 服务端 Redis < 6.2 不支持 getdel 抛 unknown command 时降级 Lua，且并发回调只消费一次
  it("getdel 抛错时降级 eval 原子消费且并发重放只有一次成功", async () => {
    const store = new Map<string, string>([
      ["oauth:google:state:fallback", JSON.stringify({ redirect: "/" })],
    ]);
    const redis = {
      set: jest.fn(),
      getdel: jest
        .fn()
        .mockRejectedValue(new Error("ERR unknown command 'getdel'")),
      eval: jest.fn(
        async (
          _script: string,
          _numKeys: number,
          key: string,
        ): Promise<string | null> => {
          const value = store.get(key) ?? null;
          store.delete(key);
          return value;
        },
      ),
      del: jest.fn(),
    };
    const base = setup();
    const provider = base.provider;
    (provider.fetchIdentity as jest.Mock).mockResolvedValue({
      provider_user_id: "p1",
    });
    (provider.findOrCreateUser as jest.Mock).mockResolvedValue({
      code: 200,
      data: { id: 5, name: "alice" },
    });
    const logger = { error: jest.fn(), warning: jest.fn() };
    const service = new OAuth2Service(
      { getClient: () => redis } as never,
      logger as never,
      provider,
    );

    const [first, second] = await Promise.all([
      service.handleCallback({ state: "fallback", code: "c1" }),
      service.handleCallback({ state: "fallback", code: "c1" }),
    ]);
    const firstUrl = new URL(first);
    const secondUrl = new URL(second);

    expect(redis.getdel).toHaveBeenCalledTimes(2);
    expect(redis.eval).toHaveBeenCalledTimes(2);
    expect(
      [firstUrl, secondUrl].filter((url) => url.searchParams.has("ticket")),
    ).toHaveLength(1);
    expect(
      [firstUrl, secondUrl].filter((url) =>
        url.searchParams.has("oauth_error"),
      ),
    ).toHaveLength(1);
    expect(store.size).toBe(0);
    expect(logger.warning).toHaveBeenCalled();
  });

  // getdel 正常返回 null 表示 state 不存在时不重复执行 Lua，直接 fail-closed
  it("getdel 返回 null 时不触发 Lua 降级", async () => {
    const { service, redis } = setup();
    redis.getdel.mockResolvedValue(null);

    const url = new URL(await service.handleCallback({ state: "missing" }));

    expect(url.searchParams.get("oauth_error")).toBe("google");
    expect(redis.eval).not.toHaveBeenCalled();
  });

  // getdel 与降级 eval 均失败时按原失败契约返回失败跳转，不静默通过
  it("getdel 与降级 eval 均失败时返回失败跳转", async () => {
    const redis = {
      set: jest.fn(),
      getdel: jest.fn().mockRejectedValue(new Error("unknown command")),
      eval: jest.fn().mockRejectedValue(new Error("lua failed")),
      del: jest.fn(),
    };
    const base = setup();
    const logger = { error: jest.fn(), warning: jest.fn() };
    const service = new OAuth2Service(
      { getClient: () => redis } as never,
      logger as never,
      base.provider,
    );

    const url = new URL(await service.handleCallback({ state: "s-down" }));

    expect(url.searchParams.get("oauth_error")).toBe("google");
    expect(redis.eval).toHaveBeenCalledTimes(1);
    expect(logger.warning).toHaveBeenCalledTimes(1);
    expect(logger.error).toHaveBeenCalled();
  });
});
