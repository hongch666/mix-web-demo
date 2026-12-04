import { ClsService } from "nestjs-cls";
import { ConfigService } from "@nestjs/config";
import type { OnModuleDestroy } from "@nestjs/common";
import { OAuth2Client } from "google-auth-library";
import type { OAuthApp } from "@octokit/oauth-app";
import type { Dispatcher } from "undici";
import { randomUUID } from "crypto";
import { Defaults, ErrorIds, Messages, RedisKeys } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import type { GithubOAuthConfig } from "src/common/interfaces";
import { LoggerService } from "src/module/common/logger";
import { SpringClientService } from "src/module/common/client";
import { RedisService } from "src/module/common/redis";
import {
  GithubAuthorizeQueryDto,
  GithubCallbackQueryDto,
} from "src/module/integration/github/dto";

/**
 * 获取授权地址的结果，包含拼接好的授权 URL 与对应的 state 值
 */
interface GithubAuthorizeResult {
  authorizeUrl: string;
  state: string;
}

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

/** Google UserInfo 端点返回的身份资料 */
interface GoogleUserResponse {
  sub?: string;
  email?: string;
  email_verified?: boolean;
  name?: string;
  picture?: string;
  locale?: string;
}

/**
 * 存入 Redis 的 OAuth state 载荷，记录授权完成后要回跳的前端路径
 */
interface GithubStatePayload {
  redirect: string;
  userId?: number;
}

/**
 * GitHub OAuth 登录服务，负责生成授权地址、处理回调换取用户信息并创建登录票据
 */
export class OAuth2Service implements OnModuleDestroy {
  private readonly oauthConfig: GithubOAuthConfig;

  private readonly stateTtlSeconds = 600;
  private githubApp?: OAuthApp;

  private readonly githubProxyUrl: string;
  private githubDispatcher?: Dispatcher;

  constructor(
    private readonly configService: ConfigService,
    private readonly redisService: RedisService,
    private readonly springClientService: SpringClientService,
    private readonly logger: LoggerService,
    private readonly provider: "github" | "google",
    private readonly cls?: ClsService,
  ) {
    this.oauthConfig = this.buildOAuthConfig();
    this.githubProxyUrl = this.resolveGithubProxyUrl();
  }

  /**
   * 校验 OAuth 配置后生成随机 state 存入 Redis，并拼接携带客户端信息的 GitHub 授权地址
   */
  async buildAuthorizeUrl(
    query: GithubAuthorizeQueryDto,
  ): Promise<GithubAuthorizeResult> {
    this.validateOAuthConfig();

    const redisClient = this.redisService.getClient();
    if (!redisClient) {
      throw BusinessException.serviceUnavailable(
        Messages.GITHUB_REDIS_UNAVAILABLE,
      );
    }

    const userId: number | undefined =
      query.intent === "bind" ? this.cls?.get("userId") : undefined;
    if (query.intent === "bind") {
      if (!userId || !this.cls?.get("sessionId")) {
        throw BusinessException.unauthorized(
          Messages.OAUTH_BIND_LOGIN_REQUIRED,
        );
      }
      this.bindingRedirect();
    }
    const state: string = randomUUID().replace(/-/g, "");
    const redirect: string = this.normalizeRedirect(query.redirect);
    const stateKey: string = RedisKeys.OAUTH_STATE(this.provider, state);

    await redisClient.set(
      stateKey,
      JSON.stringify(userId ? { redirect, userId } : { redirect }),
      "EX",
      this.stateTtlSeconds,
    );

    const authorizeUrl =
      this.provider === "github"
        ? await this.buildGithubAuthorizeUrl(state)
        : this.createGoogleClient().generateAuthUrl({
            state,
            scope: this.oauthConfig.scope,
          });
    return { authorizeUrl, state };
  }

  /**
   * 处理 OAuth 回调的完整流程，校验 state、换取令牌、获取用户信息并在 Spring 侧落库后生成登录票据，失败时返回失败跳转地址
   */
  async handleCallback(query: GithubCallbackQueryDto): Promise<string> {
    let statePayload: GithubStatePayload | undefined;
    try {
      this.validateOAuthConfig();
      if (!query.state) {
        throw BusinessException.unauthorized(
          Messages.GITHUB_AUTH_PARAMS_MISSING,
        );
      }
      statePayload = await this.consumeState(query.state);
      if (query.error) {
        return statePayload.userId
          ? this.bindingRedirect(
              query.error === "access_denied" ? "cancelled" : "oauth_failed",
            )
          : this.buildFailureRedirectUrl();
      }
      if (!query.code) {
        throw BusinessException.unauthorized(
          Messages.GITHUB_AUTH_PARAMS_MISSING,
        );
      }
      const identity =
        this.provider === "github"
          ? await this.fetchGithubIdentity(query.code)
          : await this.fetchGoogleIdentity(query.code);
      if (statePayload.userId) {
        const response = await this.springClientService.bindOAuthAccount(
          this.provider,
          statePayload.userId,
          identity,
        );
        return this.bindingRedirect(
          response.code === 200
            ? undefined
            : response.code === 409
              ? "conflict"
              : "oauth_failed",
        );
      }
      const response =
        this.provider === "github"
          ? await this.springClientService.findOrCreateGithubUser({
              github_id: identity.provider_user_id,
              github_login: identity.provider_login,
              github_name: identity.provider_name,
              github_url: identity.provider_url,
              avatar_url: identity.avatar_url,
              email: identity.email,
            })
          : await this.springClientService.findOrCreateGoogleUser(identity);
      if (response.code === 409) {
        return this.buildFailureRedirectUrl("email_conflict");
      }
      const user = SpringClientService.extractData<{
        id: number;
        name: string;
      }>(response);
      const ticket = await this.createLoginTicket(user.id, user.name);
      return this.buildSuccessRedirectUrl(ticket, statePayload.redirect);
    } catch (error) {
      this.logger.error(
        this.provider === "github"
          ? Messages.GITHUB_LOGIN_PROCESS_FAILED(this.describeError(error))
          : Messages.GOOGLE_OAUTH_FAILED,
      );
      return statePayload?.userId
        ? this.bindingRedirect("oauth_failed")
        : this.buildFailureRedirectUrl();
    }
  }

  /** 使用 Octokit 生成授权参数，并保留配置中的授权端点 */
  private async buildGithubAuthorizeUrl(state: string): Promise<string> {
    const app = await this.getGithubApp();
    const { url } = app.getWebFlowAuthorizationUrl({ state });
    const endpoint = new URL(this.oauthConfig.authorizeUrl);
    new URL(url).searchParams.forEach((value, key) => {
      endpoint.searchParams.set(key, value);
    });
    return endpoint.toString();
  }

  /** 初始化 GitHub OAuth SDK，令牌请求沿用配置中的端点 */
  private async getGithubApp(): Promise<OAuthApp> {
    const { OAuthApp } = await import("@octokit/oauth-app");
    if (!this.githubApp) {
      const { clientId, clientSecret, redirectUri, scope, accessTokenUrl } =
        this.oauthConfig;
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

  /** 为 Octokit 请求统一注入超时并禁止重定向转发 OAuth 凭据，配置代理时经代理转发 */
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

  /** 把请求地址统一成字符串，避免全局 Request 与 undici 的 Request 类型混用 */
  private toFetchUrl(url: string | URL | Request): string {
    if (typeof url === "string") {
      return url;
    }
    return url instanceof URL ? url.toString() : url.url;
  }

  /** 懒加载代理连接池，同一实例内复用，未配置代理时不会被调用 */
  private async getGithubDispatcher(): Promise<Dispatcher> {
    if (!this.githubDispatcher) {
      const { ProxyAgent } = await import("undici");
      this.githubDispatcher = new ProxyAgent(this.githubProxyUrl);
    }
    return this.githubDispatcher;
  }

  /** 解析 GitHub 请求使用的代理地址，优先业务配置，其次沿用进程级代理变量 */
  private resolveGithubProxyUrl(): string {
    if (this.oauthConfig.proxyUrl) {
      return this.oauthConfig.proxyUrl;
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

  /** 释放 GitHub 请求代理连接池 */
  async onModuleDestroy(): Promise<void> {
    if (this.githubDispatcher) {
      await this.githubDispatcher.close();
      this.githubDispatcher = undefined;
    }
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

  /** 判断 GitHub 请求错误是否可重试，4xx 表示请求本身有问题，重试不会改变结果 */
  private isRetryableGithubError(error: unknown): boolean {
    const status: unknown = (error as { status?: unknown }).status;
    return !(typeof status === "number" && status >= 400 && status < 500);
  }

  /** 换取 GitHub 访问令牌并并行读取用户资料与主邮箱 */
  private async fetchGithubIdentity(
    code: string,
  ): Promise<Record<string, unknown>> {
    const app = await this.getGithubApp();
    let token: string;
    try {
      const { authentication } = await app.createToken({
        code,
        redirectUrl: this.oauthConfig.redirectUri,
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
    const headers = { "X-GitHub-Api-Version": this.oauthConfig.apiVersion };
    const [profile, emails] = await Promise.allSettled([
      this.withGithubRetry(() =>
        github.request(`GET ${this.oauthConfig.userApiUrl}`, { headers }),
      ),
      this.withGithubRetry(() =>
        github.request(`GET ${this.oauthConfig.emailsApiUrl}`, { headers }),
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

  /** 为每次 Google 回调创建独立的 OAuth 客户端 */
  private createGoogleClient(): OAuth2Client {
    const {
      clientId,
      clientSecret,
      redirectUri,
      authorizeUrl,
      accessTokenUrl,
    } = this.oauthConfig;
    return new OAuth2Client({
      clientId,
      clientSecret,
      redirectUri,
      endpoints: {
        oauth2AuthBaseUrl: authorizeUrl,
        oauth2TokenUrl: accessTokenUrl,
      },
      transporterOptions: { timeout: Defaults.GITHUB_HTTP_TIMEOUT_MS },
    });
  }

  /** 换取 Google 访问令牌并读取用户标识和已验证邮箱 */
  private async fetchGoogleIdentity(
    code: string,
  ): Promise<Record<string, unknown>> {
    const client = this.createGoogleClient();
    const { tokens } = await client.getToken(code);
    if (!tokens.access_token) {
      throw BusinessException.unauthorized(Messages.GOOGLE_OAUTH_FAILED);
    }
    client.setCredentials({ access_token: tokens.access_token });
    const { data } = await client.request<GoogleUserResponse>({
      url: this.oauthConfig.userApiUrl,
    });
    if (
      typeof data.sub !== "string" ||
      !data.sub ||
      data.email_verified !== true ||
      typeof data.email !== "string" ||
      !data.email
    ) {
      throw BusinessException.unauthorized(Messages.GOOGLE_OAUTH_FAILED);
    }
    return {
      provider_user_id: data.sub,
      provider_login: data.email,
      provider_name: data.name || data.email,
      avatar_url: data.picture,
      email: data.email,
      provider_data:
        typeof data.locale === "string"
          ? JSON.stringify({ locale: data.locale })
          : undefined,
    };
  }

  /** 生成账号安全页的回跳 URL */
  private bindingRedirect(reason?: string): string {
    let url: URL;
    try {
      url = new URL(this.oauthConfig.frontendBindUrl);
      if (url.protocol !== "http:" && url.protocol !== "https:") {
        throw new Error();
      }
    } catch {
      throw BusinessException.serviceUnavailable(
        Messages.OAUTH_BIND_URL_INVALID,
      );
    }
    if (reason) {
      url.searchParams.set("bind_error", this.provider);
      url.searchParams.set("reason", reason);
    } else {
      url.searchParams.set("bound", this.provider);
    }
    return url.toString();
  }

  /**
   * 从配置服务读取当前平台对应的 OAuth 配置
   */
  private buildOAuthConfig(): GithubOAuthConfig {
    const providerConfig =
      this.configService.get<Record<string, unknown>>(this.provider) || {};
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

  /**
   * 校验 OAuth 配置必填项是否齐全，缺失任一项时抛出内部服务器错误
   */
  private validateOAuthConfig(): void {
    const requiredFields: Array<{ value: string; name: string }> = [
      { value: this.oauthConfig.clientId, name: "clientId" },
      { value: this.oauthConfig.clientSecret, name: "clientSecret" },
      { value: this.oauthConfig.redirectUri, name: "redirectUri" },
      { value: this.oauthConfig.scope, name: "scope" },
      { value: this.oauthConfig.authorizeUrl, name: "authorizeUrl" },
      { value: this.oauthConfig.accessTokenUrl, name: "accessTokenUrl" },
      { value: this.oauthConfig.userApiUrl, name: "userApiUrl" },
      { value: this.oauthConfig.emailsApiUrl, name: "emailsApiUrl" },
      { value: this.oauthConfig.apiVersion, name: "apiVersion" },
      {
        value: this.oauthConfig.frontendSuccessUrl,
        name: "frontendSuccessUrl",
      },
      {
        value: this.oauthConfig.frontendFailureUrl,
        name: "frontendFailureUrl",
      },
    ];

    const fields =
      this.provider === "github"
        ? requiredFields
        : requiredFields.filter(
            ({ name }) => name !== "emailsApiUrl" && name !== "apiVersion",
          );
    const missingField: { value: string; name: string } | undefined =
      fields.find(({ value }) => !value);
    if (missingField) {
      if (this.provider === "google") {
        throw BusinessException.serviceUnavailable(
          Messages.GOOGLE_OAUTH_CONFIG_INCOMPLETE,
        );
      }
      throw BusinessException.internalServerError(
        `${Messages.GITHUB_OAUTH_CONFIG_INCOMPLETE_PREFIX}${missingField.name}`,
      );
    }
  }

  /**
   * 读取并删除 Redis 中的 state 记录（一次性消费），校验其有效性并解析出回跳路径
   */
  private async consumeState(state: string): Promise<GithubStatePayload> {
    const redisClient = this.redisService.getClient();
    if (!redisClient) {
      throw BusinessException.serviceUnavailable(
        Messages.GITHUB_REDIS_STATE_UNAVAILABLE,
      );
    }

    const stateKey: string = RedisKeys.OAUTH_STATE(this.provider, state);
    const storedState: string | null = await redisClient.get(stateKey);
    if (!storedState) {
      throw BusinessException.unauthorized(Messages.GITHUB_STATE_EXPIRED);
    }

    await redisClient.del(stateKey);

    try {
      return JSON.parse(storedState) as GithubStatePayload;
    } catch {
      throw BusinessException.unauthorized(Messages.GITHUB_STATE_PARSE_FAILED);
    }
  }

  /**
   * 调用 Spring 服务为 GitHub 用户创建登录令牌票据，失败或票据缺失时抛出网关错误
   */
  private async createLoginTicket(
    userId: number,
    username: string,
  ): Promise<string> {
    const response: { data?: unknown; code?: number } =
      this.provider === "github"
        ? await this.springClientService.createTokenTicket(userId, username)
        : await this.springClientService.createGoogleTokenTicket(
            userId,
            username,
          );

    if (response.code !== 200) {
      throw BusinessException.badGateway(
        Messages.GITHUB_SPRING_TOKEN_TICKET_FAILED,
        ErrorIds.GITHUB_TOKEN_TICKET_FAILED,
      );
    }

    const data: Record<string, unknown> | undefined = response.data as
      | Record<string, unknown>
      | undefined;
    const ticket: string | undefined = data?.ticket as string | undefined;
    if (!ticket) {
      throw BusinessException.badGateway(
        Messages.GITHUB_SPRING_TOKEN_TICKET_MISSING,
        ErrorIds.GITHUB_TOKEN_TICKET_FAILED,
      );
    }

    return ticket;
  }

  /**
   * 在配置的前端成功页地址上附加 ticket 与 redirect 参数，拼出登录成功回跳地址
   */
  private buildSuccessRedirectUrl(ticket: string, redirect: string): string {
    const successUrl = new URL(this.oauthConfig.frontendSuccessUrl);
    successUrl.searchParams.set("ticket", ticket);
    if (this.provider === "google") {
      successUrl.searchParams.set("provider", this.provider);
    }
    successUrl.searchParams.set("redirect", this.normalizeRedirect(redirect));
    return successUrl.toString();
  }

  /**
   * 在配置的前端失败页地址上附加 oauth_error 参数，拼出登录失败回跳地址
   */
  private buildFailureRedirectUrl(reason?: string): string {
    const failureUrl = new URL(
      this.oauthConfig.frontendFailureUrl || "http://localhost:5173/login",
    );
    failureUrl.searchParams.set("oauth_error", this.provider);
    if (reason) {
      failureUrl.searchParams.set("reason", reason);
    }
    return failureUrl.toString();
  }

  /**
   * 规范化前端回跳路径，只允许站内相对路径，外部链接与空值统一回退到根路径
   */
  private normalizeRedirect(redirect?: string): string {
    const fallbackRedirect = "/";
    if (!redirect) {
      return fallbackRedirect;
    }

    const trimmedRedirect = redirect.trim();
    if (!trimmedRedirect) {
      return fallbackRedirect;
    }

    if (
      trimmedRedirect.startsWith("http://") ||
      trimmedRedirect.startsWith("https://") ||
      trimmedRedirect.startsWith("//")
    ) {
      return fallbackRedirect;
    }

    return trimmedRedirect.startsWith("/")
      ? trimmedRedirect
      : `/${trimmedRedirect}`;
  }
}
