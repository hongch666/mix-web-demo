/**
 * OSS 对象账本登记参数
 */
export interface OssObjectRecord {
  /** 对象 key（不含域名） */
  ossKey: string;
  /** 完整访问 URL */
  ossUrl: string;
  /** key 前缀类型 */
  prefixType: string;
  /** 上传来源 */
  source: string;
  /** 上传用户ID，匿名上传为 null */
  uploaderUserId?: number | null;
  /** 对象字节数 */
  fileSize?: number | null;
}

/**
 * OSS 清理结果统计
 */
export interface OssCleanupResult {
  /** 扫描到的在用引用数 */
  scanned: number;
  /** 补录的历史对象数 */
  backfilled: number;
  /** 删除的无引用对象数 */
  deleted: number;
  /** 处理失败数 */
  failed: number;
}
