import { Injectable } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { Cron } from "@nestjs/schedule";
import { trace } from "@opentelemetry/api";
import { Defaults, Messages, RedisKeys } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { taskDuration, taskRuns } from "src/module/common/telemetry";
import { ApiLogService } from "src/module/business/apiLog";
import { RedisService } from "src/module/common/redis";
import { OssObjectService } from "src/module/system/ossObject";

/**
 * 定时任务服务，通过 Cron 定时并配合 Redis 分布式锁清理过期的 API 日志与文章日志
 */
@Injectable()
export class TaskService {
  constructor(
    private readonly apiLogService: ApiLogService,
    private readonly redisService: RedisService,
    private readonly logger: LoggerService,
    private readonly ossObjectService: OssObjectService,
    private readonly configService: ConfigService,
  ) {}

  /**
   * 每天凌晨2点执行的调度入口，负责分布式锁获取与释放、运行次数与耗时指标等后台处理，并调用日志清理逻辑
   * Cron 表达式: 秒 分 时 日 月 星期
   * '0 0 2 * * *' = 每天凌晨2点，频率提高后单次清理量小，且错过单次窗口仅影响一天
   * Service 层分批删除，锁过期时间只需覆盖单日清理时长
   * 使用 Redis 分布式锁，保证多实例部署时只有一个实例执行
   */
  @Cron("0 0 2 * * *")
  async cleanupOldApiLogs(): Promise<void> {
    // 定时任务没有请求入口，手动开启一段根 span，让本次执行的日志关联到同一个 trace_id
    await trace
      .getTracer(Defaults.OTEL_TRACER_NAME)
      .startActiveSpan("job:api-log-cleanup", async (span) => {
        try {
          await this.runCleanupWithLock();
        } catch (error: unknown) {
          span.recordException(error as Error);
          throw error;
        } finally {
          span.end();
        }
      });
  }

  /**
   * 每 10 分钟执行的 OSS 对象清理调度入口：清理无引用对象与 OSS 孤儿
   * Cron 表达式: 秒 分 时 日 月 星期，分钟字段按 10 分钟步长，即每小时的第 0、10、20…50 分执行
   * 对象仍受 1 小时宽限期保护（Defaults.OSS_CLEANUP_GRACE_MS），新建对象不会被立即清理
   * 默认 dry-run 只扫描不删除，需通过 task.oss_cleanup_dry_run=false 显式开启删除
   */
  @Cron("0 */10 * * * *")
  async cleanupOssObjects(): Promise<void> {
    await trace
      .getTracer(Defaults.OTEL_TRACER_NAME)
      .startActiveSpan("job:oss-cleanup", async (span) => {
        try {
          await this.runOssCleanupWithLock();
        } catch (error: unknown) {
          span.recordException(error as Error);
          throw error;
        } finally {
          span.end();
        }
      });
  }

  /**
   * OSS 清理的完整流程：读取 dry-run 开关、分布式锁、指标与异常处理
   */
  private async runOssCleanupWithLock(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_OSS_CLEANUP;
    await this.redisService.runWithLock(
      lockKey,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      () => this.executeOssCleanup(),
      {
        wait: false,
        onLocked: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
          ),
        onSkipped: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
          ),
        onReleased: (released: boolean) =>
          this.logger.info(
            released
              ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
              : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
          ),
      },
    );
  }

  /**
   * 执行一次 OSS 清理并记录成功失败指标，供定时与手动触发共用
   */
  private async executeOssCleanup(): Promise<void> {
    const startedAt: bigint = process.hrtime.bigint();
    let result: string = "success";

    try {
      const dryRun: boolean = this.isOssCleanupDryRun();
      this.logger.info(Messages.OSS_CLEANUP_START(dryRun));
      await this.ossObjectService.cleanup(dryRun);
    } catch (error: unknown) {
      result = "failure";
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.OSS_CLEANUP_FAILED(errorMessage));
    } finally {
      taskRuns.labels("oss-cleanup", result).inc();
      taskDuration
        .labels("oss-cleanup")
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);
    }
  }

  /**
   * 读取 OSS 清理 dry-run 开关，缺省为 true，仅显式配置为 false 才执行真实删除
   */
  private isOssCleanupDryRun(): boolean {
    const value: unknown = this.configService.get<unknown>(
      "task.oss_cleanup_dry_run",
    );
    if (value === false || value === "false" || value === 0 || value === "0") {
      return false;
    }
    return true;
  }

  /**
   * 清理任务的完整流程：分布式锁获取与释放、运行次数与耗时指标、锁相关日志
   */
  private async runCleanupWithLock(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_API_LOG_CLEANUP;
    await this.redisService.runWithLock(
      lockKey,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      () => this.executeApiLogCleanupWithMetrics(),
      {
        wait: false,
        onLocked: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
          ),
        onSkipped: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
          ),
        onReleased: (released: boolean) =>
          this.logger.info(
            released
              ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
              : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
          ),
      },
    );
  }

  /**
   * 执行一次 API 日志清理并记录成功失败指标，供定时与手动触发共用
   */
  private async executeApiLogCleanupWithMetrics(): Promise<void> {
    const startedAt: bigint = process.hrtime.bigint();
    let result: string = "success";

    try {
      await this.executeApiLogCleanup();
    } catch (error: unknown) {
      result = "failure";
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.API_LOG_CLEANUP_FAILED(errorMessage));
    } finally {
      taskRuns.labels("api-log-cleanup", result).inc();
      taskDuration
        .labels("api-log-cleanup")
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);
    }
  }

  /**
   * 手动触发一次 API 日志清理任务，供控制器调用
   * 手动场景通过 Redis 分布式锁等待前一个任务完成，后台异步执行不等待
   */
  async triggerApiLogCleanup(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_API_LOG_CLEANUP;
    void this.redisService
      .runWithLock(
        lockKey,
        Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
        () => this.executeApiLogCleanupWithMetrics(),
        {
          wait: true,
          retryIntervalMs: Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
          onLocked: () =>
            this.logger.info(
              Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
            ),
          onSkipped: () =>
            this.logger.info(
              Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
            ),
          onReleased: (released: boolean) =>
            this.logger.info(
              released
                ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
                : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
            ),
        },
      )
      .catch((error: unknown) => {
        const errorMessage: string =
          error instanceof Error ? error.message : String(error);
        this.logger.error(Messages.API_LOG_CLEANUP_FAILED(errorMessage));
      });
  }

  /**
   * 手动触发一次 OSS 对象清理任务，供控制器调用
   * 手动场景通过 Redis 分布式锁等待前一个任务完成，后台异步执行不等待
   */
  async triggerOssCleanup(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_OSS_CLEANUP;
    void this.redisService
      .runWithLock(
        lockKey,
        Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
        () => this.executeOssCleanup(),
        {
          wait: true,
          retryIntervalMs: Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
          onLocked: () =>
            this.logger.info(
              Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
            ),
          onSkipped: () =>
            this.logger.info(
              Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
            ),
          onReleased: (released: boolean) =>
            this.logger.info(
              released
                ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
                : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
            ),
        },
      )
      .catch((error: unknown) => {
        const errorMessage: string =
          error instanceof Error ? error.message : String(error);
        this.logger.error(Messages.OSS_CLEANUP_FAILED(errorMessage));
      });
  }

  /**
   * API 日志清理的业务逻辑，按保留期限计算过期时间点并分批删除过期日志，由定时调度入口调用
   */
  async executeApiLogCleanup(): Promise<void> {
    this.logger.info(Messages.TASK_CLEAN);

    // 计算保留期限对应的过期时间点
    const expireBefore: Date = new Date();
    expireBefore.setMonth(
      expireBefore.getMonth() - Defaults.LOG_RETENTION_MONTHS,
    );

    // 通过 ApiLogService 清理日志（不再直接操作 Model，消除跨层引用）
    const deletedCount: number =
      await this.apiLogService.cleanupOldLogs(expireBefore);

    this.logger.info(Messages.API_LOG_CLEANUP_COMPLETED(deletedCount));
  }
}
