import { ApiProperty } from "@nestjs/swagger";
import {
  IsIn,
  IsInt,
  IsNotEmpty,
  IsOptional,
  IsString,
  Matches,
  Min,
} from "class-validator";
import { Defaults, Messages } from "src/common/constants";
import { ExposeName } from "src/common/utils";

/**
 * 内部服务发送手机验证码的请求体，包含接收手机号、验证码、场景类型与可选过期分钟数
 */
export class InternalSmsCodeSendDto {
  @ApiProperty({ description: "接收手机号", example: "13800138000" })
  @Matches(Defaults.PHONE_PATTERN, {
    message: Messages.DTO_PHONE_FORMAT_INVALID,
  })
  @IsNotEmpty({ message: Messages.DTO_PHONE_NOT_EMPTY })
  phone!: string;

  @ApiProperty({ description: "验证码", example: "123456" })
  @IsString({ message: Messages.DTO_VERIFICATION_CODE_MUST_BE_STRING })
  @IsNotEmpty({ message: Messages.DTO_VERIFICATION_CODE_NOT_EMPTY })
  code!: string;

  @ApiProperty({
    description: "验证码场景",
    example: "login",
    enum: ["login", "reset"],
  })
  @IsIn(["login", "reset"], {
    message: Messages.DTO_SMS_VERIFICATION_CODE_TYPE_INVALID,
  })
  @IsNotEmpty({ message: Messages.DTO_VERIFICATION_CODE_TYPE_NOT_EMPTY })
  type!: string;

  @ApiProperty({
    description: "过期时间（分钟）",
    example: 5,
    required: false,
  })
  @ExposeName()
  @IsOptional()
  @IsInt({ message: Messages.DTO_EXPIRE_MINUTES_MUST_BE_INT })
  @Min(1, { message: Messages.DTO_EXPIRE_MINUTES_TOO_SMALL })
  expireMinutes?: number;
}
