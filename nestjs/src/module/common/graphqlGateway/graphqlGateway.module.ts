import { Module } from "@nestjs/common";
import { NacosModule } from "src/module/common/nacos";
import { GraphqlGatewayService } from "./graphqlGateway.service";

/** 聚合四个业务服务的 GraphQL 只读查询 */
@Module({
  imports: [NacosModule],
  providers: [GraphqlGatewayService],
  exports: [GraphqlGatewayService],
})
export class GraphqlGatewayModule {}
