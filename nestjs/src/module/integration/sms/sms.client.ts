import { Defaults } from "src/common/constants";

/**
 * 阿里云短信认证客户端建立参数
 */
export interface AliyunSmsClientOptions {
  accessKeyId: string;
  accessKeySecret: string;
  endpoint: string;
  connectTimeout: number;
  readTimeout: number;
  /** 平台侧同一号码发送间隔，单位秒 */
  intervalSeconds: number;
  /** 平台侧验证码有效时长，单位秒 */
  validTimeSeconds: number;
  /** 平台生成的验证码位数 */
  codeLength: number;
  /** 模板中验证码变量的名称 */
  codeVarName: string;
  /** 模板中有效期变量的名称，为空表示模板没有该变量 */
  minVarName: string;
}

/**
 * 发送验证码短信的入参
 */
export interface SmsSendOptions {
  phone: string;
  signName: string;
  templateCode: string;
}

/**
 * 发送结果，success 为 false 时 code 与 message 来自阿里云返回体
 */
export interface SmsSendResult {
  success: boolean;
  code: string;
  message: string;
  /** 平台生成的验证码，由 Spring 写入 Redis 并自行校验 */
  verifyCode?: string;
}

/**
 * 短信认证客户端抽象，便于替换实现与在单测中打桩
 */
export interface SmsClient {
  sendVerificationCode(options: SmsSendOptions): Promise<SmsSendResult>;
}

/**
 * 基于号码认证服务 OpenAPI 创建客户端，动态导入以兼容 CJS 默认导出的打包行为
 */
export async function createAliyunSmsClient(
  options: AliyunSmsClientOptions,
): Promise<SmsClient> {
  const { default: Dypnsapi, SendSmsVerifyCodeRequest } = await import(
    "@alicloud/dypnsapi20170525"
  );
  const { Config } = await import("@alicloud/openapi-client");
  const $Util = await import("@alicloud/tea-util");

  const openApiConfig = new Config({
    accessKeyId: options.accessKeyId,
    accessKeySecret: options.accessKeySecret,
  });
  openApiConfig.endpoint = options.endpoint;
  const client = new Dypnsapi(openApiConfig);
  const runtimeOptions = new $Util.RuntimeOptions({
    connectTimeout: options.connectTimeout,
    readTimeout: options.readTimeout,
  });

  return {
    async sendVerificationCode(
      sendOptions: SmsSendOptions,
    ): Promise<SmsSendResult> {
      // TemplateParam 必填：验证码变量传平台占位符即由系统按 CodeType 生成
      // 变量集合必须与模板完全一致，多传或漏传都会被判成模板变量非法
      const templateParam: Record<string, string> = {
        [options.codeVarName]: Defaults.SMS_CODE_PLACEHOLDER,
      };
      if (options.minVarName) {
        templateParam[options.minVarName] = String(
          Math.max(1, Math.round(options.validTimeSeconds / 60)),
        );
      }
      // returnVerifyCode 为 true 时响应体会带回 verifyCode，供 Spring 存入 Redis 自行校验
      const request = new SendSmsVerifyCodeRequest({
        phoneNumber: sendOptions.phone,
        signName: sendOptions.signName,
        templateCode: sendOptions.templateCode,
        templateParam: JSON.stringify(templateParam),
        codeLength: options.codeLength,
        codeType: 1,
        interval: options.intervalSeconds,
        validTime: options.validTimeSeconds,
        returnVerifyCode: true,
      });
      const response = await client.sendSmsVerifyCodeWithOptions(
        request,
        runtimeOptions,
      );
      const body = response.body;
      return {
        success: body?.code === "OK",
        code: body?.code ?? "UNKNOWN",
        message: body?.message ?? "",
        verifyCode: body?.model?.verifyCode,
      };
    },
  };
}
