import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import type {
  MiniappClient,
  MiniappEnvVersion,
} from "@qzsy/weixin-miniapp-sdk";
import { Defaults, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { LoggerService } from "src/module/common/logger";

/** 通知扫码服务按 Redis 缓存规则刷新上游凭证 */
const STALE_TOKEN = new Error(Messages.WECHAT_ACCESS_TOKEN_FAILED);

/** 限制微信请求的超时和重定向行为 */
const sdkOptions = {
  timeoutMs: Defaults.WECHAT_HTTP_TIMEOUT_MS,
  fetch: (input: RequestInfo | URL, init?: RequestInit) =>
    globalThis.fetch(input, { ...init, redirect: "error" }),
};

/** 通过微信小程序 SDK 调用上游并转换为本服务的错误 */
@Injectable()
export class WechatMiniProgramClient {
  private sdk?: MiniappClient;

  /** 注入微信凭证配置与上游错误日志 */
  constructor(
    private readonly config: ConfigService,
    private readonly logger: LoggerService,
  ) {}

  /** 检查小程序登录所需的配置 */
  credentials(): { appId: string; appSecret: string } {
    const appId = this.config.get<string>("wechat.miniprogram.appId")?.trim();
    const appSecret = this.config
      .get<string>("wechat.miniprogram.appSecret")
      ?.trim();
    if (!appId || !appSecret) {
      throw BusinessException.serviceUnavailable(
        Messages.WECHAT_CONFIG_INCOMPLETE,
      );
    }
    return { appId, appSecret };
  }

  /** 申请小程序稳定版调用凭证，由扫码服务负责跨实例缓存 */
  async fetchAccessToken(
    forceRefresh = false,
  ): Promise<{ accessToken: string; expiresIn: number }> {
    const sdk = await this.getSdk();
    try {
      const { access_token, expires_in } = await sdk.auth.getStableAccessToken({
        force_refresh: forceRefresh,
      });
      if (access_token && Number.isInteger(expires_in) && expires_in > 0) {
        return { accessToken: access_token, expiresIn: expires_in };
      }
    } catch (error) {
      this.logger.error(
        Messages.WECHAT_UPSTREAM_ERROR(
          "获取小程序调用凭证",
          this.describeError(error),
        ),
      );
      throw BusinessException.badGateway(Messages.WECHAT_ACCESS_TOKEN_FAILED);
    }
    throw BusinessException.badGateway(Messages.WECHAT_ACCESS_TOKEN_FAILED);
  }

  /** 换取小程序用户标识 */
  async code2Session(code: string): Promise<string> {
    return (await this.exchangeIdentity(code)).openid;
  }

  /** 获取微信身份，丢弃会话密钥 */
  async exchangeIdentity(
    code: string,
  ): Promise<{ openid: string; unionid?: string }> {
    const sdk = await this.getSdk();
    try {
      const { openid, unionid } = await sdk.auth.code2Session(code);
      if (openid) {
        return { openid, unionid };
      }
    } catch (error) {
      this.logger.error(
        Messages.WECHAT_UPSTREAM_ERROR(
          "换取小程序用户标识",
          this.describeError(error),
        ),
      );
      const { WeixinApiError } = await import("@qzsy/weixin-miniapp-sdk");
      if (
        error instanceof WeixinApiError &&
        [40029, 40163].includes(error.errcode)
      ) {
        throw BusinessException.unauthorized(Messages.WECHAT_CODE_INVALID);
      }
    }
    throw BusinessException.badGateway(Messages.WECHAT_UPSTREAM_FAILED);
  }

  /** 使用扫码服务提供的凭证出码，微信拒绝该凭证时交回扫码服务刷新 */
  async createQrcode(
    scene: string,
    envVersion: MiniappEnvVersion,
    accessToken: string,
  ): Promise<string | null> {
    const { appId } = this.credentials();
    const { MiniappClient } = await import("@qzsy/weixin-miniapp-sdk");
    const sdk = MiniappClient.forAuthorizer(
      {
        appId,
        getAccessToken: (forceRefresh) => {
          if (forceRefresh) {
            throw STALE_TOKEN;
          }
          return Promise.resolve(accessToken);
        },
      },
      sdkOptions,
    );
    try {
      const image = await sdk.qrcode.getUnlimitedQrcode({
        scene,
        page: "pages/login/confirm",
        env_version: envVersion,
        check_path: envVersion === "release",
        width: 280,
      });
      const data = Buffer.from(image.data);
      if (data.subarray(0, 8).equals(Buffer.from("89504e470d0a1a0a", "hex"))) {
        return `data:image/png;base64,${data.toString("base64")}`;
      }
      if (data[0] === 0xff && data[1] === 0xd8) {
        return `data:image/jpeg;base64,${data.toString("base64")}`;
      }
      this.logger.error(
        Messages.WECHAT_UPSTREAM_ERROR(
          "解析小程序码图片",
          `content_type=${image.contentType}, size=${image.data.byteLength}`,
        ),
      );
    } catch (error) {
      if (error === STALE_TOKEN) {
        return null;
      }
      this.logger.error(
        Messages.WECHAT_UPSTREAM_ERROR(
          `生成小程序码(env_version=${envVersion})`,
          this.describeError(error),
        ),
      );
      // 85412 表示个人主体小程序未完成微信认证，出码接口对该资质不开放
      if ((error as { errcode?: number }).errcode === 85412) {
        throw BusinessException.badGateway(Messages.WECHAT_QRCODE_UNVERIFIED);
      }
    }
    throw BusinessException.badGateway(Messages.WECHAT_QRCODE_CREATE_FAILED);
  }

  /** 首次调用时构造 SDK 客户端 */
  private async getSdk(): Promise<MiniappClient> {
    const credentials = this.credentials();
    const { MiniappClient } = await import("@qzsy/weixin-miniapp-sdk");
    return (this.sdk ??= new MiniappClient(credentials, sdkOptions));
  }

  /** 把 SDK 抛出的异常压成单行文本，优先保留微信错误码、错误信息与请求 path */
  private describeError(error: unknown): string {
    if (error instanceof Error) {
      const structured = error as Error & { toJSON?: () => unknown };
      if (typeof structured.toJSON === "function") {
        return JSON.stringify(structured.toJSON());
      }
      return `${error.name}: ${error.message}`;
    }
    return String(error);
  }
}
