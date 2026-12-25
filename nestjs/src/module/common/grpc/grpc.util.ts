/**
 * 把配置值解析为布尔开关，布尔值直接返回，字符串非 false 视为真，缺省返回默认值
 */
export function toBooleanFlag(value: unknown, defaultValue: boolean): boolean {
  if (typeof value === "boolean") {
    return value;
  }
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if (
      normalized === "false" ||
      normalized === "0" ||
      normalized === "no" ||
      normalized === "off"
    ) {
      return false;
    }
    if (
      normalized === "true" ||
      normalized === "1" ||
      normalized === "yes" ||
      normalized === "on"
    ) {
      return true;
    }
  }
  return defaultValue;
}

/**
 * 把查询参数值安全转换为字符串，仅接受原始字符串、有限数字或布尔值
 */
export function toQueryString(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return String(value);
  }
  if (typeof value === "boolean") {
    return String(value);
  }
  return "";
}
