import { Module } from "@nestjs/common";
import { GithubModule } from "src/module/integration/github";
import { GoogleModule } from "src/module/integration/google";
import { MailModule } from "src/module/integration/mail";
import { OssModule } from "src/module/integration/oss";
import { SmsModule } from "src/module/integration/sms";

import { WechatModule } from "./wechat";

/**
 * 外部集成模块，集中注册 GitHub、Google、邮件、短信、微信与 OSS 等外部系统对接与外部 SDK 封装模块
 */
@Module({
  imports: [
    GithubModule,
    GoogleModule,
    MailModule,
    SmsModule,
    WechatModule,
    OssModule,
  ],
})
export class IntegrationModule {}
