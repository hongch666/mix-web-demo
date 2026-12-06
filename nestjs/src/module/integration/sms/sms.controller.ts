import {
  Body,
  Controller,
  HttpCode as HttpCodeDecorator,
  Post,
} from "@nestjs/common";
import {
  ApiOperation,
  ApiResponse as ApiErrorResponse,
  ApiTags,
} from "@nestjs/swagger";
import { HttpCode } from "src/common/constants";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerSmsVerifyCodeData,
  success,
} from "src/common/utils";
import { ApiLog, RequireInternalToken } from "src/framework/decorators";
import { InternalSmsCodeSendDto } from "./dto/sms.dto";
import { SmsService } from "./sms.service";

/**
 * 短信模块控制器，仅对内部服务提供发送手机验证码接口
 */
@Controller("sms")
@ApiTags("短信模块")
export class SmsController {
  constructor(private readonly smsService: SmsService) {}

  /**
   * 发送手机验证码接口，同步等待阿里云返回并回传平台生成的验证码，失败直接抛出业务异常
   */
  @Post("internal/send-code")
  @HttpCodeDecorator(HttpCode.OK)
  @RequireInternalToken("spring")
  @ApiOperation({
    summary: "发送手机号验证码",
    description:
      "通过阿里云短信认证服务发送验证码短信，并回传平台生成的验证码供调用方存储与校验",
  })
  @ApiErrorResponse({ status: 500, description: "短信认证配置不完整" })
  @ApiErrorResponse({ status: 502, description: "阿里云短信认证返回失败" })
  @ApiLog({
    message: "发送手机号验证码",
    excludeFields: ["phone"],
    skipMq: true,
  })
  @ApiResponseModel({ data: SwaggerSmsVerifyCodeData })
  async sendSmsCode(
    @Body() dto: InternalSmsCodeSendDto,
  ): Promise<ApiResponse<{ code: string }>> {
    const code: string = await this.smsService.sendVerificationCode(dto);
    return success({ code });
  }
}
