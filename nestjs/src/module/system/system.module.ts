import { Module } from "@nestjs/common";
import { ApiLogModule } from "src/module/system/apiLog";
import { ArticleLogModule } from "src/module/system/articleLog";
import { LogDeletionModule } from "src/module/system/logDeletion";
import { MongoToolsModule } from "src/module/system/mongoTools";
import { OssObjectModule } from "src/module/system/ossObject";
import { SqlToolsModule } from "src/module/system/sqlTools";
import { TaskModule } from "src/module/system/task";
import { TestModule } from "src/module/system/test";
import { UploadModule } from "src/module/system/upload";

/**
 * 系统模块，聚合日志、上传、对象账本、定时任务与数据库工具等子系统模块并统一导出
 */
@Module({
  imports: [
    TestModule,
    ArticleLogModule,
    ApiLogModule,
    LogDeletionModule,
    MongoToolsModule,
    UploadModule,
    OssObjectModule,
    SqlToolsModule,
    TaskModule,
  ],
  exports: [
    ArticleLogModule,
    ApiLogModule,
    MongoToolsModule,
    UploadModule,
    OssObjectModule,
    SqlToolsModule,
    TaskModule,
  ],
})
export class SystemModule {}
