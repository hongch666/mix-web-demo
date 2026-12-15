import { Module } from "@nestjs/common";
import { TypeOrmModule } from "@nestjs/typeorm";
import { ClientModule } from "src/module/common/client";
import { NacosModule } from "src/module/common/nacos";
import { OssModule } from "src/module/integration/oss";
import { WordModule } from "src/module/common/word";
import { DownloadController } from "./download.controller";
import { DownloadService } from "./download.service";
import { Download } from "./entities/download.entity";

/**
 * 下载模块，注册文章导出下载的控制器、服务与下载记录实体
 */
@Module({
  imports: [
    ClientModule,
    WordModule,
    NacosModule,
    OssModule,
    TypeOrmModule.forFeature([Download]),
  ],
  controllers: [DownloadController],
  providers: [DownloadService],
})
export class DownloadModule {}
