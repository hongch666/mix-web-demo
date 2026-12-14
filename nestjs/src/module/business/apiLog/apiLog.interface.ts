import type { Types } from "mongoose";
import type { ApiLog } from "./schema/apiLog.schema";

/**
 * lean 查询返回的纯对象结构，在文档类型上补回 _id 供直接透传给前端
 */
export type LeanApiLog = ApiLog & { _id: Types.ObjectId };

/**
 * API 日志分页列表项，时间为格式化后的字符串
 */
export interface ApiLogListItem {
  _id: unknown;
  userId: number;
  username: string;
  apiDescription: string;
  apiPath: string;
  apiMethod: string;
  queryParams: Record<string, unknown>;
  pathParams: Record<string, unknown>;
  requestBody: Record<string, unknown>;
  responseTime: number;
  createdAt?: string;
  updatedAt?: string;
}

/**
 * API 日志游标同步的单条结构，供数仓按 _id 增量拉取
 */
export interface ApiLogSyncItem {
  _id: unknown;
  userId: number;
  username: string;
  apiDescription: string;
  apiPath: string;
  apiMethod: string;
  responseTime: number;
  createdAt?: string;
}

/**
 * 单个接口的平均响应耗时统计，字段名保持聚合输出的蛇形命名
 */
export interface ApiResponseTimeStat {
  api_path: string;
  api_method: string;
  api_description: string;
  avg_response_time: number;
}

/**
 * 单个接口的调用次数统计，字段名保持聚合输出的蛇形命名
 */
export interface ApiCallCountStat {
  api_path: string;
  api_method: string;
  api_description: string;
  call_count: number;
  avg_response_time: number;
}
