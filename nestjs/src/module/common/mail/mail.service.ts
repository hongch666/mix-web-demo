import { Inject, Injectable, Optional } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import type * as nodemailer from "nodemailer";
import { Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { InternalEmailCodeSendDto } from "./dto/mail.dto";
import { MAIL_TRANSPORTER } from "./mail.tokens";
import { buildEmailContent } from "./templates/mail.template";

/**
 * 邮件服务，通过 SMTP 传输器异步发送验证码邮件并记录发送结果日志
 */
@Injectable()
export class MailService {
  private readonly transporter: nodemailer.Transporter | null;

  constructor(
    private readonly configService: ConfigService,
    private readonly logger: LoggerService,
    @Optional()
    @Inject(MAIL_TRANSPORTER)
    transporter: nodemailer.Transporter | null = null,
  ) {
    this.transporter = transporter;
    if (!this.transporter) {
      this.logger.warning(Messages.MAIL_SERVICE_CONFIG_INCOMPLETE);
    }
  }

  /**
   * 向指定邮箱异步发送验证码邮件，按场景渲染模板与主题，发送结果仅通过日志记录
   */
  async sendVerificationCode(dto: InternalEmailCodeSendDto): Promise<void> {
    const { email, code, type, expireMinutes = 10 } = dto;

    // 脱敏记录日志，不打印完整验证码
    const maskedEmail: string = email.replace(/(.{3}).+(.{2}@)/, "$1***$2");
    this.logger.info(
      Messages.VERIFICATION_CODE_EMAIL_SENDING(maskedEmail, type),
    );

    if (!this.transporter) {
      throw new Error(Messages.MAIL_SERVICE_CONFIG_INCORRECT);
    }

    const from: string | undefined =
      this.configService.get<string>("mail.from") ||
      this.configService.get<string>("mail.username");
    // 异步发送邮件，不阻塞调用方，发送结果通过日志记录，不影响主流程
    this.transporter
      .sendMail({
        from: `"MixWeb" <${from}>`,
        to: email,
        subject: Messages.EMAIL_VERIFICATION_CODE_SUBJECT_WITH_CODE(
          this.getSubject(type),
          code,
        ),
        text: Messages.EMAIL_VERIFICATION_CODE_TEXT(code, expireMinutes),
        html: buildEmailContent(code, type, expireMinutes),
      })
      .then((): void => {
        this.logger.info(Messages.VERIFICATION_CODE_EMAIL_SENT(maskedEmail));
      })
      .catch((error: unknown) => {
        const errorMessage: string =
          error instanceof Error ? error.message : String(error);
        const errorCode: unknown =
          error && typeof error === "object"
            ? (error as { code?: unknown }).code
            : undefined;
        const errorCommand: unknown =
          error && typeof error === "object"
            ? (error as { command?: unknown }).command
            : undefined;
        const errorDetails: string = ` code=${typeof errorCode === "string" ? errorCode : "unknown"}, command=${typeof errorCommand === "string" ? errorCommand : "unknown"}`;
        this.logger.error(
          `${Messages.VERIFICATION_CODE_EMAIL_FAILED(maskedEmail)}: ${errorMessage}${errorDetails}`,
        );
      });
  }

  /**
   * 根据验证码场景（注册、登录、重置）返回对应的邮件主题
   */
  private getSubject(type: string): string {
    switch (type) {
      case "register":
        return Messages.EMAIL_VERIFICATION_CODE_REGISTER_SUBJECT;
      case "login":
        return Messages.EMAIL_VERIFICATION_CODE_LOGIN_SUBJECT;
      case "bind":
        return Messages.EMAIL_VERIFICATION_CODE_BIND_SUBJECT;
      case "reset":
        return Messages.EMAIL_VERIFICATION_CODE_RESET_SUBJECT;
      default:
        return Messages.EMAIL_VERIFICATION_CODE_SUBJECT;
    }
  }
}
