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
  /** 模板中验证码变量的名称 */
  codeVarName: string;
  /** 模板中有效期变量的名称，为空时不传该变量 */
  minVarName: string;
}

/**
 * 发送验证码短信的入参
 */
export interface SmsSendOptions {
  phone: string;
  code: string;
  signName: string;
  templateCode: string;
  expireMinutes?: number;
}

/**
 * 发送结果，success 为 false 时 code 与 message 来自阿里云返回体
 */
export interface SmsSendResult {
  success: boolean;
  code: string;
  message: string;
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
      // 模板参数直接传具体验证码值即为自定义验证码，阿里云不负责校验，由 Spring 自行比对
      const templateParam: Record<string, string> = {
        [options.codeVarName]: sendOptions.code,
      };
      if (options.minVarName && sendOptions.expireMinutes) {
        templateParam[options.minVarName] = String(sendOptions.expireMinutes);
      }
      const request = new SendSmsVerifyCodeRequest({
        phoneNumber: sendOptions.phone,
        signName: sendOptions.signName,
        templateCode: sendOptions.templateCode,
        templateParam: JSON.stringify(templateParam),
        interval: options.intervalSeconds,
        validTime: options.validTimeSeconds,
        returnVerifyCode: false,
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
      };
    },
  };
}
