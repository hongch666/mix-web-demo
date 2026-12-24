import { Module } from "@nestjs/common";
import { GrpcModule } from "src/module/common/grpc";
import { SqlToolsController } from "./sqlTools.controller";
import { SqlToolsGrpcRegistrar } from "./sqlTools.grpc";
import { SqlToolsService } from "./sqlTools.service";

/**
 * SQL 工具模块，注册并导出受限只读 SQL 查询服务
 */
@Module({
  imports: [GrpcModule],
  controllers: [SqlToolsController],
  providers: [SqlToolsService, SqlToolsGrpcRegistrar],
  exports: [SqlToolsService],
})
export class SqlToolsModule {}
