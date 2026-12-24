import { ConfigModule, ConfigService } from "@nestjs/config";
import { Module, Provider } from "@nestjs/common";
import { VerificationCodeModule } from "src/module/system/verificationCode";
import { GrpcModule } from "src/module/common/grpc";
import { createAliyunSmsClient, SmsClient } from "./sms.client";
import { SmsController } from "./sms.controller";
import { SmsGrpcRegistrar } from "./sms.grpc";
import { SmsService } from "./sms.service";
import { SMS_CLIENT } from "./sms.tokens";

const smsClientProvider: Provider = {
  provide: SMS_CLIENT,
  inject: [ConfigService],
  useFactory: async (
    configService: ConfigService,
  ): Promise<SmsClient | null> => {
    const accessKeyId: string | undefined =
      configService.get<string>("sms.access_key_id");
    const accessKeySecret: string | undefined = configService.get<string>(
      "sms.access_key_secret",
    );
    if (!accessKeyId || !accessKeySecret) {
      return null;
    }
    return createAliyunSmsClient({
      accessKeyId,
      accessKeySecret,
      endpoint:
        configService.get<string>("sms.endpoint") ?? "dypnsapi.aliyuncs.com",
      connectTimeout:
        Number(configService.get<string>("sms.connect_timeout")) || 5000,
      readTimeout:
        Number(configService.get<string>("sms.read_timeout")) || 10000,
      intervalSeconds:
        Number(configService.get<string>("sms.interval_seconds")) || 60,
      validTimeSeconds:
        Number(configService.get<string>("sms.valid_time_seconds")) || 300,
      codeLength: Number(configService.get<string>("sms.code_length")) || 6,
      codeVarName: configService.get<string>("sms.template_code_var") ?? "code",
      minVarName: configService.get<string>("sms.template_min_var") ?? "",
    });
  },
};

/**
 * 短信模块，基于配置创建阿里云短信认证客户端并注册短信控制器与服务
 */
@Module({
  imports: [ConfigModule, VerificationCodeModule, GrpcModule],
  controllers: [SmsController],
  providers: [smsClientProvider, SmsService, SmsGrpcRegistrar],
})
export class SmsModule {}
