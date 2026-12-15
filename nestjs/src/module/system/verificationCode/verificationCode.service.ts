import { createHash } from "crypto";
import { Injectable } from "@nestjs/common";
import { InjectRepository } from "@nestjs/typeorm";
import { Repository } from "typeorm";
import { Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { VerificationCode } from "./entities/verificationCode.entity";
import type { VerificationCodeInput } from "./verificationCode.interface";

/**
 * 验证码发送记录服务，负责把实际发送结果脱敏后写入审计表，审计失败不影响发送主流程
 */
@Injectable()
export class VerificationCodeService {
  /** 注入验证码发送记录仓库与日志服务 */
  constructor(
    @InjectRepository(VerificationCode)
    private readonly repository: Repository<VerificationCode>,
    private readonly logger: LoggerService,
  ) {}

  /**
   * 写入一条验证码发送记录，只保存目标摘要与脱敏值，写入失败只记录日志不向上抛出
   */
  async write(input: VerificationCodeInput): Promise<void> {
    try {
      const target: string = input.target.trim();
      const normalized: string =
        input.channel === "email" ? target.toLowerCase() : target;
      await this.repository.insert({
        channel: input.channel,
        target_hash: createHash("sha256")
          .update(normalized, "utf8")
          .digest("hex"),
        target_masked: this.maskTarget(input.channel, target),
        type: input.type,
        status: input.success ? "success" : "failed",
        fail_reason: input.failReason ? input.failReason.slice(0, 255) : null,
      });
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.VERIFICATION_CODE_SAVE_FAILED + errorMessage);
    }
  }

  /**
   * 按渠道脱敏目标，邮箱保留本地段前三位与域名，手机号保留前三后四位
   */
  private maskTarget(channel: "email" | "sms", target: string): string {
    if (channel === "email") {
      const atIndex: number = target.indexOf("@");
      if (atIndex <= 0) {
        return target ? `${target.charAt(0)}***` : "";
      }
      const local: string = target.slice(0, atIndex);
      const domain: string = target.slice(atIndex);
      return `${local.slice(0, Math.min(3, local.length))}***${domain}`;
    }
    return target.replace(/^(\d{3})\d{4}(\d{4})$/, "$1****$2");
  }
}
