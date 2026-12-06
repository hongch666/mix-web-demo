import {
  Body,
  Controller,
  HttpCode as HttpCodeDecorator,
  Post,
} from "@nestjs/common";
import { ApiOperation, ApiTags } from "@nestjs/swagger";
import { HttpCode } from "src/common/constants";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerNullData,
  success,
} from "src/common/utils";
import { ApiLog, RequireInternalToken } from "src/framework/decorators";
import { InternalEmailCodeSendDto } from "./dto/mail.dto";
import { MailService } from "./mail.service";

/**
 * 邮件模块控制器，仅对内部服务提供发送邮箱验证码接口
 */
@Controller("email")
@ApiTags("邮件模块")
export class MailController {
  constructor(private readonly mailService: MailService) {}

  /**
   * 发送邮箱验证码接口，触发异步发信后立即返回成功，不阻塞响应
   */
  @Post("internal/send-code")
  @HttpCodeDecorator(HttpCode.OK)
  @RequireInternalToken("spring")
  @ApiOperation({
    summary: "发送邮箱验证码",
    description: "通过 SMTP 发送验证码邮件",
  })
  @ApiLog({
    message: "发送邮箱验证码",
    excludeFields: ["email", "code"],
    skipMq: true,
  })
  @ApiResponseModel({ data: SwaggerNullData })
  async sendEmailCode(
    @Body() dto: InternalEmailCodeSendDto,
  ): Promise<ApiResponse<null>> {
    // 不 await，邮件异步发送，避免 SMTP 耗时导致调用方超时，使用 void 显式标记为有意忽略返回值（发送结果由 MailService 内部记录日志）
    void this.mailService.sendVerificationCode(dto);
    return success(null);
  }
}
