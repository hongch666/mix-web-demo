import { Injectable, ValidationPipe } from "@nestjs/common";
import { GrpcConstants } from "src/common/constants";
import {
  createGrpcValidationPipe,
  GrpcHandlerRegistry,
} from "src/module/common/grpc";
import { LoggerService } from "src/module/common/logger";
import { InternalEmailCodeSendDto } from "./dto/mail.dto";
import { MailService } from "./mail.service";

/**
 * 邮件 gRPC 注册器，仅允许 Spring 调用并复刻异步发信立即返回 null 的契约
 */
@Injectable()
export class MailGrpcRegistrar {
  private readonly validationPipe: ValidationPipe = createGrpcValidationPipe();

  /**
   * 构造并注册邮箱验证码发送 RPC 处理器
   */
  constructor(
    private readonly mailService: MailService,
    registry: GrpcHandlerRegistry,
    private readonly logger: LoggerService,
  ) {
    registry.register(
      "SendEmailCode",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: InternalEmailCodeSendDto,
          data: undefined,
        })) as InternalEmailCodeSendDto;
        void this.mailService
          .sendVerificationCode(dto)
          .catch((error: unknown) => {
            const message =
              error instanceof Error ? error.message : String(error);
            this.logger.error(GrpcConstants.MAIL_SEND_FAILED(message));
          });
        return null;
      },
      "spring",
      "nestjs.message.MessageInternalService",
    );
  }
}
