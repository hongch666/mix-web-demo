import { Messages } from "src/common/constants";
import * as protoLoader from "@grpc/proto-loader";
import { Types } from "mongoose";
import { GRPC_DESCRIPTOR_MODULES, GRPC_FIELD_TYPES } from "./grpcDescriptors";
import type { GrpcFieldSpec } from "./grpcDescriptors";

/**
 * protoLoader.fromJSON 单次加载后的全局包定义缓存，运行期不再读取任何 .proto 文件
 */
let cachedPackageDefinition: protoLoader.PackageDefinition | undefined;

/**
 * 判断未知值是否为非数组的对象记录
 */
function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * 判断是否为原型为 Object.prototype 或 null 的普通对象，排除类实例与 BSON 特殊类型
 */
function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (!isRecord(value)) {
    return false;
  }
  const prototype = Object.getPrototypeOf(value);
  return prototype === Object.prototype || prototype === null;
}

/**
 * 判断是否为 Date 实例（兼容跨 realm 场景）
 */
function isDateValue(value: unknown): value is Date {
  return (
    value instanceof Date ||
    Object.prototype.toString.call(value) === "[object Date]"
  );
}

/**
 * 判断是否为 BSON ObjectId（优先 mongoose 类型判断，兼容 _bsontype 与跨 realm 实例）
 */
function isObjectIdValue(value: unknown): value is { toHexString(): string } {
  if (value instanceof Types.ObjectId) {
    return true;
  }
  if (!isRecord(value)) {
    return false;
  }
  const candidate = value as {
    _bsontype?: unknown;
    toHexString?: unknown;
  };
  return (
    (candidate._bsontype === "ObjectId" ||
      candidate._bsontype === "ObjectID") &&
    typeof candidate.toHexString === "function"
  );
}

/**
 * 判断能否作为嵌套 message 对象编码，排除字符串、数组、Date、Buffer 等不匹配类型
 */
function isEncodableMessageObject(value: unknown): boolean {
  return (
    isRecord(value) &&
    !isDateValue(value) &&
    !Buffer.isBuffer(value) &&
    !(value instanceof Map)
  );
}

/**
 * 返回值的类型描述用于编码异常提示
 */
function describeValueType(value: unknown): string {
  if (value === null) {
    return "null";
  }
  if (Array.isArray(value)) {
    return "array";
  }
  if (Buffer.isBuffer(value)) {
    return "Buffer";
  }
  return typeof value === "object"
    ? value.constructor?.name || "object"
    : typeof value;
}

/**
 * 递归归一化 BSON 特殊类型（Date→ISO 字符串、ObjectId→hex 字符串、Buffer→base64 字符串，Map→普通对象）
 */
export function normalizeBsonValue(value: unknown): unknown {
  if (isDateValue(value)) {
    return value.toISOString();
  }
  if (isObjectIdValue(value)) {
    return value.toHexString();
  }
  if (Buffer.isBuffer(value)) {
    // Buffer 在动态查询结果中统一按 base64 字符串返回，避免拆成数字键对象
    return value.toString("base64");
  }
  if (Array.isArray(value)) {
    return value.map((item) => normalizeBsonValue(item));
  }
  if (value instanceof Map) {
    const record: Record<string, unknown> = {};
    for (const [key, item] of value.entries()) {
      record[String(key)] = normalizeBsonValue(item);
    }
    return record;
  }
  if (isPlainObject(value)) {
    const record: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value)) {
      record[key] = normalizeBsonValue(item);
    }
    return record;
  }
  return value;
}

/**
 * 按标量类型转换基本字段值，double 与 int 统一转成 number，string 目标类型下的 Date/ObjectId/Buffer 转字符串
 */
function toScalarValue(value: unknown, arg: string): unknown {
  if (arg === "double" || arg === "int") {
    return typeof value === "number" ? value : Number(value);
  }
  if (arg === "string") {
    if (isDateValue(value)) {
      return value.toISOString();
    }
    if (isObjectIdValue(value)) {
      return value.toHexString();
    }
    if (Buffer.isBuffer(value)) {
      return value.toString("base64");
    }
  }
  return normalizeBsonValue(value);
}

/**
 * 解包 Struct 的 fields 映射为普通 JS 对象
 */
function unwrapStructFields(structWire: unknown): Record<string, unknown> {
  if (!isRecord(structWire) || !isRecord(structWire.fields)) {
    return {};
  }
  const result: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(structWire.fields)) {
    result[key] = unwrapGrpcValue(item);
  }
  return result;
}

/**
 * 提取 map 字段的键值对，仅允许 null、普通对象或 Map，其余类型显式抛错防静默吞数据
 */
function resolveMapEntries(raw: unknown): Array<[string, unknown]> {
  if (raw === null || raw === undefined) {
    return [];
  }
  if (raw instanceof Map) {
    return Array.from(raw.entries()).map(([key, item]) => [String(key), item]);
  }
  if (!isPlainObject(raw)) {
    throw new Error(
      `${Messages.GRPC_MAP_ENCODING_INVALID_PREFIX}${describeValueType(raw)}`,
    );
  }
  return Object.entries(raw);
}

/**
 * 校验嵌套 message 字段值，非对象（如字符串或数组）显式抛错而不是编码成空对象
 */
function assertMessageObject(raw: unknown): void {
  if (!isEncodableMessageObject(raw)) {
    throw new Error(
      `${Messages.GRPC_MESSAGE_ENCODING_INVALID_PREFIX}${describeValueType(raw)}`,
    );
  }
}

/**
 * 按字段描述把业务值编码为 proto-loader 可序列化的字段 wire 值
 */
function encodeFieldValue(kind: string, arg: string, raw: unknown): unknown {
  switch (kind) {
    case "s":
      return toScalarValue(raw, arg);
    case "rs":
      return Array.isArray(raw)
        ? raw.map((item) => toScalarValue(item, arg))
        : [];
    case "m":
      assertMessageObject(raw);
      return toProtoMessage(arg, raw);
    case "rm":
      if (!Array.isArray(raw)) {
        return [];
      }
      return raw.map((item) => {
        assertMessageObject(item);
        return toProtoMessage(arg, item);
      });
    case "v":
      return wrapGrpcValue(raw);
    case "rv":
      return Array.isArray(raw) ? raw.map(wrapGrpcValue) : [];
    case "lv":
      return wrapGrpcListValue(Array.isArray(raw) ? raw : []);
    case "rlv":
      return Array.isArray(raw)
        ? raw.map((item) => wrapGrpcListValue(Array.isArray(item) ? item : []))
        : [];
    case "mps": {
      const mapValue: Record<string, unknown> = {};
      for (const [key, item] of resolveMapEntries(raw)) {
        if (item !== undefined && item !== null) {
          mapValue[key] = toScalarValue(item, arg);
        }
      }
      return mapValue;
    }
    case "mpv": {
      const mapValue: Record<string, unknown> = {};
      for (const [key, item] of resolveMapEntries(raw)) {
        mapValue[key] = wrapGrpcValue(item);
      }
      return mapValue;
    }
    default:
      return normalizeBsonValue(raw);
  }
}

/**
 * 按字段描述把 proto-loader 解码的字段 wire 值还原为以 json_name 为键的业务值
 */
function decodeFieldValue(kind: string, arg: string, raw: unknown): unknown {
  switch (kind) {
    case "m":
      return fromProtoMessage(arg, raw);
    case "rm":
      return Array.isArray(raw)
        ? raw.map((item) => fromProtoMessage(arg, item))
        : [];
    case "v":
      return unwrapGrpcValue(raw);
    case "rv":
      return Array.isArray(raw) ? raw.map(unwrapGrpcValue) : [];
    case "lv":
      return unwrapGrpcListValue(raw);
    case "rlv":
      return Array.isArray(raw)
        ? raw.map((item) => unwrapGrpcListValue(item))
        : [];
    case "mpv": {
      const mapValue: Record<string, unknown> = {};
      if (isRecord(raw)) {
        for (const [key, item] of Object.entries(raw)) {
          mapValue[key] = unwrapGrpcValue(item);
        }
      }
      return mapValue;
    }
    default:
      return raw;
  }
}

/**
 * 从方法定义推导请求与响应消息的全限定名（package.MessageName）
 */
export function resolveGrpcMessageNames(methodDef: {
  path: string;
  requestType?: unknown;
  responseType?: unknown;
}): { requestFullName: string; responseFullName: string } {
  const segments = methodDef.path.slice(1).split("/");
  const serviceFullName = segments[0] ?? "";
  const methodName = segments[1] ?? "";
  const lastDot = serviceFullName.lastIndexOf(".");
  const pkg =
    lastDot >= 0 ? serviceFullName.slice(0, lastDot) : serviceFullName;

  const requestType = methodDef.requestType as
    | { type?: { name?: unknown } }
    | undefined;
  const responseType = methodDef.responseType as
    | { type?: { name?: unknown } }
    | undefined;
  const requestSimple =
    typeof requestType?.type?.name === "string" &&
    requestType.type.name.length > 0
      ? requestType.type.name
      : `${methodName}Request`;
  const responseSimple =
    typeof responseType?.type?.name === "string" &&
    responseType.type.name.length > 0
      ? responseType.type.name
      : `${methodName}Response`;
  return {
    requestFullName: `${pkg}.${requestSimple}`,
    responseFullName: `${pkg}.${responseSimple}`,
  };
}

/**
 * 合并全部按 provider 拆分的内嵌描述符模块为单个 Root JSON
 */
function mergedProtoRootJson(): Parameters<typeof protoLoader.fromJSON>[0] {
  const merged: { nested: Record<string, unknown> } = { nested: {} };
  for (const module of GRPC_DESCRIPTOR_MODULES) {
    const rootJson = JSON.parse(
      Buffer.from(module.protoRootJsonBase64, "base64").toString("utf8"),
    ) as { nested?: Record<string, unknown> };
    mergeProtoNamespace(merged.nested, rootJson.nested ?? {});
  }
  return merged as Parameters<typeof protoLoader.fromJSON>[0];
}

/**
 * 递归合并两个 protobufjs 命名空间 JSON 树，同名的 google.protobuf 等依赖节点按属性合并
 */
function mergeProtoNamespace(
  target: Record<string, unknown>,
  source: Record<string, unknown>,
): void {
  for (const [key, value] of Object.entries(source)) {
    const existing = target[key];
    if (isRecord(existing) && isRecord(value)) {
      mergeProtoNamespace(existing, value);
    } else {
      target[key] = value;
    }
  }
}

/**
 * 获取全局共享的 proto 包定义（基于生成 JSON 描述符内存加载，模块内单例缓存）
 */
export function getGrpcPackageDefinition(): protoLoader.PackageDefinition {
  if (!cachedPackageDefinition) {
    const rootJson = mergedProtoRootJson();
    cachedPackageDefinition = protoLoader.fromJSON(rootJson, {
      keepCase: true,
      longs: Number,
      enums: String,
      defaults: true,
      oneofs: true,
    });
  }
  return cachedPackageDefinition;
}

/**
 * 把任意 JS 值包装为 proto-loader camelCase 结构的 google.protobuf.Value wire 对象
 */
export function wrapGrpcValue(value: unknown): Record<string, unknown> {
  if (value === null || value === undefined) {
    return { nullValue: 0 };
  }
  if (typeof value === "boolean") {
    return { boolValue: value };
  }
  if (typeof value === "number") {
    return { numberValue: value };
  }
  if (typeof value === "string") {
    return { stringValue: value };
  }
  if (isDateValue(value)) {
    return { stringValue: value.toISOString() };
  }
  if (isObjectIdValue(value)) {
    return { stringValue: value.toHexString() };
  }
  if (Buffer.isBuffer(value)) {
    // Buffer 在动态查询结果中按 base64 字符串编码返回
    return { stringValue: value.toString("base64") };
  }
  if (Array.isArray(value)) {
    return { listValue: { values: value.map(wrapGrpcValue) } };
  }
  if (value instanceof Map) {
    const fields: Record<string, unknown> = {};
    for (const [key, item] of value.entries()) {
      fields[String(key)] = wrapGrpcValue(item);
    }
    return { structValue: { fields } };
  }
  if (isRecord(value)) {
    const fields: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value)) {
      fields[key] = wrapGrpcValue(item);
    }
    return { structValue: { fields } };
  }
  if (typeof value === "bigint") {
    return { numberValue: Number(value) };
  }
  return { nullValue: 0 };
}

/**
 * 把 proto-loader 解码的 google.protobuf.Value 还原为 JS 值，优先依据 oneof 的 kind 字段防串分支
 */
export function unwrapGrpcValue(wire: unknown): unknown {
  if (!isRecord(wire)) {
    return wire === undefined ? null : wire;
  }
  const kind = typeof wire.kind === "string" ? wire.kind : undefined;
  if (kind === "nullValue") {
    return null;
  }
  if (kind === "stringValue") {
    return wire.stringValue;
  }
  if (kind === "numberValue") {
    return typeof wire.numberValue === "number"
      ? wire.numberValue
      : Number(wire.numberValue ?? 0);
  }
  if (kind === "boolValue") {
    return Boolean(wire.boolValue);
  }
  if (kind === "structValue") {
    return unwrapStructFields(wire.structValue);
  }
  if (kind === "listValue") {
    return unwrapGrpcListValue(wire.listValue);
  }

  // kind 不存在时回退到显式存在的属性判断（numberValue 为 0 / boolValue 为 false 时 !== undefined 仍成立）
  if (wire.stringValue !== undefined) {
    return wire.stringValue;
  }
  if (wire.numberValue !== undefined) {
    return typeof wire.numberValue === "number"
      ? wire.numberValue
      : Number(wire.numberValue);
  }
  if (wire.boolValue !== undefined) {
    return Boolean(wire.boolValue);
  }
  if (wire.structValue !== undefined) {
    return unwrapStructFields(wire.structValue);
  }
  if (wire.listValue !== undefined) {
    return unwrapGrpcListValue(wire.listValue);
  }
  return null;
}

/**
 * 把 JS 数组包装为 google.protobuf.ListValue wire 对象
 */
export function wrapGrpcListValue(values: unknown[]): Record<string, unknown> {
  return {
    values: (Array.isArray(values) ? values : []).map(wrapGrpcValue),
  };
}

/**
 * 把 google.protobuf.ListValue wire 对象还原为 JS 数组，未提供时返回空数组
 */
export function unwrapGrpcListValue(wireList: unknown): unknown[] {
  if (!isRecord(wireList) || !Array.isArray(wireList.values)) {
    return [];
  }
  return wireList.values.map(unwrapGrpcValue);
}

/**
 * 按 GRPC_FIELD_TYPES 把业务对象（以 json_name 或 proto 字段名为键）编码为 proto 字段名为键的 wire 对象
 */
export function toProtoMessage(
  msgFullName: string,
  obj: unknown,
): Record<string, unknown> {
  const specs: Readonly<Record<string, GrpcFieldSpec>> | undefined =
    GRPC_FIELD_TYPES[msgFullName];
  if (!specs || !isRecord(obj)) {
    return {};
  }
  const result: Record<string, unknown> = {};
  for (const [protoFieldName, spec] of Object.entries(specs)) {
    const [kind, arg, jsonName] = spec;
    const raw =
      obj[jsonName] !== undefined ? obj[jsonName] : obj[protoFieldName];
    if (raw === undefined) {
      continue;
    }
    if (raw === null && kind !== "v") {
      continue;
    }
    result[protoFieldName] = encodeFieldValue(kind, arg, raw);
  }
  return result;
}

/**
 * 按 GRPC_FIELD_TYPES 把 proto-loader 解码的 wire 对象还原为以 json_name 为键的业务对象
 */
export function fromProtoMessage(
  msgFullName: string,
  wire: unknown,
): Record<string, unknown> {
  const specs: Readonly<Record<string, GrpcFieldSpec>> | undefined =
    GRPC_FIELD_TYPES[msgFullName];
  if (!specs || !isRecord(wire)) {
    return {};
  }
  const result: Record<string, unknown> = {};
  for (const [protoFieldName, spec] of Object.entries(specs)) {
    const [kind, arg, jsonName] = spec;
    const raw =
      wire[protoFieldName] !== undefined
        ? wire[protoFieldName]
        : wire[jsonName];
    if (raw === undefined || raw === null) {
      continue;
    }
    result[jsonName] = decodeFieldValue(kind, arg, raw);
  }
  return result;
}
