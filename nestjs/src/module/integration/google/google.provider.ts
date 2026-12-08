import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { OAuth2Client } from "google-auth-library";
import { Defaults, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import type {
  OAuthFrontendConfig,
  OAuthIdentity,
  OAuthProvider,
  OAuthProviderConfig,
  OAuthProviderResult,
} from "src/module/integration/oauth2";
import { SpringClientService } from "src/module/common/client";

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
 * Google OAuth 平台适配器，封装 google-auth-library 授权与用户身份解析
 */
@Injectable()
export class GoogleOAuthProvider implements OAuthProvider {
  readonly name = "google" as const;

  readonly frontend: OAuthFrontendConfig;

  readonly successParams = { provider: "google" };

  private readonly config: OAuthProviderConfig;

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
  }

  /**
   * 校验 Google OAuth 配置必填项是否齐全，缺失任一项时抛出服务不可用
   */
  validateConfig(): void {
    const requiredFields: string[] = [
      this.config.clientId,
      this.config.clientSecret,
      this.config.redirectUri,
      this.config.scope,
      this.config.authorizeUrl,
      this.config.accessTokenUrl,
      this.config.userApiUrl,
      this.config.frontendSuccessUrl,
      this.config.frontendFailureUrl,
    ];
    if (requiredFields.some((value) => !value)) {
      throw BusinessException.serviceUnavailable(
        Messages.GOOGLE_OAUTH_CONFIG_INCOMPLETE,
      );
    }
  }

  /**
   * 使用 Google OAuth 客户端生成授权地址
   */
  async buildAuthorizeUrl(state: string): Promise<string> {
    return this.createGoogleClient().generateAuthUrl({
      state,
      scope: this.config.scope,
    });
  }

  /**
   * 换取 Google 访问令牌并读取用户标识和已验证邮箱
   */
  async fetchIdentity(code: string): Promise<OAuthIdentity> {
    const client = this.createGoogleClient();
    const { tokens } = await client.getToken(code);
    if (!tokens.access_token) {
      throw BusinessException.unauthorized(Messages.GOOGLE_OAUTH_FAILED);
    }
    client.setCredentials({ access_token: tokens.access_token });
    const { data } = await client.request<GoogleUserResponse>({
      url: this.config.userApiUrl,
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

  /**
   * 调用 Spring 查找或创建 Google 用户
   */
  async findOrCreateUser(
    identity: OAuthIdentity,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.findOrCreateGoogleUser(
      identity as unknown as Record<string, unknown>,
    );
    return this.toResult(response);
  }

  /**
   * 调用 Spring 将 Google 身份绑定到当前用户
   */
  async bindAccount(
    userId: number,
    identity: OAuthIdentity,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.bindOAuthAccount(
      "google",
      userId,
      identity as unknown as Record<string, unknown>,
    );
    return this.toResult(response);
  }

  /**
   * 调用 Spring 生成 Google 一次性登录票据
   */
  async createTicket(
    userId: number,
    username: string,
  ): Promise<OAuthProviderResult> {
    const response = await this.springClientService.createGoogleTokenTicket(
      userId,
      username,
    );
    return this.toResult(response);
  }

  /**
   * 生成 Google 登录失败日志消息
   */
  failureMessage(): string {
    return Messages.GOOGLE_OAUTH_FAILED;
  }

  /**
   * 为每次 Google 回调创建独立的 OAuth 客户端
   */
  private createGoogleClient(): OAuth2Client {
    const {
      clientId,
      clientSecret,
      redirectUri,
      authorizeUrl,
      accessTokenUrl,
    } = this.config;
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
   * 从配置服务读取 Google 平台配置
   */
  private buildConfig(): OAuthProviderConfig {
    const providerConfig =
      this.configService.get<Record<string, unknown>>("google") || {};
    const oauth = (providerConfig.oauth as Record<string, unknown>) || {};

    return {
      clientId: this.readConfigString(oauth.clientId),
      clientSecret: this.readConfigString(oauth.clientSecret),
      redirectUri: this.readConfigString(oauth.redirectUri),
      scope: this.readConfigString(oauth.scope),
      authorizeUrl: this.readConfigString(oauth.authorizeUrl),
      accessTokenUrl: this.readConfigString(oauth.accessTokenUrl),
      userApiUrl: this.readConfigString(oauth.userApiUrl),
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
