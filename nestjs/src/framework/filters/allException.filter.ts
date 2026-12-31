import {
  ArgumentsHost,
  Catch,
  ExceptionFilter,
  HttpException,
  Injectable,
} from "@nestjs/common";
import type { FastifyReply, FastifyRequest } from "fastify";
import { ErrorIds, HttpCode, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { error } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";

/**
 * HttpException 响应体中 message 字段的结构描述，兼容字符串与字符串数组两种形态
 */
interface HttpExceptionResponse {
  message?: string | string[];
}

/**
 * 全局异常过滤器，在 app.module 中注册，捕获所有异常并记录错误日志后返回统一错误响应体
 */
@Catch()
@Injectable()
export class AllExceptionsFilter implements ExceptionFilter {
  constructor(private readonly logger: LoggerService) {}

  /**
   * 拦截处理过程中的异常，区分业务异常与其他异常提取消息与状态码，记录详细错误日志后输出统一响应
   */
  catch(exception: unknown, host: ArgumentsHost): void {
    if (host.getType() !== "http") {
      throw exception;
    }
    const ctx = host.switchToHttp();
    const response: FastifyReply = ctx.getResponse<FastifyReply>();
    const request: FastifyRequest = ctx.getRequest<FastifyRequest>();

    let message: string = Messages.ERROR_DEFAULT_MSG;
    let httpStatus: number = HttpCode.INTERNAL_SERVER_ERROR;
    let errorIdentifier: string = ErrorIds.NESTJS_SERVER_ERROR;

    if (exception instanceof BusinessException) {
      // 业务异常：使用其状态码和消息，暴露给客户端
      const res: string | object = exception.getResponse();
      if (typeof res === "string") {
        message = res;
      } else {
        const exceptionResponse = res as HttpExceptionResponse;
        if (typeof exceptionResponse.message === "string") {
          message = exceptionResponse.message;
        } else if (Array.isArray(exceptionResponse.message)) {
          message = exceptionResponse.message.join("; ");
        }
      }
      httpStatus = exception.getStatus();
      errorIdentifier = exception.getErrorIdentifier();
    } else if (exception instanceof HttpException) {
      // 保留框架 4xx 的原始语义，5xx 仍对外隐藏内部错误详情
      httpStatus = exception.getStatus();
      const res: string | object = exception.getResponse();
      if (httpStatus < HttpCode.INTERNAL_SERVER_ERROR) {
        if (typeof res === "string") {
          message = res;
        } else {
          const exceptionResponse = res as HttpExceptionResponse;
          if (typeof exceptionResponse.message === "string") {
            message = exceptionResponse.message;
          } else if (Array.isArray(exceptionResponse.message)) {
            message = exceptionResponse.message.join("; ");
          }
        }
      }
      errorIdentifier = ErrorIds.NESTJS_SERVER_ERROR;
    } else if (typeof exception === "string") {
      // 其他字符串异常也只返回通用错误信息
      message = Messages.ERROR_DEFAULT_MSG;
      httpStatus = HttpCode.INTERNAL_SERVER_ERROR;
      errorIdentifier = ErrorIds.NESTJS_SERVER_ERROR;
    }

    const exceptionMessage =
      exception instanceof Error
        ? exception.message
        : Messages.ERROR_DEFAULT_MSG;
    const exceptionStack = exception instanceof Error ? exception.stack : "";

    // 打印错误日志（所有异常都记录详细信息）
    this.logger.error(
      Messages.EXCEPTION_LOG(
        request.method,
        request.url,
        errorIdentifier,
        exception instanceof BusinessException ? message : exceptionMessage,
        exceptionStack,
      ),
    );

    response.status(httpStatus).send(error(httpStatus, message));
  }
}
