import { createHash } from "crypto";
import { VerificationCodeService } from "./verificationCode.service";

describe("VerificationCodeService", () => {
  const repository = { insert: jest.fn() };
  const logger = { error: jest.fn(), info: jest.fn(), warning: jest.fn() };

  const createService = (): VerificationCodeService =>
    new VerificationCodeService(repository as never, logger as never);

  afterEach(() => {
    jest.clearAllMocks();
  });

  it("成功发送邮箱验证码时保存摘要与脱敏目标且不保存明文", async () => {
    repository.insert.mockResolvedValue(undefined);

    await createService().write({
      channel: "email",
      target: " User@Example.com ",
      type: "register",
      success: true,
      failReason: null,
    });

    const inserted: Record<string, unknown> = repository.insert.mock
      .calls[0][0] as Record<string, unknown>;
    expect(inserted).toEqual({
      channel: "email",
      target_hash: createHash("sha256")
        .update("user@example.com", "utf8")
        .digest("hex"),
      target_masked: "Use***@Example.com",
      type: "register",
      status: "success",
      fail_reason: null,
    });
    expect(JSON.stringify(inserted)).not.toContain("User@Example.com");
  });

  it("发送手机号验证码失败时脱敏手机号并截断失败原因", async () => {
    repository.insert.mockResolvedValue(undefined);

    await createService().write({
      channel: "sms",
      target: "13800138000",
      type: "login",
      success: false,
      failReason: "x".repeat(300),
    });

    expect(repository.insert).toHaveBeenCalledWith(
      expect.objectContaining({
        channel: "sms",
        target_masked: "138****8000",
        status: "failed",
        fail_reason: "x".repeat(255),
      }),
    );
  });

  it("写入异常时只记录错误日志不向上抛出", async () => {
    repository.insert.mockRejectedValue(new Error("db down"));

    await expect(
      createService().write({
        channel: "sms",
        target: "13800138000",
        type: "login",
        success: true,
      }),
    ).resolves.toBeUndefined();
    expect(logger.error).toHaveBeenCalledWith(
      expect.stringContaining("db down"),
    );
  });
});
