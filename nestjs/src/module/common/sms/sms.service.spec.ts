import type { SmsClient, SmsSendResult } from "./sms.client";
import { SmsService } from "./sms.service";

/**
 * 构造读取短信配置的桩，未指定键时返回传入的默认值
 */
function configStub(values: Record<string, string>): { get: jest.Mock } {
  return {
    get: jest.fn((key: string): string | undefined => values[key]),
  };
}

/**
 * 构造按固定结果返回的短信客户端桩
 */
function clientStub(result: SmsSendResult): {
  client: SmsClient;
  sendVerificationCode: jest.Mock;
} {
  const sendVerificationCode = jest.fn().mockResolvedValue(result);
  return { client: { sendVerificationCode }, sendVerificationCode };
}

describe("SmsService", () => {
  // 验证短信配置缺失时发送验证码会失败并记录警告
  it("验证缺少配置时拒绝发送验证码", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const service = new SmsService(configStub({}) as never, logger as never);

    await expect(
      service.sendVerificationCode({
        phone: "13800138000",
        code: "123456",
        type: "login",
      }),
    ).rejects.toThrow();
    expect(logger.warning).toHaveBeenCalled();
  });

  // 验证阿里云返回非成功码时抛出业务异常并记录错误码
  it("验证阿里云返回失败时抛出异常并记录错误码", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const { client } = clientStub({
      success: false,
      code: "isv.BUSINESS_LIMIT_CONTROL",
      message: "触发分钟级流控",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_code": "100001",
      }) as never,
      logger as never,
      client,
    );

    await expect(
      service.sendVerificationCode({
        phone: "13800138000",
        code: "123456",
        type: "login",
        expireMinutes: 5,
      }),
    ).rejects.toThrow();
    expect(logger.error).toHaveBeenCalled();
  });

  // 验证发送成功时把签名、模板与验证码一并传给客户端，且日志里手机号已脱敏
  it("验证发送成功时传递签名模板并脱敏手机号", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const { client, sendVerificationCode } = clientStub({
      success: true,
      code: "OK",
      message: "OK",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_code": "100001",
      }) as never,
      logger as never,
      client,
    );

    await service.sendVerificationCode({
      phone: "13800138000",
      code: "123456",
      type: "login",
      expireMinutes: 5,
    });

    expect(sendVerificationCode).toHaveBeenCalledWith({
      phone: "13800138000",
      code: "123456",
      signName: "恒信众联",
      templateCode: "100001",
      expireMinutes: 5,
    });
    const loggedText: string = logger.info.mock.calls
      .map((call: unknown[]): string => String(call[0]))
      .join("\n");
    expect(loggedText).toContain("138****8000");
    expect(loggedText).not.toContain("123456");
  });
});
