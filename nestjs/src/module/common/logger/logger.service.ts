import {
  Injectable,
  Logger as NestLogger,
  OnApplicationShutdown,
  OnModuleDestroy,
  OnModuleInit,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { context, isSpanContextValid, trace } from "@opentelemetry/api";
import * as fs from "fs";
import * as path from "path";
import { Defaults, Messages, TelemetryConstants } from "src/common/constants";

/**
 * 日志服务
 *
 * 统一负责控制台输出与文件落盘，通过依赖注入获取配置，
 * 替代原先模块级单例的工具类实现
 */
@Injectable()
export class LoggerService
  implements OnModuleInit, OnModuleDestroy, OnApplicationShutdown
{
  private readonly nestLogger = new NestLogger(LoggerService.name);
  private logPath!: string;
  /**
   * 是否在日志行写入时间戳，容器部署关闭后由 Loki 采集时间承担，避免行内出现两个日期
   */
  private includeTimestamp: boolean = true;
  /** 串行写队列，保证同一进程内异步落盘顺序与日志调用顺序一致 */
  private writeQueue: Promise<void> = Promise.resolve();
  /** 当前排队与正在写入的文件日志任务数，配合上限防止内存无限增长 */
  private pendingWrites: number = 0;
  /** 日志目录是否已初始化，避免每条日志重复检查与创建目录 */
  private directoryReady: boolean = false;

  constructor(private readonly configService: ConfigService) {}

  /**
   * 模块初始化时加载日志配置
   */
  onModuleInit(): void {
    this.ensureConfigLoaded();
  }

  /**
   * 模块销毁时排空当前在途日志写入，避免进程退出丢失尾部日志
   */
  async onModuleDestroy(): Promise<void> {
    await this.drainWriteQueue();
  }

  /**
   * 应用关闭阶段再次排空日志队列，覆盖其它消费者在 onApplicationShutdown 收尾时产生的日志
   */
  async onApplicationShutdown(): Promise<void> {
    await this.drainWriteQueue();
  }

  /**
   * 等待文件写队列排空，直到捕获的队列引用在等待后未变化或达到最大轮数
   */
  private async drainWriteQueue(): Promise<void> {
    for (
      let round: number = 0;
      round < Defaults.LOG_DRAIN_MAX_ROUNDS;
      round += 1
    ) {
      const current: Promise<void> = this.writeQueue;
      await current;
      if (this.writeQueue === current) {
        return;
      }
    }
  }

  /**
   * 确保日志配置已加载
   * 使用惰性加载：构造函数阶段（如 BatchBuffer 初始化）可能早于 onModuleInit，
   * 此时首次写日志会触发加载，避免 logPath 为 undefined
   */
  private ensureConfigLoaded(): void {
    if (this.logPath) {
      return;
    }
    this.loadConfig();
  }

  /**
   * 加载日志目录配置
   * 支持 LOG_PATH 环境变量覆盖，其次读取 YAML 配置的 logs.path
   */
  private loadConfig(): void {
    try {
      const logPathFromEnv: string | undefined =
        this.configService.get<string>("LOG_PATH");
      const logPathFromYaml: string | undefined =
        this.configService.get<string>("logs.path");

      this.logPath = logPathFromEnv || logPathFromYaml || "logs";

      // 时间戳开关：YAML 里的值经环境变量替换后是字符串，按常见假值统一归一
      const includeTimestampFromYaml: string | boolean | undefined =
        this.configService.get<string | boolean>("logs.include_timestamp");
      this.includeTimestamp =
        String(includeTimestampFromYaml ?? "true")
          .trim()
          .toLowerCase() !== "false";

      this.nestLogger.log(Messages.LOG_CONFIG_LOADED(this.logPath));
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      throw new Error(Messages.LOG_CONFIG_LOAD_FAILED(errorMessage));
    }
  }

  /**
   * 异步顺序写入日志到文件，不阻塞事件循环且并发调用按入队顺序落盘
   * @param message 日志消息
   * @param level 日志级别
   */
  private writeFileLog(message: string, level: string): void {
    // 惰性加载配置，保证构造阶段调用（如 BatchBuffer 初始化）也能正常写日志
    this.ensureConfigLoaded();

    // 日志文件名 (按日期)
    const now: Date = new Date();
    const year: number = now.getFullYear();
    const month: string = String(now.getMonth() + 1).padStart(2, "0");
    const day: string = String(now.getDate()).padStart(2, "0");
    const today: string = `${year}-${month}-${day}`;
    const logFile: string = path.join(this.logPath, `app_${today}.log`);

    // 格式化日志消息（使用本地时间）
    const hours: string = String(now.getHours()).padStart(2, "0");
    const minutes: string = String(now.getMinutes()).padStart(2, "0");
    const seconds: string = String(now.getSeconds()).padStart(2, "0");
    const timestamp: string = `${year}-${month}-${day} ${hours}:${minutes}:${seconds}`;
    const spanContext = trace.getSpan(context.active())?.spanContext();
    const traceId: string =
      spanContext && isSpanContextValid(spanContext)
        ? spanContext.traceId
        : TelemetryConstants.EMPTY_TRACE_ID;
    if (this.pendingWrites >= Defaults.LOG_PENDING_LIMIT) {
      this.nestLogger.warn(
        Messages.LOG_QUEUE_OVERFLOW_SKIPPED(Defaults.LOG_PENDING_LIMIT),
      );
      return;
    }

    const logEntry: string = this.includeTimestamp
      ? `${timestamp} - ${level} - ${TelemetryConstants.TRACE_ID_FIELD}=${traceId} - ${message}\n`
      : `${level} - ${TelemetryConstants.TRACE_ID_FIELD}=${traceId} - ${message}\n`;

    this.pendingWrites += 1;
    this.writeQueue = this.writeQueue
      .then(async (): Promise<void> => {
        await this.ensureLogDirectory();
        await fs.promises.appendFile(logFile, logEntry, "utf8");
      })
      .catch((error: unknown): void => {
        // 文件写入失败不应中断应用运行，仅通过控制台输出错误
        const errorMessage: string =
          error instanceof Error ? error.message : String(error);
        this.nestLogger.error(Messages.LOG_WRITE_FAILED(errorMessage));
      })
      .finally((): void => {
        this.pendingWrites -= 1;
      });
  }

  /**
   * 仅初始化一次日志目录，后续写入直接复用已就绪状态
   */
  private async ensureLogDirectory(): Promise<void> {
    if (this.directoryReady) {
      return;
    }
    await fs.promises.mkdir(this.logPath, { recursive: true });
    this.directoryReady = true;
  }

  /**
   * 记录信息级别日志
   * @param message 日志消息
   */
  info(message: string): void {
    this.nestLogger.log(message);
    this.writeFileLog(message, "INFO");
  }

  /**
   * 记录错误级别日志
   * @param message 日志消息
   */
  error(message: string): void {
    this.nestLogger.error(message);
    this.writeFileLog(message, "ERROR");
  }

  /**
   * 记录警告级别日志
   * @param message 日志消息
   */
  warning(message: string): void {
    this.nestLogger.warn(message);
    this.writeFileLog(message, "WARNING");
  }

  /**
   * 记录调试级别日志
   * @param message 日志消息
   */
  debug(message: string): void {
    this.nestLogger.debug(message);
    this.writeFileLog(message, "DEBUG");
  }
}
