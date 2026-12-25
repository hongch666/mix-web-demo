import { BusinessException } from "src/common/exceptions";
import { GrpcConstants } from "src/common/constants";
import type { LoggerService } from "src/module/common/logger";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { MailGrpcRegistrar } from "./mail.grpc";
import type { MailService } from "./mail.service";

function createRegistrar() {
  const mailService = { sendVerificationCode: jest.fn() };
  const logger = { error: jest.fn() };
  const registry = new GrpcHandlerRegistry();
  new MailGrpcRegistrar(
    mailService as unknown as MailService,
    registry,
    logger as unknown as LoggerService,
  );
  return { mailService, logger, registry };
}

describe("MailGrpcRegistrar", () => {
  it("SendEmailCode 仅允许 spring 调用、异步发信成功时立即返回 null", async () => {
    const { mailService, logger, registry } = createRegistrar();
    mailService.sendVerificationCode.mockResolvedValue(undefined);
    const registration = registry.get(
      "SendEmailCode",
      "nestjs.message.MessageInternalService",
    );
    expect(registration?.requiredServiceName).toBe("spring");

    const body = { email: "user@example.com", code: "123456", type: "login" };
    await expect(registration?.handler({}, body)).resolves.toBeNull();
    expect(mailService.sendVerificationCode).toHaveBeenCalledWith(
      expect.objectContaining(body),
    );
    await new Promise<void>((resolve) => setImmediate(resolve));
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("SendEmailCode 后台发信失败时记录错误日志且不抛出到调用方", async () => {
    const { mailService, logger, registry } = createRegistrar();
    mailService.sendVerificationCode.mockRejectedValueOnce(
      new Error("smtp down"),
    );
    const handler = registry.get("SendEmailCode")?.handler;
    await handler?.(
      {},
      { email: "user@example.com", code: "123456", type: "login" },
    );
    await new Promise<void>((resolve) => setImmediate(resolve));
    expect(logger.error).toHaveBeenCalledWith(
      GrpcConstants.MAIL_SEND_FAILED("smtp down"),
    );

    mailService.sendVerificationCode.mockRejectedValueOnce("raw-failure");
    await handler?.(
      {},
      { email: "user@example.com", code: "123456", type: "login" },
    );
    await new Promise<void>((resolve) => setImmediate(resolve));
    expect(logger.error).toHaveBeenLastCalledWith(
      GrpcConstants.MAIL_SEND_FAILED("raw-failure"),
    );
  });

  it("SendEmailCode 邮箱格式非法时抛出 400", async () => {
    const { mailService, registry } = createRegistrar();
    await expect(
      registry
        .get("SendEmailCode")
        ?.handler({}, { email: "not-email", code: "123456", type: "login" }),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(mailService.sendVerificationCode).not.toHaveBeenCalled();
  });
});
