import {
  ArgumentsHost,
  HttpException,
  NotFoundException,
} from "@nestjs/common";
import { BusinessException } from "src/common/exceptions";
import { AllExceptionsFilter } from "./allException.filter";

describe("AllExceptionsFilter异常过滤器", () => {
  // 验证业务异常会转换为统一的错误响应
  it("验证业务异常转换为统一响应", () => {
    const response = { status: jest.fn().mockReturnThis(), send: jest.fn() };
    const host = {
      getType: () => "http",
      switchToHttp: () => ({
        getResponse: () => response,
        getRequest: () => ({ method: "GET", url: "/test" }),
      }),
    } as unknown as ArgumentsHost;
    const logger = { error: jest.fn() };
    new AllExceptionsFilter(logger as never).catch(
      new BusinessException("参数错误", 422),
      host,
    );
    expect(response.status).toHaveBeenCalledWith(422);
    expect(response.send).toHaveBeenCalled();
  });

  it("透传 GraphQL 上下文异常交由 GraphQL 错误格式化处理", () => {
    const error = new Error("resolver failed");
    const host = { getType: () => "graphql" } as unknown as ArgumentsHost;
    const logger = { error: jest.fn() };
    expect(() =>
      new AllExceptionsFilter(logger as never).catch(error, host),
    ).toThrow(error);
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("保留框架 404 的真实路由错误并隐藏 500 的内部详情", () => {
    const response = { status: jest.fn().mockReturnThis(), send: jest.fn() };
    const host = {
      getType: () => "http",
      switchToHttp: () => ({
        getResponse: () => response,
        getRequest: () => ({ method: "POST", url: "/graphql" }),
      }),
    } as unknown as ArgumentsHost;
    const logger = { error: jest.fn() };
    new AllExceptionsFilter(logger as never).catch(
      new NotFoundException("Cannot POST /graphql"),
      host,
    );
    expect(response.status).toHaveBeenCalledWith(404);
    expect(response.send).toHaveBeenCalledWith({
      code: 404,
      msg: "Cannot POST /graphql",
      data: null,
    });

    response.status.mockClear();
    response.send.mockClear();
    new AllExceptionsFilter(logger as never).catch(
      new HttpException("database connection string", 500),
      host,
    );
    expect(response.send).toHaveBeenCalledWith({
      code: 500,
      msg: "NestJS服务器错误",
      data: null,
    });
  });
});
