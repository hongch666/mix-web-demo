/**
 * 表列信息结构，包含列名、类型、键类型与注释
 */
export interface SqlColumnInfo {
  name: string;
  type: string;
  key: string;
  comment: string;
}

/**
 * 白名单表信息结构，统一包含表名、行数与列信息
 */
export interface TableInfo {
  table: string;
  rowCount: number;
  columns: SqlColumnInfo[];
}
