import { Nack, RabbitSubscribe } from "@golevelup/nestjs-rabbitmq";
import {
  Injectable,
  OnApplicationShutdown,
  OnModuleDestroy,
} from "@nestjs/common";
import { Interval } from "@nestjs/schedule";
import { trace } from "@opentelemetry/api";
import { ClsService } from "nestjs-cls";
import { Defaults, Messages } from "src/common/constants";
import { BatchBuffer } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { ArticleLogService } from "./articleLog.service";
import {
  ArticleAction,
  ArticleLogMessage,
  CreateArticleLogDto,
} from "./dto/articleLog.dto";

type RawArticleLogMessage = Partial<ArticleLogMessage> & {
  user_id?: number;
  article_id?: number;
};

/**
 * 消费 RabbitMQ 的文章日志消息并攒批写入 MongoDB
 */
@Injectable()
export class LogConsumerService
  implements OnModuleDestroy, OnApplicationShutdown
{
  private readonly batchBuffer: BatchBuffer<CreateArticleLogDto>;

  constructor(
    private readonly articleLogService: ArticleLogService,
    private readonly logger: LoggerService,
    private readonly clsService: ClsService,
  ) {
    this.batchBuffer = new BatchBuffer<CreateArticleLogDto>(
      "ArticleLog",
      {
        batchSize: Defaults.LOG_BATCH_SIZE,
        flushIntervalMs: Defaults.LOG_BATCH_FLUSH_INTERVAL_MS,
        maxBufferSize: Defaults.LOG_BATCH_MAX_BUFFER_SIZE,
      },
      async (batch) => {
        await this.articleLogService.insertMany(batch);
      },
      logger,
    );
  }

  /**
   * 定时 flush 攒批缓冲：按 flushIntervalMs 周期触发，保证低并发下数据也能及时落库
   * buffer 为空时 flush() 会快速返回，无副作用
   */
  @Interval(Defaults.LOG_BATCH_FLUSH_INTERVAL_MS)
  async flushPendingLogs(): Promise<void> {
    // 定时 flush 没有请求入口，手动开启 CLS 上下文与根 span，让批次日志关联到本次执行
    await this.clsService.run(async () => {
      await trace
        .getTracer(Defaults.OTEL_TRACER_NAME)
        .startActiveSpan("job:article-log-flush", async (span) => {
          try {
            await this.batchBuffer.flush();
          } catch (error: unknown) {
            span.recordException(error as Error);
            throw error;
          } finally {
            span.end();
          }
        });
    });
  }

  /**
   * 模块销毁时先停止攒批缓冲并落库剩余日志，避免 MQ 通道关闭后丢失已消费消息
   */
  async onModuleDestroy(): Promise<void> {
    await this.batchBuffer.shutdown();
  }

  /**
   * 应用关闭时再次确认攒批缓冲已关闭，重复调用幂等
   */
  async onApplicationShutdown(): Promise<void> {
    await this.batchBuffer.shutdown();
  }

  /**
   * 订阅 article-log-queue 消息，校验通过后等待批次落库成功才确认 ack，落库失败返回 Nack 重投
   */
  @RabbitSubscribe({
    queue: Defaults.RABBITMQ_ARTICLE_LOG_QUEUE,
  })
  async handleArticleLog(msg: unknown): Promise<Nack | undefined> {
    // MQ 消费没有请求上下文，手动开启 CLS 上下文与根 span，让消费日志关联到本次处理
    const persisted: boolean = await this.clsService.run(async () => {
      return trace
        .getTracer(Defaults.OTEL_TRACER_NAME)
        .startActiveSpan("mq:article-log-consume", async (span) => {
          try {
            return await this.processArticleLog(msg);
          } finally {
            span.end();
          }
        });
    });
    return persisted ? undefined : new Nack(true);
  }

  /**
   * 处理单条文章日志消息：格式非法消息确认后忽略避免毒丸死循环，合法消息等待落库成功返回 true
   */
  private async processArticleLog(msg: unknown): Promise<boolean> {
    let dto: CreateArticleLogDto | null;
    try {
      // 处理两种消息格式：1.对象, 2.JSON 字符串
      let logData: RawArticleLogMessage;

      if (typeof msg === "string") {
        logData = JSON.parse(msg) as RawArticleLogMessage;
      } else {
        logData = msg as RawArticleLogMessage;
      }

      dto = this.buildDto({
        action: logData.action!,
        content: logData.content!,
        msg: logData.msg,
        userId: logData.userId ?? logData.user_id ?? -1,
        articleId: logData.articleId ?? logData.article_id ?? -1,
      });
    } catch (error) {
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.ARTICLE_LOG_PROCESS_FAILED(errorMessage));
      return true;
    }

    if (!dto) {
      return true;
    }
    try {
      await this.batchBuffer.enqueueConfirmed(dto);
      return true;
    } catch (error: unknown) {
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.ARTICLE_LOG_PROCESS_FAILED(errorMessage));
      return false;
    }
  }

  /**
   * 校验消息并构建 DTO，无效消息返回 null
   */
  private buildDto(msg: ArticleLogMessage): CreateArticleLogDto | null {
    // 验证必填字段
    if (!msg.action) {
      this.logger.error(
        Messages.ARTICLE_LOG_MISSING_ACTION(JSON.stringify(msg)),
      );
      return null;
    }

    if (!msg.content) {
      this.logger.error(
        Messages.ARTICLE_LOG_MISSING_CONTENT(JSON.stringify(msg)),
      );
      return null;
    }

    // 验证 action 是否是有效的枚举值
    const validActions: ArticleAction[] = Object.values(ArticleAction);
    if (!validActions.includes(msg.action)) {
      this.logger.error(Messages.ARTICLE_LOG_INVALID_ACTION_DETAIL(msg.action));
      return null;
    }

    // 解析 content 为对象（如果是 JSON 字符串）
    let contentObj: Record<string, unknown>;
    if (typeof msg.content === "string") {
      try {
        contentObj = JSON.parse(msg.content) as Record<string, unknown>;
      } catch {
        contentObj = { value: msg.content };
      }
    } else {
      contentObj = msg.content;
    }

    return {
      articleId: msg.articleId ? msg.articleId : -1,
      userId: msg.userId ? msg.userId : -1,
      action: msg.action,
      msg: msg.msg ? msg.msg : undefined,
      content: contentObj,
    };
  }
}
