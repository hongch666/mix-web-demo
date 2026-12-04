import { Module } from "@nestjs/common";
import { GithubModule } from "src/module/integration/github";
import { GoogleModule } from "src/module/integration/google";
import { MailModule } from "src/module/integration/mail";
import { SmsModule } from "src/module/integration/sms";

import { WechatModule } from "./wechat";

/**
 * 外部集成模块，集中注册 GitHub、Google、邮件与短信等第三方对接模块
 */
@Module({
  imports: [GithubModule, GoogleModule, MailModule, SmsModule, WechatModule],
})
export class IntegrationModule {}
