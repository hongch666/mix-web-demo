import { Module } from "@nestjs/common";
import { TypeOrmModule } from "@nestjs/typeorm";
import { VerificationCode } from "./entities/verificationCode.entity";
import { VerificationCodeService } from "./verificationCode.service";

/**
 * 验证码发送记录模块，注册验证码发送记录实体与写入服务
 */
@Module({
  imports: [TypeOrmModule.forFeature([VerificationCode])],
  providers: [VerificationCodeService],
  exports: [VerificationCodeService],
})
export class VerificationCodeModule {}
