import type { Types } from "mongoose";
import type { ArticleLog } from "./schema/articleLog.schema";

/**
 * lean 查询返回的纯对象结构，在文档类型上补回 _id 供直接透传给前端
 */
export type LeanArticleLog = ArticleLog & { _id: Types.ObjectId };

/**
 * 文章日志分页列表项，含远程映射的用户名与文章标题，时间为格式化后的字符串
 */
export interface ArticleLogListItem {
  _id: unknown;
  userId: number;
  username: string;
  articleId: number;
  articleTitle: string;
  action: string;
  content: Record<string, unknown>;
  msg?: string;
  createdAt?: string;
  updatedAt?: string;
}

/**
 * 文章日志游标同步的单条结构，供数仓按 _id 增量拉取
 */
export interface ArticleLogSyncItem {
  _id: unknown;
  userId: number;
  articleId: number;
  action: string;
  content: Record<string, unknown>;
  createdAt?: Date;
}

/**
 * 搜索关键词及其搜索次数
 */
export interface SearchKeywordCount {
  keyword: string;
  count: number;
}

/**
 * 用户文章浏览分布，字段名与数仓 ADS 层口径保持一致
 */
export interface ArticleViewDistribution {
  total_views: number;
  articles: ArticleViewItem[];
}

/**
 * 用户浏览过的单篇文章及浏览次数
 */
export interface ArticleViewItem {
  article_id: number;
  title: string;
  views: number;
}

/**
 * Spring 侧按名称检索返回的用户标识
 */
export interface RemoteUserId {
  id: number;
}

/**
 * Spring 侧按 ID 批量解析返回的用户名
 */
export interface RemoteUserName {
  id: number;
  name: string;
}

/**
 * Spring 侧按 ID 批量解析返回的文章标题
 */
export interface RemoteArticleTitle {
  id: number;
  title: string;
}
