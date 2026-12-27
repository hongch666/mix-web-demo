/**
 * OpenAPI 3.x → Markdown 导出器（浏览器端，无依赖）
 *
 * 输入是已经加载好的规范对象，输出一份可直接发给前端的 Markdown 文档；
 * 不读取任何预生成文件，内容完全来自当前 Swagger 页面加载的 /swagger/*.json
 * 导出结构按「服务 → 模块（OpenAPI tag）→ 接口」三级分层
 *
 * 用法：
 *   var markdown = SwaggerMarkdownExport.build([
 *     { name: "Spring 服务", spec: specObject }
 *   ]);
 */
(function (root) {
  "use strict";

  var METHODS = ["get", "post", "put", "patch", "delete", "head", "options"];
  var MAX_DEPTH = 3;
  var UNTAGGED_MODULE = "未分组";

  // 公共请求头在展示层的声明，不写回仓库里的 OpenAPI 产物，避免 Apifox 侧重复定义
  var COMMON_HEADERS = [
    {
      name: "Authorization",
      description:
        "用户登录令牌，格式 Bearer <token>；网关 Swagger 调试时自动使用环境变量 {{devToken}}（登录/刷新响应自动写入；别名 {{token}}）",
    },
    {
      name: "X-Internal-Token",
      description:
        "服务间调用令牌，格式 Bearer <token>；网关 Swagger 调试时自动使用环境变量 {{internalToken}}（手动粘贴 ./mix token 生成值）",
    },
    {
      name: "X-User-Id",
      description: "用户 ID，网关校验通过后注入，调用方无需传",
    },
    {
      name: "X-Username",
      description: "用户名，网关校验通过后注入，调用方无需传",
    },
    {
      name: "X-Session-Id",
      description: "会话 ID，网关校验通过后注入，调用方无需传",
    },
  ];

  // 给规范注入展示用的 securitySchemes，方便在 Swagger UI 与导出文档中看到公共请求头
  function injectSecurity(spec) {
    if (!isObject(spec)) {
      return spec;
    }
    var enhanced = Object.assign({}, spec);
    var components = Object.assign({}, spec.components || {});
    var schemes = Object.assign({}, components.securitySchemes || {});
    COMMON_HEADERS.forEach(function (header) {
      schemes[header.name] = {
        type: "apiKey",
        in: "header",
        name: header.name,
        description: header.description,
      };
    });
    components.securitySchemes = schemes;
    enhanced.components = components;
    return enhanced;
  }

  function isObject(value) {
    return value && typeof value === "object" && !Array.isArray(value);
  }

  function refName(schema) {
    if (
      isObject(schema) &&
      typeof schema.$ref === "string" &&
      schema.$ref.indexOf("#/components/schemas/") === 0
    ) {
      return schema.$ref.split("/").pop();
    }
    return null;
  }

  function mergeAllOf(schema, spec, seen) {
    if (!schema || !Array.isArray(schema.allOf)) {
      return schema || {};
    }
    var merged = { type: "object", properties: {}, required: [] };
    schema.allOf.forEach(function (item) {
      var part = resolveRef(item, spec, seen);
      if (isObject(part.properties)) {
        Object.keys(part.properties).forEach(function (key) {
          merged.properties[key] = part.properties[key];
        });
      }
      if (Array.isArray(part.required)) {
        merged.required = merged.required.concat(part.required);
      }
      if (part.description && !merged.description) {
        merged.description = part.description;
      }
    });
    if (schema.description) {
      merged.description = schema.description;
    }
    return merged;
  }

  function resolveRef(schema, spec, seen) {
    seen = seen || [];
    var name = refName(schema);
    if (!name) {
      return schema || {};
    }
    if (seen.indexOf(name) >= 0) {
      return { type: "object", description: "（递归引用）" };
    }
    var schemas = (spec.components || {}).schemas || {};
    var target = schemas[name];
    if (!isObject(target)) {
      return {};
    }
    return mergeAllOf(target, spec, seen.concat([name]));
  }

  function isNullable(schema) {
    if (!isObject(schema)) {
      return false;
    }
    if (schema.nullable === true) {
      return true;
    }
    if (schema.type === "null") {
      return true;
    }
    if (Array.isArray(schema.type) && schema.type.indexOf("null") >= 0) {
      return true;
    }
    var variants = schema.anyOf || schema.oneOf || [];
    for (var i = 0; i < variants.length; i += 1) {
      if (isObject(variants[i]) && variants[i].type === "null") {
        return true;
      }
    }
    return false;
  }

  function typeLabel(schema, spec, seen) {
    if (!isObject(schema)) {
      return "any";
    }
    seen = seen || [];

    var name = refName(schema);
    if (name) {
      var resolved = resolveRef(schema, spec, seen);
      if (resolved.type === "object" || resolved.properties) {
        return "`" + name + "`（对象）";
      }
      return "`" + name + "`";
    }

    if (Array.isArray(schema.anyOf) || Array.isArray(schema.oneOf)) {
      var labels = (schema.anyOf || schema.oneOf)
        .map(function (item) {
          return typeLabel(item, spec, seen);
        })
        .filter(function (label) {
          return label !== "null";
        });
      return unique(labels).join(" / ") || "any";
    }

    if (Array.isArray(schema.type)) {
      var filtered = schema.type.filter(function (item) {
        return item !== "null";
      });
      return unique(filtered).join(" / ") || "any";
    }

    if (schema.type === "array") {
      return "array<" + typeLabel(schema.items || {}, spec, seen) + ">";
    }
    if (isObject(schema.additionalProperties)) {
      return "object<string, " + typeLabel(schema.additionalProperties, spec, seen) + ">";
    }
    if (schema.type === "object" || schema.properties) {
      return "object";
    }
    var base = schema.type || "any";
    return schema.format ? base + "(" + schema.format + ")" : base;
  }

  function unique(list) {
    return list.filter(function (item, index) {
      return list.indexOf(item) === index;
    });
  }

  function escapeCell(text) {
    return String(text == null ? "" : text)
      .replace(/\r?\n/g, " ")
      .replace(/\|/g, "\\|")
      .trim();
  }

  function describeField(schema, resolved, spec, seen) {
    var parts = [];
    var description = (resolved && resolved.description) || (schema && schema.description) || "";
    description = escapeCell(description);
    if (description) {
      parts.push(description);
    }
    var enums = (resolved && resolved.enum) || (schema && schema.enum);
    if (Array.isArray(enums) && enums.length) {
      parts.push(
        "可选值：" +
          enums
            .slice(0, 10)
            .map(function (item) {
              return "`" + item + "`";
            })
            .join("、"),
      );
    }
    if (resolved && resolved.default !== undefined) {
      parts.push("默认 `" + resolved.default + "`");
    }
    if (isNullable(schema) || isNullable(resolved)) {
      parts.push("可为空");
    }
    return parts.join("；");
  }

  function flattenFields(schema, spec, prefix, depth, seen) {
    if (depth > MAX_DEPTH) {
      return [];
    }
    prefix = prefix || "";
    depth = depth || 0;
    seen = seen || [];

    var name = refName(schema);
    if (name) {
      if (seen.indexOf(name) >= 0) {
        return [];
      }
      schema = resolveRef(schema, spec, seen);
      seen = seen.concat([name]);
    }
    if (!isObject(schema)) {
      return [];
    }
    schema = mergeAllOf(schema, spec, seen);
    var properties = schema.properties || {};
    var required = schema.required || [];
    var rows = [];

    Object.keys(properties).forEach(function (fieldName) {
      var fieldSchema = isObject(properties[fieldName]) ? properties[fieldName] : {};
      var resolved = resolveRef(fieldSchema, spec, seen);
      rows.push([
        "`" + prefix + fieldName + "`",
        typeLabel(fieldSchema, spec, seen),
        required.indexOf(fieldName) >= 0 ? "是" : "否",
        describeField(fieldSchema, resolved, spec, seen),
      ]);

      var nested = resolved;
      var nestedPrefix = prefix + fieldName + ".";
      if (resolved.type === "array") {
        var itemsName = refName(resolved.items);
        if (itemsName && seen.indexOf(itemsName) >= 0) {
          return;
        }
        nested = resolveRef(resolved.items || {}, spec, seen);
        nestedPrefix = prefix + fieldName + "[].";
      }
      if (isObject(nested.properties) && Object.keys(nested.properties).length) {
        rows = rows.concat(flattenFields(nested, spec, nestedPrefix, depth + 1, seen));
      }
    });
    return rows;
  }

  function exampleValue(schema, spec, depth, seen) {
    depth = depth || 0;
    seen = seen || [];
    if (depth > 4 || !isObject(schema)) {
      return null;
    }
    if (schema.example !== undefined) {
      return schema.example;
    }
    if (Array.isArray(schema.examples) && schema.examples.length) {
      return schema.examples[0];
    }

    var name = refName(schema);
    if (name) {
      if (seen.indexOf(name) >= 0) {
        return {};
      }
      return exampleValue(resolveRef(schema, spec, seen), spec, depth, seen.concat([name]));
    }
    if (Array.isArray(schema.allOf)) {
      return exampleValue(mergeAllOf(schema, spec, seen), spec, depth, seen);
    }
    if (Array.isArray(schema.anyOf) || Array.isArray(schema.oneOf)) {
      var variants = (schema.anyOf || schema.oneOf).filter(function (item) {
        return typeLabel(item, spec) !== "null";
      });
      return variants.length ? exampleValue(variants[0], spec, depth, seen) : null;
    }
    if (Array.isArray(schema.enum) && schema.enum.length) {
      return schema.enum[0];
    }

    var rawType = schema.type;
    if (Array.isArray(rawType)) {
      rawType = rawType.filter(function (item) {
        return item !== "null";
      })[0] || "null";
    }
    if (rawType === "object" || schema.properties) {
      var result = {};
      Object.keys(schema.properties || {})
        .slice(0, 12)
        .forEach(function (key) {
          result[key] = exampleValue(schema.properties[key], spec, depth + 1, seen);
        });
      return result;
    }
    if (rawType === "array") {
      return [exampleValue(schema.items || {}, spec, depth + 1, seen)];
    }
    if (rawType === "integer") {
      return 0;
    }
    if (rawType === "number") {
      return 0.0;
    }
    if (rawType === "boolean") {
      return true;
    }
    if (rawType === "null") {
      return null;
    }
    if (schema.format === "date-time") {
      return "2026-01-01T00:00:00Z";
    }
    if (schema.format === "date") {
      return "2026-01-01";
    }
    return "string";
  }

  function table(headers, rows) {
    var lines = [
      "| " + headers.join(" | ") + " |",
      "| " + headers.map(function () { return "---"; }).join(" | ") + " |",
    ];
    rows.forEach(function (row) {
      lines.push(
        "| " +
          row
            .map(function (cell) {
              var text = escapeCell(cell);
              return text || "-";
            })
            .join(" | ") +
          " |",
      );
    });
    return lines;
  }

  function pushTable(lines, headers, rows) {
    table(headers, rows).forEach(function (line) {
      lines.push(line);
    });
    lines.push("");
  }

  function collectOperations(spec) {
    var paths = (spec && spec.paths) || {};
    var operations = [];
    Object.keys(paths).forEach(function (path) {
      METHODS.forEach(function (method) {
        if (isObject(paths[path]) && isObject(paths[path][method])) {
          operations.push({ path: path, method: method, operation: paths[path][method] });
        }
      });
    });
    return operations;
  }

  function normalizeTagName(name) {
    return typeof name === "string" ? name.trim() : "";
  }

  // 按接口首个 tag 归入模块，模块顺序优先跟随规范顶层 tags，未声明的 tag 与未分组排在后面
  function groupOperationsByModule(spec, operations) {
    var descriptions = {};
    var declaredOrder = [];
    (spec.tags || []).forEach(function (tag) {
      if (!isObject(tag)) {
        return;
      }
      var name = normalizeTagName(tag.name);
      if (!name) {
        return;
      }
      if (declaredOrder.indexOf(name) < 0) {
        declaredOrder.push(name);
      }
      if (!descriptions[name] && tag.description) {
        descriptions[name] = tag.description;
      }
    });

    var grouped = {};
    var extraOrder = [];
    operations.forEach(function (item) {
      var tags = (item.operation.tags || [])
        .map(normalizeTagName)
        .filter(function (name) {
          return name;
        });
      var moduleName = tags.length ? tags[0] : UNTAGGED_MODULE;
      if (!grouped[moduleName]) {
        grouped[moduleName] = [];
        if (moduleName !== UNTAGGED_MODULE && declaredOrder.indexOf(moduleName) < 0) {
          extraOrder.push(moduleName);
        }
      }
      grouped[moduleName].push(item);
    });

    var order = declaredOrder.filter(function (name) {
      return grouped[name] && grouped[name].length;
    });
    order = order.concat(extraOrder);
    if (grouped[UNTAGGED_MODULE] && grouped[UNTAGGED_MODULE].length) {
      order.push(UNTAGGED_MODULE);
    }

    return order.map(function (name) {
      return {
        name: name,
        description: descriptions[name] || "",
        operations: grouped[name],
      };
    });
  }

  function collectModules(spec) {
    return groupOperationsByModule(spec || {}, collectOperations(spec || {}));
  }

  function renderOperation(serviceName, path, method, operation, spec) {
    var lines = ["##### `" + method.toUpperCase() + " " + path + "`", ""];
    var summary = (operation.summary || "").trim();
    var description = (operation.description || "").trim();

    if (summary) {
      lines.push("**" + escapeCell(summary) + "**", "");
    }
    if (description) {
      description.split(/\n{2,}/).forEach(function (paragraph) {
        var text = paragraph.trim();
        if (text) {
          lines.push(text, "");
        }
      });
    }

    pushTable(lines, ["项目", "值"], [
      ["方法与路径", "`" + method.toUpperCase() + "` `" + path + "`"],
      ["接口分组", (operation.tags || []).join("、") || "-"],
      ["所属服务", serviceName],
    ]);

    var parameters = (operation.parameters || []).filter(isObject);
    [
      ["路径参数", parameters.filter(function (item) { return item.in === "path"; })],
      ["查询参数", parameters.filter(function (item) { return item.in === "query"; })],
      ["请求头参数", parameters.filter(function (item) { return item.in === "header"; })],
    ].forEach(function (group) {
      if (!group[1].length) {
        return;
      }
      var rows = group[1].map(function (item) {
        var schema = item.schema || {};
        return [
          "`" + item.name + "`",
          typeLabel(schema, spec),
          item.required ? "是" : "否",
          escapeCell(item.description || schema.description || ""),
        ];
      });
      lines.push("**" + group[0] + "**", "");
      pushTable(lines, ["参数", "类型", "必填", "说明"], rows);
    });

    var content = (operation.requestBody || {}).content || {};
    Object.keys(content).forEach(function (mediaType) {
      var schema = (content[mediaType] || {}).schema || {};
      lines.push("**请求体**（`" + mediaType + "`）", "");
      var fields = flattenFields(schema, spec);
      if (fields.length) {
        pushTable(lines, ["字段", "类型", "必填", "说明"], fields);
      } else {
        lines.push("类型：" + typeLabel(schema, spec), "");
      }
      if (mediaType === "multipart/form-data") {
        lines.push("表单上传，类型为 `file` 的字段需要以文件字段提交。", "");
      } else {
        var sample = exampleValue(schema, spec);
        if (sample !== null) {
          lines.push("```json", JSON.stringify(sample, null, 2), "```", "");
        }
      }
    });

    var responses = operation.responses || {};
    lines.push("**响应**", "");
    Object.keys(responses)
      .sort(function (a, b) {
        var aNum = /^\d+$/.test(a);
        var bNum = /^\d+$/.test(b);
        if (aNum !== bNum) {
          return aNum ? -1 : 1;
        }
        return a < b ? -1 : a > b ? 1 : 0;
      })
      .forEach(function (statusCode) {
        var response = responses[statusCode] || {};
        var desc = escapeCell(response.description || "");
        lines.push(("`" + statusCode + "` " + desc).trim(), "");

        var responseContent = response.content || {};
        if (responseContent["text/event-stream"]) {
          responseContent = { "text/event-stream": responseContent["text/event-stream"] };
        }
        Object.keys(responseContent).forEach(function (mediaType) {
          var schema = (responseContent[mediaType] || {}).schema || {};
          if (!isObject(schema) || !Object.keys(schema).length) {
            return;
          }
          var isStream = mediaType === "text/event-stream";
          if (isStream) {
            lines.push("SSE 流式响应（`" + mediaType + "`），逐帧返回，单帧结构如下：", "");
          }
          var fields = flattenFields(schema, spec);
          if (fields.length) {
            pushTable(lines, ["字段", "类型", "必填", "说明"], fields);
          }
          if (
            isStream ||
            mediaType === "*/*" ||
            mediaType === "application/json" ||
            mediaType === "application/*"
          ) {
            var sample = exampleValue(schema, spec);
            if (sample !== null) {
              lines.push("```json", JSON.stringify(sample, null, 2), "```", "");
            }
          }
        });
      });
    lines.push("");
    return lines;
  }

  // 内部 HTTP 接口路径统一形如 /<资源>/internal/...
  function isInternalPath(path) {
    return /^\/[^/]+\/internal(?:\/|$)/.test(path || "");
  }

  // 长连接接口从「普通接口」中分离，单独在「三、长连接接口」汇总输出
  var LONG_CONNECTION_PATHS = ["/ws", "/sse", "/ai-chat/stream"];

  function isLongConnectionPath(path) {
    return LONG_CONNECTION_PATHS.indexOf(path) >= 0;
  }

  function renderService(service, spec, section) {
    var info = spec.info || {};
    var paths = spec.paths || {};
    var internal = section === "internal";
    var operations = collectOperations(spec).filter(function (item) {
      if (internal) {
        return isInternalPath(item.path);
      }
      return !isInternalPath(item.path) && !isLongConnectionPath(item.path);
    });
    if (!operations.length) {
      return [];
    }
    var modules = groupOperationsByModule(spec, operations);

    var lines = ["### " + service.name, ""];
    if (info.description || info.title) {
      lines.push("> " + escapeCell(info.description || info.title), "");
    }
    if (internal) {
      lines.push(
        "> 内部接口：dev 模式直连服务本地端口（8081~8084），compose 模式经网关 `/internal-proxy/<服务>` 代理转发；均需 `X-Internal-Token: Bearer <token>`，compose 另需网关登录 `Authorization`",
        "",
      );
    }
    pushTable(lines, ["项目", "值"], [
      ["服务标识", "`" + (info.title || service.name) + "`"],
      ["OpenAPI 版本", spec.openapi || "-"],
      ["接口数量", operations.length + " 个（" + Object.keys(paths).length + " 条路径）"],
      ["模块数量", modules.length + " 个"],
    ]);

    modules.forEach(function (module) {
      lines.push("#### " + module.name, "");
      if (module.description) {
        lines.push("> " + escapeCell(module.description), "");
      }
      lines.push((internal ? "内部接口数：" : "模块接口数：") + module.operations.length + " 个", "");
      module.operations.forEach(function (item) {
        lines = lines.concat(
          renderOperation(service.name, item.path, item.method, item.operation, spec),
        );
      });
    });
    return lines;
  }

  // ==================== gRPC 接口章节 ====================

  var GRPC_PROVIDER_LABELS = {
    spring: "Spring 服务",
    gozero: "GoZero 服务",
    nestjs: "NestJS 服务",
    fastapi: "FastAPI 服务",
  };

  // 把方法上的短类型名解析为带 package 的完整名（不同服务存在同名消息，不能按短名全局查找）
  function qualifiedTypeName(serviceFull, rawTypeName) {
    if (!rawTypeName) {
      return "";
    }
    var raw = String(rawTypeName).replace(/^\./, "");
    if (raw.indexOf(".") >= 0) {
      return raw;
    }
    var serviceName = String(serviceFull || "").replace(/^\./, "");
    var parts = serviceName.split(".");
    parts.pop();
    var packageName = parts.join(".");
    return packageName ? packageName + "." + raw : raw;
  }

  function resolveMethodType(serviceFull, method, resolvedKey, rawKey) {
    var resolved = method ? method[resolvedKey] : null;
    if (resolved && resolved.fullName) {
      return String(resolved.fullName).replace(/^\./, "");
    }
    return qualifiedTypeName(serviceFull, method ? method[rawKey] : "");
  }

  function collectGrpcServices(grpcRoot) {
    var list = [];
    function collect(ns, prefix) {
      var nested = (ns && ns.nested) || {};
      Object.keys(nested).forEach(function (name) {
        var child = nested[name];
        var full = prefix ? prefix + "." + name : name;
        if (child && child.methods && !child.fields) {
          var serviceFull = String(child.fullName || "." + full).replace(/^\./, "");
          var methods = Object.keys(child.methods).map(function (methodName) {
            var method = child.methods[methodName];
            return {
              name: methodName,
              requestType: resolveMethodType(
                serviceFull,
                method,
                "resolvedRequestType",
                "requestType",
              ),
              responseType: resolveMethodType(
                serviceFull,
                method,
                "resolvedResponseType",
                "responseType",
              ),
            };
          });
          methods.sort(function (a, b) {
            return a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
          });
          list.push({ service: full, provider: full.split(".")[0], methods: methods });
        } else if (child && child.nested) {
          collect(child, full);
        }
      });
    }
    collect(grpcRoot, "");
    list.sort(function (a, b) {
      return a.service < b.service ? -1 : a.service > b.service ? 1 : 0;
    });
    return list;
  }

  // proto3 optional 在 protobufjs 中会生成单字段合成 oneof（如 _table），只对真正的多字段 oneof 标注
  function isRealOneof(field) {
    if (!field || !field.partOf || !field.partOf.oneof) {
      return false;
    }
    var fields = field.partOf.fieldsArray;
    return Array.isArray(fields) ? fields.length > 1 : true;
  }

  function renderProtoFields(type) {
    var rows = type.fieldsArray.map(function (field) {
      var typeName = field.resolvedType
        ? String(field.resolvedType.fullName || field.resolvedType.name).replace(/^\./, "")
        : field.type || "unknown";
      var kind = field.repeated ? "repeated " : field.map ? "map<" + field.keyType + ", " : "";
      var suffix = field.map ? ">" : "";
      var extra = isRealOneof(field) ? "oneof " + field.partOf.name : "-";
      return ["`" + field.name + "`", "`" + kind + typeName + suffix + "`", extra];
    });
    return table(["字段", "类型", "备注"], rows);
  }

  function renderGrpcSection(grpcRoot) {
    if (!grpcRoot || typeof grpcRoot.lookupType !== "function") {
      return ["> 未加载 gRPC 描述符（`/swagger-ui/grpc-descriptors.json`），无法输出 gRPC 接口章节", ""];
    }
    var services = collectGrpcServices(grpcRoot);
    var lines = [];
    ["spring", "gozero", "nestjs", "fastapi"].forEach(function (provider) {
      var providerServices = services.filter(function (item) {
        return item.provider === provider;
      });
      if (!providerServices.length) {
        return;
      }
      var methodCount = providerServices.reduce(function (sum, item) {
        return sum + item.methods.length;
      }, 0);
      lines.push("### " + (GRPC_PROVIDER_LABELS[provider] || provider), "");
      lines.push(
        "gRPC 服务数：" + providerServices.length + " 个，RPC 方法数：" + methodCount + " 个",
        "",
      );
      providerServices.forEach(function (item) {
        lines.push("#### " + item.service, "");
        item.methods.forEach(function (method) {
          lines.push("##### `" + method.name + "`", "");
          pushTable(lines, ["项目", "值"], [
            ["完整方法", "`" + item.service + "/" + method.name + "`"],
            [
              "调试入口",
              "`POST /grpc-web/" +
                provider +
                "/" +
                item.service +
                "/" +
                method.name +
                "`（网关 forward-auth）",
            ],
            ["鉴权", "gRPC metadata `internal-token: Bearer <token>`（`./mix token` 生成）"],
          ]);
          var requestType = grpcRoot.lookupType(method.requestType);
          var responseType = grpcRoot.lookupType(method.responseType);
          lines.push("**请求消息** `" + method.requestType + "`", "");
          lines.push(renderProtoFields(requestType), "");
          lines.push("**响应消息** `" + method.responseType + "`", "");
          lines.push(renderProtoFields(responseType), "");
        });
      });
    });
    return lines;
  }

  // ==================== 长连接接口章节 ====================

  var LONG_CONNECTION_SPECS = [
    {
      provider: "gozero",
      providerLabel: "GoZero 服务",
      module: "聊天模块",
      method: "GET",
      path: "/ws",
      name: "WebSocket 聊天连接",
      mode: "WebSocket（握手 101 后文本帧双向通信）",
      auth: "query 参数 `token`（浏览器 WebSocket 不能自定义请求头；网关 forward-auth 从 `X-Forwarded-Uri` 解析，`/ws`、`/sse` 在 query token 白名单内）",
      params: "查询参数：`user_id`（可选，正整数）、`last_message_seq`（可选）、`last_notification_seq`（可选）",
      frames: "文本帧为 `ChatWsMessage` JSON：`message`（聊天消息：`receiver_id`/`content`/`client_msg_id` 等）、`ping`/`pong`（心跳）、`read`（已读上报）、`read_ack`（已读回执）",
      note: "网关路由 `gozero-websocket` 开启 WebSocket，上游读超时 3600s",
    },
    {
      provider: "gozero",
      providerLabel: "GoZero 服务",
      module: "聊天模块",
      method: "GET",
      path: "/sse",
      name: "SSE 消息通知连接",
      mode: "SSE（`text/event-stream` 持续推送）",
      auth: "`Authorization: Bearer <token>` 或 query 参数 `token`（`/sse` 在 query token 白名单内）",
      params: "查询参数：`user_id`（可选，正整数）、`last_message_seq`（可选）、`last_notification_seq`（可选）",
      frames: "数据帧为 `ChatSSEMessage` JSON（`type`、`ts`、`message`、`notice`、`unread_counts`、`read_ack` 等字段）",
      note: "网关路由 `gozero-sse` 上游读超时 3600s；参数非法时返回统一 JSON 错误体",
    },
    {
      provider: "fastapi",
      providerLabel: "FastAPI 服务",
      module: "AI聊天模块",
      method: "POST",
      path: "/ai-chat/stream",
      name: "流式聊天（AI 聊天）",
      mode: "SSE（`text/event-stream` 逐帧响应）",
      auth: "`Authorization: Bearer <token>`（不在 query token 白名单内，必须用请求头；浏览器用 fetch 流式读取，不能用 EventSource）",
      params: "请求体 `AiChatStreamRequest`：`message`（必填）、`userId`（默认 default）、`conversationId`（可选）、`service`（可选，缺省取首个启用模型）、`streamFormat`（`native` 默认 / `openai`）",
      frames: "`native`：`data: {\"code\":200,\"msg\":\"success\",\"data\":{\"message\":累计正文,\"chunk\":增量,\"message_type\":\"thinking/content/error/done\",\"conversation_id\":...,\"chat_id\":...}}`；`openai`：`choices[0].delta.reasoning_content`（思考）/`delta.content`（正文），末尾 `data: [DONE]`",
      note: "网关路由 `fastapi-chat-stream` 配 AI 限流；实际交互见 Swagger「长连接调试」页签",
    },
  ];

  function renderLongConnectionSection() {
    var lines = [];
    ["gozero", "fastapi"].forEach(function (provider) {
      var specs = LONG_CONNECTION_SPECS.filter(function (item) {
        return item.provider === provider;
      });
      if (!specs.length) {
        return;
      }
      lines.push("### " + specs[0].providerLabel, "");
      specs.forEach(function (item) {
        lines.push("#### " + item.module, "");
        lines.push("##### `" + item.method + " " + item.path + "`（" + item.name + "）", "");
        pushTable(lines, ["项目", "值"], [
          ["连接方式", escapeCell(item.mode)],
          ["鉴权", escapeCell(item.auth)],
          ["连接参数", escapeCell(item.params)],
          ["帧格式", escapeCell(item.frames)],
          ["说明", escapeCell(item.note)],
        ]);
        lines.push("");
      });
    });
    return lines;
  }

  function build(services, options) {
    options = options || {};
    var grpcRoot = options.grpcRoot || null;
    var now = new Date();
    var timestamp =
      now.getFullYear() +
      "-" +
      pad(now.getMonth() + 1) +
      "-" +
      pad(now.getDate()) +
      " " +
      pad(now.getHours()) +
      ":" +
      pad(now.getMinutes());

    var totalNormal = 0;
    var totalInternal = 0;
    var totalModules = 0;
    var overview = [];
    var normalBody = [];
    var internalBody = [];
    var grpcServices = grpcRoot ? collectGrpcServices(grpcRoot) : [];
    var grpcCountByProvider = {};
    grpcServices.forEach(function (item) {
      grpcCountByProvider[item.provider] =
        (grpcCountByProvider[item.provider] || 0) + item.methods.length;
    });
    var totalGrpc = grpcServices.reduce(function (sum, item) {
      return sum + item.methods.length;
    }, 0);
    var longConnectionCountByProvider = {};
    LONG_CONNECTION_SPECS.forEach(function (item) {
      longConnectionCountByProvider[item.provider] =
        (longConnectionCountByProvider[item.provider] || 0) + 1;
    });
    var totalLongConnection = LONG_CONNECTION_SPECS.length;
    var providerByServiceName = {
      "Spring 服务": "spring",
      "GoZero 服务": "gozero",
      "NestJS 服务": "nestjs",
      "FastAPI 服务": "fastapi",
    };

    services.forEach(function (service) {
      var spec = service.spec || {};
      var operations = collectOperations(spec);
      var normalOps = operations.filter(function (item) {
        return !isInternalPath(item.path) && !isLongConnectionPath(item.path);
      });
      var internalOps = operations.filter(function (item) {
        return isInternalPath(item.path);
      });
      var modules = collectModules(spec);
      var provider = providerByServiceName[service.name] || "";
      totalNormal += normalOps.length;
      totalInternal += internalOps.length;
      totalModules += modules.length;
      var specTitle = (spec.info || {}).title || "-";
      overview.push([
        service.name,
        "`" + specTitle + "`",
        String(normalOps.length),
        String(internalOps.length),
        String(grpcCountByProvider[provider] || 0),
        String(longConnectionCountByProvider[provider] || 0),
      ]);
      normalBody = normalBody.concat(renderService(service, spec, "normal"));
      internalBody = internalBody.concat(renderService(service, spec, "internal"));
    });

    var header = [
      "# 项目接口文档",
      "",
      "> 由网关 Swagger 页面导出（" + timestamp + "），数据来源为各服务实时 OpenAPI 规范、gRPC 描述符与长连接协议定义",
      ">",
      "> 导出全部接口，分为「一、普通接口」「二、gRPC 接口」「三、长连接接口」「四、内部接口」四部分，各部分内按「服务 → 模块/服务域 → 接口/方法」分点",
      "",
      "## 使用说明",
      "",
      "1. 普通接口走网关统一入口，调用方只需传 `Authorization`；`X-User-Id` 等身份头由网关注入。",
      "2. gRPC 接口经网关 `/grpc-web/<服务>/<package.Service>/<Method>` 发起，网关 `forward-auth` 校验登录态，gRPC metadata `internal-token` 校验内部令牌。",
      "3. 长连接接口：WebSocket `/ws` 走 query `token`；SSE `/sse` 支持 `Authorization` 头或 query `token`；AI 聊天 `/ai-chat/stream` 仅支持 `Authorization` 头。",
      "4. 内部 HTTP 接口（`/<资源>/internal/*`）：dev 模式直连服务本地端口（8081~8084）；compose 模式经网关 `/internal-proxy/<服务>/...` 代理转发；均携带 `X-Internal-Token`。",
      "5. 响应统一为 `{\"code\": 200, \"msg\": \"success\", \"data\": ...}`，`code` 为 3 位 HTTP 状态码。",
      "6. 字段类型若显示为 `` `XxxVO`（对象） ``，表示引用规范 `components/schemas` 中的结构，字段表已展开常用层级。",
      "7. 网关 Swagger 页面支持类似 Apifox 的环境变量：接口参数/请求头/请求体、gRPC 请求 JSON、长连接消息中可用 `{{变量名}}` 引用（如 `{{captchaId}}`、`{{wxTicket}}`、`{{refreshToken}}`）；登录/刷新响应自动写入 `devToken`、`refreshToken`、`userId`、`username`、`sessionId`，图形验证码响应自动写入 `captchaId`，微信二维码响应自动写入 `wxTicket`/`wxScene`，扫码状态自动写入 `wxStatus`/`wxLoginTicket`；内部令牌 `internalToken` 由使用者手动粘贴 `./mix token` 生成值。",
      "",
      "## 公共请求头",
      "",
    ];
    header = header.concat(
      table(
        ["请求头", "说明"],
        COMMON_HEADERS.map(function (item) {
          return ["`" + item.name + "`", escapeCell(item.description)];
        }),
      ),
    );
    header.push("", "## 服务概览", "");
    header = header.concat(
      table(["服务", "标识", "普通接口", "内部接口", "gRPC 方法", "长连接"], overview),
    );
    header.push(
      "",
      "合计 " +
        totalModules +
        " 个模块、" +
        totalNormal +
        " 个普通接口、" +
        totalInternal +
        " 个内部接口、" +
        totalGrpc +
        " 个 gRPC 方法、" +
        totalLongConnection +
        " 个长连接接口。",
      "",
      "---",
      "",
      "## 一、普通接口",
      "",
    );
    header = header.concat(normalBody);
    header.push(
      "",
      "---",
      "",
      "## 二、gRPC 接口",
      "",
      "> 经网关 `/grpc-web/<服务>/<package.Service>/<Method>` 调用，网关 `forward-auth` 校验登录态，gRPC metadata `internal-token` 校验内部令牌",
      "",
    );
    header = header.concat(renderGrpcSection(grpcRoot));
    header.push(
      "",
      "---",
      "",
      "## 三、长连接接口",
      "",
      "> WebSocket `/ws`、SSE `/sse` 与 AI 聊天流 `/ai-chat/stream` 按「服务 → 模块 → 接口」列出连接方式、鉴权、参数与帧格式",
      "",
    );
    header = header.concat(renderLongConnectionSection());
    header.push("", "---", "", "## 四、内部接口", "");
    header = header.concat(internalBody);
    return header.join("\n") + "\n";
  }

  function pad(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function fileName() {
    var now = new Date();
    return (
      "mix-web-demo-api-" +
      now.getFullYear() +
      pad(now.getMonth() + 1) +
      pad(now.getDate()) +
      ".md"
    );
  }

  root.SwaggerMarkdownExport = {
    build: build,
    fileName: fileName,
    injectSecurity: injectSecurity,
  };
})(typeof window !== "undefined" ? window : globalThis);
