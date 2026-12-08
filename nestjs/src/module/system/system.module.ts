import { Module } from "@nestjs/common";
import { LogDeletionModule } from "src/module/system/logDeletion";
import { MongoToolsModule } from "src/module/system/mongoTools";
import { OssObjectModule } from "src/module/system/ossObject";
import { SqlToolsModule } from "src/module/system/sqlTools";
import { TaskModule } from "src/module/system/task";
import { TestModule } from "src/module/system/test";

/**
 * 系统模块，聚合日志删除、对象账本、定时任务与数据库工具等运维类模块并统一导出
 */
@Module({
  imports: [
    TestModule,
    LogDeletionModule,
    MongoToolsModule,
    OssObjectModule,
    SqlToolsModule,
    TaskModule,
  ],
  exports: [MongoToolsModule, OssObjectModule, SqlToolsModule, TaskModule],
})
export class SystemModule {}
