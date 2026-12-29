/**
 * Redis 标识常量 — 锁Key、客户端Token、OAuth状态Key、Lua脚本
 */
export class RedisKeys {
  // ===== 微信小程序扫码 =====

  /** 使用扫码场景值定位会话状态 */
  static readonly WECHAT_QRCODE_TICKET = (scene: string): string =>
    `wechat:qrcode:ticket:${scene}`;

  // ===== 多级缓存 Key =====

  /** 构造用户单个页面表格列设置的缓存 key 主体，实际 key 由 CacheService 统一加前缀 */
  static readonly CACHE_TABLE_SETTINGS = (
    userId: number,
    tableKey: string,
  ): string => `table:settings:${userId}:${tableKey}`;

  /** 构造用户全部页面表格列设置的缓存 key 主体，保存与删除列设置时一并失效 */
  static readonly CACHE_TABLE_SETTINGS_LIST = (userId: number): string =>
    `table:settings:${userId}:all`;

  /** 构造文章日志用户名映射的缓存 key 主体，userId 升序拼接保证同一批用户命中同一 key */
  static readonly CACHE_ARTICLE_LOG_USER_NAMES = (userIds: number[]): string =>
    `article:log:user:${[...userIds].sort((a: number, b: number): number => a - b).join(",")}`;

  /** 构造文章日志文章标题映射的缓存 key 主体，articleId 升序拼接保证同一批文章命中同一 key */
  static readonly CACHE_ARTICLE_LOG_ARTICLE_TITLES = (
    articleIds: number[],
  ): string =>
    `article:log:article:${[...articleIds].sort((a: number, b: number): number => a - b).join(",")}`;

  // ===== GitHub OAuth =====

  // ===== OAuth 状态 Key =====

  /** 根据第三方平台生成授权状态键 */
  static readonly OAUTH_STATE = (
    provider: "github" | "google",
    state: string,
  ): string =>
    provider === "github"
      ? RedisKeys.OAUTH_GITHUB_STATE(state)
      : "oauth:google:state:" + state;

  /** GitHub 授权状态键，兼容已有登录流程 */
  static readonly OAUTH_GITHUB_STATE = (state: string): string =>
    `oauth:github:state:${state}`;

  // ===== Redis 客户端与锁 =====

  // ===== Redis 客户端 Token =====

  /** Redis 客户端的注入令牌 */
  static readonly REDIS_CLIENT = "REDIS_CLIENT";

  // ===== 分布式锁 Key =====

  /** API 日志清理任务的分布式锁 key */
  static readonly LOCK_TASK_API_LOG_CLEANUP = "lock:task:api:log:cleanup";

  /** OSS 对象清理任务的分布式锁 key */
  static readonly LOCK_TASK_OSS_CLEANUP = "lock:task:oss:cleanup";

  // ===== Lua 脚本 =====

  /** 比对持有者后再删除锁的 Lua 脚本 */
  static readonly UNLOCK_SCRIPT = `
    if redis.call("get", KEYS[1]) == ARGV[1] then
      return redis.call("del", KEYS[1])
    else
      return 0
    end
  `;

  /** 比对持有者后原子续期锁的 Lua 脚本，避免长任务 TTL 过期后被重复执行 */
  static readonly EXTEND_LOCK_SCRIPT = `
    if redis.call("get", KEYS[1]) == ARGV[1] then
      return redis.call("expire", KEYS[1], ARGV[2])
    else
      return 0
    end
  `;

  /** 原子读取并删除 key 的 Lua 脚本，供不支持 getdel 的 Redis/ioredis 降级使用 */
  static readonly GETDEL_SCRIPT = `
    local value = redis.call("get", KEYS[1])
    if value then
      redis.call("del", KEYS[1])
    end
    return value
  `;

  // ===== 多级缓存通道 =====

  /** 多级缓存跨实例失效的 Pub/Sub 频道，按服务隔离避免与 FastAPI 的失效消息格式互相干扰，写操作删除 Redis 缓存后向该频道广播被失效的 key */
  static readonly CACHE_INVALIDATE_CHANNEL = "cache:invalidate:nestjs";

  // ===== 微信小程序调用凭证 =====

  /** 缓存微信全局调用凭证 */
  static readonly WECHAT_ACCESS_TOKEN = "wechat:miniprogram:access_token";
  /** 串行刷新微信全局调用凭证 */
  static readonly WECHAT_ACCESS_TOKEN_LOCK =
    "wechat:miniprogram:access_token:lock";
}
