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
