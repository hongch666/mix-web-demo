import { ClsService } from "nestjs-cls";
import { ConfigService } from "@nestjs/config";
import axios, { AxiosResponse } from "axios";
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

/**
 * GitHub 令牌接口的响应结构，包含访问令牌或错误码与错误描述
 */
interface GithubAccessTokenResponse {
  access_token?: string;
  scope?: string;
  token_type?: string;
  error?: string;
  errorDescription?: string;
  error_description?: string;
}

/**
 * GitHub 用户信息接口的响应结构，包含用户 ID、登录名、昵称、头像等字段
 */
interface GithubUserResponse {
  id: number;
  login: string;
  name?: string | null;
  email?: string | null;
  avatar_url?: string | null;
  html_url?: string | null;
}

/**
 * GitHub 用户邮箱接口的响应元素，包含邮箱地址及其主要与已验证标记
 */
interface GithubEmailResponse {
  email: string;
  primary: boolean;
  verified: boolean;
  visibility?: string | null;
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
export class OAuth2Service {
  private readonly oauthConfig: GithubOAuthConfig;

  private readonly stateTtlSeconds = 600;

  constructor(
    private readonly configService: ConfigService,
    private readonly redisService: RedisService,
    private readonly springClientService: SpringClientService,
    private readonly logger: LoggerService,
    private readonly provider: "github" | "google",
    private readonly cls?: ClsService,
  ) {
    this.oauthConfig = this.buildOAuthConfig();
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

    const authorizeUrl: URL = new URL(this.oauthConfig.authorizeUrl);
    authorizeUrl.searchParams.set("client_id", this.oauthConfig.clientId);
    authorizeUrl.searchParams.set("redirect_uri", this.oauthConfig.redirectUri);
    authorizeUrl.searchParams.set("scope", this.oauthConfig.scope);
    authorizeUrl.searchParams.set("state", state);
    if (this.provider === "github") {
      authorizeUrl.searchParams.set("allow_signup", "true");
    } else {
      authorizeUrl.searchParams.set("response_type", "code");
    }

    return {
      authorizeUrl: authorizeUrl.toString(),
      state,
    };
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
      const accessToken = await this.exchangeCodeForAccessToken(query.code);
      const identity =
        this.provider === "github"
          ? await this.fetchGithubIdentity(accessToken)
          : await this.fetchGoogleIdentity(accessToken);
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
          ? Messages.GITHUB_LOGIN_PROCESS_FAILED_PREFIX +
              (error instanceof Error ? error.message : "")
          : Messages.GOOGLE_OAUTH_FAILED,
      );
      return statePayload?.userId
        ? this.bindingRedirect("oauth_failed")
        : this.buildFailureRedirectUrl();
    }
  }

  /** 获取 GitHub 资料，邮箱沿用现有取值顺序 */
  private async fetchGithubIdentity(
    accessToken: string,
  ): Promise<Record<string, unknown>> {
    const [profile, emails] = await Promise.allSettled([
      this.fetchGithubProfile(accessToken),
      this.fetchPrimaryEmail(accessToken),
    ]);
    if (profile.status === "rejected") {
      throw profile.reason;
    }
    const user = profile.value;
    return {
      provider_user_id: String(user.id),
      provider_login: user.login,
      provider_name: user.name?.trim() || user.login,
      provider_url: user.html_url || "https://github.com/" + user.login,
      avatar_url: user.avatar_url ?? null,
      email:
        user.email || (emails.status === "fulfilled" ? emails.value : null),
    };
  }

  /** 从 Google UserInfo 读取原始 sub 和已验证邮箱 */
  private async fetchGoogleIdentity(
    accessToken: string,
  ): Promise<Record<string, unknown>> {
    const { data } = await axios.get<GoogleUserResponse>(
      this.oauthConfig.userApiUrl,
      {
        headers: { Authorization: "Bearer " + accessToken },
        timeout: Defaults.GITHUB_HTTP_TIMEOUT_MS,
      },
    );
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
   * 用授权码调用 GitHub 令牌接口换取访问令牌，兼容 JSON 与表单两种响应格式并校验错误
   */
  private async exchangeCodeForAccessToken(code: string): Promise<string> {
    try {
      const request = {
        client_id: this.oauthConfig.clientId,
        client_secret: this.oauthConfig.clientSecret,
        code,
        redirect_uri: this.oauthConfig.redirectUri,
      };
      const google = this.provider === "google";
      const response = await axios.post<GithubAccessTokenResponse | string>(
        this.oauthConfig.accessTokenUrl,
        google
          ? new URLSearchParams({
              ...request,
              grant_type: "authorization_code",
            }).toString()
          : request,
        {
          headers: {
            Accept: "application/json",
            "Content-Type": google
              ? "application/x-www-form-urlencoded"
              : "application/json",
          },
          timeout: Defaults.GITHUB_HTTP_TIMEOUT_MS,
          validateStatus: (status: number) => status < 500,
        },
      );

      const responseData: unknown = response.data;
      let data: GithubAccessTokenResponse = {};
      if (responseData !== null && typeof responseData === "object") {
        data = responseData as GithubAccessTokenResponse;
      } else if (typeof responseData === "string") {
        try {
          data = JSON.parse(responseData) as GithubAccessTokenResponse;
        } catch {
          const formData: URLSearchParams = new URLSearchParams(responseData);
          data = {
            access_token: formData.get("access_token") || undefined,
            error: formData.get("error") || undefined,
            error_description: formData.get("error_description") || undefined,
          };
        }
      }
      const errorCode: string = data.error || "";
      const errorDescription: string =
        data.errorDescription || data.error_description || "";
      const contentType: string = String(
        response.headers["content-type"] || "",
      );

      if (
        response.status < 200 ||
        response.status >= 300 ||
        errorCode ||
        !data.access_token
      ) {
        this.logger.error(
          Messages.GITHUB_ACCESS_TOKEN_RESPONSE(
            response.status,
            errorCode,
            errorDescription,
            contentType,
          ),
        );
        throw BusinessException.badGateway(
          errorDescription || Messages.GITHUB_ACCESS_TOKEN_FAILED,
          ErrorIds.GITHUB_ACCESS_TOKEN_FAILED,
        );
      }

      return data.access_token;
    } catch (error: unknown) {
      if (axios.isAxiosError(error)) {
        this.logger.error(
          Messages.GITHUB_ACCESS_TOKEN_REQUEST_FAILED(
            error.code || "",
            error.message,
            error.response?.status,
          ),
        );
      }
      throw error;
    }
  }

  /**
   * 携带访问令牌调用 GitHub 用户信息接口，校验响应并返回用户资料
   */
  private async fetchGithubProfile(
    accessToken: string,
  ): Promise<GithubUserResponse> {
    try {
      const response: AxiosResponse<GithubUserResponse> =
        await axios.get<GithubUserResponse>(this.oauthConfig.userApiUrl, {
          headers: {
            Accept: "application/vnd.github+json",
            Authorization: `Bearer ${accessToken}`,
            "X-GitHub-Api-Version": this.oauthConfig.apiVersion,
          },
          timeout: Defaults.GITHUB_HTTP_TIMEOUT_MS,
          // 保留 4xx 作为业务响应，5xx 交给 axios-retry 自动重试
          validateStatus: (status: number) => status < 500,
        });

      if (response.status < 200 || response.status >= 300) {
        const responseData: unknown = response.data;
        const responseMessageValue: unknown =
          responseData !== null && typeof responseData === "object"
            ? (responseData as { message?: unknown }).message
            : undefined;
        const responseMessage: string =
          typeof responseMessageValue === "string" ? responseMessageValue : "";
        this.logger.error(
          Messages.GITHUB_USER_PROFILE_RESPONSE(
            response.status,
            responseMessage,
            String(response.headers["content-type"] || ""),
            String(response.headers["x-github-request-id"] || ""),
          ),
        );
        throw BusinessException.badGateway(
          Messages.GITHUB_USER_PROFILE_FAILED,
          ErrorIds.GITHUB_USER_PROFILE_FAILED,
        );
      }

      const data: GithubUserResponse = response.data;
      if (!data.id || !data.login) {
        this.logger.error(
          Messages.GITHUB_USER_PROFILE_RESPONSE(
            response.status,
            Messages.GITHUB_USER_PROFILE_MISSING_FIELDS,
            String(response.headers["content-type"] || ""),
            String(response.headers["x-github-request-id"] || ""),
          ),
        );
        throw BusinessException.badGateway(
          Messages.GITHUB_USER_PROFILE_INVALID,
          ErrorIds.GITHUB_USER_PROFILE_INVALID,
        );
      }

      return data;
    } catch (error: unknown) {
      if (axios.isAxiosError(error)) {
        this.logger.error(
          Messages.GITHUB_USER_PROFILE_REQUEST_FAILED(
            error.code || "",
            error.message,
            error.response?.status,
          ),
        );
      }
      throw error;
    }
  }

  /**
   * 携带访问令牌调用 GitHub 邮箱接口，返回主要且已验证的邮箱地址，失败时返回 null
   */
  private async fetchPrimaryEmail(accessToken: string): Promise<string | null> {
    const response: AxiosResponse<GithubEmailResponse[]> = await axios.get<
      GithubEmailResponse[]
    >(this.oauthConfig.emailsApiUrl, {
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${accessToken}`,
        "X-GitHub-Api-Version": this.oauthConfig.apiVersion,
      },
      timeout: Defaults.GITHUB_HTTP_TIMEOUT_MS,
      // 保留 4xx 作为业务响应，5xx 交给 axios-retry 自动重试
      validateStatus: (status: number) => status < 500,
    });

    if (response.status < 200 || response.status >= 300) {
      return null;
    }

    const data: GithubEmailResponse[] = response.data;
    const primaryEmail: GithubEmailResponse | undefined = data.find(
      (item: GithubEmailResponse) => item.primary && item.verified,
    );
    return primaryEmail?.email ?? null;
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
