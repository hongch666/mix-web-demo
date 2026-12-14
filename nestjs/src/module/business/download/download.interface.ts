/**
 * 远程返回的文章数据结构
 */
export interface RemoteArticle {
  id: number;
  title: string;
  content: string;
  user_id: number;
  username: string;
  tags: string;
  status: number;
  views: number;
  category_name: string | null;
  sub_category_name: string | null;
  create_at: string | null;
  update_at: string | null;
}

/**
 * 远程返回的用户数据结构
 */
export interface RemoteUser {
  id: number;
  name: string;
}
