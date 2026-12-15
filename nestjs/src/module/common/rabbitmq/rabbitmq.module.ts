import {
  RabbitMQConfig,
  RabbitMQModule as GolevelupRabbitMQModule,
} from "@golevelup/nestjs-rabbitmq";
import { Global, Module } from "@nestjs/common";
import { ConfigModule, ConfigService } from "@nestjs/config";
import { Defaults } from "src/common/constants";

/**
 * RabbitMQ 连接模块，全局导出 AmqpConnection 供接口日志、任务记录等发布方注入
 */
@Global()
@Module({
  imports: [
    ConfigModule,
    GolevelupRabbitMQModule.forRootAsync({
      imports: [ConfigModule],
      inject: [ConfigService],
      useFactory: (configService: ConfigService): RabbitMQConfig => {
        const host: string = configService.get<string>("rabbitmq.host")!;
        const port: number = configService.get<number>("rabbitmq.port")!;
        const username: string =
          configService.get<string>("rabbitmq.username")!;
        const password: string =
          configService.get<string>("rabbitmq.password")!;
        const vhost: string = configService.get<string>("rabbitmq.vhost")!;
        const uri: string = `amqp://${username}:${password}@${host}:${port}${vhost === "/" ? "" : `/${vhost}`}`;

        return {
          uri,
          exchanges: [],
          defaultRpcTimeout: 10000,
          defaultExchangeType: "direct",
          connectionInitOptions: { timeout: 10000 },
          queues: [
            {
              name: Defaults.RABBITMQ_API_LOG_QUEUE,
              options: { durable: true },
            },
            {
              name: Defaults.RABBITMQ_ARTICLE_LOG_QUEUE,
              options: { durable: true },
            },
            {
              name: Defaults.RABBITMQ_TASK_RUN_RECORD_QUEUE,
              options: { durable: true },
            },
          ],
        };
      },
    }),
  ],
  exports: [GolevelupRabbitMQModule],
})
export class RabbitMQModule {}
