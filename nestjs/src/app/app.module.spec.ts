import {
  AmqpConnection,
  AmqpConnectionManager,
} from "@golevelup/nestjs-rabbitmq";
import { getConnectionToken } from "@nestjs/mongoose";
import { Test } from "@nestjs/testing";
import { getDataSourceToken } from "@nestjs/typeorm";
import { FastifyAdapter } from "@nestjs/platform-fastify";
import { GraphqlGatewayService } from "src/module/common/graphqlGateway";
import { OssService } from "src/module/integration/oss";
import { DatabaseService } from "src/module/common/database";
import { GrpcServerService } from "src/module/common/grpc";
import { NacosService } from "src/module/common/nacos";

// uuid@14 为 ESM-only 包，jest-runtime 的 CJS require 无法加载（生产 Node 20.19+ 与 Bun 均支持），冒烟测试只关心 DI 图解析，与 uuid 的真实实现无关，这里按单测规范在工厂中提供被用到的成员
jest.mock("uuid", () => ({ v4: () => "mocked-uuid" }));
// puppeteer 依赖的 env-paths 在 Bun 安装布局下被提升为 ESM-only 版本，Jest 的 CJS require 无法加载，冒烟测试只验证 DI 图解析，这里提供 launch 桩
jest.mock("puppeteer", () => ({ launch: jest.fn() }));
import { RedisKeys } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { InternalTokenUtil } from "src/common/utils";
import { AppModule } from "./app.module";

/**
 * 万能 noop 代理：任意属性访问与方法调用都返回自身
 *
 * 基础设施 provider 的工厂在 compile 阶段就会执行（TypeORM 还会重试 10 次、每次 3 秒），
 * 用它可以替换数据源与 Mongo 连接：既保留完整 DI 图校验，又不建立真实连接、不残留句柄。
 * then 返回 undefined，保证被 await 时不会被当成 thenable 卡住
 */
const noop: unknown = new Proxy(
  function noopFn(): unknown {
    return noop;
  },
  {
    get: (_target: unknown, property: string | symbol): unknown =>
      property === "then" ? undefined : noop,
  },
);

const mongooseConnectionStub = {
  models: {} as Record<string, unknown>,
  model: (): unknown => noop,
  close: async (): Promise<void> => undefined,
};

/**
 * RabbitMQ 连接管理器桩：RabbitMQModule 的工厂在编译阶段就会建立真实连接，
 * 连接超时 10s 且失败后持续重连，替换后不产生 socket、不残留句柄
 * 只提供 RabbitMQModule 自身用到的成员，不放行任意属性访问
 */
const amqpConnectionManagerStub = {
  getConnections: (): unknown[] => [],
  close: async (): Promise<void> => undefined,
  clearConnections: (): void => undefined,
};

/**
 * RabbitMQ 连接桩：ApiLogInterceptor 注入它并在请求完成后 publish 接口日志，
 * 显式提供该成员，冒烟测试不走请求流故不会真正调用
 */
const amqpConnectionStub = {
  publish: async (): Promise<boolean> => true,
};

/**
 * 内部令牌工具桩：真实构造依赖配置中的密钥，冒烟测试只关心 DI 图解析，
 * 按单测规范以固定桩替换，避免依赖真实 .env 或应用配置
 */
const internalTokenUtilStub = {
  generateInternalToken: (): string => "stub-token",
  validateInternalToken: (): unknown => ({ userId: -1 }),
};

const nacosServiceStub = {
  getServiceInstances: async (): Promise<never[]> => [],
};

/**
 * AppModule 冒烟测试
 *
 * 模块未 import、Provider 未导出等依赖装配错误只有 Nest 解析整个 DI 图时才会暴露，
 * TypeScript 编译与函数级单测都无法发现，此处通过编译完整根模块兜底
 */
describe("AppModule 冒烟测试", () => {
  it("AppModule 应能完成整个依赖图的解析", async () => {
    const moduleRef = await Test.createTestingModule({
      imports: [AppModule],
    })
      .overrideProvider(getDataSourceToken())
      .useValue(noop)
      .overrideProvider(getConnectionToken())
      .useValue(mongooseConnectionStub)
      .overrideProvider(RedisKeys.REDIS_CLIENT)
      .useValue(null)
      .overrideProvider(AmqpConnectionManager)
      .useValue(amqpConnectionManagerStub)
      .overrideProvider(AmqpConnection)
      .useValue(amqpConnectionStub)
      .overrideProvider(InternalTokenUtil)
      .useValue(internalTokenUtilStub)
      .overrideProvider(NacosService)
      .useValue(nacosServiceStub)
      .compile();

    try {
      // 关键基础设施 Provider 可获取，说明全部模块的依赖装配成功
      expect(moduleRef.get(LoggerService)).toBeDefined();
      expect(moduleRef.get(InternalTokenUtil)).toBeDefined();
    } finally {
      await moduleRef.close();
    }
  });

  it("Nest 初始化后仍应注册 GraphQL 网关路由", async () => {
    const moduleRef = await Test.createTestingModule({
      imports: [AppModule],
    })
      .overrideProvider(getDataSourceToken())
      .useValue(noop)
      .overrideProvider(getConnectionToken())
      .useValue(mongooseConnectionStub)
      .overrideProvider(RedisKeys.REDIS_CLIENT)
      .useValue(null)
      .overrideProvider(AmqpConnectionManager)
      .useValue(amqpConnectionManagerStub)
      .overrideProvider(AmqpConnection)
      .useValue(amqpConnectionStub)
      .overrideProvider(InternalTokenUtil)
      .useValue(internalTokenUtilStub)
      .overrideProvider(NacosService)
      .useValue(nacosServiceStub)
      .overrideProvider(OssService)
      .useValue({ onModuleInit: async () => undefined })
      .overrideProvider(DatabaseService)
      .useValue({ onApplicationBootstrap: async () => undefined })
      .overrideProvider(GrpcServerService)
      .useValue({ onApplicationBootstrap: async () => undefined })
      .compile();
    const adapter = new FastifyAdapter();
    const app = moduleRef.createNestApplication(adapter, { logger: false });
    const fastify = app.getHttpAdapter().getInstance();
    await app.get(GraphqlGatewayService).register(fastify);
    try {
      await app.init();
      const response = await fastify.inject({
        method: "POST",
        url: "/graphql",
        headers: { "x-user-id": "42" },
        payload: {
          operationName: "Unregistered",
          query: "query Unregistered { unknown }",
        },
      });
      expect(response.statusCode).toBe(400);
      expect(response.json()).toMatchObject({
        errors: [{ extensions: { httpStatus: 400 } }],
      });
      expect(response.body).not.toContain("Cannot POST /graphql");
    } finally {
      await app.close();
      await moduleRef.close();
    }
  }, 20_000);
});
