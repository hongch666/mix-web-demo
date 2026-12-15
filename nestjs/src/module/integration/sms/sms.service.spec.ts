import type { SmsClient, SmsSendResult } from "./sms.client";
import { SmsService } from "./sms.service";

/**
 * 构造读取短信配置的桩，未指定键时返回 undefined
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
      service.sendVerificationCode({ phone: "13800138000", type: "login" }),
    ).rejects.toThrow();
    expect(logger.warning).toHaveBeenCalled();
  });

  // 验证阿里云返回非成功码时抛出业务异常并记录错误码
  it("验证阿里云返回失败时抛出异常并记录错误码", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const { client } = clientStub({
      success: false,
      code: "isv.INVALID_PARAMETERS",
      message: "模板变量内容非法",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_codes.login": "100001",
      }) as never,
      logger as never,
      client,
    );

    await expect(
      service.sendVerificationCode({ phone: "13800138000", type: "login" }),
    ).rejects.toThrow();
    expect(logger.error).toHaveBeenCalled();
  });

  // 验证成功但未带回验证码时同样按失败处理，避免上层写入空值
  it("验证响应缺少验证码时抛出异常", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const { client } = clientStub({ success: true, code: "OK", message: "OK" });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_codes.login": "100001",
      }) as never,
      logger as never,
      client,
    );

    await expect(
      service.sendVerificationCode({ phone: "13800138000", type: "login" }),
    ).rejects.toThrow();
  });

  // 验证按场景选择模板，绑定场景也可使用登录模板 ID
  it.each([
    ["login", "100004", "100001"],
    ["reset", "100004", "100003"],
    ["bind", "100004", "100004"],
    ["bind", "100001", "100001"],
  ])(
    "验证 %s 场景在绑定模板为 %s 时使用 %s",
    async (type, bindTemplate, expected) => {
      const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
      const { client, sendVerificationCode } = clientStub({
        success: true,
        code: "OK",
        message: "OK",
        verifyCode: "654321",
      });
      const service = new SmsService(
        configStub({
          "sms.sign_name": "恒信众联",
          "sms.template_codes.login": "100001",
          "sms.template_codes.reset": "100003",
          "sms.template_codes.bind": bindTemplate,
        }) as never,
        logger as never,
        client,
      );

      const code: string = await service.sendVerificationCode({
        phone: "13800138000",
        type,
      });

      expect(code).toBe("654321");
      expect(sendVerificationCode).toHaveBeenCalledWith({
        phone: "13800138000",
        signName: "恒信众联",
        templateCode: expected,
      });
      const loggedText: string = logger.info.mock.calls
        .map((call: unknown[]): string => String(call[0]))
        .join("\n");
      expect(loggedText).toContain("138****8000");
      expect(loggedText).not.toContain("654321");
    },
  );

  it("验证绑定场景缺少模板时拒绝发码", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const { client, sendVerificationCode } = clientStub({
      success: true,
      code: "OK",
      message: "OK",
      verifyCode: "654321",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_codes.login": "100001",
        "sms.template_codes.bind": "",
      }) as never,
      logger as never,
      client,
    );

    await expect(
      service.sendVerificationCode({ phone: "13800138000", type: "bind" }),
    ).rejects.toThrow();
    expect(sendVerificationCode).not.toHaveBeenCalled();
  });

  // 验证短信实际发送成功后写入验证码发送记录
  it("验证短信发送成功后记录成功", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const { client } = clientStub({
      success: true,
      code: "OK",
      message: "OK",
      verifyCode: "654321",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_codes.login": "100001",
      }) as never,
      logger as never,
      client,
      auditService as never,
    );

    await service.sendVerificationCode({
      phone: "13800138000",
      type: "login",
    });

    expect(auditService.write).toHaveBeenCalledWith({
      channel: "sms",
      target: "13800138000",
      type: "login",
      success: true,
      failReason: null,
    });
  });

  // 验证阿里云返回失败时写入失败记录并继续抛出异常
  it("验证短信发送失败后记录失败原因", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const { client } = clientStub({
      success: false,
      code: "isv.INVALID_PARAMETERS",
      message: "模板变量内容非法",
    });
    const service = new SmsService(
      configStub({
        "sms.sign_name": "恒信众联",
        "sms.template_codes.login": "100001",
      }) as never,
      logger as never,
      client,
      auditService as never,
    );

    await expect(
      service.sendVerificationCode({ phone: "13800138000", type: "login" }),
    ).rejects.toThrow();
    expect(auditService.write).toHaveBeenCalledWith(
      expect.objectContaining({
        channel: "sms",
        target: "13800138000",
        type: "login",
        success: false,
        failReason: expect.stringContaining("isv.INVALID_PARAMETERS"),
      }),
    );
  });

  // 验证缺少短信配置时写入失败记录
  it("验证缺少配置时记录失败发送", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const service = new SmsService(
      configStub({}) as never,
      logger as never,
      null,
      auditService as never,
    );

    await expect(
      service.sendVerificationCode({ phone: "13800138000", type: "login" }),
    ).rejects.toThrow();
    expect(auditService.write).toHaveBeenCalledWith(
      expect.objectContaining({ channel: "sms", success: false }),
    );
  });
});
