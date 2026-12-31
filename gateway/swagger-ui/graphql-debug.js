(function () {
  "use strict";

  const ports = { spring: 8081, gozero: 8082, nestjs: 8083, fastapi: 8084 };
  const jsonView =
    (typeof window !== "undefined" && window.MixJsonView) ||
    (typeof require === "function" ? require("./json-view.js") : null);

  function endpoint(base, service, mode) {
    if (!service) return new URL(base("/graphql")).href;
    if (!Object.hasOwn(ports, service)) throw new Error("未知子图");
    return mode === "dev"
      ? `http://localhost:${ports[service]}/_graphql`
      : new URL(base(`/internal-proxy/${service}/_graphql`)).href;
  }

  function interpolate(value, getVariable) {
    return value.replace(/{{\s*([\w.-]+)\s*}}/g, (_, key) => {
      const found = getVariable(key);
      if (found === undefined || found === null) throw new Error(`环境变量 ${key} 未设置`);
      return String(found);
    });
  }

  function namedType(type) {
    return type.replace(/[!\[\]]/g, "");
  }

  function example(argument) {
    if (argument.defaultValue !== undefined) return argument.defaultValue;
    if (argument.type.startsWith("[")) return [];
    const name = namedType(argument.type);
    if (name === "Int" || name === "Long" || name === "Float") return 1;
    if (name === "Boolean") return false;
    if (name === "ID") return "1";
    if (argument.name === "tableKey") return "articles";
    return "example";
  }

  function buildQuery(operationName, root, types, selected) {
    const variables = {};
    const declarations = [];
    function render(field, path, depth) {
      const indent = "  ".repeat(depth);
      const args = field.args.filter((arg) => arg.type.endsWith("!") || arg.defaultValue !== undefined)
        .map((arg) => {
          const variable = path.includes(".") ? path.replaceAll(".", "_") + "_" + arg.name : arg.name;
          declarations.push(`$${variable}: ${arg.type}`);
          variables[variable] = example(arg);
          return `${arg.name}: $${variable}`;
        });
      const type = types[namedType(field.type)];
      const children = type?.filter((child) => selected.has(`${path}.${child.name}`))
        .map((child) => render(child, `${path}.${child.name}`, depth + 1));
      const selection = type
        ? ` {\n${children?.join("\n") || indent + "  __typename"}\n${indent}}`
        : "";
      return indent + field.name + (args.length ? `(${args.join(", ")})` : "") + selection;
    }
    const body = render(root, root.name, 1);
    const signature = declarations.length ? `(${declarations.join(", ")})` : "";
    return { query: `query ${operationName}${signature} {\n${body}\n}`, variables };
  }

  function selectedFields(query) {
    const tokens = query.match(/"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|#[^\n]*|\.\.\.|[_A-Za-z]\w*|[!$():{}\[\]@=]/g) ?? [];
    const result = new Set();
    const stack = [];
    let parentheses = 0;
    let field = "";
    let started = false;
    for (let index = 0; index < tokens.length; index++) {
      const token = tokens[index];
      if (token === "(") {
        parentheses++;
      } else if (token === ")") {
        parentheses--;
      } else if (parentheses !== 0) {
        continue;
      } else if (token === "{") {
        started = true;
        if (field) stack.push(field);
        field = "";
      } else if (token === "}") {
        stack.pop();
        field = "";
      } else if (started && /^[_A-Za-z]/.test(token) && tokens[index + 1] !== ":") {
        field = token;
        result.add([...stack, field].join("."));
      }
    }
    return result;
  }

  function formatResponse(content) {
    if (jsonView) return jsonView.format(content);
    try {
      return JSON.stringify(JSON.parse(content), null, 2);
    } catch (error) {
      return content;
    }
  }

  function renderResult(result, statusLine, content) {
    if (!result) return;
    if (jsonView) {
      result.innerHTML = jsonView.escapeHtml(statusLine) + "\n" + jsonView.highlight(content);
    } else {
      result.textContent = `${statusLine}\n${formatResponse(content)}`;
    }
  }

  let initialized = false;
  async function init(options) {
    if (initialized) return;
    initialized = true;
    const find = (id) => document.getElementById(id);
    const scope = find("graphqlScope");
    const list = find("graphqlOperations");
    const query = find("graphqlQuery");
    const vars = find("graphqlVariables");
    const fields = find("graphqlFields");
    const result = find("graphqlResult");
    const copy = find("graphqlCopy");
    const history = find("graphqlHistory");
    const send = find("graphqlSend");
    const historyItems = [];
    let descriptors;
    let curl = "";
    try {
      const response = await fetch("/swagger-ui/graphql-descriptors.json", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      descriptors = await response.json();
    } catch (error) {
      result.textContent = `无法加载 GraphQL 描述符：${error.message}`;
      initialized = false;
      return;
    }

    const schema = () => scope.value ? descriptors.subgraphs[scope.value] : descriptors.publicSchema;
    const operation = () => schema().operations[Number(list.value)];

    function drawFields() {
      const selected = selectedFields(query.value);
      const root = schema().queryFields.find((field) => selected.has(field.name));
      fields.replaceChildren();
      if (!root) return;
      function row(field, parts, parent) {
        const path = [...parts, field.name];
        const key = path.join(".");
        const label = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        check.checked = parts.length === 0 || selected.has(key);
        check.disabled = parts.length === 0;
        const group = document.createElement("div");
        group.style.paddingInlineStart = parts.length ? "1em" : "0";
        label.append(check, ` ${field.name} · ${field.type}`);
        group.append(label);
        parent.append(group);
        check.addEventListener("change", () => {
          if (check.checked) path.forEach((_, index) => selected.add(path.slice(0, index + 1).join(".")));
          else for (const item of selected) {
            if (item === key || item.startsWith(key + ".")) selected.delete(item);
          }
          const previous = JSON.parse(vars.value || "{}");
          const generated = buildQuery(operation().operationName, root, schema().types, selected);
          for (const key of Object.keys(generated.variables)) {
            if (Object.hasOwn(previous, key)) generated.variables[key] = previous[key];
          }
          query.value = generated.query;
          vars.value = JSON.stringify(generated.variables, null, 2);
          drawFields();
        });
        if (parts.length < 4) {
          const children = schema().types[namedType(field.type)] ?? [];
          children.forEach((child) => row(child, path, group));
        }
      }
      row(root, [], fields);
    }

    function loadOperation() {
      const current = operation();
      query.value = current.query;
      vars.value = JSON.stringify(current.variables, null, 2);
      drawFields();
    }

    function loadScope() {
      options.onScope(Boolean(scope.value));
      list.replaceChildren(...schema().operations.map((item, index) => new Option(item.operationName, index)));
      loadOperation();
    }

    scope.onchange = loadScope;
    list.onchange = loadOperation;
    query.onchange = drawFields;
    copy.onclick = async () => {
      if (curl) await navigator.clipboard.writeText(curl);
    };
    history.onchange = () => {
      const item = historyItems[Number(history.value)];
      if (!item) return;
      scope.value = item.service;
      loadScope();
      list.value = item.index;
      query.value = item.query;
      vars.value = item.variables;
      drawFields();
    };
    send.onclick = async () => {
      send.disabled = true;
      const start = performance.now();
      try {
        const service = scope.value;
        const mode = options.mode();
        const url = endpoint(options.base, service, mode);
        copy.title = url;
        const headers = { "Content-Type": "application/json" };
        const safeHeaders = { ...headers };
        if (!service || mode !== "dev") {
          headers.Authorization = `Bearer ${options.gatewayToken().replace(/^Bearer\s+/i, "")}`;
          safeHeaders.Authorization = "Bearer {{devToken}}";
        }
        if (service) {
          headers["X-Internal-Token"] = `Bearer ${options.internalToken().replace(/^Bearer\s+/i, "")}`;
          safeHeaders["X-Internal-Token"] = "Bearer {{graphqlInternalToken}}";
          if (mode === "dev") {
            headers["X-User-Id"] = options.variable("userId") || options.variable("user_id") || "1";
            safeHeaders["X-User-Id"] = headers["X-User-Id"];
          }
        }
        const body = JSON.stringify({
          query: interpolate(query.value, options.variable),
          variables: JSON.parse(interpolate(vars.value, options.variable) || "{}"),
          operationName: operation().operationName,
        });
        const quote = (value) => "'" + value.replaceAll("'", "'\\''") + "'";
        curl = `curl -X POST ${quote(url)} ${Object.entries(safeHeaders)
          .map(([key, value]) => `-H ${quote(key + ": " + value)}`).join(" ")} --data-raw ${quote(body)}`;
        const response = await fetch(url, { method: "POST", headers, body, signal: AbortSignal.timeout(30000) });
        const content = await response.text();
        renderResult(result, `HTTP ${response.status} · ${Math.round(performance.now() - start)} ms`, content);
        historyItems.unshift({ service, index: list.value, query: query.value, variables: vars.value, name: operation().operationName });
        if (historyItems.length > 20) historyItems.pop();
        history.replaceChildren(new Option("请求历史", ""), ...historyItems.map((item, index) => new Option(item.name, index)));
      } catch (error) {
        result.textContent = error.message;
      } finally {
        send.disabled = false;
      }
    };
    loadScope();
  }

  const api = { init, endpoint, interpolate, buildQuery, selectedFields, formatResponse };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.MixGraphqlDebug = api;
})();
