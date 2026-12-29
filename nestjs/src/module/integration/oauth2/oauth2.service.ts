import { ClsService } from "nestjs-cls";
import { randomUUID } from "crypto";
import { Repository } from "typeorm";
import { Defaults, ErrorIds, Messages, RedisKeys } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { LoggerService } from "src/module/common/logger";
import { RedisService } from "src/module/common/redis";
import { OAuth2 } from "./oauth2.entity";
import type {
  OAuthAuthorizeQuery,
  OAuthCallbackQuery,
  OAuthProvider,
  OAuthStatePayload,
  OAuthUser,
} from "./oauth2.types";

/**
 * 获取授权地址的结果，包含拼接好的授权 URL 与对应的 state 值
 */
interface OAuthAuthorizeResult {
  authorizeUrl: string;
  state: string;
}

/**
 * OAuth 登录流程编排器，负责 state 管理、回调处理与前端重定向，平台差异全部委托给 OAuthProvider
 */
export class OAuth2Service {
  constructor(
    private readonly redisService: RedisService,
    private readonly logger: LoggerService,
    private readonly provider: OAuthProvider,
    private readonly cls?: ClsService,
    private readonly oauth2Repository?: Repository<OAuth2>,
  ) {}

  /**
   * 校验平台配置后生成随机 state 存入 Redis，并委托适配器拼接授权地址
   */
  async buildAuthorizeUrl(
    query: OAuthAuthorizeQuery,
  ): Promise<OAuthAuthorizeResult> {
    this.provider.validateConfig();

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
    const stateKey: string = RedisKeys.OAUTH_STATE(this.provider.name, state);

    await redisClient.set(
      stateKey,
      JSON.stringify(userId ? { redirect, userId } : { redirect }),
      "EX",
      Defaults.OAUTH_STATE_TTL_SECONDS,
    );

    const authorizeUrl: string = await this.provider.buildAuthorizeUrl(state);
    return { authorizeUrl, state };
  }

  /**
   * 处理 OAuth 回调的完整流程，校验 state、换取身份、落库或绑定后在 Spring 侧生成登录票据，失败时返回失败跳转地址
   */
  async handleCallback(query: OAuthCallbackQuery): Promise<string> {
    let statePayload: OAuthStatePayload | undefined;
    let resolvedUserId: number | undefined;
    let failureReason = "oauth_failed";
    let saved = false;
    try {
      this.provider.validateConfig();
      if (!query.state) {
        failureReason = "missing_state";
        throw BusinessException.unauthorized(
          Messages.GITHUB_AUTH_PARAMS_MISSING,
        );
      }
      statePayload = await this.consumeState(query.state);
      resolvedUserId = statePayload.userId;
      if (query.error) {
        const reason =
          query.error === "access_denied" ? "cancelled" : "oauth_failed";
        if (statePayload.userId) {
          await this.saveCallback("bind", resolvedUserId, false, reason);
          saved = true;
          return this.bindingRedirect(reason);
        }
        await this.saveCallback("login", undefined, false, reason);
        saved = true;
        return this.buildFailureRedirectUrl();
      }
      if (!query.code) {
        failureReason = "missing_code";
        throw BusinessException.unauthorized(
          Messages.GITHUB_AUTH_PARAMS_MISSING,
        );
      }
      const identity = await this.provider.fetchIdentity(query.code);
      if (statePayload.userId) {
        const response = await this.provider.bindAccount(
          statePayload.userId,
          identity,
        );
        const reason =
          response.code === 200
            ? "success"
            : response.code === 409
              ? "conflict"
              : "oauth_failed";
        await this.saveCallback(
          "bind",
          statePayload.userId,
          response.code === 200,
          reason,
        );
        saved = true;
        return this.bindingRedirect(response.code === 200 ? undefined : reason);
      }
      const response = await this.provider.findOrCreateUser(identity);
      if (response.code === 409) {
        await this.saveCallback("login", undefined, false, "email_conflict");
        saved = true;
        return this.buildFailureRedirectUrl("email_conflict");
      }
      const user = response.data as OAuthUser | undefined;
      if (!user?.id) {
        failureReason = "ticket_failed";
        throw BusinessException.badGateway(
          Messages.GITHUB_SPRING_TOKEN_TICKET_FAILED,
          ErrorIds.GITHUB_TOKEN_TICKET_FAILED,
        );
      }
      resolvedUserId = user.id;
      const ticketResult = await this.provider.createTicket(user.id, user.name);
      if (ticketResult.code !== 200) {
        failureReason = "ticket_failed";
        throw BusinessException.badGateway(
          Messages.GITHUB_SPRING_TOKEN_TICKET_FAILED,
          ErrorIds.GITHUB_TOKEN_TICKET_FAILED,
        );
      }
      const ticket = ticketResult.data?.ticket;
      if (typeof ticket !== "string" || !ticket) {
        failureReason = "ticket_missing";
        throw BusinessException.badGateway(
          Messages.GITHUB_SPRING_TOKEN_TICKET_MISSING,
          ErrorIds.GITHUB_TOKEN_TICKET_FAILED,
        );
      }
      await this.saveCallback("login", user.id, true, "success");
      saved = true;
      return this.buildSuccessRedirectUrl(ticket, statePayload.redirect);
    } catch (error) {
      this.logger.error(this.provider.failureMessage(error));
      if (!saved) {
        await this.saveCallback(
          statePayload?.userId ? "bind" : "login",
          resolvedUserId,
          false,
          failureReason,
        );
      }
      return statePayload?.userId
        ? this.bindingRedirect("oauth_failed")
        : this.buildFailureRedirectUrl();
    }
  }

  /**
   * 写入一条 OAuth2 回调记录，仓库未注入时跳过，写入异常只记日志不影响回调重定向
   */
  private async saveCallback(
    intent: "login" | "bind",
    userId: number | undefined,
    success: boolean,
    reason: string,
  ): Promise<void> {
    if (!this.oauth2Repository) {
      return;
    }
    try {
      await this.oauth2Repository.insert({
        provider: this.provider.name,
        intent,
        user_id:
          userId === undefined || userId === null ? null : String(userId),
        success: success ? 1 : 0,
        reason,
      });
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.OAUTH_CALLBACK_SAVE_FAILED + errorMessage);
    }
  }

  /**
   * 原子读取并删除 Redis 中的 state 记录（一次性消费），校验其有效性并解析出回跳路径
   */
  private async consumeState(state: string): Promise<OAuthStatePayload> {
    const redisClient = this.redisService.getClient();
    if (!redisClient) {
      throw BusinessException.serviceUnavailable(
        Messages.GITHUB_REDIS_STATE_UNAVAILABLE,
      );
    }

    const stateKey: string = RedisKeys.OAUTH_STATE(this.provider.name, state);
    let storedState: string | null = null;
    let fallbackToLua: boolean = typeof redisClient.getdel !== "function";
    if (!fallbackToLua) {
      try {
        storedState = await redisClient.getdel(stateKey);
      } catch (error: unknown) {
        const detail: string =
          error instanceof Error ? error.message : String(error);
        this.logger.warning(Messages.OAUTH_STATE_GETDEL_FALLBACK(detail));
        fallbackToLua = true;
      }
    }
    if (fallbackToLua) {
      storedState = (await redisClient.eval(
        RedisKeys.GETDEL_SCRIPT,
        1,
        stateKey,
      )) as string | null;
    }
    if (!storedState) {
      throw BusinessException.unauthorized(Messages.GITHUB_STATE_EXPIRED);
    }

    try {
      return JSON.parse(storedState) as OAuthStatePayload;
    } catch {
      throw BusinessException.unauthorized(Messages.GITHUB_STATE_PARSE_FAILED);
    }
  }

  /**
   * 生成账号安全页的回跳 URL
   */
  private bindingRedirect(reason?: string): string {
    let url: URL;
    try {
      url = new URL(this.provider.frontend.bindUrl);
      if (url.protocol !== "http:" && url.protocol !== "https:") {
        throw new Error();
      }
    } catch {
      throw BusinessException.serviceUnavailable(
        Messages.OAUTH_BIND_URL_INVALID,
      );
    }
    if (reason) {
      url.searchParams.set("bind_error", this.provider.name);
      url.searchParams.set("reason", reason);
    } else {
      url.searchParams.set("bound", this.provider.name);
    }
    return url.toString();
  }

  /**
   * 在配置的前端成功页地址上附加 ticket 与 redirect 参数，拼出登录成功回跳地址
   */
  private buildSuccessRedirectUrl(ticket: string, redirect: string): string {
    const successUrl = new URL(this.provider.frontend.successUrl);
    successUrl.searchParams.set("ticket", ticket);
    Object.entries(this.provider.successParams ?? {}).forEach(
      ([key, value]) => {
        successUrl.searchParams.set(key, value);
      },
    );
    successUrl.searchParams.set("redirect", this.normalizeRedirect(redirect));
    return successUrl.toString();
  }

  /**
   * 在配置的前端失败页地址上附加 oauth_error 参数，拼出登录失败回跳地址
   */
  private buildFailureRedirectUrl(reason?: string): string {
    const failureUrl = new URL(
      this.provider.frontend.failureUrl || "http://localhost:5173/login",
    );
    failureUrl.searchParams.set("oauth_error", this.provider.name);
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
