import * as protoLoader from "@grpc/proto-loader";
import {
  GRPC_FIELD_TYPES,
  GRPC_PROTO_ROOT_JSON_BASE64,
} from "./grpcDescriptors";
import type { GrpcFieldSpec } from "./grpcDescriptors";

/**
 * protoLoader.fromJSON 单次加载后的全局包定义缓存，运行期不再读取任何 .proto 文件
 */
let cachedPackageDefinition: protoLoader.PackageDefinition | undefined;

/**
 * 判断未知值是否为非数组的普通对象记录
 */
function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * 按标量类型转换基本字段值，double 与 int 统一转成 number
 */
function toScalarValue(value: unknown, arg: string): unknown {
  if (arg === "double" || arg === "int") {
    return typeof value === "number" ? value : Number(value);
  }
  return value;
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
      return toProtoMessage(arg, raw);
    case "rm":
      return Array.isArray(raw)
        ? raw.map((item) => toProtoMessage(arg, item))
        : [];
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
      if (isRecord(raw)) {
        for (const [key, item] of Object.entries(raw)) {
          if (item !== undefined && item !== null) {
            mapValue[key] = toScalarValue(item, arg);
          }
        }
      }
      return mapValue;
    }
    case "mpv": {
      const mapValue: Record<string, unknown> = {};
      if (isRecord(raw)) {
        for (const [key, item] of Object.entries(raw)) {
          mapValue[key] = wrapGrpcValue(item);
        }
      }
      return mapValue;
    }
    default:
      return raw;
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
 * 获取全局共享的 proto 包定义（基于生成 JSON 描述符内存加载，模块内单例缓存）
 */
export function getGrpcPackageDefinition(): protoLoader.PackageDefinition {
  if (!cachedPackageDefinition) {
    const rootJson: Parameters<typeof protoLoader.fromJSON>[0] = JSON.parse(
      Buffer.from(GRPC_PROTO_ROOT_JSON_BASE64, "base64").toString("utf8"),
    ) as Parameters<typeof protoLoader.fromJSON>[0];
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
  if (Array.isArray(value)) {
    return { listValue: { values: value.map(wrapGrpcValue) } };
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
