import { Expose } from "class-transformer";

/**
 * 将驼峰命名的键名转换为下划线命名
 */
export function toSnakeCase(key: string): string {
  return key.replace(/[A-Z]/g, (letter) => `_${letter.toLowerCase()}`);
}

/**
 * 动态 JSON 数据容器：这些字段的值是业务数据本身，内部键由写入方决定而非接口契约
 */
const RAW_VALUE_KEYS: ReadonlySet<string> = new Set(["content"]);

/**
 * 判断值是否为原型为 Object.prototype 或 null 的普通对象，限定递归转换范围
 */
function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object") {
    return false;
  }

  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

/**
 * 递归把响应数据对象键转换为下划线命名，content 等原始数据容器内部保持原样
 */
export function transformResponseKeys(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map((item: unknown) => transformResponseKeys(item));
  }

  if (!isPlainObject(value)) {
    return value;
  }

  const result: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    result[toSnakeCase(key)] = RAW_VALUE_KEYS.has(key)
      ? item
      : transformResponseKeys(item);
  }
  return result;
}

/**
 * class-transformer 属性装饰器，将属性以驼峰转下划线后的名称对外暴露
 */
export function ExposeName(): PropertyDecorator {
  return (target: object, propertyKey: string | symbol) => {
    if (typeof propertyKey !== "string") {
      Expose()(target, propertyKey);
      return;
    }

    Expose({ name: toSnakeCase(propertyKey) })(target, propertyKey);
  };
}
