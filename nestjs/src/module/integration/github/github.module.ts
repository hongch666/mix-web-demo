import { Module } from "@nestjs/common";
import { ClientModule } from "src/module/common/client";
import { RedisModule } from "src/module/common/redis";
import { OAuth2Module } from "src/module/integration/oauth2";
import { GithubController } from "./github.controller";
import { GithubOAuthProvider } from "./github.provider";
import { GithubService } from "./github.service";

/**
 * GitHub 登录模块，注册 GithubController、GithubService 与平台适配器并依赖 Redis、OAuth2 公共模块和服务调用客户端
 */
@Module({
  imports: [RedisModule, ClientModule, OAuth2Module],
  controllers: [GithubController],
  providers: [GithubOAuthProvider, GithubService],
})
export class GithubModule {}
