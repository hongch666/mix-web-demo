import { Module } from "@nestjs/common";
import { ClientModule } from "src/module/common/client";
import { RedisModule } from "src/module/common/redis";
import { WechatController } from "./wechat.controller";
import { WechatService } from "./wechat.service";
import { WechatMiniProgramClient } from "./wechat.client";

/** 注册微信小程序登录接口与客户端 */
@Module({
  imports: [RedisModule, ClientModule],
  controllers: [WechatController],
  providers: [WechatService, WechatMiniProgramClient],
})
export class WechatModule {}
