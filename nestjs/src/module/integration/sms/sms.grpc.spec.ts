import { BusinessException } from "src/common/exceptions";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { SmsGrpcRegistrar } from "./sms.grpc";
import type { SmsService } from "./sms.service";

describe("SmsGrpcRegistrar", () => {
  it("SendSmsCode 仅允许 spring 调用并回传平台验证码", async () => {
    const smsService = {
      sendVerificationCode: jest.fn().mockResolvedValue("654321"),
    };
    const registry = new GrpcHandlerRegistry();
    new SmsGrpcRegistrar(smsService as unknown as SmsService, registry);
    const registration = registry.get(
      "SendSmsCode",
      "nestjs.message.MessageInternalService",
    );
    expect(registration?.requiredServiceName).toBe("spring");

    await expect(
      registration?.handler({}, { phone: "13800138000", type: "login" }),
    ).resolves.toEqual({ code: "654321" });
    expect(smsService.sendVerificationCode).toHaveBeenCalledWith(
      expect.objectContaining({ phone: "13800138000", type: "login" }),
    );
  });

  it("SendSmsCode 手机号格式非法时抛出 400", async () => {
    const smsService = { sendVerificationCode: jest.fn() };
    const registry = new GrpcHandlerRegistry();
    new SmsGrpcRegistrar(smsService as unknown as SmsService, registry);
    await expect(
      registry.get("SendSmsCode")?.handler({}, { phone: "123", type: "login" }),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(smsService.sendVerificationCode).not.toHaveBeenCalled();
  });
});
