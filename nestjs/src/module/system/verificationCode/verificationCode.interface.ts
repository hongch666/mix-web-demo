/**
 * 写入验证码发送记录所需的字段
 */
export interface VerificationCodeInput {
  /** 发送渠道 */
  channel: "email" | "sms";
  /** 收件目标，邮箱或手机号 */
  target: string;
  /** 验证码用途 */
  type: string;
  /** 实际发送是否成功 */
  success: boolean;
  /** 失败原因摘要 */
  failReason?: string | null;
}
