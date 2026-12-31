import { AmqpConnection } from "@golevelup/nestjs-rabbitmq";
import {
  CallHandler,
  ExecutionContext,
  Injectable,
  NestInterceptor,
} from "@nestjs/common";
import { Reflector } from "@nestjs/core";
import { ClsService } from "nestjs-cls";
import { Observable } from "rxjs";
import { finalize } from "rxjs/operators";
import { Defaults, Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { API_LOG_KEY, ApiLogOptions } from "src/framework/decorators";

/**
 * API 日志拦截器，通过 APP_INTERCEPTOR 全局注册，为标注 @ApiLog 的接口记录操作日志与耗时并投递到 RabbitMQ
 */
@Injectable()
export class ApiLogInterceptor implements NestInterceptor {
  constructor(
    private readonly reflector: Reflector,
    private readonly cls: ClsService,
    private readonly amqpConnection: AmqpConnection,
    private readonly logger: LoggerService,
  ) {}

  /**
   * 读取 @ApiLog 装饰器配置，记录请求日志并计时，请求结束后将接口调用明细异步发送到 api-log-queue 消息队列
   */
  intercept(context: ExecutionContext, next: CallHandler): Observable<unknown> {
    if (context.getType() !== "http") {
      return next.handle();
    }
    // 获取装饰器配置
    const logConfig: ApiLogOptions | undefined =
      this.reflector.get<ApiLogOptions>(API_LOG_KEY, context.getHandler());

    if (!logConfig) {
      return next.handle();
    }

    const request: Record<string, unknown> = context
      .switchToHttp()
      .getRequest();
    const method: string = (request.method as string) || "UNKNOWN";
    const url: string = this.resolveRequestPath(request);

    // 获取用户信息
    const userId: number = this.cls.get<number>("userId") || 0;
    const username: string = this.cls.get<string>("username") || "unknown";
    const sessionId: string = this.cls.get<string>("sessionId") || "";

    // 构建基础日志消息
    let logMessage: string = Messages.API_LOG_REQUEST(
      userId,
      username,
      sessionId,
      method,
      url,
      logConfig.message,
    );

    // 添加参数信息
    if (logConfig.includeParams) {
      const params: string = this.extractParams(
        context,
        logConfig.excludeFields,
      );
      if (params) {
        logMessage += `\n${params}`;
      }
    }

    // 记录日志
    const logLevel: string = logConfig.logLevel || "info";
    if (logLevel in this.logger) {
      (
        this.logger[logLevel as keyof typeof this.logger] as (
          message: string,
        ) => void
      )(logMessage);
    }

    // 开始计时
    const start: number = Date.now();

    return next.handle().pipe(
      finalize(() => {
        // 计算耗时
        const responseTime: number = Date.now() - start;
        const timeMessage: string = Messages.API_LOG_RESPONSE_TIME(
          method,
          url,
          responseTime,
        );
        const timeLogLevel: string = logConfig.logLevel || "info";
        if (timeLogLevel in this.logger) {
          (
            this.logger[timeLogLevel as keyof typeof this.logger] as (
              message: string,
            ) => void
          )(timeMessage);
        }

        // 装饰器声明 skipMq 时只保留本地日志，不向消息队列投递
        if (logConfig.skipMq) {
          return;
        }

        // 向消息队列发送 API 日志
        this.sendApiLogToQueue(
          request,
          userId,
          username,
          logConfig.message,
          method,
          url,
          responseTime,
          logConfig.excludeFields,
        ).catch((error: unknown) => {
          const errorMessage: string =
            error instanceof Error ? error.message : String(error);
          this.logger.error(Messages.API_LOG_QUEUE_SEND_FAILED(errorMessage));
        });
      }),
    );
  }

  /**
   * 解析用于日志与统计的请求路径，优先取路由模板，让路径参数保留为 :name 占位而不是实际取值
   */
  private resolveRequestPath(request: Record<string, unknown>): string {
    // Fastify 把路由模板放在 routeOptions.url，例如 /download/markdown/:id
    const routeOptions = request.routeOptions as
      | Record<string, unknown>
      | undefined;
    if (
      routeOptions &&
      typeof routeOptions.url === "string" &&
      routeOptions.url
    ) {
      return routeOptions.url;
    }
    // Express 适配器下路由模板放在 route.path
    const route = request.route as Record<string, unknown> | undefined;
    if (route && typeof route.path === "string" && route.path) {
      return route.path;
    }
    // 未命中路由时退回不含查询串的原始路径
    if (typeof request.url === "string") {
      const splitUrl: string | undefined = request.url.split("?")[0];
      return splitUrl || "UNKNOWN";
    }
    return "UNKNOWN";
  }

  /**
   * 向消息队列发送 API 日志
   */
  private async sendApiLogToQueue(
    request: Record<string, unknown>,
    userId: number,
    username: string,
    description: string,
    method: string,
    path: string,
    responseTime: number,
    excludeFields: string[] = [],
  ): Promise<void> {
    try {
      // 检查是否是 multipart/form-data 请求（文件上传）
      const contentType: string =
        typeof (request.headers as Record<string, unknown>)?.[
          "content-type"
        ] === "string"
          ? ((request.headers as Record<string, unknown>)[
              "content-type"
            ] as string)
          : "";
      const isMultipart: boolean = contentType.includes("multipart/form-data");

      // 提取查询参数，同样按 excludeFields 过滤，否则凭据会随 query 进入队列
      const queryParams: Record<string, unknown> | null =
        method === "GET" && request.query
          ? this.filterFields(
              request.query as Record<string, unknown>,
              excludeFields,
            )
          : null;

      // 提取路径参数
      const pathParams: Record<string, unknown> | null =
        request.params &&
        typeof request.params === "object" &&
        Object.keys(request.params as Record<string, unknown>).length > 0
          ? (request.params as Record<string, unknown>)
          : null;

      // 提取请求体（跳过 multipart 请求）
      let requestBody: Record<string, unknown> | null = null;
      if (
        !isMultipart &&
        method !== "GET" &&
        request.body &&
        typeof request.body === "object"
      ) {
        requestBody = this.filterFields(
          request.body as Record<string, unknown>,
          excludeFields,
        );
      }

      // 构建消息对象
      const apiLogMessage: Record<string, unknown> = {
        userId: userId,
        username: username,
        apiDescription: description,
        apiPath: path,
        apiMethod: method,
        queryParams: queryParams,
        pathParams: pathParams,
        requestBody: isMultipart ? Messages.FILE_UPLOAD_MARK : requestBody,
        responseTime: responseTime,
      };

      // 发送到消息队列，await 发布结果以便失败时进入下方 catch 记录日志
      await this.amqpConnection.publish(
        "",
        Defaults.RABBITMQ_API_LOG_QUEUE,
        apiLogMessage,
      );

      this.logger.info(
        Messages.API_LOG_QUEUE_SENT(JSON.stringify(apiLogMessage)),
      );
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.API_LOG_QUEUE_ERROR(errorMessage));
      // 不要抛出异常，避免影响业务逻辑
    }
  }

  /**
   * 提取当前请求的 query、body 与路径参数拼装成日志文本，multipart 请求标记为文件上传并按配置排除敏感字段
   */
  private extractParams(
    context: ExecutionContext,
    excludeFields: string[] = [],
  ): string {
    const request: Record<string, unknown> = context
      .switchToHttp()
      .getRequest();
    const method: string =
      typeof request.method === "string" ? request.method : "UNKNOWN";
    const contentType: string =
      typeof (request.headers as Record<string, unknown>)?.["content-type"] ===
      "string"
        ? ((request.headers as Record<string, unknown>)[
            "content-type"
          ] as string)
        : "";
    const params: string[] = [];

    try {
      // 检查是否是 multipart/form-data 请求（文件上传）
      if (contentType.includes("multipart/form-data")) {
        params.push(Messages.MULTIPART_REQUEST_TYPE(Messages.FILE_UPLOAD_MARK));
        return params.join("\n");
      }

      // 处理不同类型的参数
      if (method === "GET") {
        // Query 参数
        if (
          request.query &&
          typeof request.query === "object" &&
          Object.keys(request.query as Record<string, unknown>).length > 0
        ) {
          const filteredQuery: Record<string, unknown> = this.filterFields(
            request.query as Record<string, unknown>,
            excludeFields,
          );
          const paramName: string = this.getQueryParamName(context);
          params.push(`${paramName}: ${JSON.stringify(filteredQuery)}`);
        }
      } else {
        // Body 参数
        if (
          request.body &&
          typeof request.body === "object" &&
          Object.keys(request.body as Record<string, unknown>).length > 0
        ) {
          const filteredBody: Record<string, unknown> = this.filterFields(
            request.body as Record<string, unknown>,
            excludeFields,
          );
          const paramName: string = this.getBodyParamName(context);
          params.push(`${paramName}: ${JSON.stringify(filteredBody)}`);
        }
      }

      // Path 参数
      if (
        request.params &&
        typeof request.params === "object" &&
        Object.keys(request.params as Record<string, unknown>).length > 0
      ) {
        const pathParamName: string = this.getPathParamName(context);
        params.push(`${pathParamName}: ${JSON.stringify(request.params)}`);
      }

      return params.join("\n");
    } catch {
      return Messages.PARAM_ERROR;
    }
  }

  /**
   * 根据处理方法名推断 GET 请求查询参数在日志中的展示名称
   */
  private getQueryParamName(context: ExecutionContext): string {
    // 对于GET请求的查询参数，通常使用DTO名称
    const handler = context.getHandler();
    const handlerName = handler.name;

    // 根据方法名推断参数类型
    if (
      handlerName.includes("find") ||
      handlerName.includes("query") ||
      handlerName.includes("search")
    ) {
      return "QueryDto";
    }
    return Messages.QUERY_PARAM_FALLBACK;
  }

  /**
   * 根据处理方法名推断请求体参数在日志中的展示名称，区分创建与更新类 DTO
   */
  private getBodyParamName(context: ExecutionContext): string {
    // 对于POST/PUT请求的body参数，通常使用DTO名称
    const handler = context.getHandler();
    const handlerName = handler.name;

    // 根据方法名推断参数类型
    if (handlerName.includes("create")) {
      return "CreateDto";
    } else if (handlerName.includes("update")) {
      return "UpdateDto";
    }
    return "RequestBody";
  }

  /**
   * 依据实际路径参数键名确定路径参数在日志中的展示名称
   */
  private getPathParamName(context: ExecutionContext): string {
    const request: Record<string, unknown> = context
      .switchToHttp()
      .getRequest();
    const paramKeys: string[] =
      request.params && typeof request.params === "object"
        ? Object.keys(request.params as Record<string, unknown>)
        : [];

    if (paramKeys.length === 1) {
      const paramKey = paramKeys[0];
      if (paramKey) {
        return paramKey.toUpperCase();
      }
    }
    if (paramKeys.length > 1) {
      return "PARAMS";
    }
    return "PathParams";
  }

  /**
   * 从参数对象副本中剔除指定敏感字段，防止凭据等信息随日志进入消息队列
   */
  private filterFields(
    obj: Record<string, unknown>,
    excludeFields: string[],
  ): Record<string, unknown> {
    if (!excludeFields || !excludeFields.length) return obj;

    const filtered: Record<string, unknown> = { ...obj };
    excludeFields.forEach((field: string) => {
      delete filtered[field];
    });
    return filtered;
  }
}
