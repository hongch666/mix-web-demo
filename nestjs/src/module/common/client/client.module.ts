import { Module } from "@nestjs/common";
import { GrpcModule } from "src/module/common/grpc";
import { NacosModule } from "src/module/common/nacos";
import { FastapiClientService } from "./fastapiClient.service";
import { SpringClientService } from "./springClient.service";

/**
 * 客户端模块，装配并导出基于 gRPC 优先与 Nacos HTTP 兜底的下游服务调用客户端
 */
@Module({
  imports: [NacosModule, GrpcModule],
  providers: [SpringClientService, FastapiClientService],
  exports: [SpringClientService, FastapiClientService],
})
export class ClientModule {}
