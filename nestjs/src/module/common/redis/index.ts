// module/common/redis 目录的公开出口，跨目录引用统一从此处导入
export { RedisModule } from "./redis.module";
export type {
  DistributedLockOptions,
  DistributedLockRunResult,
  RedisMessageHandler,
  RedisSubscription,
} from "./redis.interface";
export { RedisService } from "./redis.service";
