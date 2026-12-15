import { Module } from "@nestjs/common";
import { TypeOrmModule } from "@nestjs/typeorm";
import { OAuth2 } from "./oauth2.entity";

/**
 * OAuth2 公共模块，注册 OAuth2 实体并将仓库导出给 GitHub 与 Google 登录模块
 */
@Module({
  imports: [TypeOrmModule.forFeature([OAuth2])],
  exports: [TypeOrmModule],
})
export class OAuth2Module {}
