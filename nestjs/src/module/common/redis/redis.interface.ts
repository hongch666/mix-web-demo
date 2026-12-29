/** Redis Pub/Sub 消息处理器，接收频道与消息正文 */
export type RedisMessageHandler = (channel: string, message: string) => void;

/** Redis 订阅句柄，屏蔽底层 duplicate 客户端，便于调用方在模块销毁时释放 */
export interface RedisSubscription {
  /** 关闭订阅连接 */
  close(): Promise<void>;
}

/** 分布式锁执行选项 */
export interface DistributedLockOptions {
  /** 锁被占用时是否等待前一个持有者释放 */
  wait: boolean;
  /** 等待重试间隔（毫秒），wait 为 true 时生效 */
  retryIntervalMs?: number;
  /** 等待获取锁的最大时长（毫秒），超时返回未获取，缺省使用 Defaults.LOCK_DEFAULT_MAX_WAIT_MS 有界等待 */
  maxWaitMs?: number;
  /** 执行任务期间是否按锁 TTL 的三分之一周期自动续期 */
  heartbeat?: boolean;
  /** 心跳续期间隔（毫秒），缺省按锁 TTL 的三分之一计算 */
  heartbeatIntervalMs?: number;
  /** 成功获取锁后的回调 */
  onLocked?: () => void;
  /** 未获取到锁时的回调 */
  onSkipped?: () => void;
  /** 释放锁后的回调 */
  onReleased?: (released: boolean) => void;
}

/** 分布式锁执行结果 */
export interface DistributedLockRunResult {
  /** 是否成功获取锁并执行了任务 */
  acquired: boolean;
  /** 锁释放结果，未获取锁时为 null */
  released: boolean | null;
}
