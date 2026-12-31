import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const root = fileURLToPath(new URL("../../", import.meta.url));
const require = createRequire(join(root, "nestjs/package.json"));
const { composeServices } = require("@apollo/composition");
const { Supergraph } = require("@apollo/federation-internals");
const { buildSubgraphSchema } = require("@apollo/subgraph");
const { getNamedType, isObjectType, isNonNullType, isListType, parse, print, validate } = require("graphql");
const prettier = require("prettier");

const read = (file) => readFileSync(join(root, file), "utf8");
const localPython = join(root, process.platform === "win32"
  ? "fastapi/.venv/Scripts/python.exe"
  : "fastapi/.venv/bin/python");
const python = process.env.GRAPHQL_PYTHON || (existsSync(localPython) ? localPython : "python");
const fastapi = execFileSync(python, ["-c", "from app.internal.graphql import schema; print(schema.as_str())"], {
  cwd: join(root, "fastapi"),
  encoding: "utf8",
});
const nestjs = read("nestjs/src/module/business/tableSettings/tableSettings.schema.ts").split("\`")[1];

const inputs = {
  spring: read("spring/src/main/resources/graphql/query.graphqls"),
  gozero: read("gozero/app/internal/graphql/schema/query.graphqls"),
  nestjs,
  fastapi: fastapi.replace(/^\s*_service: _Service!\s*$/m, "").replace(/^scalar _Any\s*$/m, "")
    .replace(/^type _Service\s*\{[^}]*\}/m, ""),
};
const definitions = Object.entries(inputs).map(([name, sdl]) => ({
  name,
  url: `http://${name}/_graphql`,
  typeDefs: parse(sdl),
}));
const result = composeServices(definitions);
if (result.errors?.length) {
  throw new AggregateError(result.errors, "GraphQL supergraph composition failed");
}
const publicSchema = Supergraph.build(result.supergraphSdl).apiSchema().toGraphQLJSSchema();
const operations = JSON.parse(read("scripts/codegen/graphql-operations.json"));

function responseSchema(type, selection, fragments) {
  const nullable = !isNonNullType(type);
  const value = nullable ? type : type.ofType;
  const jsonType = (name) => nullable ? [name, "null"] : name;
  if (isListType(value)) {
    return { type: jsonType("array"), items: responseSchema(value.ofType, selection, fragments) };
  }
  if (isObjectType(value)) {
    const properties = {};
    for (const item of selection?.selections ?? []) {
      if (item.kind !== "Field") {
        const nested = item.selectionSet ?? fragments.get(item.name.value);
        Object.assign(properties, responseSchema(value, nested, fragments).properties);
        continue;
      }
      const name = item.name.value;
      const field = value.getFields()[name];
      properties[item.alias?.value ?? name] = name === "__typename"
        ? { type: "string" }
        : field ? responseSchema(field.type, item.selectionSet, fragments) : {};
    }
    return { type: jsonType("object"), properties };
  }
  if (value.name === "JSON") return {};
  const scalars = { Boolean: "boolean", Int: "integer", Long: "integer", Float: "number" };
  return { type: jsonType(scalars[value.name] ?? "string") };
}

function operationResponse(schema, ast) {
  const fragments = new Map(ast.definitions.filter((definition) => definition.kind === "FragmentDefinition")
    .map((definition) => [definition.name.value, definition.selectionSet]));
  const query = ast.definitions.find((definition) => definition.kind === "OperationDefinition");
  return {
    ...responseSchema(schema.getQueryType(), query.selectionSet, fragments),
    type: ["object", "null"],
  };
}

for (const operation of operations) {
  const ast = parse(operation.query);
  const failures = validate(publicSchema, ast);
  if (failures.length) {
    throw new AggregateError(failures, `Invalid operation ${operation.operationName}`);
  }
  operation.query = print(ast);
  operation.responseSchema = operationResponse(publicSchema, ast);
}

function fields(object) {
  return Object.values(object.getFields())
    .filter((field) => !field.name.startsWith("_"))
    .map((field) => ({
      name: field.name,
      type: String(field.type),
      description: field.description,
      args: field.args.map((arg) => ({
        name: arg.name, type: String(arg.type), defaultValue: arg.defaultValue,
      })),
    }));
}

function describe(schema) {
  const query = schema.getQueryType();
  return {
    queryFields: fields(query),
    types: Object.fromEntries(Object.values(schema.getTypeMap())
      .filter((type) => isObjectType(type) && !type.name.startsWith("_"))
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((type) => [type.name, fields(type)])),
  };
}

function exampleValue(type) {
  if (isNonNullType(type)) return exampleValue(type.ofType);
  if (isListType(type)) return [];
  if (type.name === "Int" || type.name === "Long") return 1;
  if (type.name === "Boolean") return false;
  return type.name === "ID" ? "1" : "example";
}

function exampleSelection(type, depth = 2) {
  const named = getNamedType(type);
  if (!isObjectType(named)) return "";
  const available = Object.values(named.getFields()).filter((field) =>
    !field.name.startsWith("_") &&
    field.args.every((arg) => !isNonNullType(arg.type) || arg.defaultValue !== undefined));
  const selected = available
    .filter((field) => !isObjectType(getNamedType(field.type)) || depth > 0)
    .map((field) => field.name + exampleSelection(field.type, depth - 1));
  return ` { ${selected.length ? selected.join(" ") : "__typename"} }`;
}

function buildExamples(schema, service) {
  return Object.values(schema.getQueryType().getFields())
    .filter((field) => !field.name.startsWith("_"))
    .map((field) => {
      const operationName = service + field.name[0].toUpperCase() + field.name.slice(1) + "Query";
      const vars = field.args.filter((arg) => isNonNullType(arg.type) && arg.defaultValue === undefined);
      const declare = vars.map((arg) => `$${arg.name}: ${arg.type}`).join(", ");
      const args = vars.map((arg) => `${arg.name}: $${arg.name}`).join(", ");
      const selection = exampleSelection(field.type);
      const ast = parse(`query ${operationName}${declare ? `(${declare})` : ""} { ${field.name}${args ? `(${args})` : ""}${selection} }`);
      const failures = validate(schema, ast);
      if (failures.length) {
        throw new AggregateError(failures, `Invalid operation ${operationName}`);
      }
      const query = print(ast);
      return {
        operationName,
        query,
        variables: Object.fromEntries(vars.map((arg) => [arg.name, exampleValue(arg.type)])),
        responseSchema: operationResponse(schema, ast),
      };
    });
}

const subgraphs = Object.fromEntries(definitions.map(({ name, typeDefs }) => {
  const schema = buildSubgraphSchema([{ typeDefs }]);
  return [name, { ...describe(schema), operations: buildExamples(schema, name) }];
}));
const generated = "nestjs/src/module/common/graphqlGateway/supergraph.generated.ts";
const operationRows = operations.map(({ operationName, query }) => {
  const rootField = parse(query).definitions[0].selectionSet.selections[0].name.value;
  return `  ${operationName}: "${rootField}",`;
});
const source =
  "// Generated by scripts/codegen/gen-graphql-supergraph.mjs. DO NOT EDIT.\n"
  + "export const operationRoots: Readonly<Record<string, string>> = {\n" + operationRows.join("\n") + "\n};\n\n"
  + "export const supergraphSdl =\n  " + JSON.stringify(result.supergraphSdl) + ";\n";
const generatedPath = join(root, generated);
writeFileSync(generatedPath, await prettier.format(source, {
  ...await prettier.resolveConfig(generatedPath),
  filepath: generatedPath,
}));
writeFileSync(join(root, "gateway/swagger-ui/graphql-descriptors.json"),
  JSON.stringify({ publicSchema: { ...describe(publicSchema), operations }, subgraphs }, null, 2) + "\n");
