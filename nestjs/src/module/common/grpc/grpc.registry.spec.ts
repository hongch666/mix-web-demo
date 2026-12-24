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
