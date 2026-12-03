import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { ClsService } from "nestjs-cls";
import { LoggerService } from "src/module/common/logger";
import { SpringClientService } from "src/module/common/client";
import { RedisService } from "src/module/common/redis";
import { OAuth2Service } from "src/module/common/oauth2";

/** Github 登录与绑定服务 */
@Injectable()
export class GithubService extends OAuth2Service {
  /** 注入 OAuth 流程依赖 */
  constructor(
    config: ConfigService,
    redis: RedisService,
    spring: SpringClientService,
    logger: LoggerService,
    cls?: ClsService,
  ) {
    super(config, redis, spring, logger, "github", cls);
  }
}
