import { Injectable, OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import axios, { type AxiosRequestConfig } from "axios";
import { Agent } from "node:https";
import { Defaults, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";

/** 微信接口的凭证和错误字段 */
interface WechatResponse {
  access_token?: string;
  expires_in?: number;
  openid?: string;
  errcode?: number;
}

/** 微信小程序接口客户端，统一过滤上游请求错误中的凭证 */
@Injectable()
export class WechatMiniProgramClient implements OnModuleDestroy {
  private readonly agent = new Agent({ keepAlive: true });
  private readonly http = axios.create({
    baseURL: "https://api.weixin.qq.com",
    httpsAgent: this.agent,
    timeout: Defaults.WECHAT_HTTP_TIMEOUT_MS,
    maxRedirects: 0,
    maxContentLength: 1024 * 1024,
  });

  /** 注入微信凭证配置 */
  constructor(private readonly config: ConfigService) {}

  /** 释放连接池 */
  onModuleDestroy(): void {
    this.agent.destroy();
  }

  /** 检查小程序登录所需的配置 */
  credentials(): { appid: string; secret: string } {
    const appid = this.config.get<string>("wechat.miniprogram.appId")?.trim();
    const secret = this.config
      .get<string>("wechat.miniprogram.appSecret")
      ?.trim();
    if (!appid || !secret) {
      throw BusinessException.serviceUnavailable(
        Messages.WECHAT_CONFIG_INCOMPLETE,
      );
    }
    return { appid, secret };
  }

  /** 申请小程序全局调用凭证 */
  async fetchAccessToken(): Promise<{
    accessToken: string;
    expiresIn: number;
  }> {
    const data = await this.request<WechatResponse>({
      url: "/cgi-bin/token",
      params: { ...this.credentials(), grant_type: "client_credential" },
    });
    if (
      !data?.access_token ||
      !Number.isInteger(data.expires_in) ||
      data.expires_in! <= 0 ||
      data.errcode
    ) {
      throw BusinessException.badGateway(Messages.WECHAT_ACCESS_TOKEN_FAILED);
    }
    return { accessToken: data.access_token, expiresIn: data.expires_in! };
  }

  /** 换取小程序用户标识 */
  async code2Session(code: string): Promise<string> {
    const data = await this.request<WechatResponse>({
      url: "/sns/jscode2session",
      params: {
        ...this.credentials(),
        js_code: code,
        grant_type: "authorization_code",
      },
    });
    if (data?.errcode === 40029 || data?.errcode === 40163) {
      throw BusinessException.unauthorized(Messages.WECHAT_CODE_INVALID);
    }
    if (!data?.openid || data.errcode) {
      throw BusinessException.badGateway(Messages.WECHAT_UPSTREAM_FAILED);
    }
    return data.openid;
  }

  /** 获取指定小程序版本的扫码图片，过期调用凭证返回空值供调用方刷新 */
  async createQrcode(
    scene: string,
    envVersion: string,
    accessToken: string,
  ): Promise<string | null> {
    const data = Buffer.from(
      await this.request<ArrayBuffer>({
        method: "POST",
        url: "/wxa/getwxacodeunlimit",
        params: { access_token: accessToken },
        data: {
          scene,
          page: "pages/login/confirm",
          env_version: envVersion,
          check_path: envVersion === "release",
          width: 280,
        },
        responseType: "arraybuffer",
      }),
    );
    if (data.subarray(0, 8).equals(Buffer.from("89504e470d0a1a0a", "hex"))) {
      return `data:image/png;base64,${data.toString("base64")}`;
    }
    if (data[0] === 0xff && data[1] === 0xd8) {
      return `data:image/jpeg;base64,${data.toString("base64")}`;
    }
    let response: WechatResponse | undefined;
    try {
      response = JSON.parse(data.toString("utf8")) as WechatResponse;
    } catch {
      throw BusinessException.badGateway(Messages.WECHAT_QRCODE_CREATE_FAILED);
    }
    if (response?.errcode === 40001 || response?.errcode === 42001) {
      return null;
    }
    throw BusinessException.badGateway(Messages.WECHAT_QRCODE_CREATE_FAILED);
  }

  /** 执行微信请求并用业务异常替换带请求细节的原始异常 */
  private async request<T>(config: AxiosRequestConfig): Promise<T> {
    try {
      return (await this.http.request<T>(config)).data;
    } catch {
      throw BusinessException.badGateway(Messages.WECHAT_UPSTREAM_FAILED);
    }
  }
}
