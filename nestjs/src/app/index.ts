import "src/module/common/telemetry/instrumentation";
import multipart from "@fastify/multipart";
import { ValidationPipe } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { NestFactory } from "@nestjs/core";
import type { NestFastifyApplication } from "@nestjs/platform-fastify";
import { FastifyAdapter } from "@nestjs/platform-fastify";
import type { OpenAPIObject } from "@nestjs/swagger";
import { SwaggerModule } from "@nestjs/swagger";
import type { ValidationError } from "class-validator";
import type { FastifyInstance } from "fastify";
import {
  Defaults,
  ErrorIds,
  HttpCode,
  Messages,
  SwaggerConfig,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import config, { isGraphqlEnabled } from "src/config";
import { AllExceptionsFilter } from "src/framework/filters";
import {
  FieldNamingInterceptor,
  MetricsInterceptor,
} from "src/framework/interceptors";
import { LoggerService } from "src/module/common/logger";
import { GraphqlGatewayService } from "src/module/common/graphqlGateway";
import { AppModule } from "./app.module";
import { buildSwaggerDocument } from "./swagger";

type FastifyRegisterPlugin = Parameters<NestFastifyApplication["register"]>[0];

/**
 * 从 ValidationPipe 校验错误中提取各字段的首条错误信息并以分号拼接，无结果时返回默认错误文案
 */
function extractValidationMessage(errors: unknown[]): string {
  const messages: string[] = [];

  for (const item of errors as Array<{
    constraints?: Record<string, string>;
  }>) {
    const constraints = item.constraints;
    if (!constraints) {
      continue;
    }

    const constraintMessages = Object.values(constraints);
    if (constraintMessages.length > 0) {
      const firstMessage = constraintMessages[0];
      if (firstMessage) {
        messages.push(firstMessage);
      }
    }
  }

  return messages.length > 0 ? messages.join("; ") : Messages.ERROR_DEFAULT_MSG;
}

/**
 * 创建并初始化基于 Fastify 的 Nest 应用，依次注册文件上传插件、Swagger 文档、全局过滤器、拦截器与校验管道
 */
export async function createApp(): Promise<NestFastifyApplication> {
  // 创建 Fastify 适配器和 Nest 应用实例
  const fastifyAdapter: FastifyAdapter = new FastifyAdapter();
  const app: NestFastifyApplication =
    await NestFactory.create<NestFastifyApplication>(AppModule, fastifyAdapter);
  app.enableShutdownHooks();

  // 读取配置以确定单文件上传体积上限，multipart 插件注册时就需要该值
  const configService: ConfigService<unknown, boolean> = app.get(ConfigService);
  const maxUploadSizeMb: number =
    Number(configService.get<number>("files.max_size")) ||
    Defaults.MAX_UPLOAD_SIZE_MB;

  // 支持 multipart/form-data 文件上传
  await app.register(multipart as unknown as FastifyRegisterPlugin, {
    attachFieldsToBody: false,
    // 关闭插件内置抛错，改由业务层按 truncated 标记返回 413，避免超限被兜底成 500
    throwFileSizeLimit: false,
    limits: {
      fileSize: maxUploadSizeMb * 1024 * 1024,
    },
  });

  // 配置 Fastify 以接受没有 Content-Type 的请求（解决 DELETE 请求的 Unsupported Media Type 错误）
  const fastifyInstance = app.getHttpAdapter().getInstance();
  fastifyInstance.addHook("onRequest", async (request, reply) => {
    if (request.routeOptions.url !== "/_graphql") {
      return;
    }
    reply.header("Cache-Control", "no-store");
    const origin = request.headers.origin;
    if (
      origin === "http://localhost:8080" ||
      origin === "http://127.0.0.1:8080"
    ) {
      reply
        .header("Access-Control-Allow-Origin", origin)
        .header("Vary", "Origin");
      if (request.method === "OPTIONS") {
        return reply
          .header("Access-Control-Allow-Methods", "POST")
          .header(
            "Access-Control-Allow-Headers",
            "Authorization, Content-Type, X-User-Id, X-Internal-Token",
          )
          .code(204)
          .send();
      }
    }
    if (request.method !== "POST") {
      return reply.header("Allow", "POST").code(405).send();
    }
  });
  if (isGraphqlEnabled(config)) {
    await app
      .get(GraphqlGatewayService)
      .register(fastifyInstance as unknown as FastifyInstance);
  }
  // 使用安全的正则表达式来处理各种 Content-Type
  fastifyInstance.addContentTypeParser(
    /^.*/,
    async (_req: unknown, payload: NodeJS.ReadableStream): Promise<unknown> => {
      return payload;
    },
  );

  // Swagger 配置
  const document: OpenAPIObject = buildSwaggerDocument(app);
  SwaggerModule.setup(SwaggerConfig.SWAGGER_PATH, app, document);

  // 注册全局异常过滤器（从容器获取以支持依赖注入）
  app.useGlobalFilters(app.get(AllExceptionsFilter));

  // 全局转换对外字段命名：请求下划线转内部驼峰，响应内部驼峰转下划线
  app.useGlobalInterceptors(
    new FieldNamingInterceptor(),
    new MetricsInterceptor(),
  );

  // 全局启用校验管道
  app.useGlobalPipes(
    new ValidationPipe({
      transform: true,
      transformOptions: { enableImplicitConversion: true },
      exceptionFactory: (errors: ValidationError[]) => {
        const message = extractValidationMessage(errors);
        return new BusinessException(
          message,
          HttpCode.BAD_REQUEST,
          ErrorIds.PARAM_PARSE_FAILED,
        );
      },
    }),
  );

  // 读取yaml文件中的端口和IP
  const port: number = configService.get<number>("server.port")!;
  const mode: string = configService.get<string>("server.mode")!;
  const ip: string = configService.get<string>("server.ip")!;

  // 输出启动信息和Swagger地址（从容器获取日志服务）
  const logger: LoggerService = app.get(LoggerService);
  logger.info(Messages.START_WELCOME);
  logger.info(Messages.STARTUP_SERVER_MODE(mode));
  logger.info(Messages.STARTUP_SERVICE_ADDRESS(ip, port));
  logger.info(Messages.STARTUP_SWAGGER_ADDRESS(ip, port));

  // 返回 app
  return app;
}
