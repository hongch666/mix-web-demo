import { createGrpcValidationPipe } from "./grpc.validation";
import { GrpcHandlerRegistry } from "./grpc.registry";
import { IsNotEmpty, IsString } from "class-validator";
import { ExposeName } from "src/common/utils";
import { BusinessException } from "src/common/exceptions";

class SampleDto {
  @ExposeName()
  @IsString()
  @IsNotEmpty()
  collectionName!: string;
}

describe("GrpcHandlerRegistry 与 gRPC DTO 校验", () => {
  it("注册并按名称获取处理器与调用方服务名约束", async () => {
    const registry = new GrpcHandlerRegistry();
    const handler = jest.fn().mockResolvedValue({ ok: true });
    expect(registry.get("MissingRpc")).toBeUndefined();

    registry.register("SampleRpc", handler, "spring");
    const registration = registry.get("SampleRpc");
    expect(registration?.requiredServiceName).toBe("spring");
    await expect(registration?.handler({ a: 1 }, { b: 2 })).resolves.toEqual({
      ok: true,
    });
    expect(handler).toHaveBeenCalledWith({ a: 1 }, { b: 2 });
  });

  it("DTO 校验管道把下划线字段转换为驼峰属性并返回实例", async () => {
    const pipe = createGrpcValidationPipe();
    const result = (await pipe.transform(
      { collection_name: "apilogs" },
      { type: "body", metatype: SampleDto, data: undefined },
    )) as SampleDto;
    expect(result).toBeInstanceOf(SampleDto);
    expect(result.collectionName).toBe("apilogs");
  });

  it("DTO 校验失败抛出 400 BusinessException", async () => {
    const pipe = createGrpcValidationPipe();
    await expect(
      pipe.transform(
        { collection_name: "" },
        { type: "body", metatype: SampleDto, data: undefined },
      ),
    ).rejects.toMatchObject({
      status: 400,
    });
    await expect(
      pipe.transform(
        {},
        { type: "body", metatype: SampleDto, data: undefined },
      ),
    ).rejects.toBeInstanceOf(BusinessException);
  });
});

describe("GrpcHandlerRegistry 复合键索引与冲突保护", () => {
  it("不同 service 的同名 RPC 按复合键独立存储、查询互不覆盖，裸 rpcName 歧义时返回 undefined", async () => {
    const registry = new GrpcHandlerRegistry();
    const h1 = jest.fn().mockResolvedValue("one");
    const h2 = jest.fn().mockResolvedValue("two");
    registry.register("SharedRpc", h1, "spring", "svc.a.ServiceA");
    registry.register("SharedRpc", h2, "fastapi", "svc.b.ServiceB");

    expect(registry.get("SharedRpc")).toBeUndefined();
    expect(
      registry.get("SharedRpc", "svc.a.ServiceA")?.requiredServiceName,
    ).toBe("spring");
    expect(
      registry.get("SharedRpc", "svc.b.ServiceB")?.requiredServiceName,
    ).toBe("fastapi");
    expect(registry.getByPath("/svc.a.ServiceA/SharedRpc")?.handler).toBe(h1);
    expect(registry.getByPath("/svc.b.ServiceB/SharedRpc")?.handler).toBe(h2);
    expect(registry.get("/svc.b.ServiceB/SharedRpc")?.handler).toBe(h2);
    expect(
      await registry.getByPath("/svc.b.ServiceB/SharedRpc")?.handler({}, {}),
    ).toBe("two");
    expect(registry.get("SharedRpc", "missing.Service")).toBeUndefined();
    expect(registry.getServiceFullNames()).toEqual([
      "svc.a.ServiceA",
      "svc.b.ServiceB",
    ]);
  });

  it("重复注册同一 serviceFullName/rpcName 时显式抛出冲突错误", () => {
    const registry = new GrpcHandlerRegistry();
    registry.register("DupRpc", async () => 1, undefined, "pkg.Svc");
    expect(() =>
      registry.register("DupRpc", async () => 2, undefined, "pkg.Svc"),
    ).toThrow(/重复注册.*\/pkg\.Svc\/DupRpc/);
  });

  it("省略 serviceFullName 时自动从 proto 描述推断唯一所属服务，未知 RPC 退化为 /rpcName 键", () => {
    const registry = new GrpcHandlerRegistry();
    registry.register("SyncArticleLogs", async () => ({}));
    expect(
      registry.getByPath("/nestjs.log.LogInternalService/SyncArticleLogs"),
    ).toBeDefined();
    expect(
      registry.get("SyncArticleLogs", "nestjs.log.LogInternalService"),
    ).toBeDefined();
    expect(registry.getServiceFullNames()).toEqual([
      "nestjs.log.LogInternalService",
    ]);

    registry.register("LocalOnlyRpc", async () => 1);
    expect(registry.get("LocalOnlyRpc")?.handler).toBeDefined();
    expect(registry.getByPath("/LocalOnlyRpc")).toBeDefined();
    expect(registry.get("/MissingPath/Rpc")).toBeUndefined();
  });
});
