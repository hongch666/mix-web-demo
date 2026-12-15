import { Module } from "@nestjs/common";
import { ClientModule } from "src/module/common/client";
import { RedisModule } from "src/module/common/redis";
import { OAuth2Module } from "src/module/integration/oauth2";
import { GoogleController } from "./google.controller";
import { GoogleOAuthProvider } from "./google.provider";
import { GoogleService } from "./google.service";

/**
 * Google 登录模块，注册 GoogleController、GoogleService 与平台适配器并依赖 Redis、OAuth2 公共模块和服务调用客户端
 */
@Module({
  imports: [RedisModule, ClientModule, OAuth2Module],
  controllers: [GoogleController],
  providers: [GoogleOAuthProvider, GoogleService],
})
export class GoogleModule {}
