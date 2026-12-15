import { Injectable, Optional } from "@nestjs/common";
import { InjectRepository } from "@nestjs/typeorm";
import { ClsService } from "nestjs-cls";
import { Repository } from "typeorm";
import { LoggerService } from "src/module/common/logger";
import { OAuth2, OAuth2Service } from "src/module/integration/oauth2";
import { RedisService } from "src/module/common/redis";
import { GithubOAuthProvider } from "./github.provider";

/** Github 登录与绑定服务 */
@Injectable()
export class GithubService extends OAuth2Service {
  /** 注入 OAuth 流程依赖与 GitHub 平台适配器 */
  constructor(
    redis: RedisService,
    logger: LoggerService,
    provider: GithubOAuthProvider,
    cls?: ClsService,
    @Optional()
    @InjectRepository(OAuth2)
    repository?: Repository<OAuth2>,
  ) {
    super(redis, logger, provider, cls, repository);
  }
}
