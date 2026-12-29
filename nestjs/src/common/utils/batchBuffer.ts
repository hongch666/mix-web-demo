import { Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";

/**
 * 攒批配置选项
 */
export interface BatchBufferOptions {
  /** 批量大小：达到此数量立即 flush */
  batchSize: number;
  /** flush 间隔（毫秒）：由外部定时任务按此间隔触发 flush */
  flushIntervalMs: number;
  /** 缓冲区最大容量：超过后强制 flush 防止 OOM */
  maxBufferSize: number;
  /** flush 失败后的最大重试次数：超过后丢弃该批并记录错误 */
  maxRetries: number;
}

const DEFAULT_OPTIONS: BatchBufferOptions = {
  batchSize: 100,
  flushIntervalMs: 2000,
  maxBufferSize: 5000,
  maxRetries: 3,
};

/** 缓冲区内单条数据及其落库确认回调，普通入队的回调为 null */
interface BatchEntry<T> {
  /** 业务数据 */
  value: T;
  /** 落库成功或最终丢弃时的结算回调，传入 Error 表示失败 */
  settle: ((error?: Error) => void) | null;
}

/**
 * 通用攒批缓冲区
 *
 * 触发 flush 条件（满足其一）：
 * 1. 缓冲区数量 >= batchSize（enqueue 时立即触发）
 * 2. 距上次 flush 时间 >= flushIntervalMs（由外部定时任务统一触发）
 * 3. 缓冲区数量 >= maxBufferSize（强制 flush 防止 OOM）
 *
 * flush 失败时该批数据放回缓冲区头部等待下次 flush 重试，
 * 连续失败达到 maxRetries 后丢弃并记录错误日志
 */
export class BatchBuffer<T> {
  private buffer: BatchEntry<T>[] = [];
  private isFlushing = false;
  private isShutdown = false;
  private retryCount = 0;
  private shutdownPromise: Promise<void> | null = null;
  private flushCompleteResolver: (() => void) | null = null;
  private flushCompletePromise: Promise<void> | null = null;
  private readonly options: BatchBufferOptions;
  private readonly onFlush: (batch: T[]) => Promise<void>;
  private readonly name: string;
  private readonly logger: LoggerService;

  constructor(
    name: string,
    options: Partial<BatchBufferOptions>,
    onFlush: (batch: T[]) => Promise<void>,
    logger: LoggerService,
  ) {
    this.name = name;
    this.options = { ...DEFAULT_OPTIONS, ...options };
    this.onFlush = onFlush;
    this.logger = logger;
    this.logger.info(
      Messages.BATCH_INITIALIZED(
        this.name,
        this.options.batchSize,
        this.options.flushIntervalMs,
      ),
    );
  }

  /**
   * 入队一条数据
   */
  enqueue(item: T): void {
    if (this.isShutdown) {
      this.logger.warning(Messages.BATCH_DISCARDED_AFTER_SHUTDOWN(this.name));
      return;
    }
    this.pushEntry({ value: item, settle: null });
  }

  /**
   * 入队一条数据并等待其所在批次实际落库成功后才 resolve；最终失败或关闭丢弃时 reject，供 MQ 消费方控制 ack
   */
  enqueueConfirmed(item: T): Promise<void> {
    return new Promise<void>((resolve, reject): void => {
      if (this.isShutdown) {
        const message: string = Messages.BATCH_DISCARDED_AFTER_SHUTDOWN(
          this.name,
        );
        this.logger.warning(message);
        reject(new Error(message));
        return;
      }
      this.pushEntry({
        value: item,
        settle: (error?: Error): void => {
          if (error !== undefined) {
            reject(error);
          } else {
            resolve();
          }
        },
      });
    });
  }

  /**
   * 立即 flush 缓冲区（由外部定时任务按 flushIntervalMs 周期调用）
   */
  async flush(): Promise<void> {
    if (this.isShutdown || this.isFlushing || this.buffer.length === 0) {
      return;
    }
    await this.doFlush();
  }

  /**
   * 优雅关闭：flush 剩余数据，重复调用复用同一个关闭 Promise
   */
  shutdown(): Promise<void> {
    if (!this.shutdownPromise) {
      this.shutdownPromise = this.performShutdown();
    }
    return this.shutdownPromise;
  }

  /**
   * 获取当前缓冲区大小（用于监控）
   */
  get size(): number {
    return this.buffer.length;
  }

  // ========== 私有方法 ==========

  /**
   * 将条目放入缓冲区并在达到批量或容量阈值时调度异步 flush
   */
  private pushEntry(entry: BatchEntry<T>): void {
    this.buffer.push(entry);

    // 数量达到阈值，立即 flush
    if (this.buffer.length >= this.options.batchSize) {
      this.scheduleFlush();
      return;
    }

    // 超过最大容量，强制 flush 防止 OOM
    if (this.buffer.length >= this.options.maxBufferSize) {
      this.logger.warning(
        Messages.BATCH_FORCE_FLUSH_MAX_CAPACITY(
          this.name,
          this.options.maxBufferSize,
        ),
      );
      this.scheduleFlush();
    }
  }

  /**
   * 执行优雅关闭核心流程：停止新入队，等待在途 flush 并刷写剩余数据
   */
  private async performShutdown(): Promise<void> {
    this.isShutdown = true;
    // 等待当前正在进行的 flush 完成（使用 Promise 通知，避免轮询）
    if (this.isFlushing) {
      await this.flushCompletePromise;
    }
    // flush 剩余数据（直接调用 doFlush，绕过 flush() 的 isShutdown 检查）
    if (this.buffer.length > 0) {
      this.logger.info(
        Messages.BATCH_SHUTDOWN_FLUSH_REMAINING(this.name, this.buffer.length),
      );
      await this.doFlush();
    }
    this.logger.info(Messages.BATCH_SHUTDOWN_COMPLETED(this.name));
  }

  /**
   * 执行 flush 核心逻辑（不含前置守卫检查）
   * 由 flush() 和 shutdown() 调用
   */
  private async doFlush(): Promise<void> {
    this.isFlushing = true;
    // 创建 Promise 用于通知 flush 完成
    this.flushCompletePromise = new Promise((resolve) => {
      this.flushCompleteResolver = resolve;
    });

    const entries: BatchEntry<T>[] = this.buffer.splice(0, this.buffer.length);
    const batch: T[] = entries.map((entry: BatchEntry<T>): T => entry.value);
    const batchSize = batch.length;
    try {
      await this.onFlush(batch);
      this.retryCount = 0;
      this.logger.info(Messages.BATCH_FLUSH_SUCCESS(this.name, batchSize));
      for (const entry of entries) {
        entry.settle?.();
      }
    } catch (error) {
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      const dropped: boolean = this.handleFlushFailure(
        entries,
        batchSize,
        errorMessage,
      );
      if (dropped) {
        for (const entry of entries) {
          entry.settle?.(new Error(errorMessage));
        }
      }
    } finally {
      this.isFlushing = false;
      // 通知等待者 flush 已完成
      if (this.flushCompleteResolver) {
        this.flushCompleteResolver();
        this.flushCompleteResolver = null;
      }
    }
  }

  /**
   * flush 失败处理：未关闭且未达重试上限时放回缓冲区头部等待重试并返回 false，
   * 达到重试上限或关闭期间丢弃并返回 true，由调用方结算等待者
   */
  private handleFlushFailure(
    entries: BatchEntry<T>[],
    batchSize: number,
    errorMessage: string,
  ): boolean {
    if (this.isShutdown) {
      this.logger.error(
        Messages.BATCH_FLUSH_DROPPED_ON_SHUTDOWN(
          this.name,
          batchSize,
          errorMessage,
        ),
      );
      return true;
    }

    this.retryCount += 1;
    if (this.retryCount >= this.options.maxRetries) {
      this.logger.error(
        Messages.BATCH_FLUSH_DROPPED_AFTER_RETRIES(
          this.name,
          batchSize,
          this.retryCount,
          errorMessage,
        ),
      );
      this.retryCount = 0;
      return true;
    }

    // 放回缓冲区头部，保证与后续新数据相比的原始顺序
    this.buffer.unshift(...entries);
    this.logger.warning(
      Messages.BATCH_FLUSH_RETRY_SCHEDULED(
        this.name,
        batchSize,
        this.retryCount,
        this.options.maxRetries,
        errorMessage,
      ),
    );
    return false;
  }

  /**
   * 通过 setImmediate 将 flush 推迟到下一轮事件循环，避免在 enqueue 调用栈内同步刷盘
   */
  private scheduleFlush(): void {
    // 使用 setImmediate 避免在 enqueue 调用栈中同步 flush
    setImmediate(() => {
      void this.flush();
    });
  }
}
