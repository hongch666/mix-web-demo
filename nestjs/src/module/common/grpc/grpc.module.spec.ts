import { MODULE_METADATA } from "@nestjs/common/constants";
import { GrpcModule } from "./grpc.module";
import { GrpcClientService } from "./grpc.client.service";
import { GrpcHandlerRegistry } from "./grpc.registry";
import { GrpcServerService } from "./grpc.server.service";

describe("GrpcModule 装配", () => {
  it("声明处理器注册表、服务端与客户端 Provider 并导出", () => {
    const providers = Reflect.getMetadata(
      MODULE_METADATA.PROVIDERS,
      GrpcModule,
    ) as unknown[];
    const exports = Reflect.getMetadata(
      MODULE_METADATA.EXPORTS,
      GrpcModule,
    ) as unknown[];
    expect(providers).toEqual(
      expect.arrayContaining([
        GrpcHandlerRegistry,
        GrpcServerService,
        GrpcClientService,
      ]),
    );
    expect(exports).toHaveLength(3);
  });
});
