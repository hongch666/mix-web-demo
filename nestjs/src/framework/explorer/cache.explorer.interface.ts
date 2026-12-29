/**
 * 同一缓存 key 正在进行中的回源任务及其启动代际号
 */
export interface InFlightCacheTask {
  /** 回源并回填的 Promise */
  promise: Promise<unknown>;
  /** 启动回源时的失效代际号，代际变化后不得复用 */
  generation: number;
}
