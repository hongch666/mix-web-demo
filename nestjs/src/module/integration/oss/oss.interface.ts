/**
 * OSS 对象简要信息，列取接口返回
 */
export interface OssObjectInfo {
  /** 对象 key（不含 bucket 域名） */
  name: string;
  /** 对象字节数 */
  size?: number;
  /** 对象最后修改时间（毫秒时间戳），供清理任务判断宽限期 */
  lastModified?: number;
}

/**
 * OSS 列取一页的结果
 */
export interface OssListPage {
  /** 本页对象列表 */
  objects: OssObjectInfo[];
  /** 下一页游标，为空表示已列取完毕 */
  nextMarker: string | null;
}

/**
 * ali-oss list 接口的选项
 */
export interface OssListOptions {
  prefix?: string;
  marker?: string;
  "max-keys"?: number;
}

/**
 * ali-oss list 接口的原始返回结构
 */
export interface OssListRawResult {
  objects?: Array<{
    name?: string;
    size?: number;
    lastModified?: string | Date;
  }>;
  isTruncated?: boolean;
  nextMarker?: string;
}

/**
 * OSS 客户端最小接口，形状与 ali-oss 原生方法对齐，便于注入与单测打桩
 */
export interface OssClient {
  put(name: string, file: string): Promise<unknown>;
  list(options: OssListOptions): Promise<OssListRawResult>;
  deleteMulti(keys: string[], options?: { quiet?: boolean }): Promise<unknown>;
}
