import { Inject, Injectable, Optional } from "@nestjs/common";
import Redis from "ioredis";
import { Defaults, Messages, RedisKeys } from "src/common/constants";
import { v4 as uuidv4 } from "uuid";
import { LoggerService } from "src/module/common/logger";
import type {
  DistributedLockOptions,
  DistributedLockRunResult,
  RedisMessageHandler,
  RedisSubscription,
} from "./redis.interface";

/**
 * Redis 服务封装，提供客户端可用性判断、缓存读写、失效广播订阅与基于 set NX 及 Lua 脚本的分布式锁能力
 * 上层缓存组件只依赖本服务的业务级方法，不再直接调用 ioredis 命令
 */
@Injectable()
export class RedisService {
  private readonly redis: Redis | null;

  constructor(
    @Inject(RedisKeys.REDIS_CLIENT) redis: Redis | null,
    @Optional() private readonly logger?: LoggerService,
  ) {
    this.redis = redis;
  }

  /**
   * 判断 Redis 客户端是否可用（未配置时为 false）
   */
  isAvailable(): boolean {
    return this.redis !== null;
  }

  /**
   * 获取 Redis 客户端实例（可能为 null，表示未配置 Redis）
   * 仅供需要原生命令的业务使用（如 OAuth 一次性状态），缓存读写请使用本服务封装方法
   */
  getClient(): Redis | null {
    return this.redis;
  }

  /**
   * 读取字符串值，未配置 Redis 或 key 不存在时返回 null
   */
  async getValue(key: string): Promise<string | null> {
    if (!this.redis) {
      return null;
    }
    return await this.redis.get(key);
  }

  /**
   * 写入字符串值并设置过期时间（秒），未配置 Redis 时静默跳过
   */
  async setValue(
    key: string,
    value: string,
    ttlSeconds: number,
  ): Promise<void> {
    if (!this.redis) {
      return;
    }
    await this.redis.set(key, value, "EX", ttlSeconds);
  }

  /**
   * 批量删除 key，未配置 Redis 或 key 列表为空时静默跳过
   */
  async deleteKeys(keys: string[]): Promise<void> {
    if (!this.redis || keys.length === 0) {
      return;
    }
    await this.redis.del(...keys);
  }

  /**
   * 向指定频道发布消息，未配置 Redis 时静默跳过
   */
  async publish(channel: string, message: string): Promise<void> {
    if (!this.redis) {
      return;
    }
    await this.redis.publish(channel, message);
  }

  /**
   * 订阅频道：使用独立的 duplicate 客户端，避免主客户端进入订阅模式后无法读写
   * 订阅命令的异步失败通过 onError 回调交给调用方记录日志，未配置 Redis 时返回 null
   */
  subscribe(
    channel: string,
    handler: RedisMessageHandler,
    onError: (error: unknown) => void,
  ): RedisSubscription | null {
    if (!this.redis || typeof this.redis.duplicate !== "function") {
      return null;
    }

    const subscriber: Redis = this.redis.duplicate();
    subscriber.on("message", handler);
    void subscriber.subscribe(channel).catch(onError);

    return {
      close: async (): Promise<void> => {
        await subscriber.quit();
      },
    };
  }

  /**
   * 尝试获取分布式锁
   * @param lockKey 锁的 Redis key
   * @param expireSeconds 锁的过期时间（秒），应大于任务执行时间，防止死锁
   * @returns 锁的唯一标识（UUID），获取失败或 Redis 未配置时返回 null
   */
  async tryLock(
    lockKey: string,
    expireSeconds: number,
  ): Promise<string | null> {
    if (!this.redis) {
      // Redis 未配置时无法保证分布式互斥，直接判定加锁失败
      return null;
    }

    const lockValue = uuidv4();
    const result = await this.redis.set(
      lockKey,
      lockValue,
      "EX",
      expireSeconds,
      "NX",
    );
    return result === "OK" ? lockValue : null;
  }

  /**
   * 释放分布式锁（原子操作，只有锁持有者才能解锁）
   * @param lockKey 锁的 Redis key
   * @param lockValue 锁的唯一标识
   * @returns 是否成功释放
   */
  async unlock(lockKey: string, lockValue: string): Promise<boolean> {
    if (!this.redis) {
      return true;
    }

    const result = await this.redis.eval(
      RedisKeys.UNLOCK_SCRIPT,
      1,
      lockKey,
      lockValue,
    );
    return result === 1;
  }

  /**
   * 阻塞等待获取分布式锁，锁被占用时按固定间隔重试，超过最大等待时间时返回 null
   * @param lockKey 锁的 Redis key
   * @param expireSeconds 锁的过期时间（秒）
   * @param retryIntervalMs 锁被占用时的重试间隔（毫秒）
   * @param maxWaitMs 最大等待毫秒数，缺省按 Defaults.LOCK_DEFAULT_MAX_WAIT_MS 有界等待
   * @returns 锁的唯一标识，未配置 Redis 或等待超时返回 null
   */
  async acquireLock(
    lockKey: string,
    expireSeconds: number,
    retryIntervalMs: number = Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
    maxWaitMs: number = Defaults.LOCK_DEFAULT_MAX_WAIT_MS,
  ): Promise<string | null> {
    if (!this.redis) {
      return null;
    }
    const startedAt: number = Date.now();
    while (true) {
      const lockValue = await this.tryLock(lockKey, expireSeconds);
      if (lockValue !== null) {
        return lockValue;
      }
      if (Date.now() - startedAt >= maxWaitMs) {
        return null;
      }
      await new Promise<void>((resolve): void => {
        setTimeout(resolve, retryIntervalMs);
      });
    }
  }

  /**
   * 原子续期分布式锁，仅锁持有者可延长过期时间
   * @param lockKey 锁的 Redis key
   * @param lockValue 锁的唯一标识
   * @param expireSeconds 续期后的过期时间（秒）
   * @returns 是否续期成功
   */
  async extendLock(
    lockKey: string,
    lockValue: string,
    expireSeconds: number,
  ): Promise<boolean> {
    if (!this.redis) {
      return false;
    }
    const result = await this.redis.eval(
      RedisKeys.EXTEND_LOCK_SCRIPT,
      1,
      lockKey,
      lockValue,
      expireSeconds,
    );
    return result === 1;
  }

  /**
   * 在持有分布式锁期间启动心跳续期，防止慢续期重叠，锁丢失时任务结束后抛错且结束后清理定时器
   * @param lockKey 锁的 Redis key
   * @param lockValue 锁的唯一标识
   * @param expireSeconds 锁的过期时间（秒）
   * @param task 持锁执行的任务
   * @param heartbeatIntervalMs 心跳间隔（毫秒），缺省为锁 TTL 的三分之一
   * @returns 任务返回值，心跳期间丢失锁时任务完成后抛出锁丢失错误
   */
  async withLockHeartbeat<T>(
    lockKey: string,
    lockValue: string,
    expireSeconds: number,
    task: () => Promise<T>,
    heartbeatIntervalMs: number = Math.max(
      1000,
      Math.floor((expireSeconds * 1000) / 3),
    ),
  ): Promise<T> {
    let lockLost = false;
    let renewing = false;
    let stopped = false;
    const renewalState: { promise: Promise<void> | null } = { promise: null };
    const markLost = (detail: string): void => {
      lockLost = true;
      this.logger?.warning(
        Messages.REDIS_LOCK_HEARTBEAT_FAILED(lockKey, detail),
      );
    };
    const timer = setInterval((): void => {
      if (stopped || renewing || lockLost) {
        return;
      }
      renewing = true;
      renewalState.promise = this.extendLock(lockKey, lockValue, expireSeconds)
        .then((extended: boolean): void => {
          if (!extended) {
            markLost(Messages.REDIS_LOCK_RENEW_REJECTED);
          }
        })
        .catch((error: unknown): void => {
          const detail: string =
            error instanceof Error ? error.message : String(error);
          markLost(detail);
        })
        .finally((): void => {
          renewing = false;
        });
    }, heartbeatIntervalMs);
    timer.unref?.();
    try {
      const result: T = await task();
      if (renewalState.promise) {
        await renewalState.promise;
      }
      if (lockLost) {
        throw new Error(Messages.REDIS_LOCK_LOST(lockKey));
      }
      return result;
    } finally {
      stopped = true;
      clearInterval(timer);
    }
  }

  /**
   * 在分布式锁保护下执行任务：wait 为 true 时等待前一个持有者释放，为 false 时获取失败直接跳过
   * @param lockKey 锁的 Redis key
   * @param expireSeconds 锁的过期时间（秒）
   * @param task 拿到锁后执行的任务
   * @param options 是否等待、重试间隔、超时上限、心跳续期与阶段回调
   * @returns 是否获取锁并执行任务以及锁释放结果
   */
  async runWithLock(
    lockKey: string,
    expireSeconds: number,
    task: () => Promise<void>,
    options: DistributedLockOptions,
  ): Promise<DistributedLockRunResult> {
    const lockValue: string | null = options.wait
      ? await this.acquireLock(
          lockKey,
          expireSeconds,
          options.retryIntervalMs ?? Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
          options.maxWaitMs,
        )
      : await this.tryLock(lockKey, expireSeconds);
    if (lockValue === null) {
      options.onSkipped?.();
      return { acquired: false, released: null };
    }

    options.onLocked?.();
    let released: boolean | null = null;
    try {
      if (options.heartbeat) {
        await this.withLockHeartbeat(
          lockKey,
          lockValue,
          expireSeconds,
          task,
          options.heartbeatIntervalMs,
        );
      } else {
        await task();
      }
    } finally {
      try {
        released = await this.unlock(lockKey, lockValue);
      } catch (error: unknown) {
        const detail: string =
          error instanceof Error ? error.message : String(error);
        this.logger?.error(
          `${Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey)}，${detail}`,
        );
        released = null;
      }
      options.onReleased?.(released ?? false);
    }
    return { acquired: true, released };
  }
}
