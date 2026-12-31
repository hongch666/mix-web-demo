import { MiddlewareConsumer, Module, RequestMethod } from "@nestjs/common";
import { ConfigModule, ConfigService } from "@nestjs/config";
import { APP_GUARD, APP_INTERCEPTOR } from "@nestjs/core";
import { ApolloFederationDriver } from "@nestjs/apollo";
import type { ApolloFederationDriverConfig } from "@nestjs/apollo";
import { GraphQLModule } from "@nestjs/graphql";
import type { MongooseModuleOptions } from "@nestjs/mongoose";
import { MongooseModule } from "@nestjs/mongoose";
import { ScheduleModule } from "@nestjs/schedule";
import type { TypeOrmModuleOptions } from "@nestjs/typeorm";
import { TypeOrmModule } from "@nestjs/typeorm";
import mongoose from "mongoose";
import { ClsModule } from "nestjs-cls";
import type { DatabaseConfig, MongoDbConfig } from "src/common/interfaces";
import config, { isGraphqlEnabled, isTaskEnabled } from "src/config";
import { AllExceptionsFilter } from "src/framework/filters";
import {
  InternalTokenGuard,
  RequireAdminGuard,
  RequireSelfGuard,
} from "src/framework/guards";
import { ApiLogInterceptor } from "src/framework/interceptors";
import { BusinessModule } from "src/module/business/business.module";
import {
  TableSettingsModule,
  tableSettingsTypeDefs,
} from "src/module/business/tableSettings";
import { CommonModule } from "src/module/common/common.module";
import { GraphqlGatewayModule } from "src/module/common/graphqlGateway";
import {
  LoggerModule,
  LoggerService,
  createMongooseDebugLogger,
} from "src/module/common/logger";
import { RabbitMQModule } from "src/module/common/rabbitmq";
import { IntegrationModule } from "src/module/integration/integration.module";
import { SystemModule } from "src/module/system/system.module";
import { ClsMiddleware } from "src/framework/middleware";
import { GraphQLJSON } from "graphql-type-json";
import {
  formatSubgraphError,
  authenticateSubgraph,
  InternalTokenUtil,
} from "src/common/utils";
import { NacosModule } from "src/module/common/nacos";

/**
 * NestJS 根模块，聚合 TypeORM、Mongoose、Redis、RabbitMQ、CLS 等基础设施配置，并注册全局过滤器、拦截器与守卫
 */
@Module({
  imports: [
    TypeOrmModule.forRootAsync({
      imports: [ConfigModule],
      inject: [ConfigService],
      useFactory: (configService: ConfigService): TypeOrmModuleOptions => {
        const db: DatabaseConfig =
          configService.get<DatabaseConfig>("database.mysql")!;
        return {
          type: db.type,
          host: db.host,
          port: db.port,
          username: db.username,
          password: db.password,
          database: db.database,
          // 关闭全量同步：已有表绝不改结构，缺失的表由 DatabaseService 启动时补建
          synchronize: false,
          logging: db.logging,
          autoLoadEntities: true,
        };
      },
    }),
    ConfigModule.forRoot({
      isGlobal: true,
      load: [(): Record<string, unknown> => config],
    }),
    MongooseModule.forRootAsync({
      imports: [ConfigModule, LoggerModule],
      useFactory: async (
        configService: ConfigService,
        loggerService: LoggerService,
      ): Promise<MongooseModuleOptions> => {
        const mongodb: MongoDbConfig =
          configService.get<MongoDbConfig>("database.mongodb")!;
        const { host, port, username, password, dbName, logging } = mongodb;

        // 独立开关开启时把 mongoose 集合操作日志路由到统一日志服务，mongoose.set 是全局生效，本项目只有一个 mongo 连接，无隔离问题
        if (logging) {
          mongoose.set("debug", createMongooseDebugLogger(loggerService));
        }

        // 根据是否有用户名和密码构建 URI
        let uri: string;
        if (username && password) {
          uri = `mongodb://${username}:${password}@${host}:${port}`;
        } else {
          uri = `mongodb://${host}:${port}`;
        }

        return {
          uri,
          dbName,
          // 集合与索引只在首次创建时由 DatabaseService 同步，Mongoose 自身不再自动建集合与索引
          autoCreate: false,
          autoIndex: false,
        };
      },
      inject: [ConfigService, LoggerService],
    }),
    ClsModule.forRoot({
      global: true,
      middleware: { mount: true },
    }),
    // 定时任务开关关闭时不注册 ScheduleModule，@Cron 任务不再触发（改由 Dolphin 调度器触发 /task/* 接口）
    ...(isTaskEnabled(config) ? [ScheduleModule.forRoot()] : []),
    CommonModule,
    RabbitMQModule,
    IntegrationModule,
    SystemModule,
    BusinessModule,
    ...(isGraphqlEnabled(config)
      ? [
          GraphqlGatewayModule,
          GraphQLModule.forRootAsync<ApolloFederationDriverConfig>({
            driver: ApolloFederationDriver,
            imports: [NacosModule],
            inject: [InternalTokenUtil, LoggerService],
            useFactory: (tokens: InternalTokenUtil, logger: LoggerService) => ({
              driver: ApolloFederationDriver,
              path: "/_graphql",
              include: [TableSettingsModule],
              typeDefs: tableSettingsTypeDefs,
              resolvers: { JSON: GraphQLJSON },
              introspection: false,
              playground: false,
              allowBatchedHttpRequests: false,
              context: async (request: import("fastify").FastifyRequest) =>
                authenticateSubgraph(request, tokens),
              formatError: (formatted, error) =>
                formatSubgraphError(formatted, error, logger),
            }),
          }),
        ]
      : []),
  ],
  controllers: [],
  providers: [
    AllExceptionsFilter,
    {
      provide: APP_INTERCEPTOR,
      useClass: ApiLogInterceptor,
    },
    {
      provide: APP_GUARD,
      useClass: InternalTokenGuard,
    },
    {
      provide: APP_GUARD,
      useClass: RequireAdminGuard,
    },
    {
      provide: APP_GUARD,
      useClass: RequireSelfGuard,
    },
  ],
})
export class AppModule {
  /**
   * 为所有路由注册 ClsMiddleware，建立请求级上下文
   */
  configure(consumer: MiddlewareConsumer) {
    consumer
      .apply(ClsMiddleware)
      .forRoutes({ path: "*", method: RequestMethod.ALL });
  }
}
