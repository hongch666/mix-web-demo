import { Module } from "@nestjs/common";
import { ClientModule } from "src/module/common/client";
import { RedisModule } from "src/module/common/redis";
import { GoogleController } from "./google.controller";
import { GoogleService } from "./google.service";

/**
 * Google 登录模块，注册 GoogleController 与 GoogleService 并依赖 Redis 和服务调用客户端
 */
@Module({
  imports: [RedisModule, ClientModule],
  controllers: [GoogleController],
  providers: [GoogleService],
})
export class GoogleModule {}
