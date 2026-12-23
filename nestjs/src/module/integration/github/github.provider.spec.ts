import { BusinessException } from "src/common/exceptions";
import { GithubOAuthProvider } from "./github.provider";

const mockOctokitState: {
  request: jest.Mock;
  octokitFetch?: (url: unknown, init?: unknown) => Promise<unknown>;
  defaultsFetch?: (url: unknown, init?: unknown) => Promise<unknown>;
} = { request: jest.fn() };

jest.mock("@octokit/rest", () => {
  class MockOctokit {
    constructor(options?: {
      request?: { fetch?: (url: unknown, init?: unknown) => Promise<unknown> };
    }) {
      if (options?.request?.fetch) {
        mockOctokitState.octokitFetch = options.request.fetch;
      }
    }

    static defaults(options?: {
      request?: { fetch?: (url: unknown, init?: unknown) => Promise<unknown> };
    }): typeof MockOctokit {
      if (options?.request?.fetch) {
        mockOctokitState.defaultsFetch = options.request.fetch;
      }
      return MockOctokit;
    }

    request = (...args: unknown[]): Promise<unknown> =>
      mockOctokitState.request(...args);
  }
  return { Octokit: MockOctokit };
});

const mockOAuthState: {
  createToken?: jest.Mock;
  authorizeUrl?: jest.Mock;
  options?: Record<string, unknown>;
} = {};

jest.mock("@octokit/oauth-app", () => {
  class MockOAuthApp {
    constructor(options: Record<string, unknown>) {
      mockOAuthState.options = options;
    }

    getWebFlowAuthorizationUrl(...args: unknown[]): unknown {
      return mockOAuthState.authorizeUrl!(...args);
    }

    createToken(...args: unknown[]): Promise<unknown> {
      return mockOAuthState.createToken!(...args);
    }
  }
  return { OAuthApp: MockOAuthApp };
});

const mockUndiciState: {
  fetch: jest.Mock;
  createdAgents: Array<{ close: jest.Mock }>;
} = { fetch: jest.fn(), createdAgents: [] };

jest.mock("undici", () => ({
  ProxyAgent: jest.fn(() => {
    const agent = { close: jest.fn().mockResolvedValue(undefined) };
    mockUndiciState.createdAgents.push(agent);
    return agent;
  }),
  fetch: (...args: unknown[]) => mockUndiciState.fetch(...args),
}));

const BASE_OAUTH: Record<string, unknown> = {
  clientId: "unit-test-client-id",
  clientSecret: "unit-test-client-secret",
  redirectUri: "http://localhost/callback",
  scope: "read:user,user:email",
  authorizeUrl: "https://github.example.com/login/oauth/authorize",
  accessTokenUrl: "https://github.example.com/login/oauth/access_token",
  userApiUrl: "https://api.github.com/user",
  emailsApiUrl: "https://api.github.com/user/emails",
  apiVersion: "2022-11-28",
  frontendSuccessUrl: "http://localhost:5173/oauth/success",
  frontendFailureUrl: "http://localhost:5173/oauth/failure",
  frontendBindUrl: "http://localhost:5173/account/security",
};

function createProvider(oauth: Record<string, unknown> = BASE_OAUTH): {
  provider: GithubOAuthProvider;
  spring: {
    findOrCreateGithubUser: jest.Mock;
    bindOAuthAccount: jest.Mock;
    createTokenTicket: jest.Mock;
  };
} {
  const spring = {
    findOrCreateGithubUser: jest.fn(),
    bindOAuthAccount: jest.fn(),
    createTokenTicket: jest.fn(),
  };
  const provider = new GithubOAuthProvider(
    { get: jest.fn(() => ({ oauth })) } as never,
    spring as never,
  );
  return { provider, spring };
}

function response(ok: boolean, status: number, text = ""): Response {
  return {
    ok,
    status,
    statusText: status === 200 ? "OK" : "Error",
    text: jest.fn().mockResolvedValue(text),
  } as unknown as Response;
}

describe("GithubOAuthProvider", () => {
  beforeEach(() => {
    mockOctokitState.request.mockReset();
    mockOAuthState.createToken = jest.fn().mockResolvedValue({
      authentication: { token: "gho_token" },
    });
    mockOAuthState.authorizeUrl = jest.fn().mockReturnValue({
      url: "https://github.com/login/oauth/authorize?client_id=unit-test-client-id&state=s1",
    });
    mockUndiciState.fetch.mockReset();
    mockUndiciState.createdAgents.splice(0);
    delete mockOctokitState.octokitFetch;
    delete mockOctokitState.defaultsFetch;
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("缺少 OAuth 配置时校验失败", () => {
    const provider = new GithubOAuthProvider(
      { get: () => ({}) } as never,
      {} as never,
    );
    expect(() => provider.validateConfig()).toThrow();
  });

  // 验证配置齐全时校验通过并映射前端地址
  it("配置齐全时校验通过并映射前端地址", () => {
    const { provider } = createProvider();

    expect(() => provider.validateConfig()).not.toThrow();
    expect(provider.frontend).toEqual({
      successUrl: "http://localhost:5173/oauth/success",
      failureUrl: "http://localhost:5173/oauth/failure",
      bindUrl: "http://localhost:5173/account/security",
    });
  });

  // 验证缺失字段时错误消息包含具体字段名
  it("缺失字段时消息包含字段名", () => {
    const { provider } = createProvider({ ...BASE_OAUTH, clientId: "  " });

    expect(() => provider.validateConfig()).toThrow(/clientId/);
  });

  // 验证数字、布尔与 bigint 配置值被转换为字符串
  it("非字符串配置值规范化为字符串", () => {
    const { provider } = createProvider({
      ...BASE_OAUTH,
      clientId: 123,
      clientSecret: true,
      scope: BigInt(10),
    });

    expect(() => provider.validateConfig()).not.toThrow();
    expect(provider.frontend.successUrl).toBe(
      "http://localhost:5173/oauth/success",
    );
  });

  // 验证授权地址保留配置的授权端点并合并 Octokit 生成参数
  it("buildAuthorizeUrl 保留配置端点并合并参数", async () => {
    const { provider } = createProvider();

    const url = await provider.buildAuthorizeUrl("state-1");

    expect(url).toBe(
      "https://github.example.com/login/oauth/authorize?client_id=unit-test-client-id&state=s1",
    );
    expect(mockOAuthState.options).toMatchObject({
      clientId: "unit-test-client-id",
      redirectUrl: "http://localhost/callback",
      allowSignup: true,
      defaultScopes: ["read:user", "user:email"],
    });
  });

  // 验证换取令牌成功时并行拉取资料与主邮箱并产出身份
  it("fetchIdentity 成功时返回完整身份", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.resolve({
          data: [
            { email: "other@example.com", primary: false, verified: true },
            { email: "primary@example.com", primary: true, verified: true },
          ],
        });
      }
      return Promise.resolve({
        data: {
          id: 99,
          login: "alice",
          name: " Alice ",
          html_url: "",
          avatar_url: null,
          email: null,
        },
      });
    });

    const identity = await provider.fetchIdentity("code-1");

    expect(mockOAuthState.createToken).toHaveBeenCalledWith({
      code: "code-1",
      redirectUrl: "http://localhost/callback",
    });
    expect(identity).toEqual({
      provider_user_id: "99",
      provider_login: "alice",
      provider_name: "Alice",
      provider_url: "https://github.com/alice",
      avatar_url: null,
      email: "primary@example.com",
    });
    expect(mockOctokitState.request).toHaveBeenCalledWith(
      "GET https://api.github.com/user",
      { headers: { "X-GitHub-Api-Version": "2022-11-28" } },
    );
  });

  // 验证用户自带邮箱与头像时优先使用用户资料
  it("fetchIdentity 用户资料自带邮箱与名称时优先使用", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.resolve({ data: [] });
      }
      return Promise.resolve({
        data: {
          id: 1,
          login: "bob",
          name: "",
          html_url: "https://github.com/bob",
          avatar_url: "https://avatar/bob.png",
          email: "bob@example.com",
        },
      });
    });

    const identity = await provider.fetchIdentity("code-2");

    expect(identity).toMatchObject({
      provider_name: "bob",
      provider_url: "https://github.com/bob",
      avatar_url: "https://avatar/bob.png",
      email: "bob@example.com",
    });
  });

  // 验证邮箱接口失败时降级为空邮箱
  it("fetchIdentity 邮箱请求失败时降级为空邮箱", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.reject(
          Object.assign(new Error("forbidden"), { status: 404 }),
        );
      }
      return Promise.resolve({ data: { id: 2, login: "carol", email: null } });
    });

    const identity = await provider.fetchIdentity("code-3");

    expect(identity.email).toBeNull();
    expect(mockOctokitState.request).toHaveBeenCalledTimes(2);
  });

  // 验证用户资料失败时抛出 502 并携带错误标识
  it("fetchIdentity 用户资料失败时抛出 502", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.resolve({ data: [] });
      }
      return Promise.reject(
        Object.assign(new Error("server error"), { status: 500 }),
      );
    });

    await expect(provider.fetchIdentity("code-4")).rejects.toMatchObject({
      status: 502,
      error: "GITHUB_USER_PROFILE_FAILED",
    });
  });

  // 验证可重试错误重试后再失败，重试次数为配置次数
  it("fetchIdentity 资料 5xx 时重试配置次数", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.resolve({ data: [] });
      }
      return Promise.reject(
        Object.assign(new Error("server error"), { status: 503 }),
      );
    });

    await expect(provider.fetchIdentity("code-5")).rejects.toMatchObject({
      status: 502,
    });
    const profileCalls = mockOctokitState.request.mock.calls.filter(
      (call) => call[0] === "GET https://api.github.com/user",
    );
    expect(profileCalls).toHaveLength(2);
  });

  // 验证用户资料缺少 id 或 login 时抛出无效资料错误
  it("fetchIdentity 用户资料缺少 id 时抛出 502", async () => {
    const { provider } = createProvider();
    mockOctokitState.request.mockImplementation((url: string) => {
      if (url.includes("/emails")) {
        return Promise.resolve({ data: [] });
      }
      return Promise.resolve({ data: { id: 0, login: "alice" } });
    });

    await expect(provider.fetchIdentity("code-6")).rejects.toMatchObject({
      status: 502,
      error: "GITHUB_USER_PROFILE_INVALID",
    });
  });

  // 验证换取令牌异常时转换为 502 并展开错误链
  it("fetchIdentity 令牌交换异常时展开错误链", async () => {
    const { provider } = createProvider();
    const error = Object.assign(new Error("fetch failed"), {
      code: "ECONNRESET",
    });
    mockOAuthState.createToken = jest.fn().mockRejectedValue(error);

    await expect(provider.fetchIdentity("code-7")).rejects.toMatchObject({
      status: 502,
      error: "GITHUB_ACCESS_TOKEN_FAILED",
    });
  });

  // 验证令牌缺失时抛出 502
  it("fetchIdentity 令牌缺失时抛出 502", async () => {
    const { provider } = createProvider();
    mockOAuthState.createToken = jest
      .fn()
      .mockResolvedValue({ authentication: { token: "" } });

    await expect(provider.fetchIdentity("code-8")).rejects.toMatchObject({
      status: 502,
      error: "GITHUB_ACCESS_TOKEN_FAILED",
    });
  });

  // 验证调用 Spring 创建或查找用户并规范化结果
  it("findOrCreateUser 与 bindAccount 转换 Spring 响应", async () => {
    const { provider, spring } = createProvider();
    spring.findOrCreateGithubUser.mockResolvedValue({
      code: 200,
      data: { id: 1 },
    });
    spring.bindOAuthAccount.mockResolvedValue({ data: { id: 1 } });

    const identity = {
      provider_user_id: "1",
      provider_login: "alice",
      provider_name: "Alice",
      provider_url: "https://github.com/alice",
      avatar_url: null,
      email: null,
    };

    await expect(provider.findOrCreateUser(identity)).resolves.toEqual({
      code: 200,
      data: { id: 1 },
    });
    await expect(provider.bindAccount(7, identity)).resolves.toEqual({
      code: 0,
      data: { id: 1 },
    });
    expect(spring.bindOAuthAccount).toHaveBeenCalledWith("github", 7, identity);
  });

  // 验证创建一次性登录票据
  it("createTicket 调用 Spring 并返回结果", async () => {
    const { provider, spring } = createProvider();
    spring.createTokenTicket.mockResolvedValue({
      code: 200,
      data: { ticket: "t1" },
    });

    await expect(provider.createTicket(7, "alice")).resolves.toEqual({
      code: 200,
      data: { ticket: "t1" },
    });
    expect(spring.createTokenTicket).toHaveBeenCalledWith(7, "alice");
  });

  // 验证失败日志消息展开业务异常的标识与消息
  it("failureMessage 展开业务异常标识", () => {
    const { provider } = createProvider();
    const error = new BusinessException("bad gateway", 502, "GITHUB_FAIL");

    const message = provider.failureMessage(error);

    expect(message).toContain("GITHUB_FAIL: bad gateway");
  });

  // 验证失败日志消息展开带错误码与 cause 的异常链
  it("failureMessage 展开带错误码与 cause 的异常链", () => {
    const { provider } = createProvider();
    const cause = Object.assign(new Error("socket hang up"), {
      code: "ECONNRESET",
    });
    const error = Object.assign(new Error("fetch failed"), { cause });

    const message = provider.failureMessage(error);

    expect(message).toContain("fetch failed");
    expect(message).toContain("socket hang up [ECONNRESET]");
  });

  // 验证失败日志消息处理字符串、对象与未知值
  it("failureMessage 处理字符串与未知值", () => {
    const { provider } = createProvider();

    expect(provider.failureMessage("plain-text")).toContain("plain-text");
    expect(provider.failureMessage({ code: 1 })).toContain('{"code":1}');
    expect(provider.failureMessage(null)).toContain("未知错误");
  });

  // 验证无代理时 fetchGithub 直接使用全局 fetch 并禁止重定向
  it("无代理时 fetchGithub 直接使用全局 fetch", async () => {
    const { provider } = createProvider();
    const originalFetch = globalThis.fetch;
    const fetchMock = jest.fn().mockResolvedValue(response(true, 200));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    try {
      await provider.buildAuthorizeUrl("s1");
      expect(mockOctokitState.defaultsFetch).toBeDefined();

      await mockOctokitState.defaultsFetch!("https://api.github.com/user", {
        headers: { a: "b" },
      });
      await mockOctokitState.defaultsFetch!(
        new URL("https://api.github.com/x"),
      );
      await mockOctokitState.defaultsFetch!({
        url: "https://api.github.com/y",
      });

      expect(fetchMock).toHaveBeenCalledTimes(3);
      expect(fetchMock.mock.calls[0][0]).toBe("https://api.github.com/user");
      expect(fetchMock.mock.calls[0][1]).toMatchObject({ redirect: "error" });
      expect(fetchMock.mock.calls[1][0]).toBe("https://api.github.com/x");
      expect(fetchMock.mock.calls[2][0]).toBe("https://api.github.com/y");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // 验证配置代理时经 undici ProxyAgent 转发并复用连接池
  it("配置代理时经 ProxyAgent 转发并关闭连接池", async () => {
    const { provider } = createProvider({
      ...BASE_OAUTH,
      proxyUrl: "http://127.0.0.1:7890",
    });
    await provider.buildAuthorizeUrl("s1");
    mockUndiciState.fetch.mockResolvedValue(response(true, 200));

    await mockOctokitState.defaultsFetch!("https://api.github.com/user");
    await mockOctokitState.defaultsFetch!("https://api.github.com/user");

    expect(mockUndiciState.createdAgents).toHaveLength(1);
    expect(mockUndiciState.fetch).toHaveBeenCalledTimes(2);
    expect(mockUndiciState.fetch.mock.calls[0]![1]).toMatchObject({
      dispatcher: mockUndiciState.createdAgents[0],
    });

    await provider.onModuleDestroy();
    expect(mockUndiciState.createdAgents[0]!.close).toHaveBeenCalledTimes(1);
    await provider.onModuleDestroy();
    expect(mockUndiciState.createdAgents[0]!.close).toHaveBeenCalledTimes(1);
  });

  // 验证代理优先取配置，其次按环境变量优先级回退
  it("代理地址优先配置其次环境变量", () => {
    const envKeys = [
      "HTTPS_PROXY",
      "https_proxy",
      "HTTP_PROXY",
      "http_proxy",
    ] as const;
    const saved: Record<string, string | undefined> = {};
    for (const key of envKeys) {
      saved[key] = process.env[key];
      delete process.env[key];
    }
    try {
      const readProxy = (oauth: Record<string, unknown>): string =>
        (
          createProvider(oauth).provider as unknown as {
            githubProxyUrl: string;
          }
        ).githubProxyUrl;

      expect(
        readProxy({ ...BASE_OAUTH, proxyUrl: "http://config-proxy:8080" }),
      ).toBe("http://config-proxy:8080");
      expect(readProxy(BASE_OAUTH)).toBe("");

      process.env.https_proxy = "http://https-lower:8080";
      expect(readProxy(BASE_OAUTH)).toBe("http://https-lower:8080");
      delete process.env.https_proxy;

      process.env.HTTP_PROXY = "http://http-upper:8080";
      expect(readProxy(BASE_OAUTH)).toBe("http://http-upper:8080");
      delete process.env.HTTP_PROXY;

      process.env.http_proxy = "http://http-lower:8080";
      expect(readProxy(BASE_OAUTH)).toBe("http://http-lower:8080");
    } finally {
      for (const key of envKeys) {
        if (saved[key] === undefined) {
          delete process.env[key];
        } else {
          process.env[key] = saved[key];
        }
      }
    }
  });
});
