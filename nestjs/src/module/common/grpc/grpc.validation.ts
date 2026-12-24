import { ValidationPipe } from "@nestjs/common";
import type { ValidationError } from "class-validator";
import { ErrorIds, HttpCode, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";

/**
 * 从 class-validator 错误列表提取各字段首条约束消息拼接，无结果时使用默认提示
 */
function extractValidationMessage(errors: ValidationError[]): string {
  const messages: string[] = [];
  for (const item of errors) {
    const constraints = item.constraints;
    if (!constraints) {
      continue;
    }
    const first = Object.values(constraints)[0];
    if (first) {
      messages.push(first);
    }
  }
  return messages.length > 0 ? messages.join("; ") : Messages.ERROR_DEFAULT_MSG;
}

/**
 * 创建与 HTTP 全局配置一致的 gRPC DTO 校验管道，校验失败抛出 400 BusinessException
 */
export function createGrpcValidationPipe(): ValidationPipe {
  return new ValidationPipe({
    transform: true,
    transformOptions: { enableImplicitConversion: true },
    exceptionFactory: (errors: ValidationError[]) =>
      new BusinessException(
        extractValidationMessage(errors),
        HttpCode.BAD_REQUEST,
        ErrorIds.PARAM_PARSE_FAILED,
      ),
  });
}
