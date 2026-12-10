import { ApiProperty, ApiPropertyOptional } from "@nestjs/swagger";
import { ExposeName } from "src/common/utils";
import {
  IsIn,
  IsNotEmpty,
  IsOptional,
  IsString,
  Matches,
  MaxLength,
} from "class-validator";

/** 生成小程序码的查询参数 */
export class WechatQrcodeQueryDto {
  /** 登录成功后前端回跳路径，只允许站内相对路径 */
  @ApiPropertyOptional({ description: "登录成功后回跳路径", example: "/" })
  @IsOptional()
  @IsString()
  @MaxLength(512)
  redirect?: string;

  /** 扫码用途，绑定时需要登录 */
  @ApiPropertyOptional({
    description: "扫码用途，bind 表示绑定到当前登录账号",
    enum: ["login", "bind"],
    default: "login",
  })
  @IsOptional()
  @IsIn(["login", "bind"])
  intent?: "login" | "bind";
}

/** 轮询扫码状态的查询参数 */
export class WechatQrcodeStatusQueryDto {
  /** 生成小程序码时下发的扫码会话标识，32 位小写十六进制 */
  @ApiProperty({
    description: "扫码会话标识",
    example: "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  })
  @IsString()
  @Matches(/^[a-f0-9]{32}$/)
  ticket!: string;
}

/** 小程序独立登录的参数 */
export class WechatMiniProgramDirectLoginDto {
  /** wx.login 返回的一次性 code */
  @ApiProperty({ description: "wx.login 返回的临时登录凭证" })
  @IsString()
  @IsNotEmpty()
  @MaxLength(128)
  code!: string;
}

/** 小程序换取扫码会话的参数 */
export class WechatMiniProgramLoginDto extends WechatMiniProgramDirectLoginDto {
  /** 扫到的小程序码 scene，即扫码会话标识 */
  @ApiProperty({ description: "小程序码 scene 值" })
  @IsString()
  @Matches(/^[a-f0-9]{32}$/)
  scene!: string;
}

/** 小程序确认或取消登录的参数 */
export class WechatMiniProgramConfirmDto {
  /** 换取会话时下发的确认令牌 */
  @ApiProperty({ description: "确认令牌" })
  @ExposeName()
  @IsString()
  @Matches(/^[a-f0-9]{32}$/)
  confirmToken!: string;

  /** 小程序码携带的 scene */
  @ApiProperty({ description: "小程序码 scene 值" })
  @IsString()
  @Matches(/^[a-f0-9]{32}$/)
  scene!: string;

  /** 用户操作，确认登录或取消 */
  @ApiProperty({ description: "用户操作", enum: ["confirm", "cancel"] })
  @IsIn(["confirm", "cancel"])
  action!: "confirm" | "cancel";
}
