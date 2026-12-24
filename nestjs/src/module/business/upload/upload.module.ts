import { Module } from "@nestjs/common";
import { ConfigModule } from "@nestjs/config";
import { GrpcModule } from "src/module/common/grpc";
import { OssModule } from "src/module/integration/oss";
import { OssObjectModule } from "src/module/system/ossObject";
import { UploadController } from "./upload.controller";
import { UploadGrpcRegistrar } from "./upload.grpc";
import { UploadService } from "./upload.service";

/**
 * 文件上传模块，注册上传控制器与服务，并依赖 OSS 对象模块登记上传记录
 */
@Module({
  imports: [ConfigModule, OssModule, OssObjectModule, GrpcModule],
  controllers: [UploadController],
  providers: [UploadService, UploadGrpcRegistrar],
  exports: [UploadService],
})
export class UploadModule {}
