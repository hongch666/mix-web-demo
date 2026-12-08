import { Injectable } from "@nestjs/common";
import type { OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import type { OAuthApp } from "@octokit/oauth-app";
import type { Dispatcher } from "undici";
import { Defaults, ErrorIds, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import type {
  GithubOAuthConfig,
  OAuthFrontendConfig,
  OAuthIdentity,
  OAuthProvider,
  OAuthProviderResult,
} from "src/module/integration/oauth2";
import { SpringClientService } from "src/module/common/client";

/** GitHub 用户资料端点返回的字段子集 */
interface GithubUserResponse {
  id?: number;
  login?: string;
  name?: string | null;
  html_url?: string;
  avatar_url?: string | null;
  email?: string | null;
}

/** GitHub 邮箱端点返回的字段子集 */
interface GithubEmailResponse {
  email?: string;
  primary?: boolean;
  verified?: boolean;
}

/**
 * GitHub OAuth 平台适配器，封装 Octokit 授权、代理、重试与用户身份解析
 */
@Injectable()
export class GithubOAuthProvider implements OAuthProvider, OnModuleDestroy {
  readonly name = "github" as const;

  readonly frontend: OAuthFrontendConfig;

  private readonly config: GithubOAuthConfig;

  private readonly githubProxyUrl: string;

  private githubApp?: OAuthApp;

  private githubDispatcher?: Dispatcher;

  constructor(
    private readonly configService: ConfigService,
    private readonly springClientService: SpringClientService,
  ) {
    this.config = this.buildConfig();
    this.frontend = {
      successUrl: this.config.frontendSuccessUrl,
      failureUrl: this.config.frontendFailureUrl,
      bindUrl: this.config.frontendBindUrl,
    };
    this.githubProxyUrl = this.resolveGithubProxyUrl();
  }

  /**
   * 校验 GitHub OAuth 配置必填项是否齐全，缺失任一项时抛出内部服务器错误
   */
  validateConfig(): void {
    const requiredFields: Array<{ value: string; name: string }> = [
      { value: this.config.clientId, name: "clientId" },
      { value: this.config.clientSecret, name: "clientSecret" },
      { value: this.config.redirectUri, name: "redirectUri" },
      { value: this.config.scope, name: "scope" },
      { value: this.config.authorizeUrl, name: "authorizeUrl" },
      { value: this.config.accessTokenUrl, name: "accessTokenUrl" },
      { value: this.config.userApiUrl, name: "userApiUrl" },
      { value: this.config.emailsApiUrl, name: "emailsApiUrl" },
      { value: this.config.apiVersion, name: "apiVersion" },
      { value: this.config.frontendSuccessUrl, name: "frontendSuccessUrl" },
      { value: this.config.frontendFailureUrl, name: "frontendFailureUrl" },
    ];
    const missingField: { value: string; name: string } | undefined =
      requiredFields.find(({ value }) => !value);
    if (missingField) {
      throw BusinessException.internalServerError(
        `${Messages.GITHUB_OAUTH_CONFIG_INCOMPLETE_PREFIX}${missingField.name}`,
      );
    }
  }

  /**
   * 使用 Octokit 生成授权参数，并保留配置中的授权端点
   */
  async buildAuthorizeUrl(state: string): Promise<string> {
    const app = await this.getGithubApp();
    const { url } = app.getWebFlowAuthorizationUrl({ state });
    const endpoint = new URL(this.config.authorizeUrl);
    new URL(url).searchParams.forEach((value, key) => {
      endpoint.searchParams.set(key, value);
    });
    return endpoint.toString();
  }

  /**
   * 换取 GitHub 访问令牌并并行读取用户资料与主邮箱
   */
  async fetchIdentity(code: string): Promise<OAuthIdentity> {
    const app = await this.getGithubApp();
    let token: string;
    try {
      const { authentication } = await app.createToken({
        code,
        redirectUrl: this.config.redirectUri,
      });
      token = authentication.token;
    } catch (error) {
      throw BusinessException.badGateway(
        Messages.GITHUB_ACCESS_TOKEN_FAILED_WITH_CAUSE(
          this.describeError(error),
        ),
        ErrorIds.GITHUB_ACCESS_TOKEN_FAILED,
      );
    }
    if (!token) {
      throw BusinessException.badGateway(
        Messages.GITHUB_ACCESS_TOKEN_FAILED,
        ErrorIds.GITHUB_ACCESS_TOKEN_FAILED,
      );
    }
    const { Octokit } = await import("@octokit/rest");
    const github = new Octokit({
      auth: token,
      request: {
        fetch: (url: string | URL | Request, init?: RequestInit) =>
          this.fetchGithub(url, init),
      },
    });
    const headers = { "X-GitHub-Api-Version": this.config.apiVersion };
    const [profile, emails] = await Promise.allSettled([
      this.withGithubRetry(() =>
        github.request(`GET ${this.config.userApiUrl}`, { headers }),
      ),
      this.withGithubRetry(() =>
        github.request(`GET ${this.config.emailsApiUrl}`, { headers }),
      ),
    ]);
    if (profile.status === "rejected") {
      throw BusinessException.badGateway(
        Messages.GITHUB_USER_PROFILE_FAILED_WITH_CAUSE(
          this.describeError(profile.reason),
        ),
        ErrorIds.GITHUB_USER_PROFILE_FAILED,
      );
    }
    const user: GithubUserResponse = profile.value.data as GithubUserResponse;
    if (!user?.id || !user.login) {
      throw BusinessException.badGateway(
        Messages.GITHUB_USER_PROFILE_INVALID,
        ErrorIds.GITHUB_USER_PROFILE_INVALID,
      );
    }
    const primaryEmail: string | undefined =
      emails.status === "fulfilled"
        ? (emails.value.data as GithubEmailResponse[]).find(
            (email) => email.primary && email.verified,
          )?.email
        : undefined;
    return {
      provider_user_id: String(user.id),
      provider_login: user.login,
      provider_name: user.name?.trim() || user.login,
      provider_url: user.html_url || "https://github.com/" + user.login,
      avatar_url: user.avatar_url ?? null,
      email: user.email || primaryEmail || null,
    };
  }

  /**
   * 调用 Spring 查找或创建 GitHub 用户
   */
  async findOrCreateUser(
    identity: OAuthIdentity,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.findOrCreateGithubUser({
      github_id: identity.provider_user_id,
      github_login: identity.provider_login,
      github_name: identity.provider_name,
      github_url: identity.provider_url,
      avatar_url: identity.avatar_url,
      email: identity.email,
    });
    return this.toResult(response);
  }

  /**
   * 调用 Spring 将 GitHub 身份绑定到当前用户
   */
  async bindAccount(
    userId: number,
    identity: OAuthIdentity,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.bindOAuthAccount(
      "github",
      userId,
      identity as unknown as Record<string, unknown>,
    );
    return this.toResult(response);
  }

  /**
   * 调用 Spring 生成 GitHub 一次性登录票据
   */
  async createTicket(
    userId: number,
    username: string,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.createTokenTicket(
      userId,
      username,
    );
    return this.toResult(response);
  }

  /**
   * 生成 GitHub 登录失败日志消息，展开异常链输出 SDK 原始消息与网络错误码
   */
  failureMessage(error: unknown): string {
    return Messages.GITHUB_LOGIN_PROCESS_FAILED(this.describeError(error));
  }

  /**
   * 释放 GitHub 请求代理连接池
   */
  async onModuleDestroy(): Promise<void> {
    if (this.githubDispatcher) {
      await this.githubDispatcher.close();
      this.githubDispatcher = undefined;
    }
  }

  /**
   * 把 Spring 统一响应转换为平台结果，缺失 code 时按 0 处理
   */
  private toResult(response: Record<string, unknown>): OAuthProviderResult {
    return {
      code: typeof response.code === "number" ? response.code : 0,
      data: response.data as Record<string, unknown> | undefined,
    };
  }

  /**
   * 初始化 GitHub OAuth SDK，令牌请求沿用配置中的端点
   */
  private async getGithubApp(): Promise<OAuthApp> {
    const { OAuthApp } = await import("@octokit/oauth-app");
    if (!this.githubApp) {
      const { clientId, clientSecret, redirectUri, scope, accessTokenUrl } =
        this.config;
      const { Octokit } = await import("@octokit/rest");
      const OAuthOctokit = Octokit.defaults({
        baseUrl: new URL(accessTokenUrl).origin,
        request: {
          fetch: (url: string | URL | Request, init?: RequestInit) =>
            this.fetchGithub(url, init),
        },
      });
      this.githubApp = new OAuthApp({
        clientId,
        clientSecret,
        redirectUrl: redirectUri,
        allowSignup: true,
        defaultScopes: scope.split(/[\s,]+/),
        Octokit: OAuthOctokit,
      });
    }
    return this.githubApp;
  }

  /**
   * 为 Octokit 请求统一注入超时并禁止重定向转发 OAuth 凭据，配置代理时经代理转发
   */
  private async fetchGithub(
    url: string | URL | Request,
    init?: RequestInit,
  ): Promise<Response> {
    const target: string = this.toFetchUrl(url);
    const options: RequestInit = {
      ...init,
      signal: AbortSignal.timeout(Defaults.GITHUB_HTTP_TIMEOUT_MS),
      redirect: "error",
    };
    if (!this.githubProxyUrl) {
      return fetch(target, options);
    }
    const dispatcher = await this.getGithubDispatcher();
    const { fetch: proxiedFetch } = await import("undici");
    const response = await proxiedFetch(target, {
      ...options,
      dispatcher,
    } as Parameters<typeof proxiedFetch>[1]);
    return response as unknown as Response;
  }

  /**
   * 把请求地址统一成字符串，避免全局 Request 与 undici 的 Request 类型混用
   */
  private toFetchUrl(url: string | URL | Request): string {
    if (typeof url === "string") {
      return url;
    }
    return url instanceof URL ? url.toString() : url.url;
  }

  /**
   * 懒加载代理连接池，同一实例内复用，未配置代理时不会被调用
   */
  private async getGithubDispatcher(): Promise<Dispatcher> {
    if (!this.githubDispatcher) {
      const { ProxyAgent } = await import("undici");
      this.githubDispatcher = new ProxyAgent(this.githubProxyUrl);
    }
    return this.githubDispatcher;
  }

  /**
   * 解析 GitHub 请求使用的代理地址，优先业务配置，其次沿用进程级代理变量
   */
  private resolveGithubProxyUrl(): string {
    if (this.config.proxyUrl) {
      return this.config.proxyUrl;
    }
    const env: NodeJS.ProcessEnv = process.env;
    return (
      env.HTTPS_PROXY ||
      env.https_proxy ||
      env.HTTP_PROXY ||
      env.http_proxy ||
      ""
    );
  }

  /**
   * 展开异常链为可读描述，输出业务错误标识、SDK 原始消息与底层网络错误码
   * undici 的 fetch failed 只给出笼统消息，真正原因在 cause 里的 ECONNRESET、ENOTFOUND 等错误码
   */
  private describeError(error: unknown): string {
    const parts: string[] = [];
    let current: unknown = error;
    for (let depth = 0; depth < 3 && current; depth += 1) {
      if (current instanceof BusinessException) {
        parts.push(`${current.getErrorIdentifier()}: ${current.message}`);
        break;
      }
      if (current instanceof Error) {
        const code: unknown = (current as { code?: unknown }).code;
        const text: string =
          typeof code === "string" && code
            ? `${current.message} [${code}]`
            : current.message;
        if (parts[parts.length - 1] !== text) {
          parts.push(text);
        }
        current = (current as { cause?: unknown }).cause;
        continue;
      }
      const text: string | undefined =
        typeof current === "string" ? current : JSON.stringify(current);
      if (text) {
        parts.push(text);
      }
      break;
    }
    return parts.filter(Boolean).join(" <- ") || "未知错误";
  }

  /**
   * 对幂等的 GitHub GET 请求做整轮重试，跨境链路偶发超时时不直接判定登录失败
   * 授权码只能使用一次，令牌交换不能复用这里
   */
  private async withGithubRetry<T>(send: () => Promise<T>): Promise<T> {
    let lastError: unknown;
    for (
      let attempt = 1;
      attempt <= Defaults.GITHUB_API_ATTEMPTS;
      attempt += 1
    ) {
      try {
        return await send();
      } catch (error) {
        lastError = error;
        if (!this.isRetryableGithubError(error)) {
          break;
        }
      }
    }
    throw lastError;
  }

  /**
   * 判断 GitHub 请求错误是否可重试，4xx 表示请求本身有问题，重试不会改变结果
   */
  private isRetryableGithubError(error: unknown): boolean {
    const status: unknown = (error as { status?: unknown }).status;
    return !(typeof status === "number" && status >= 400 && status < 500);
  }

  /**
   * 从配置服务读取 GitHub 平台配置
   */
  private buildConfig(): GithubOAuthConfig {
    const providerConfig =
      this.configService.get<Record<string, unknown>>("github") || {};
    const oauth = (providerConfig.oauth as Record<string, unknown>) || {};

    return {
      clientId: this.readConfigString(oauth.clientId),
      clientSecret: this.readConfigString(oauth.clientSecret),
      redirectUri: this.readConfigString(oauth.redirectUri),
      scope: this.readConfigString(oauth.scope),
      authorizeUrl: this.readConfigString(oauth.authorizeUrl),
      accessTokenUrl: this.readConfigString(oauth.accessTokenUrl),
      userApiUrl: this.readConfigString(oauth.userApiUrl),
      emailsApiUrl: this.readConfigString(oauth.emailsApiUrl),
      apiVersion: this.readConfigString(oauth.apiVersion),
      proxyUrl: this.readConfigString(oauth.proxyUrl),
      frontendSuccessUrl: this.readConfigString(oauth.frontendSuccessUrl),
      frontendFailureUrl: this.readConfigString(oauth.frontendFailureUrl),
      frontendBindUrl: this.readConfigString(oauth.frontendBindUrl),
    };
  }

  /**
   * 将配置值规范化为去空格的字符串，非字符串类型转字符串，缺失时返回回退值
   */
  private readConfigString(value: unknown, fallback = ""): string {
    if (typeof value === "string") {
      return value.trim();
    }

    if (
      typeof value === "number" ||
      typeof value === "boolean" ||
      typeof value === "bigint"
    ) {
      return String(value);
    }

    return fallback.trim();
  }
}
