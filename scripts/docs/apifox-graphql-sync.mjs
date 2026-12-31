import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const env = join(root, ".env");
if (existsSync(env)) process.loadEnvFile(env);
const args = process.argv.slice(2);
const scopes = ["public", "spring", "gozero", "nestjs", "fastapi"];
const selectedScopes = new Set();
const flags = new Set();
const overrides = new Map();
while (args.length) {
  const arg = args.shift();
  if (["--project", "--branch"].includes(arg)) {
    const value = args.shift();
    if (!value || value.startsWith("--")) throw new Error(`${arg} 缺少参数值`);
    overrides.set(arg, value);
  } else if (scopes.includes(arg)) {
    selectedScopes.add(arg);
  } else if (["--dry-run", "--prune", "--check", "--has-folder"].includes(arg)) {
    flags.add(arg);
  } else {
    throw new Error(`不支持的 GraphQL 同步参数：${arg}`);
  }
}
const included = (scope) => selectedScopes.size === 0 || selectedScopes.has(scope);
const dryRun = flags.has("--dry-run");
const check = flags.has("--check");
if (check && (dryRun || flags.has("--prune"))) throw new Error("--check 不能与写入或预演参数一起使用");
const token = process.env.APIFOX_ACCESS_TOKEN?.trim();
const project = overrides.get("--project") ?? process.env.APIFOX_PROJECT_ID?.trim();
const branch = overrides.get("--branch") ?? process.env.APIFOX_BRANCH_ID?.trim();
const descriptors = JSON.parse(readFileSync(join(root, "gateway/swagger-ui/graphql-descriptors.json"), "utf8"));

const windowsCli = process.platform === "win32"
  ? process.env.PATH?.split(delimiter)
    .map((directory) => join(directory.replaceAll('"', ""), "node_modules/apifox-cli/bin/cli.js"))
    .find(existsSync)
  : undefined;
const binary = windowsCli ? process.execPath : "apifox";
const prefix = windowsCli ? [windowsCli] : [];
const baseArgs = ["--project", project, "--access-token", token, ...(branch ? ["--branch", branch] : [])];

function cli(command, authenticated = false) {
  const result = spawnSync(binary, [...prefix, ...command, ...(authenticated ? baseArgs : [])], {
    encoding: "utf8",
    windowsHide: true,
    timeout: 45000,
    maxBuffer: 16 * 1024 * 1024,
  });
  let resultJson;
  try {
    resultJson = JSON.parse(result.stdout);
  } catch {
    throw new Error(`Apifox CLI ${command.slice(0, 2).join(" ")} 无法读取 JSON（${result.error?.code ?? result.status}）`);
  }
  if (result.status !== 0 || resultJson.success !== true) {
    const detail = String(resultJson.message ?? resultJson.error?.message ?? resultJson.error ?? result.status);
    throw new Error(`Apifox CLI ${command.slice(0, 2).join(" ")} 失败：${token ? detail.replaceAll(token, "[已隐藏]") : detail}`);
  }
  return resultJson.data;
}

function list(data) {
  const entries = Array.isArray(data) ? data : data?.items ?? data?.list ?? data?.folders ?? data?.endpoints;
  if (!Array.isArray(entries)) {
    throw new Error("Apifox CLI 返回的目录或接口清单格式无法识别");
  }
  return entries;
}

function folders(parentId) {
  return list(cli(["folder", "list", "--type", "endpoint", "--folder-id", String(parentId)], true))
    .filter((folder) => Number(folder.parentId ?? 0) === parentId);
}

if (!dryRun && (!token || !project)) {
  throw new Error("请配置 APIFOX_PROJECT_ID 与 APIFOX_ACCESS_TOKEN");
}

if (flags.has("--has-folder")) {
  if (process.env.APIFOX_FOLDER_GRAPHQL || folders(0).some((folder) => folder.name === "GraphQL")) {
    process.stdout.write("yes");
  } else {
    process.stdout.write("no");
  }
  process.exit(0);
}

const temp = mkdtempSync(join(tmpdir(), "mix-apifox-graphql-"));
const file = join(temp, "payload.json");
function submit(schema, payload, command) {
  writeFileSync(file, JSON.stringify(payload, null, 2), { mode: 0o600 });
  cli(["cli-schema", "validate", schema, "--file", file]);
  return command && !dryRun ? cli([...command, "--file", file], true) : undefined;
}

function ensureFolder(name, parentId) {
  const payload = { type: "endpoint", name, parentId };
  if (dryRun) {
    submit("folder-create", payload);
    return 1;
  }
  const candidates = folders(parentId).filter((folder) => folder.name === name);
  if (candidates.length > 1) throw new Error(`发现重名目录：${name}`);
  if (check && candidates.length !== 1) throw new Error(`未找到 GraphQL 目录：${name}`);
  return Number(candidates[0]?.id
    ?? submit("folder-create", payload, ["folder", "create", "--type", "endpoint"])?.id);
}

function makePayload(operation, folderId, service) {
  const header = (name, example) => ({ id: name + "#0", name, example, required: true, type: "string" });
  const headers = [header("Authorization", "Bearer {{devToken}}")];
  if (service) headers.push(header("X-Internal-Token", "Bearer {{graphqlInternalToken}}"));
  return {
    type: "http",
    method: "post",
    path: service ? `/internal-proxy/${service}/_graphql` : "/graphql",
    name: operation.operationName,
    folderId,
    status: "released",
    description: `<!-- mix-graphql -->\nGraphQL 查询 \`${operation.operationName}\`，由 ${service ?? "联邦网关"}执行。`,
    tags: ["GraphQL"],
    parameters: { header: headers },
    requestBody: {
      type: "graphql",
      graphql: { query: operation.query, variables: JSON.stringify(operation.variables, null, 2) },
    },
    responses: [{
      name: "GraphQL 响应",
      code: 200,
      contentType: "json",
      jsonSchema: {
        type: "object",
        properties: {
          data: operation.responseSchema,
          errors: {
            type: "array",
            items: {
              type: "object",
              required: ["message"],
              properties: {
                message: { type: "string" },
                path: { type: "array", items: { type: ["string", "integer"] } },
                extensions: { type: "object" },
              },
            },
          },
        },
      },
    }],
  };
}

function verify(existing, payload) {
  const body = existing.requestBody;
  const observedData = existing.responses?.find((response) => response.name === "GraphQL 响应")
    ?.jsonSchema?.properties?.data?.properties;
  const expectedFields = Object.keys(payload.responses[0].jsonSchema.properties.data.properties);
  if (
    existing.path !== payload.path ||
    Number(existing.folderId) !== payload.folderId ||
    body?.type !== "graphql" ||
    body.graphql?.query !== payload.requestBody.graphql.query ||
    JSON.stringify(JSON.parse(body.graphql?.variables ?? "null")) !==
      JSON.stringify(JSON.parse(payload.requestBody.graphql.variables)) ||
    !expectedFields.every((field) => observedData && Object.hasOwn(observedData, field))
  ) {
    throw new Error(`Apifox GraphQL 接口回读不一致：${payload.name}`);
  }
}

let updatableFields;
let responsibleId;
const autoMaintainer = !["false", "0", "no", "off"].includes(
  process.env.APIFOX_MAINTAINER_AUTO?.trim().toLowerCase(),
);

function sync(folderId, operations, service) {
  if (!Number.isSafeInteger(folderId) || folderId <= 0) throw new Error("Apifox 未返回有效目录 ID");
  const current = dryRun ? [] : list(cli(["endpoint", "list", "--folder-id", String(folderId)], true));
  const names = new Set(operations.map((operation) => operation.operationName));
  for (const operation of operations) {
    const payload = makePayload(operation, folderId, service);
    const matches = current.filter((endpoint) => endpoint.name === payload.name && endpoint.path === payload.path);
    if (matches.length > 1) throw new Error(`发现重名接口：${payload.name}`);
    const id = matches[0]?.id;
    if (id) {
      const existing = cli(["endpoint", "get", String(id)], true);
      if (!existing.description?.includes("<!-- mix-graphql -->")) {
        throw new Error(`接口已由其他来源管理：${payload.name}`);
      }
      if (check) {
        verify(existing, payload);
        continue;
      }
      const managedResponse = existing.responses?.find((response) => response.name === "GraphQL 响应");
      if (managedResponse?.id) payload.responses[0].id = managedResponse.id;
      payload.responses.push(...(existing.responses ?? []).filter((response) => response !== managedResponse));
      updatableFields ??= Object.keys(cli(["cli-schema", "get", "endpoint-update"]).properties);
      for (const key of updatableFields) {
        if (!Object.hasOwn(payload, key) && existing[key] !== undefined) payload[key] = existing[key];
      }
      submit("endpoint-update", payload, ["endpoint", "update", String(id)]);
      verify(cli(["endpoint", "get", String(id)], true), payload);
    } else {
      if (check) throw new Error(`Apifox 缺少 GraphQL 接口：${payload.name}`);
      if (dryRun) {
        submit("endpoint-update", payload);
      } else if (autoMaintainer) {
        responsibleId ??= cli(["auth", "whoami", "--access-token", token]).id;
        if (Number.isSafeInteger(responsibleId) && responsibleId > 0) {
          payload.responsibleId = responsibleId;
        }
      }
      const created = submit("endpoint-create", payload, ["endpoint", "create"]);
      if (!dryRun && !created?.id) throw new Error(`Apifox 未返回接口 ID：${payload.name}`);
      if (created?.id) verify(cli(["endpoint", "get", String(created.id)], true), payload);
    }
  }
  if (!dryRun && flags.has("--prune")) {
    for (const endpoint of current.filter((item) => !names.has(item.name))) {
      const existing = cli(["endpoint", "get", String(endpoint.id)], true);
      if (Number(existing.folderId) === folderId && existing.description?.includes("<!-- mix-graphql -->")
          && existing.path === (service ? `/internal-proxy/${service}/_graphql` : "/graphql")) {
        cli(["endpoint", "delete", String(endpoint.id)], true);
      }
    }
  }
}

try {
  const configured = Number(process.env.APIFOX_FOLDER_GRAPHQL);
  if (!dryRun && configured && !folders(0).some((folder) => Number(folder.id) === configured && folder.name === "GraphQL")) {
    throw new Error("APIFOX_FOLDER_GRAPHQL 必须指向顶层 GraphQL 目录");
  }
  const top = configured && !dryRun ? configured : ensureFolder("GraphQL", 0);
  if (included("public")) {
    sync(ensureFolder("对外聚合查询", top), descriptors.publicSchema.operations);
  }
  if (Object.keys(descriptors.subgraphs).some(included)) {
    const internal = ensureFolder("内部子图", top);
    for (const [service, schema] of Object.entries(descriptors.subgraphs)) {
      if (included(service)) {
        sync(ensureFolder(service, internal), schema.operations, service);
      }
    }
  }
  console.log(dryRun ? "GraphQL Apifox payload 校验通过"
    : check ? "GraphQL Apifox 接口回读通过" : "GraphQL Apifox 同步与回读通过");
} finally {
  rmSync(file, { force: true });
  rmdirSync(temp);
}
