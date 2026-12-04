import { ApiProperty } from "@nestjs/swagger";
import { IsIn, IsNotEmpty, Matches } from "class-validator";
import { Defaults, Messages } from "src/common/constants";

/**
 * 内部服务发送手机验证码的请求体，验证码由平台生成，只需手机号与场景类型
 */
export class InternalSmsCodeSendDto {
  @ApiProperty({ description: "接收手机号", example: "13800138000" })
  @Matches(Defaults.PHONE_PATTERN, {
    message: Messages.DTO_PHONE_FORMAT_INVALID,
  })
  @IsNotEmpty({ message: Messages.DTO_PHONE_NOT_EMPTY })
  phone!: string;

  @ApiProperty({
    description: "验证码场景",
    example: "login",
    enum: ["login", "reset", "bind"],
  })
  @IsIn(["login", "reset", "bind"], {
    message: Messages.DTO_SMS_VERIFICATION_CODE_TYPE_INVALID,
  })
  @IsNotEmpty({ message: Messages.DTO_VERIFICATION_CODE_TYPE_NOT_EMPTY })
  type!: string;
}
