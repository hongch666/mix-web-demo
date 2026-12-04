import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { createHash, randomBytes } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import { Defaults, Messages, RedisKeys } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { SpringClientService } from "src/module/common/client";
import { RedisService } from "src/module/common/redis";
import type {
  WechatMiniProgramConfirmDto,
  WechatMiniProgramLoginDto,
} from "./dto";
import { WechatMiniProgramClient } from "./wechat.client";
import { WECHAT_TRANSITION } from "./wechat.state";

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
    | "cancelled"
    | "expired";
  ticket?: string;
}

/** 小程序确认令牌与剩余有效期 */
export interface WechatSessionResult {
  confirmToken: string;
  expiresIn: number;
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
  ) {}

  /** 生成网页轮询凭证和独立的扫码场景值 */
  async createQrcode(redirect?: string): Promise<WechatQrcodeResult> {
    this.client.credentials();
    await this.withRedis((redis) => redis.ping());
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
    await this.withRedis((redis) =>
      redis.set(
        RedisKeys.WECHAT_QRCODE_TICKET(scene),
        JSON.stringify({ status: "pending", redirect: safePath }),
        "EX",
        expiresIn,
      ),
    );
    return mode === "release"
      ? { ticket, mode, qrcode, expiresIn }
      : { ticket, mode: "preview", qrcode, scene, expiresIn };
  }

  /** 读取扫码状态，确认后只向第一个轮询请求发放兑换票据 */
  async getQrcodeStatus(ticket: string): Promise<WechatStatusResult> {
    const result = await this.transition(this.sceneFor(ticket), "poll");
    return result
      ? (JSON.parse(result) as WechatStatusResult)
      : { status: "expired" };
  }

  /** 校验微信 code 后更新待确认身份 */
  async createMiniProgramSession(
    dto: WechatMiniProgramLoginDto,
  ): Promise<WechatSessionResult> {
    const raw = await this.withRedis((redis) =>
      redis.get(RedisKeys.WECHAT_QRCODE_TICKET(dto.scene)),
    );
    const state = raw ? (JSON.parse(raw) as WechatStatusResult) : null;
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
    return { confirmToken, expiresIn: Number(result) };
  }

  /** 原子领取确认资格，签发失败时恢复待确认状态 */
  async confirmLogin(dto: WechatMiniProgramConfirmDto): Promise<void> {
    const openId = await this.transition(
      dto.scene,
      dto.action,
      dto.confirmToken,
    );
    if (!openId) {
      throw BusinessException.unauthorized(
        Messages.WECHAT_CONFIRM_TOKEN_INVALID,
      );
    }
    if (dto.action === "cancel") {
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

  /** 用微信身份查找或创建用户并向 Spring 申请兑换票据 */
  private async issueTicket(openId: string): Promise<string> {
    const response = await this.spring.findOrCreateWechatUser({
      provider_user_id: openId,
      provider_login: `wechat_${openId.slice(-8)}`,
      provider_name: `微信用户${openId.slice(-6)}`,
      provider_data: JSON.stringify({ unionid: null }),
    });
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
      const cached = await this.withRedis((redis) =>
        redis.get(RedisKeys.WECHAT_ACCESS_TOKEN),
      );
      if (cached && cached !== rejectedToken) {
        return cached;
      }
      const lock = await this.withRedis(() => this.redis.tryLock(lockKey, 15));
      if (!lock) {
        await delay(200);
        continue;
      }
      try {
        const refreshed = await this.withRedis((redis) =>
          redis.get(RedisKeys.WECHAT_ACCESS_TOKEN),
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
        await this.withRedis((redis) =>
          redis.set(RedisKeys.WECHAT_ACCESS_TOKEN, accessToken, "EX", ttl),
        );
        return accessToken;
      } finally {
        await this.withRedis(() => this.redis.unlock(lockKey, lock));
      }
    }
    throw BusinessException.badGateway(Messages.WECHAT_ACCESS_TOKEN_FAILED);
  }

  /** 从浏览器凭证派生 32 位场景值 */
  private sceneFor(ticket: string): string {
    return createHash("sha256").update(ticket).digest("hex").slice(0, 32);
  }

  /** 执行原子状态迁移 */
  private async transition(
    scene: string,
    action: string,
    token = "",
    value = "",
    ttl = 0,
  ): Promise<string | null> {
    return this.withRedis(
      async (redis) =>
        (await redis.eval(
          WECHAT_TRANSITION,
          1,
          RedisKeys.WECHAT_QRCODE_TICKET(scene),
          action,
          token,
          value,
          ttl,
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

  /** 统一将 Redis 连接和命令错误转换为服务不可用 */
  private async withRedis<T>(
    action: (
      redis: NonNullable<ReturnType<RedisService["getClient"]>>,
    ) => Promise<T>,
  ): Promise<T> {
    const redis = this.redis.getClient();
    if (redis?.status === "ready") {
      try {
        return await action(redis);
      } catch {
        throw BusinessException.serviceUnavailable(
          Messages.WECHAT_REDIS_UNAVAILABLE,
        );
      }
    }
    throw BusinessException.serviceUnavailable(
      Messages.WECHAT_REDIS_UNAVAILABLE,
    );
  }
}
