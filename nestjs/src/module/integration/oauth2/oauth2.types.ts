/**
 * OAuth 平台配置的通用字段，各平台在此之上补充自身特有项
 */
export interface OAuthProviderConfig {
  clientId: string;
  clientSecret: string;
  redirectUri: string;
  scope: string;
  authorizeUrl: string;
  accessTokenUrl: string;
  userApiUrl: string;
  frontendSuccessUrl: string;
  frontendFailureUrl: string;
  frontendBindUrl: string;
}

/**
 * GitHub OAuth 配置，额外包含主邮箱端点、API 版本与代理地址
 */
export interface GithubOAuthConfig extends OAuthProviderConfig {
  emailsApiUrl: string;
  apiVersion: string;
  proxyUrl: string;
}

/**
 * 第三方平台返回并落到 Spring 的身份信息
 */
export interface OAuthIdentity {
  provider_user_id: string;
  provider_login: string;
  provider_name: string;
  provider_url?: string;
  avatar_url?: string | null;
  email?: string | null;
  provider_data?: string;
}

/**
 * 站内用户标识，用于生成登录票据
 */
export interface OAuthUser {
  id: number;
  name: string;
}

/**
 * 存入 Redis 的 state 载荷，记录授权完成后的回跳路径与绑定用户
 */
export interface OAuthStatePayload {
  redirect: string;
  userId?: number;
}

/**
 * 平台落库与票据结果，对应 Spring 统一响应中的 code 与 data
 */
export interface OAuthProviderResult {
  code: number;
  data?: Record<string, unknown>;
}

/**
 * 获取授权地址接口的查询参数
 */
export interface OAuthAuthorizeQuery {
  intent?: "login" | "bind";
  redirect?: string;
}

/**
 * OAuth 回调接口的查询参数
 */
export interface OAuthCallbackQuery {
  code?: string;
  state?: string;
  error?: string;
  errorDescription?: string;
}

/**
 * 前端重定向页地址，由各平台配置提供
 */
export interface OAuthFrontendConfig {
  successUrl: string;
  failureUrl: string;
  bindUrl: string;
}

/**
 * OAuth 平台适配器，隔离各平台 SDK 与协议差异
 */
export interface OAuthProvider {
  /** 平台标识，用于 Redis state key、重定向参数与日志 */
  readonly name: "github" | "google";
  /** 前端成功、失败与绑定页地址 */
  readonly frontend: OAuthFrontendConfig;
  /** 登录成功页需要附加的平台参数，缺失表示不追加 */
  readonly successParams?: Record<string, string>;
  /** 校验平台配置必填项，缺失时抛业务异常 */
  validateConfig(): void;
  /** 拼接平台授权地址 */
  buildAuthorizeUrl(state: string): Promise<string>;
  /** 用授权码换取平台用户身份 */
  fetchIdentity(code: string): Promise<OAuthIdentity>;
  /** 调用 Spring 查找或创建站内用户 */
  findOrCreateUser(identity: OAuthIdentity): Promise<OAuthProviderResult>;
  /** 调用 Spring 将平台身份绑定到当前用户 */
  bindAccount(
    userId: number,
    identity: OAuthIdentity,
  ): Promise<OAuthProviderResult>;
  /** 调用 Spring 生成一次性登录票据 */
  createTicket(userId: number, username: string): Promise<OAuthProviderResult>;
  /** 生成登录失败日志消息，屏蔽各平台错误文案差异 */
  failureMessage(error: unknown): string;
}
