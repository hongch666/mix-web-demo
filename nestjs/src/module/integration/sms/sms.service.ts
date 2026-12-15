import { Inject, Injectable, Optional } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { HttpCode, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { LoggerService } from "src/module/common/logger";
import { VerificationCodeService } from "src/module/system/verificationCode";
import { InternalSmsCodeSendDto } from "./dto/sms.dto";
import type { SmsClient, SmsSendResult } from "./sms.client";
import { SMS_CLIENT } from "./sms.tokens";

/**
 * 短信服务，通过阿里云短信认证服务同步发送验证码短信并把平台生成的验证码回传给调用方
 */
@Injectable()
export class SmsService {
  private readonly client: SmsClient | null;

  constructor(
    private readonly configService: ConfigService,
    private readonly logger: LoggerService,
    @Optional()
    @Inject(SMS_CLIENT)
    client: SmsClient | null = null,
    @Optional()
    private readonly verificationCodeService?: VerificationCodeService,
  ) {
    this.client = client;
    if (!this.client) {
      this.logger.warning(Messages.SMS_SERVICE_CONFIG_INCOMPLETE);
    }
  }

  /**
   * 向指定手机号发送验证码短信并返回平台生成的验证码，实际发送成功或失败后写入发送记录
   */
  async sendVerificationCode(dto: InternalSmsCodeSendDto): Promise<string> {
    const { phone, type } = dto;
    const maskedPhone: string = phone.replace(
      /^(\d{3})\d{4}(\d{4})$/,
      "$1****$2",
    );
    this.logger.info(Messages.VERIFICATION_CODE_SMS_SENDING(maskedPhone, type));

    if (!this.client) {
      await this.recordVerificationCode(
        "sms",
        phone,
        type,
        false,
        Messages.SMS_SERVICE_CONFIG_INCORRECT,
      );
      throw new BusinessException(
        Messages.SMS_SERVICE_CONFIG_INCORRECT,
        HttpCode.INTERNAL_SERVER_ERROR,
      );
    }

    const signName: string =
      this.configService.get<string>("sms.sign_name") ?? "";
    const templateCode: string | undefined = this.configService.get<string>(
      `sms.template_codes.${type}`,
    );
    if (!signName || !templateCode) {
      await this.recordVerificationCode(
        "sms",
        phone,
        type,
        false,
        Messages.SMS_SERVICE_CONFIG_INCORRECT,
      );
      throw new BusinessException(
        Messages.SMS_SERVICE_CONFIG_INCORRECT,
        HttpCode.INTERNAL_SERVER_ERROR,
      );
    }

    let result: SmsSendResult;
    try {
      result = await this.client.sendVerificationCode({
        phone,
        signName,
        templateCode,
      });
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(
        `${Messages.VERIFICATION_CODE_SMS_FAILED(maskedPhone)}: ${errorMessage}`,
      );
      await this.recordVerificationCode(
        "sms",
        phone,
        type,
        false,
        errorMessage,
      );
      throw new BusinessException(
        Messages.SMS_SEND_FAILED,
        HttpCode.BAD_GATEWAY,
      );
    }

    if (!result.success) {
      const failReason: string = `code=${result.code} message=${result.message}`;
      this.logger.error(
        Messages.VERIFICATION_CODE_SMS_FAILED(
          maskedPhone,
          result.code,
          result.message,
        ),
      );
      await this.recordVerificationCode("sms", phone, type, false, failReason);
      throw new BusinessException(
        Messages.SMS_SEND_FAILED,
        HttpCode.BAD_GATEWAY,
      );
    }

    if (!result.verifyCode) {
      const failReason: string = `code=${result.code} ${Messages.SMS_VERIFY_CODE_MISSING}`;
      this.logger.error(
        Messages.VERIFICATION_CODE_SMS_FAILED(
          maskedPhone,
          result.code,
          Messages.SMS_VERIFY_CODE_MISSING,
        ),
      );
      await this.recordVerificationCode("sms", phone, type, false, failReason);
      throw new BusinessException(
        Messages.SMS_SEND_FAILED,
        HttpCode.BAD_GATEWAY,
      );
    }

    await this.recordVerificationCode("sms", phone, type, true, null);
    this.logger.info(Messages.VERIFICATION_CODE_SMS_SENT(maskedPhone));
    return result.verifyCode;
  }

  /**
   * 调用验证码发送记录服务写入实际发送结果，记录服务未注入时跳过
   */
  private async recordVerificationCode(
    channel: "email" | "sms",
    target: string,
    type: string,
    success: boolean,
    failReason: string | null,
  ): Promise<void> {
    if (!this.verificationCodeService) {
      return;
    }
    await this.verificationCodeService.write({
      channel,
      target,
      type,
      success,
      failReason,
    });
  }
}
