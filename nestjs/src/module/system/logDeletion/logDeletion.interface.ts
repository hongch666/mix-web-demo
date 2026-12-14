/**
 * 待记录墓碑的日志来源，按被删日志的主键与原产生时间描述
 */
export interface LogDeletionSource {
  id: string;
  createdAt?: Date;
}

/**
 * 墓碑游标同步返回的单条数据结构，时间为格式化后的字符串
 */
export interface LogDeletionSyncItem {
  _id: unknown;
  logType: string;
  eventId: string;
  logCreatedAt?: string;
}
