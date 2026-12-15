import { MailService } from "./mail.service";

describe("MailService", () => {
  // 验证邮件配置缺失时发送验证码会失败并记录警告
  it("验证缺少配置时拒绝发送验证码", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const service = new MailService(
      { get: jest.fn() } as never,
      logger as never,
    );
    await expect(
      service.sendVerificationCode({
        email: "user@example.com",
        code: "123456",
        type: "login",
      }),
    ).rejects.toThrow();
    expect(logger.warning).toHaveBeenCalled();
  });

  // 验证验证码邮件同时发送纯文本正文，首行是验证码以便手机邮箱通知直接展示
  it("验证发送验证码邮件时纯文本正文首行是验证码", async () => {
    const sendMail = jest.fn().mockResolvedValue({});
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const configService = {
      get: jest.fn().mockReturnValue("noreply@example.com"),
    };
    const service = new MailService(
      configService as never,
      logger as never,
      { sendMail } as never,
    );

    await service.sendVerificationCode({
      email: "user@example.com",
      code: "123456",
      type: "login",
    });

    expect(sendMail).toHaveBeenCalledTimes(1);
    const options = sendMail.mock.calls[0][0];
    expect(options.subject).toBe("登录验证码 123456");
    const text: string = options.text;
    expect(text.split("\n")[0]).toBe("123456");
    expect(text).toContain("10 分钟内有效");
  });

  // 验证邮件实际发送成功后写入验证码发送记录
  it("验证邮件发送成功后记录发送成功", async () => {
    const sendMail = jest.fn().mockResolvedValue({});
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const configService = {
      get: jest.fn().mockReturnValue("noreply@example.com"),
    };
    const service = new MailService(
      configService as never,
      logger as never,
      { sendMail } as never,
      auditService as never,
    );

    await service.sendVerificationCode({
      email: "user@example.com",
      code: "123456",
      type: "login",
    });
    await new Promise((resolve) => setImmediate(resolve));

    expect(auditService.write).toHaveBeenCalledWith({
      channel: "email",
      target: "user@example.com",
      type: "login",
      success: true,
      failReason: null,
    });
  });

  // 验证邮件实际发送失败后写入失败记录
  it("验证邮件发送失败后记录失败原因", async () => {
    const sendMail = jest.fn().mockRejectedValue(new Error("smtp down"));
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const configService = {
      get: jest.fn().mockReturnValue("noreply@example.com"),
    };
    const service = new MailService(
      configService as never,
      logger as never,
      { sendMail } as never,
      auditService as never,
    );

    await service.sendVerificationCode({
      email: "user@example.com",
      code: "123456",
      type: "login",
    });
    await new Promise((resolve) => setImmediate(resolve));

    expect(auditService.write).toHaveBeenCalledWith(
      expect.objectContaining({
        channel: "email",
        target: "user@example.com",
        type: "login",
        success: false,
        failReason: expect.stringContaining("smtp down"),
      }),
    );
  });

  // 验证缺少 SMTP 配置时写入失败记录并继续抛出异常
  it("验证缺少配置时记录失败发送", async () => {
    const logger = { warning: jest.fn(), info: jest.fn(), error: jest.fn() };
    const auditService = { write: jest.fn().mockResolvedValue(undefined) };
    const service = new MailService(
      { get: jest.fn() } as never,
      logger as never,
      null,
      auditService as never,
    );

    await expect(
      service.sendVerificationCode({
        email: "user@example.com",
        code: "123456",
        type: "login",
      }),
    ).rejects.toThrow();
    expect(auditService.write).toHaveBeenCalledWith(
      expect.objectContaining({ channel: "email", success: false }),
    );
  });
});
