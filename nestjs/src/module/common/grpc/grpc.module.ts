import { Module } from "@nestjs/common";
import { NacosModule } from "src/module/common/nacos";
import { GrpcClientService } from "./grpc.client.service";
import { GrpcHandlerRegistry } from "./grpc.registry";
import { GrpcServerService } from "./grpc.server.service";

/**
 * gRPC 公共模块，装配处理器注册表、服务端与客户端并导出供各业务与客户端模块复用
 */
@Module({
  imports: [NacosModule],
  providers: [GrpcHandlerRegistry, GrpcServerService, GrpcClientService],
  exports: [GrpcHandlerRegistry, GrpcServerService, GrpcClientService],
})
export class GrpcModule {}
