#!/usr/bin/env node
/**
 * 将根目录 proto/ 下的 gRPC 契约同步到 Apifox 原生 gRPC 模块（rpc-modules / rpc-services / rpc-methods / rpc-messages）
 *
 * 背景：
 *   Apifox 开放 API（/v1/projects/<id>/import-openapi）只支持 OpenAPI/HTTP，不支持 .proto
 *   Apifox 客户端自身的原生 gRPC 导入走内部接口 /api/v1/projects/<pid>/project-data-sources，请求体为 CustomSpec
 *   本脚本用 protobufjs 解析 .proto 直接构造 CustomSpec（content 为 Type.toJSON()，jsonSchema 对齐 Apifox 官方 JsonSchemaParser），
 *   不依赖抓取网页 chunk，也不会触碰项目内已有的 HTTP 接口、目录与数据模型
 *
 * 幂等与清理规则：
 *   1. 按 data source 的 location（形如 spring/user/user.proto，相对 proto/ 目录）匹配已有记录：存在则 PUT 原地更新，不存在则 POST 创建
 *   2. 同一 location 重复导入产生的多余 data source 会被清理（先删其 rpc-modules，再删 data source，避免残留孤儿模块）
 *   3. 默认清理目标 provider 范围内已不属于当前 proto 的「本脚本管理的 proto 数据源」（location 匹配 <provider>/<domain>/<name>.proto），
 *      以及 dataSourceId 指向已不存在数据源的孤儿 rpc-modules；dataSourceId 为 0 的手工 gRPC 模块与全部 HTTP 资源一律不动
 *   4. GRPC 项目中自动按被调服务分目录：根目录建/复用 spring、gozero、nestjs、fastapi 四个 rpcFolder，并将各 proto 模块归入对应目录
 *   5. 同步结束后回读目录树、rpc-modules / rpc-services / rpc-methods / rpc-messages 做严格核对（目录归属、数量、路径集合、requestId/responseId 引用完整），不符则非零退出
 *
 * 依赖：Node >= 20、nestjs/node_modules 中的 protobufjs（由 @grpc/proto-loader 依赖带入，先执行 npm --prefix nestjs ci 即可）
 * 配置：根目录 .env 的 APIFOX_ACCESS_TOKEN、APIFOX_PROJECT_ID，可选 APIFOX_BRANCH_ID / APIFOX_BASE_URL
 * 用法：
 *   node scripts/docs/apifox-grpc-sync.mjs [--dry-run] [--no-prune] [--project <id>] [spring gozero nestjs fastapi]
 */

import fs from "node:fs";
import path from "node:path";
import dns from "node:dns";
import http from "node:http";
import https from "node:https";
import { fileURLToPath, URL } from "node:url";
import { createRequire } from "node:module";

const WORKDIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const PROTO_DIR = path.join(WORKDIR, "proto");
const ALL_PROVIDERS = ["gozero", "spring", "nestjs", "fastapi"];
const DEFAULT_BASE_URL = "https://api.apifox.com";
const DEFAULT_INTERNAL_API_VERSION = "2026-05-28";
const REQUEST_TIMEOUT_MS = 120000;
const RETRY_TIMES = 3;
const RETRY_INTERVAL_MS = 3000;

const PRIMITIVE_SCHEMAS = {
  bytes: { type: "string", format: "byte" },
  string: { type: "string" },
  bool: { type: "boolean" },
  int32: { type: "integer", minimum: -2147483648, maximum: 2147483647 },
  sint32: { type: "integer", minimum: -2147483648, maximum: 2147483647 },
  uint32: { type: "integer", minimum: 0, maximum: 4294967295 },
  int64: { type: "integer", minimum: -9007199254740991, maximum: 9007199254740991 },
  sint64: { type: "integer", minimum: -9007199254740991, maximum: 9007199254740991 },
  uint64: { type: "integer", minimum: 0, maximum: 9007199254740991 },
  fixed32: { type: "number" },
  fixed64: { type: "number" },
  sfixed32: { type: "number" },
  sfixed64: { type: "number" },
  float: { type: "number" },
  double: { type: "number" },
};

function logInfo(msg) {
  console.log(`[INFO] ${msg}`);
}

function logWarn(msg) {
  console.error(`[WARN] ${msg}`);
}

function logError(msg) {
  console.error(`[ERROR] ${msg}`);
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function loadProtobuf() {
  const candidates = [
    path.join(WORKDIR, "nestjs", "node_modules", "protobufjs", "package.json"),
    path.join(WORKDIR, "protobufjs"),
  ];
  const nestRequire = createRequire(path.join(WORKDIR, "nestjs", "package.json"));
  try {
    const loaderPkg = nestRequire.resolve("@grpc/proto-loader/package.json");
    candidates.unshift(createRequire(loaderPkg).resolve("protobufjs"));
  } catch {
    // 下面逐个候选路径兜底
  }
  for (const candidate of candidates) {
    try {
      if (candidate.endsWith("package.json")) {
        if (fs.existsSync(candidate)) return createRequire(candidate)(candidate.replace(/package\.json$/, ""));
      } else {
        return createRequire(candidate)(candidate);
      }
    } catch {
      // 继续尝试下一个候选
    }
  }
  try {
    return nestRequire("protobufjs");
  } catch (err) {
    throw new Error(`未找到 protobufjs，请先在 nestjs 目录执行 npm ci（错误：${err.message}）`);
  }
}

function loadEnvFile(envPath) {
  if (!fs.existsSync(envPath)) return;
  const preset = new Set(Object.keys(process.env));
  for (const rawLine of fs.readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const match = /^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/.exec(line);
    if (!match) continue;
    const key = match[1];
    if (preset.has(key)) continue;
    let value = match[2].trim();
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    process.env[key] = value;
  }
}

function envFlag(name, defaultValue) {
  const raw = (process.env[name] || "").trim().toLowerCase();
  if (!raw) return defaultValue;
  return ["1", "true", "yes", "y", "on"].includes(raw);
}

function parseArgs(argv) {
  const opts = { providers: [], dryRun: false, prune: null, projectId: "" };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--dry-run") {
      opts.dryRun = true;
    } else if (arg === "--no-prune") {
      opts.prune = false;
    } else if (arg === "--project") {
      i += 1;
      opts.projectId = argv[i] || "";
      if (!opts.projectId) throw new Error("--project 缺少项目 ID 参数");
    } else if (arg === "-h" || arg === "--help") {
      opts.help = true;
    } else if (arg.startsWith("-")) {
      throw new Error(`未知参数: ${arg}`);
    } else {
      if (!ALL_PROVIDERS.includes(arg)) throw new Error(`未知服务: ${arg}（可选 ${ALL_PROVIDERS.join(" ")}）`);
      if (!opts.providers.includes(arg)) opts.providers.push(arg);
    }
  }
  if (!/^\d*$/.test(opts.projectId)) throw new Error(`--project 必须是数字项目 ID: ${opts.projectId}`);
  return opts;
}

function printUsage() {
  console.log("用法: ./scripts/docs/apifox-grpc-sync.sh [service...] [--dry-run] [--no-prune] [--project <id>]");
  console.log("  service   可选 spring gozero nestjs fastapi，不指定时同步全部 22 个 proto");
  console.log("  --dry-run 离线解析并校验 proto 生成 CustomSpec，不访问 Apifox、不要求配置令牌");
  console.log("  --no-prune 只新增/更新，不清理多余或已删除的 proto 数据源与孤儿 rpc-modules（默认清理）");
  console.log("  --project 临时指定目标 Apifox 项目 ID，默认取 .env 的 APIFOX_PROJECT_ID");
}

// 使用 node:https 直连并强制 IPv4，避免部分网络环境下 AAAA 记录不可达导致连接超时
function createHttpClient({ baseUrl, token, apiVersion, projectId }) {
  const base = new URL(baseUrl);

  function rawRequest(method, urlPath, body, branchId) {
    return new Promise((resolve, reject) => {
      const payload = body === undefined ? null : Buffer.from(JSON.stringify(body), "utf8");
      const headers = {
        Authorization: `Bearer ${token}`,
        "X-Apifox-Api-Version": apiVersion,
        Accept: "application/json",
      };
      if (projectId) headers["X-Project-Id"] = String(projectId);
      if (branchId !== undefined && branchId !== null) headers["X-Branch-Id"] = String(branchId);
      if (payload) {
        headers["Content-Type"] = "application/json";
        headers["Content-Length"] = String(payload.length);
      }

      const client = base.protocol === "http:" ? http : https;
      const req = client.request(
        {
          protocol: base.protocol,
          hostname: base.hostname,
          port: base.port || undefined,
          path: urlPath,
          method,
          headers,
          timeout: REQUEST_TIMEOUT_MS,
          lookup: (hostname, options, callback) => {
            dns.lookup(hostname, { ...options, family: 4 }, callback);
          },
        },
        (res) => {
          const chunks = [];
          res.on("data", (chunk) => chunks.push(chunk));
          res.on("end", () => {
            const text = Buffer.concat(chunks).toString("utf8");
            let json = null;
            if (text) {
              try {
                json = JSON.parse(text);
              } catch {
                json = null;
              }
            }
            resolve({ status: res.statusCode || 0, text, json });
          });
        },
      );
      req.on("timeout", () => req.destroy(new Error(`请求超时（${REQUEST_TIMEOUT_MS}ms）`)));
      req.on("error", reject);
      if (payload) req.write(payload);
      req.end();
    });
  }

  return async function request(method, urlPath, body, branchId) {
    let lastError = null;
    for (let attempt = 1; attempt <= RETRY_TIMES; attempt += 1) {
      try {
        const res = await rawRequest(method, urlPath, body, branchId);
        const ok2xx = res.status >= 200 && res.status < 300;
        if (ok2xx && res.json && res.json.success !== false) return res.json;
        if (ok2xx && !res.json) throw new Error(`${method} ${urlPath} 返回非 JSON（HTTP ${res.status}）`);
        const detail = res.json ? JSON.stringify(res.json).slice(0, 400) : res.text.slice(0, 400);
        const retryable = res.status === 429 || res.status >= 500;
        const err = new Error(`${method} ${urlPath} 失败（HTTP ${res.status}）：${detail}`);
        if (!retryable || attempt === RETRY_TIMES) throw err;
        lastError = err;
      } catch (err) {
        lastError = err;
        if (attempt === RETRY_TIMES || /失败（HTTP 4\d\d）/.test(err.message)) throw err;
      }
      logWarn(`第 ${attempt} 次请求 ${urlPath} 未成功，${RETRY_INTERVAL_MS / 1000} 秒后重试`);
      await sleep(RETRY_INTERVAL_MS);
    }
    throw lastError;
  };
}

function toPosix(p) {
  return p.split(path.sep).join("/");
}

function collectProtoFiles(providers) {
  const targetProviders = providers.length ? providers : ALL_PROVIDERS;
  const files = [];
  for (const provider of targetProviders) {
    const providerDir = path.join(PROTO_DIR, provider);
    if (!fs.existsSync(providerDir)) continue;
    for (const domain of fs.readdirSync(providerDir).sort()) {
      const domainDir = path.join(providerDir, domain);
      if (!fs.statSync(domainDir).isDirectory()) continue;
      for (const entry of fs.readdirSync(domainDir).sort()) {
        if (entry.endsWith(".proto") && fs.statSync(path.join(domainDir, entry)).isFile()) {
          files.push(path.join(domainDir, entry));
        }
      }
    }
  }
  return files.sort();
}

function buildSpecForFile(protobuf, absFile) {
  const root = new protobuf.Root();
  root.loadSync(absFile, { keepCase: true });
  root.resolveAll();

  const pkgRel = toPosix(path.relative(PROTO_DIR, absFile));
  const baseStem = path.basename(pkgRel, ".proto");
  const absFileResolved = path.resolve(absFile);

  const services = [];
  const walk = (ns) => {
    if (ns instanceof protobuf.Service) {
      if (!ns.filename || path.resolve(ns.filename) === absFileResolved) services.push(ns);
      return;
    }
    if (ns.nested) for (const child of Object.values(ns.nested)) walk(child);
  };
  walk(root);
  if (!services.length) throw new Error(`${pkgRel} 未声明任何 service，跳过同步`);

  const messages = new Map();
  const collectType = (t) => {
    if (!t || t.fullName.startsWith(".google.protobuf.")) return;
    const full = t.fullName.replace(/^\./, "");
    if (messages.has(full)) return;
    messages.set(full, t);
    if (t.values) return;
    for (const f of t.fieldsArray) {
      f.resolve();
      if (f.resolvedType) collectType(f.resolvedType);
    }
  };
  for (const s of services) {
    for (const m of s.methodsArray) {
      m.resolve();
      collectType(m.resolvedRequestType);
      collectType(m.resolvedResponseType);
    }
  }

  const wktSchema = (t) => {
    if (t.fullName === ".google.protobuf.Struct") return { type: "object", additionalProperties: {} };
    if (t.fullName === ".google.protobuf.ListValue") return { type: "array", items: {} };
    return {};
  };

  const fieldSchema = (f) => {
    if (!f.resolvedType) return PRIMITIVE_SCHEMAS[f.type] ? { ...PRIMITIVE_SCHEMAS[f.type] } : { type: "string" };
    const rt = f.resolvedType;
    if (rt.fullName.startsWith(".google.protobuf.")) return wktSchema(rt);
    if (rt.values) return { title: rt.name, type: "string", enum: Object.keys(rt.values) };
    return { $ref: `#/definitions/${rt.fullName.replace(/^\./, "")}` };
  };

  // jsonSchema 与 Apifox 官方 JsonSchemaParser 对齐：顶层 message 展开为对象属性树，嵌套 message 用 #/definitions/<fullName> $ref 关联 rpc-messages
  const messageToSchema = (t) => {
    const props = {};
    const required = [];
    const order = [];
    for (const f of t.fieldsArray) {
      f.resolve();
      let fs;
      if (f.map) fs = { type: "object", additionalProperties: fieldSchema(f) };
      else if (f.rule === "repeated") fs = { type: "array", items: fieldSchema(f) };
      else fs = fieldSchema(f);
      if (f.comment) fs = { ...fs, description: String(f.comment).trim().split("\n")[0] };
      props[f.name] = fs;
      order.push(f.name);
      if (f.required) required.push(f.name);
    }
    const out = { title: t.name, type: "object", properties: props };
    if (required.length) out.required = required;
    out["x-apifox-orders"] = order;
    return out;
  };

  const rpcMessages = [];
  for (const t of messages.values()) {
    const jsonSchema = t.values ? { title: t.name, type: "string", enum: Object.keys(t.values) } : messageToSchema(t);
    rpcMessages.push({
      name: t.name,
      path: t.fullName.replace(/^\./, ""),
      definitionType: "PROTO",
      content: JSON.stringify(t.toJSON()),
      jsonSchema,
      moduleId: 0,
    });
  }

  const rpcServices = services.map((s) => {
    const fullName = s.fullName.replace(/^\./, "");
    return {
      moduleId: 0,
      name: fullName,
      rpcMethods: s.methodsArray.map((m) => {
        const kind =
          m.requestStream && m.responseStream
            ? "BIDIRECTIONAL_STREAMING"
            : m.requestStream
              ? "CLIENT_STREAMING"
              : m.responseStream
                ? "SERVER_STREAMING"
                : "UNARY";
        return {
          name: m.name,
          kind,
          path: `/${fullName}/${m.name}`,
          commonParameters: [],
          requestPath: m.resolvedRequestType ? m.resolvedRequestType.fullName.replace(/^\./, "") : "",
          responsePath: m.resolvedResponseType ? m.resolvedResponseType.fullName.replace(/^\./, "") : "",
          serverUrl: "",
          requestId: 0,
          responseId: 0,
          moduleId: 0,
          serviceId: 0,
        };
      }),
    };
  });

  const pkgName = root.package || rpcServices[0].name.split(".").slice(0, -1).join(".") || `filename:${baseStem}`;
  const dataResources = [
    {
      relativePath: pkgRel,
      content: fs.readFileSync(absFile, "utf8"),
      isRoot: true,
      dataSourceId: 0,
    },
  ];

  return {
    name: pkgName,
    type: "FILE",
    format: "proto",
    location: pkgRel,
    dependentLocation: [],
    dataResources,
    rpcModule: {
      name: pkgName,
      type: "GRPC",
      dataSourceId: 0,
      rpcMessages,
      rpcServices,
    },
  };
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    printUsage();
    return;
  }

  loadEnvFile(path.join(WORKDIR, ".env"));

  const prune = opts.prune !== null ? opts.prune : envFlag("APIFOX_GRPC_DELETE_UNMATCHED_RESOURCES", true);
  const protobuf = loadProtobuf();
  const files = collectProtoFiles(opts.providers);
  if (!files.length) throw new Error("未找到匹配的 .proto 文件");

  const specs = files.map((file) => buildSpecForFile(protobuf, file));
  const seenModules = new Set();
  const expectedMethods = new Map();
  let totalServices = 0;
  let totalMessages = 0;

  for (const spec of specs) {
    if (seenModules.has(spec.rpcModule.name)) {
      throw new Error(`多个 proto 文件解析出相同的 rpcModule 名称 ${spec.rpcModule.name}，无法区分归属`);
    }
    seenModules.add(spec.rpcModule.name);
    for (const svc of spec.rpcModule.rpcServices) {
      totalServices += 1;
      for (const m of svc.rpcMethods) {
        if (expectedMethods.has(m.path)) throw new Error(`RPC 方法路径重复: ${m.path}`);
        expectedMethods.set(m.path, { serviceName: svc.name, ...m });
      }
    }
    totalMessages += spec.rpcModule.rpcMessages.length;
    logInfo(`解析 ${spec.location} -> 模块 ${spec.rpcModule.name}，服务 ${spec.rpcModule.rpcServices.length} 个，方法 ${spec.rpcModule.rpcServices.reduce((n, s) => n + s.rpcMethods.length, 0)} 个，消息 ${spec.rpcModule.rpcMessages.length} 个`);
  }

  logInfo(`合计 ${specs.length} 个 proto、${totalServices} 个服务、${expectedMethods.size} 个 RPC 方法、${totalMessages} 条消息定义`);
  if (opts.dryRun) {
    logInfo("dry-run 模式：离线 CustomSpec 构造与契约校验通过，未发起任何 Apifox 请求");
    return;
  }

  const token = (process.env.APIFOX_ACCESS_TOKEN || "").trim();
  const dedicatedProjectId = (process.env.APIFOX_GRPC_PROJECT_ID || "").trim();
  const projectId = opts.projectId || dedicatedProjectId || (process.env.APIFOX_PROJECT_ID || "").trim();
  if (!token || !projectId || !/^\d+$/.test(projectId)) {
    throw new Error("请配置 APIFOX_GRPC_PROJECT_ID 或 APIFOX_PROJECT_ID（或用 --project 指定项目）与 APIFOX_ACCESS_TOKEN");
  }

  const baseUrl = (process.env.APIFOX_BASE_URL || DEFAULT_BASE_URL).replace(/\/+$/, "");
  const apiVersion = (process.env.APIFOX_GRPC_API_VERSION || DEFAULT_INTERNAL_API_VERSION).trim();
  const client = createHttpClient({ baseUrl, token, apiVersion, projectId: "" });

  const projectDetail = (await client("GET", `/api/v1/projects/${projectId}`, undefined, 0)).data || {};
  const projectType = projectDetail.type || "";
  logInfo(`目标项目：${projectDetail.name || projectId}（id=${projectId}，类型=${projectType}）`);
  if (projectType && projectType !== "GRPC") {
    logWarn(`目标项目类型为 ${projectType}（非 GRPC）。HTTP 类型项目的左侧接口目录树不会展示 rpcModule 节点，请建议配置 APIFOX_GRPC_PROJECT_ID 指向独立的 gRPC 类型项目`);
  }

  const branchList = (await client("GET", `/api/v1/projects/${projectId}/sprint-branches`, undefined, 0)).data || [];
  let branchId = (process.env.APIFOX_GRPC_BRANCH_ID || "").trim();
  if (!branchId && !opts.projectId && !dedicatedProjectId) branchId = (process.env.APIFOX_BRANCH_ID || "").trim();
  if (branchId && !/^\d+$/.test(branchId)) throw new Error(`分支 ID 必须是数字: ${branchId}`);
  if (branchId && branchList.length && !branchList.some((b) => String(b.id) === branchId)) {
    logWarn(`配置的分支 ${branchId} 不属于项目 ${projectId}，自动改用该项目主分支`);
    branchId = "";
  }
  if (!branchId) {
    const mainBranch = branchList.find((b) => b.isMain) || branchList[0];
    if (!mainBranch) throw new Error(`项目 ${projectId} 未查询到分支信息`);
    branchId = String(mainBranch.id);
    logInfo(`自动选用主分支 ${mainBranch.name}（id=${branchId}）`);
  }

  const scoped = (pathStr) => {
    if (typeof pathStr !== "string") return false;
    const provider = pathStr.split("/")[0];
    const targetProviders = opts.providers.length ? opts.providers : ALL_PROVIDERS;
    return targetProviders.includes(provider);
  };

  const dsUrl = `/api/v1/projects/${projectId}/project-data-sources`;
  const listDataSources = async () => (await client("GET", dsUrl, undefined, branchId)).data || [];
  const listRpcModules = async () => (await client("GET", `/api/v1/projects/${projectId}/rpc-modules`, undefined, branchId)).data || [];

  const initialByLocation = new Map();
  for (const ds of await listDataSources()) {
    if (ds.type !== "FILE" || typeof ds.location !== "string") continue;
    if (!initialByLocation.has(ds.location)) initialByLocation.set(ds.location, []);
    initialByLocation.get(ds.location).push(ds);
  }

  const managedDsIds = new Set();
  const managedDsProvider = new Map();
  const desiredLocations = new Set();
  let createdCount = 0;
  let updatedCount = 0;
  const duplicateDs = [];

  for (const spec of specs) {
    desiredLocations.add(spec.location);
    const provider = spec.location.split("/")[0];
    const matched = (initialByLocation.get(spec.location) || []).filter((ds) => !managedDsIds.has(String(ds.id)));
    if (!matched.length) {
      const res = await client("POST", dsUrl, spec, branchId);
      const newId = res.data && res.data.id;
      if (!newId) throw new Error(`POST ${spec.location} 返回未包含数据源 ID: ${JSON.stringify(res).slice(0, 200)}`);
      managedDsIds.add(String(newId));
      managedDsProvider.set(String(newId), provider);
      createdCount += 1;
      logInfo(`[新增] ${spec.location} -> 数据源 ${newId}（模块 ${spec.rpcModule.name}）`);
    } else {
      const keepId = matched[0].id;
      managedDsIds.add(String(keepId));
      managedDsProvider.set(String(keepId), provider);
      await client("PUT", `${dsUrl}/${keepId}`, { ...spec, id: keepId, dataSourceId: keepId }, branchId);
      updatedCount += 1;
      logInfo(`[更新] ${spec.location} -> 数据源 ${keepId}（模块 ${spec.rpcModule.name}）`);
      for (const extra of matched.slice(1)) duplicateDs.push(extra);
    }
  }

  // 删除多余/陈旧数据源：先删其 rpc-modules（级联清理服务/方法/消息），再删数据源本身，避免留下孤儿 rpcModules
  // Apifox 在删除数据源最后一个 rpc-module 时可能级联删除数据源，或上一次同步已删除，再次 DELETE 会返回 404；
  // 清理阶段按「已不存在即已清理」处理，保证 CI 重试与重复执行幂等，不因 404 中断
  const deleteIfPresent = async (urlPath, label) => {
    try {
      await client("DELETE", urlPath, undefined, branchId);
      logInfo(label);
    } catch (err) {
      if (/失败（HTTP 404）/.test(err.message)) {
        logInfo(`${label}（404，已不存在，视为已清理）`);
        return;
      }
      throw err;
    }
  };
  if (prune) {
    const allDs = await listDataSources();
    const allMods = await listRpcModules();
    const toPruneDs = new Map();
    for (const extra of duplicateDs) toPruneDs.set(String(extra.id), extra);
    for (const ds of allDs) {
      if (managedDsIds.has(String(ds.id))) continue;
      if (ds.type !== "FILE" || typeof ds.location !== "string") continue;
      const isDuplicateLocation = desiredLocations.has(ds.location);
      const isStaleManagedLocation = scoped(ds.location) && /^[^/]+\/[^/]+\/[^/]+\.proto$/.test(ds.location);
      if (isDuplicateLocation || isStaleManagedLocation) toPruneDs.set(String(ds.id), ds);
    }

    for (const mod of allMods) {
      const dsId = mod.dataSourceId ? String(mod.dataSourceId) : "";
      if (dsId && toPruneDs.has(dsId)) {
        await deleteIfPresent(
          `/api/v1/projects/${projectId}/rpc-modules/${mod.id}`,
          `[清理模块] 删除待清理数据源的 rpc-module ${mod.id}（${mod.name}）`,
        );
      }
    }
    for (const [dsId, ds] of toPruneDs) {
      await deleteIfPresent(
        `${dsUrl}/${dsId}`,
        `[清理数据源] ${ds.location}（${dsId}）`,
      );
    }

    // 清理孤儿 rpc-modules（dataSourceId 非 0 但数据源已不存在）；手工模块 dataSourceId=0 一律保留
    const remainDs = await listDataSources();
    const validDsIds = new Set(remainDs.map((d) => String(d.id)));
    for (const mod of await listRpcModules()) {
      const dsId = mod.dataSourceId ? String(mod.dataSourceId) : "";
      if (dsId && !validDsIds.has(dsId)) {
        await deleteIfPresent(
          `/api/v1/projects/${projectId}/rpc-modules/${mod.id}`,
          `[清理孤儿模块] 删除 rpc-module ${mod.id}（${mod.name}，原数据源 ${dsId} 已不存在）`,
        );
      }
    }
  } else {
    logInfo("已指定 --no-prune（或 APIFOX_GRPC_DELETE_UNMATCHED_RESOURCES=false），跳过陈旧/孤儿资源清理");
  }

  // 按被调服务分目录：在 GRPC 项目根目录建/复用 spring / gozero / nestjs / fastapi 四个 rpcFolder，并把各 proto 模块归入对应目录
  const listTree = async () => (await client("GET", `/api/v1/projects/${projectId}/api-tree-list`, undefined, branchId)).data || [];
  if (projectType === "GRPC") {
    const folderIdOfNode = (node) => (node.folder && node.folder.id) || Number(String(node.key || "").replace(/^rpcFolder\./, "")) || null;
    const providerFolderIds = new Map();
    const activeProviders = [...new Set(specs.map((s) => s.location.split("/")[0]))].sort();
    let currentTree = await listTree();
    for (const provider of activeProviders) {
      const found = currentTree.find((node) => node.type === "rpcFolder" && node.name === provider && folderIdOfNode(node));
      if (found) {
        providerFolderIds.set(provider, Number(folderIdOfNode(found)));
      } else {
        const created = await client("POST", `/api/v1/projects/${projectId}/api-folders`, { name: provider, type: "grpc", parentId: 0, moduleId: 0 }, branchId);
        const newFolderId = created.data && created.data.id;
        if (!newFolderId) throw new Error(`创建服务目录 ${provider} 未返回文件夹 ID`);
        providerFolderIds.set(provider, Number(newFolderId));
        logInfo(`[新建目录] 服务目录 ${provider}（rpcFolder id=${newFolderId}）`);
      }
    }

    const modsForPlacement = (await listRpcModules()).filter((m) => m.dataSourceId && managedDsIds.has(String(m.dataSourceId)));
    for (const mod of modsForPlacement) {
      const provider = managedDsProvider.get(String(mod.dataSourceId));
      const targetFolderId = providerFolderIds.get(provider);
      if (!targetFolderId) continue;
      const fullMod = (await client("GET", `/api/v1/projects/${projectId}/rpc-modules/${mod.id}`, undefined, branchId)).data || mod;
      if (Number(fullMod.folderId || 0) !== Number(targetFolderId)) {
        await client("PUT", `/api/v1/projects/${projectId}/rpc-modules/${mod.id}`, { ...fullMod, folderId: targetFolderId }, branchId);
      }
    }
  }

  // 回读强校验
  const finalMods = await listRpcModules();
  const finalSvcs = (await client("GET", `/api/v1/projects/${projectId}/rpc-services`, undefined, branchId)).data || [];
  const finalMethods = (await client("GET", `/api/v1/projects/${projectId}/rpc-methods`, undefined, branchId)).data || [];
  const finalMessages = (await client("GET", `/api/v1/projects/${projectId}/rpc-messages`, undefined, branchId)).data || [];

  const managedModIds = new Set(finalMods.filter((m) => m.dataSourceId && managedDsIds.has(String(m.dataSourceId))).map((m) => m.id));
  const mySvcs = finalSvcs.filter((s) => managedModIds.has(s.moduleId));
  const myMethods = finalMethods.filter((m) => managedModIds.has(m.moduleId));
  const msgById = new Map(finalMessages.map((msg) => [msg.id, msg]));

  const errors = [];
  if (managedModIds.size !== specs.length) errors.push(`rpc-modules 数量 ${managedModIds.size} != 期望 ${specs.length}`);
  if (mySvcs.length !== totalServices) errors.push(`rpc-services 数量 ${mySvcs.length} != 期望 ${totalServices}`);
  if (myMethods.length !== expectedMethods.size) errors.push(`rpc-methods 数量 ${myMethods.length} != 期望 ${expectedMethods.size}`);

  const msgPaths = new Set(finalMessages.map((msg) => msg.path));
  const collectRefs = (node, out) => {
    if (!node || typeof node !== "object") return;
    if (typeof node.$ref === "string" && node.$ref.startsWith("#/definitions/")) {
      out.push(node.$ref.slice("#/definitions/".length));
    }
    for (const value of Object.values(node)) collectRefs(value, out);
  };

  const seenPaths = new Set();
  for (const m of myMethods) {
    if (seenPaths.has(m.path)) errors.push(`远端存在重复 RPC 路径: ${m.path}`);
    seenPaths.add(m.path);
    const expected = expectedMethods.get(m.path);
    if (!expected) {
      errors.push(`远端多出非预期 RPC 方法: ${m.path}`);
      continue;
    }
    if (!msgById.has(m.requestId) || !msgById.has(m.responseId)) {
      errors.push(`方法 ${m.path} 的 requestId/responseId 未关联到 rpc-messages`);
      continue;
    }
    const refs = [];
    collectRefs(msgById.get(m.requestId).jsonSchema, refs);
    collectRefs(msgById.get(m.responseId).jsonSchema, refs);
    for (const ref of refs) {
      if (!msgPaths.has(ref)) errors.push(`方法 ${m.path} 存在无法解析的模型引用 #/definitions/${ref}`);
    }
  }
  for (const expectedPath of expectedMethods.keys()) {
    if (!seenPaths.has(expectedPath)) errors.push(`远端缺少 RPC 方法: ${expectedPath}`);
  }

  if (errors.length) {
    for (const err of errors) logError(err);
    throw new Error(`Apifox gRPC 同步后自检未通过（${errors.length} 项错误）`);
  }

  if (projectType === "GRPC") {
    const tree = await listTree();
    const expectedByProvider = new Map();
    for (const spec of specs) {
      const provider = spec.location.split("/")[0];
      if (!expectedByProvider.has(provider)) expectedByProvider.set(provider, new Set());
      expectedByProvider.get(provider).add(spec.rpcModule.name);
    }
    const managedModIdSet = new Set(managedModIds);
    for (const node of tree) {
      if (node.type === "rpcModule" && node.module && managedModIdSet.has(node.module.id)) {
        errors.push(`模块 ${node.name} 仍挂在根目录，未归入对应服务目录`);
      }
    }
    const summaryParts = [];
    for (const [provider, expectedNames] of expectedByProvider) {
      const folderNode = tree.find((node) => node.type === "rpcFolder" && node.name === provider);
      if (!folderNode) {
        errors.push(`目录树缺少服务目录 ${provider}`);
        continue;
      }
      const actualNames = new Set((folderNode.children || []).filter((c) => c.type === "rpcModule").map((c) => c.name));
      if (actualNames.size !== expectedNames.size || [...expectedNames].some((n) => !actualNames.has(n))) {
        errors.push(`服务目录 ${provider} 下模块集合不符：实际 ${actualNames.size} 个，期望 ${expectedNames.size} 个`);
      }
      summaryParts.push(`${provider}(${actualNames.size} 个模块)`);
    }
    if (errors.length) {
      for (const err of errors) logError(err);
      throw new Error(`Apifox 左侧目录树分组建档自检未通过（${errors.length} 项错误）`);
    }
    logInfo(`左侧目录树分组建档确认：根目录服务目录下共 ${[...expectedByProvider.values()].reduce((n, s) => n + s.size, 0)} 个 Proto 模块 -> ${summaryParts.join("、")}`);
  }

  logInfo(`自检通过：项目 ${projectId} 分支 ${branchId} 下共 ${managedModIds.size} 个 gRPC 模块、${mySvcs.length} 个服务、${myMethods.length} 个 RPC 方法（本次新增数据源 ${createdCount}、更新 ${updatedCount}），全部 requestId/responseId 引用完整`);
}

main().catch((err) => {
  logError(err && err.message ? err.message : String(err));
  process.exit(1);
});
