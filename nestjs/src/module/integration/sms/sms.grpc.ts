import { Injectable, ValidationPipe } from "@nestjs/common";
import {
  createGrpcValidationPipe,
  GrpcHandlerRegistry,
} from "src/module/common/grpc";
import { InternalSmsCodeSendDto } from "./dto/sms.dto";
import { SmsService } from "./sms.service";

/**
 * 短信 gRPC 注册器，仅允许 Spring 调用并回传平台生成的短信验证码
 */
@Injectable()
export class SmsGrpcRegistrar {
  private readonly validationPipe: ValidationPipe = createGrpcValidationPipe();

  /**
   * 构造并注册手机验证码发送 RPC 处理器
   */
  constructor(
    private readonly smsService: SmsService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "SendSmsCode",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: InternalSmsCodeSendDto,
          data: undefined,
        })) as InternalSmsCodeSendDto;
        const code: string = await this.smsService.sendVerificationCode(dto);
        return { code };
      },
      "spring",
      "nestjs.message.MessageInternalService",
    );
  }
}
