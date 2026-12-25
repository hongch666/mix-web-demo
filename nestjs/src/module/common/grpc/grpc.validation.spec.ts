import { IsInt, IsNotEmpty, IsString, Min } from "class-validator";
import type { ValidationError } from "class-validator";
import { ErrorIds, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { ExposeName } from "src/common/utils";
import { createGrpcValidationPipe } from "./grpc.validation";

class StrictSampleDto {
  @ExposeName()
  @IsString()
  @IsNotEmpty()
  userName!: string;

  @IsInt()
  @Min(1)
  age!: number;
}

describe("grpc.validation 校验管道", () => {
  it("开启 transform 与隐式类型转换，合法入参返回 DTO 实例", async () => {
    const pipe = createGrpcValidationPipe();
    const result = (await pipe.transform(
      { user_name: "alice", age: "18" },
      { type: "body", metatype: StrictSampleDto, data: undefined },
    )) as StrictSampleDto;
    expect(result).toBeInstanceOf(StrictSampleDto);
    expect(result.userName).toBe("alice");
    expect(result.age).toBe(18);
  });

  it("多字段校验失败时拼接多条首约束消息并携带参数解析错误码", () => {
    const pipe = createGrpcValidationPipe();
    const exceptionFactory = (
      pipe as unknown as {
        exceptionFactory: (errors: ValidationError[]) => BusinessException;
      }
    ).exceptionFactory;
    const error = exceptionFactory([
      { property: "a", constraints: { isNotEmpty: "不能为空" } },
      { property: "b", constraints: undefined },
      { property: "c", constraints: {} },
      { property: "d", constraints: { min: "必须大于0", isInt: "必须为整数" } },
    ] as ValidationError[]);
    expect(error).toBeInstanceOf(BusinessException);
    expect(error.getStatus()).toBe(400);
    expect(error.message).toBe("不能为空; 必须大于0");
  });

  it("错误项缺少 constraints 或无有效消息时回落到默认错误文案", () => {
    const pipe = createGrpcValidationPipe();
    const exceptionFactory = (
      pipe as unknown as {
        exceptionFactory: (errors: ValidationError[]) => BusinessException;
      }
    ).exceptionFactory;
    const fallback = exceptionFactory([
      { property: "a" },
      { property: "b", constraints: {} },
    ] as ValidationError[]);
    expect(fallback.message).toBe(Messages.ERROR_DEFAULT_MSG);

    const paramError = exceptionFactory([]);
    expect(paramError).toMatchObject({
      status: 400,
      error: ErrorIds.PARAM_PARSE_FAILED,
    });
  });
});
