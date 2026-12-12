import { Module } from "@nestjs/common";
import { DatabaseService } from "./database.service";

/**
 * 数据库模块，应用启动时补建缺失的表结构，已存在的表不做变更
 */
@Module({
  providers: [DatabaseService],
  exports: [DatabaseService],
})
export class DatabaseModule {}
