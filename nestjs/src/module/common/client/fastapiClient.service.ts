import { Injectable } from "@nestjs/common";
import { Defaults } from "src/common/constants";
import { GrpcClientService } from "src/module/common/grpc";
import { NacosService } from "src/module/common/nacos";

/**
 * FastAPI 服务远程调用客户端，优先走 gRPC 并按合规策略回退原 HTTP 内部接口
 */
@Injectable()
export class FastapiClientService {
  /**
   * 构造 FastAPI 客户端，注入 Nacos HTTP 调用与 gRPC 客户端底座
   */
  constructor(
    private readonly nacosService: NacosService,
    private readonly grpcClient: GrpcClientService,
  ) {}

  /**
   * 查询 FastAPI 当前词云图片 URL，只读幂等，允许在寻址失败或瞬时故障时回退 HTTP
   */
  async getWordcloudUrl(): Promise<Record<string, unknown>> {
    const httpCall = (): Promise<Record<string, unknown>> =>
      this.nacosService.call({
        serviceName: Defaults.FASTAPI_SERVICE_NAME,
        method: "GET",
        path: "/analyze/internal/wordcloud-url",
      });
    if (!this.grpcClient.isClientEnabled()) {
      return await httpCall();
    }
    return await this.grpcClient.callJson(
      {
        serviceName: Defaults.FASTAPI_SERVICE_NAME,
        serviceFullName: "fastapi.analyze.AnalyzeInternalService",
        rpcName: "GetWordcloudUrl",
        idempotent: true,
        httpFallbackPath: "GET /analyze/internal/wordcloud-url",
      },
      httpCall,
    );
  }
}
