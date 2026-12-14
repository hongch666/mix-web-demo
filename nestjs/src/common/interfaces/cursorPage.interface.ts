/**
 * 游标分页响应结构，total 为满足条件的总条数，nextCursor 为 null 表示已到末页
 */
export interface CursorPage<T> {
  total: number;
  list: T[];
  nextCursor: string | null;
}

/**
 * 游标同步响应结构，按 _id 顺序增量拉取，nextCursor 为 null 表示已同步完成
 */
export interface CursorSyncPage<T> {
  list: T[];
  nextCursor: string | null;
}
