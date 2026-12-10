import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { ClsService } from "nestjs-cls";
import { createHash, randomBytes } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import {
  Defaults,
  ErrorIds,
  HttpCode,
  Messages,
  RedisKeys,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { SpringClientService } from "src/module/common/client";
import { LoggerService } from "src/module/common/logger";
import { RedisService } from "src/module/common/redis";
import type {
  WechatMiniProgramConfirmDto,
  WechatMiniProgramLoginDto,
} from "./dto";
import { WechatMiniProgramClient } from "./wechat.client";
import { WECHAT_TRANSITION, type WechatSceneState } from "./wechat.state";

/** 网页创建扫码会话的结果 */
export interface WechatQrcodeResult {
  ticket: string;
  mode: "preview" | "release";
  qrcode: string | null;
  scene?: string;
  expiresIn: number;
}

/** 浏览器可见的扫码状态与一次性兑换票据 */
export interface WechatStatusResult {
  status:
    | "pending"
    | "scanned"
    | "confirmed"
    | "consumed"
    | "bound"
    | "failed"
    | "cancelled"
    | "expired";
  ticket?: string;
  reason?: "conflict" | "oauth_failed";
}

/** 小程序确认令牌与剩余有效期 */
export interface WechatSessionResult {
  confirmToken: string;
  intent: "login" | "bind";
  expiresIn: number;
}

/** Spring 签发的站内登录会话 */
export interface WechatLoginResult {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  refresh_expires_in: number;
  user_id: number;
  username: string;
  session_id: string;
  online_device_count: number;
}

/** 协调微信扫码、Redis 状态流转与 Spring 登录票据 */
@Injectable()
export class WechatService {
  /** 注入扫码会话和依赖服务 */
  constructor(
    private readonly config: ConfigService,
    private readonly redis: RedisService,
    private readonly spring: SpringClientService,
    private readonly client: WechatMiniProgramClient,
    private readonly cls: ClsService,
    private readonly logger: LoggerService,
  ) {}

  /** 生成网页轮询凭证和独立的扫码场景值 */
  async createQrcode(
    redirect?: string,
    intent: "login" | "bind" = "login",
  ): Promise<WechatQrcodeResult> {
    const userId = intent === "bind" ? this.requireLogin() : undefined;
    this.client.credentials();
    await this.withRedis("ping", (redis) => redis.ping());
    const ticket = randomBytes(16).toString("hex");
    const scene = this.sceneFor(ticket);
    const mode =
      this.config.get<string>("wechat.miniprogram.mode") ?? "preview";
    const envVersion =
      this.config.get<string>("wechat.miniprogram.envVersion") ?? "release";
    if (
      !["preview", "release"].includes(mode) ||
      (envVersion !== "release" &&
        envVersion !== "trial" &&
        envVersion !== "develop")
    ) {
      throw BusinessException.serviceUnavailable(
        Messages.WECHAT_CONFIG_INCOMPLETE,
      );
    }
    const expiresIn = this.ttl(
      "ticketTtlSeconds",
      Defaults.WECHAT_QRCODE_TICKET_TTL_SECONDS,
    );
    const path = redirect?.trim() ?? "/";
    const safePath =
      path.startsWith("/") && !path.startsWith("//") && !path.includes("\\")
        ? path
        : "/";
    const qrcode =
      mode === "release" ? await this.getQrcode(scene, envVersion) : null;
    await this.withRedis("set-ticket", (redis) =>
      redis.set(
        RedisKeys.WECHAT_QRCODE_TICKET(scene),
        JSON.stringify({
          status: "pending",
          redirect: intent === "bind" ? "/" : safePath,
          ...(intent === "bind" ? { intent, userId } : {}),
        }),
        "EX",
        expiresIn,
      ),
    );
    return mode === "release"
      ? { ticket, mode, qrcode, expiresIn }
      : { ticket, mode: "preview", qrcode, scene, expiresIn };
  }

  /** 从请求上下文读取发起绑定的登录用户 */
  private requireLogin(): number {
    const userId = this.cls.get<number>("userId");
    if (!userId || userId <= 0 || !this.cls.get<string>("sessionId")) {
      throw BusinessException.unauthorized(Messages.OAUTH_BIND_LOGIN_REQUIRED);
    }
    return userId;
  }

  /** 读取扫码状态，确认后只向第一个轮询请求发放兑换票据 */
  async getQrcodeStatus(ticket: string): Promise<WechatStatusResult> {
    const result = await this.transition(this.sceneFor(ticket), "poll");
    return result
      ? (JSON.parse(result) as WechatStatusResult)
      : { status: "expired" };
  }

  /** 校验微信 code 并通过 Spring 建立站内登录会话 */
  async directLogin(code: string): Promise<WechatLoginResult> {
    const { openid, unionid } = await this.client.exchangeIdentity(code);
    const ticket = await this.issueTicket(openid, unionid);
    const response = await this.spring.exchangeWechatToken(ticket);
    const login = SpringClientService.extractData<WechatLoginResult>(response);
    if (!login?.access_token || !login.refresh_token) {
      throw BusinessException.badGateway(Messages.WECHAT_SPRING_TICKET_FAILED);
    }
    return login;
  }

  /** 校验微信 code 后更新待确认身份 */
  async createMiniProgramSession(
    dto: WechatMiniProgramLoginDto,
  ): Promise<WechatSessionResult> {
    const raw = await this.withRedis("get-ticket", (redis) =>
      redis.get(RedisKeys.WECHAT_QRCODE_TICKET(dto.scene)),
    );
    const state = raw ? (JSON.parse(raw) as WechatSceneState) : null;
    if (state?.status !== "pending" && state?.status !== "scanned") {
      throw BusinessException.unauthorized(Messages.WECHAT_QRCODE_EXPIRED);
    }
    const ttl = this.ttl(
      "confirmTtlSeconds",
      Defaults.WECHAT_CONFIRM_TOKEN_TTL_SECONDS,
    );
    const openId = await this.client.code2Session(dto.code);
    const confirmToken = randomBytes(16).toString("hex");
    const result = await this.transition(
      dto.scene,
      "scan",
      confirmToken,
      openId,
      ttl,
    );
    if (!result) {
      throw BusinessException.unauthorized(Messages.WECHAT_QRCODE_EXPIRED);
    }
    return {
      confirmToken,
      expiresIn: Number(result),
      intent: state.intent ?? "login",
    };
  }

  /** 原子领取确认资格，按扫码用途绑定账号或签发登录票据 */
  async confirmLogin(dto: WechatMiniProgramConfirmDto): Promise<void> {
    const claimed = await this.transition(
      dto.scene,
      dto.action,
      dto.confirmToken,
    );
    if (!claimed) {
      throw BusinessException.unauthorized(
        Messages.WECHAT_CONFIRM_TOKEN_INVALID,
      );
    }
    if (dto.action === "cancel") {
      return;
    }
    const { intent, userId, openId } = JSON.parse(claimed) as WechatSceneState;
    if (!openId) {
      throw BusinessException.unauthorized(
        Messages.WECHAT_CONFIRM_TOKEN_INVALID,
      );
    }
    if (intent === "bind") {
      await this.bindAccount(dto.scene, dto.confirmToken, userId, openId);
      return;
    }
    let ticket: string;
    try {
      ticket = await this.issueTicket(openId);
    } catch {
      await this.transition(dto.scene, "rollback", dto.confirmToken);
      throw BusinessException.badGateway(Messages.WECHAT_SPRING_TICKET_FAILED);
    }
    const result = await this.transition(
      dto.scene,
      "finish",
      dto.confirmToken,
      ticket,
    );
    if (!result) {
      throw BusinessException.unauthorized(Messages.WECHAT_QRCODE_EXPIRED);
    }
  }

  /** 将扫码人身份绑定到发起账号，并写入网页可轮询的终态 */
  private async bindAccount(
    scene: string,
    token: string,
    userId: number | undefined,
    openId: string,
  ): Promise<void> {
    if (!userId || !Number.isSafeInteger(userId) || userId <= 0) {
      await this.transition(scene, "fail", token, "oauth_failed");
      throw BusinessException.unauthorized(Messages.OAUTH_BIND_LOGIN_REQUIRED);
    }
    let reason: WechatStatusResult["reason"];
    try {
      const response = await this.spring.bindWechatAccount(
        userId,
        this.buildWechatIdentity(openId),
      );
      if (response.code !== HttpCode.OK) {
        reason =
          Number(response.code) === HttpCode.CONFLICT
            ? "conflict"
            : "oauth_failed";
      }
    } catch {
      reason = "oauth_failed";
    }
    if (reason) {
      await this.transition(scene, "fail", token, reason);
      throw reason === "conflict"
        ? BusinessException.conflict(Messages.WECHAT_BIND_CONFLICT)
        : BusinessException.badGateway(
            Messages.WECHAT_BIND_FAILED,
            ErrorIds.WECHAT_BIND_FAILED,
          );
    }
    if (!(await this.transition(scene, "bind", token))) {
      throw BusinessException.unauthorized(Messages.WECHAT_QRCODE_EXPIRED);
    }
  }

  /** 构造提交给 Spring 的微信身份资料 */
  private buildWechatIdentity(
    openId: string,
    unionId?: string,
  ): Record<string, unknown> {
    return {
      provider_user_id: openId,
      provider_login: `wechat_${openId.slice(-8)}`,
      provider_name: `微信用户${openId.slice(-6)}`,
      ...(unionId
        ? { provider_data: JSON.stringify({ unionid: unionId }) }
        : {}),
    };
  }

  /** 用微信身份查找或创建用户并向 Spring 申请兑换票据 */
  private async issueTicket(openId: string, unionId?: string): Promise<string> {
    const response = await this.spring.findOrCreateWechatUser(
      this.buildWechatIdentity(openId, unionId),
    );
    const user = SpringClientService.extractData<{ id: number; name: string }>(
      response,
    );
    if (!user?.id || !user.name) {
      throw BusinessException.badGateway(Messages.WECHAT_SPRING_TICKET_FAILED);
    }
    const ticketResponse = await this.spring.createWechatTokenTicket(
      user.id,
      user.name,
    );
    const result = SpringClientService.extractData<{ ticket: string }>(
      ticketResponse,
    );
    if (!result?.ticket) {
      throw BusinessException.badGateway(Messages.WECHAT_SPRING_TICKET_FAILED);
    }
    return result.ticket;
  }

  /** 刷新微信拒绝的旧凭证后重新出码一次 */
  private async getQrcode(
    scene: string,
    envVersion: Parameters<WechatMiniProgramClient["createQrcode"]>[1],
  ): Promise<string> {
    const token = await this.getAccessToken();
    const qrcode = await this.client.createQrcode(scene, envVersion, token);
    if (qrcode) {
      return qrcode;
    }
    const retried = await this.client.createQrcode(
      scene,
      envVersion,
      await this.getAccessToken(token),
    );
    if (!retried) {
      throw BusinessException.badGateway(Messages.WECHAT_QRCODE_CREATE_FAILED);
    }
    return retried;
  }

  /** 跨实例复用微信凭证，只有锁持有者向微信申请新凭证 */
  private async getAccessToken(rejectedToken?: string): Promise<string> {
    const lockKey = RedisKeys.WECHAT_ACCESS_TOKEN_LOCK;
    for (let attempt = 0; attempt < 6; attempt++) {
      const cached = await this.withRedis("get-access-token", (redis) =>
        redis.get(RedisKeys.WECHAT_ACCESS_TOKEN),
      );
      if (cached && cached !== rejectedToken) {
        return cached;
      }
      const lock = await this.withRedis("lock-access-token", () =>
        this.redis.tryLock(lockKey, 15),
      );
      if (!lock) {
        await delay(200);
        continue;
      }
      try {
        const refreshed = await this.withRedis(
          "get-access-token-locked",
          (redis) => redis.get(RedisKeys.WECHAT_ACCESS_TOKEN),
        );
        if (refreshed && refreshed !== rejectedToken) {
          return refreshed;
        }
        const { accessToken, expiresIn } = await this.client.fetchAccessToken(
          rejectedToken !== undefined,
        );
        const ttl = Math.max(
          1,
          expiresIn - Defaults.WECHAT_ACCESS_TOKEN_SAFETY_SECONDS,
        );
        await this.withRedis("set-access-token", (redis) =>
          redis.set(RedisKeys.WECHAT_ACCESS_TOKEN, accessToken, "EX", ttl),
        );
        return accessToken;
      } finally {
        await this.withRedis("unlock-access-token", () =>
          this.redis.unlock(lockKey, lock),
        );
      }
    }
    throw BusinessException.badGateway(Messages.WECHAT_ACCESS_TOKEN_FAILED);
  }

  /** 从浏览器凭证派生 32 位场景值 */
  private sceneFor(ticket: string): string {
    return createHash("sha256").update(ticket).digest("hex").slice(0, 32);
  }

  /** 执行原子状态迁移，当前时间由应用侧传入以保证脚本确定性 */
  private async transition(
    scene: string,
    action: string,
    token = "",
    value = "",
    ttl = 0,
  ): Promise<string | null> {
    const now = Math.floor(Date.now() / 1000);
    return this.withRedis(
      `transition:${action}`,
      async (redis) =>
        (await redis.eval(
          WECHAT_TRANSITION,
          1,
          RedisKeys.WECHAT_QRCODE_TICKET(scene),
          action,
          token,
          value,
          ttl,
          now,
        )) as string | null,
    );
  }

  /** 读取正整数形式的会话过期时间 */
  private ttl(key: string, fallback: number): number {
    const value = Number(
      this.config.get(`wechat.miniprogram.${key}`) ?? fallback,
    );
    if (!Number.isSafeInteger(value) || value <= 0) {
      throw BusinessException.serviceUnavailable(
        Messages.WECHAT_CONFIG_INCOMPLETE,
      );
    }
    return value;
  }

  /** 统一将 Redis 连接和命令错误转换为服务不可用，并把原始错误写入日志便于定位 */
  private async withRedis<T>(
    label: string,
    action: (
      redis: NonNullable<ReturnType<RedisService["getClient"]>>,
    ) => Promise<T>,
  ): Promise<T> {
    const redis = this.redis.getClient();
    if (redis?.status === "ready") {
      try {
        return await action(redis);
      } catch (error: unknown) {
        this.logger.error(
          Messages.WECHAT_REDIS_COMMAND_FAILED(
            label,
            redis.status,
            error instanceof Error ? error.message : String(error),
          ),
        );
        throw BusinessException.serviceUnavailable(
          Messages.WECHAT_REDIS_UNAVAILABLE,
        );
      }
    }
    this.logger.error(
      Messages.WECHAT_REDIS_CLIENT_UNAVAILABLE(label, redis?.status ?? "null"),
    );
    throw BusinessException.serviceUnavailable(
      Messages.WECHAT_REDIS_UNAVAILABLE,
    );
  }
}
