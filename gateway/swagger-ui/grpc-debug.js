/**
 * Swagger UI gRPC 调试面板
 *
 * 浏览器端通过网关的 grpc-web 路由（/grpc-web/<service>/*）调用各服务内部 gRPC 接口：
 * - 描述符来自 /swagger-ui/grpc-descriptors.json（gen-grpc.sh 由 proto/ 生成的 protobufjs Root JSON）
 * - 消息编解码由 protobuf.min.js 按描述符动态完成，字段名与 proto json_name 一致
 * - 网关认证使用页面顶部的网关 Token（Authorization: Bearer <token>），gRPC 鉴权使用 internal-token metadata
 *
 * 用法：
 *   MixGrpcDebug.init({ getGatewayToken: function () { return currentToken; } });
 *   MixGrpcDebug.show();
 */
(function (root) {
  "use strict";

  var DESCRIPTOR_URL = "/swagger-ui/grpc-descriptors.json";
  var PROVIDERS = [
    { key: "spring", label: "Spring 服务" },
    { key: "gozero", label: "GoZero 服务" },
    { key: "nestjs", label: "NestJS 服务" },
    { key: "fastapi", label: "FastAPI 服务" },
  ];

  var state = {
    root: null,
    services: [],
    provider: "spring",
    methodKey: "",
    getGatewayToken: null,
    initialized: false,
    loading: null,
  };

  // ==================== 纯函数（浏览器与 Node 测试共用） ====================

  function providerOf(serviceName) {
    return String(serviceName || "").split(".")[0];
  }

  // 把方法上的短类型名解析为带 package 的完整名。
  // 各服务 proto 存在同名消息（如 spring.sqltools.GetTablesRequest 与 gozero.sqltools.GetTablesRequest），
  // 直接 root.lookupType(短名) 会拿到其他 package 的同名类型，必须用绝对全名查找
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

  // 遍历 protobufjs Root 的命名空间树，收集全部 service 及其 RPC 方法
  function indexServices(protoRoot, protobufLib) {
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
          list.push({ service: full, provider: providerOf(full), methods: methods });
        } else if (child && child.nested) {
          collect(child, full);
        }
      });
    }
    collect(protoRoot, "");
    list.sort(function (a, b) {
      return a.service < b.service ? -1 : a.service > b.service ? 1 : 0;
    });
    return list;
  }

  // 构造 gRPC-Web 二进制帧：[压缩标志 1 字节][消息长度 4 字节大端][protobuf 负载]
  function encodeGrpcWebFrame(bytes) {
    var payload = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    var frame = new Uint8Array(5 + payload.length);
    frame[0] = 0;
    new DataView(frame.buffer).setUint32(1, payload.length, false);
    frame.set(payload, 5);
    return frame;
  }

  // 解析 gRPC-Web 响应帧：0x00 为消息帧，最高位 0x80 为 trailer 文本帧
  function decodeGrpcWebMessages(buffer) {
    var bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
    var messages = [];
    var trailers = [];
    var offset = 0;
    while (offset + 5 <= bytes.length) {
      var flag = bytes[offset];
      var length = new DataView(bytes.buffer, bytes.byteOffset + offset + 1, 4).getUint32(0, false);
      var start = offset + 5;
      var end = start + length;
      if (end > bytes.length) {
        break;
      }
      var chunk = bytes.slice(start, end);
      if (flag & 0x80) {
        trailers.push(new TextDecoder("utf-8").decode(chunk));
      } else {
        messages.push(chunk);
      }
      offset = end;
    }
    return { messages: messages, trailers: trailers };
  }

  function parseTrailerText(text) {
    var result = {};
    (text || "").split(/\r?\n/).forEach(function (line) {
      var index = line.indexOf(":");
      if (index > 0) {
        result[line.slice(0, index).trim().toLowerCase()] = line.slice(index + 1).trim();
      }
    });
    return result;
  }

  // 真正的 oneof 组至少包含两个互斥字段；proto3 optional 在 protobufjs 中会生成单字段的合成 oneof（如 _table），
  // 这类字段应照常生成默认值并在字段说明中展示，不应按 oneof 跳过
  function isRealOneof(field) {
    if (!field || !field.partOf || !field.partOf.oneof) {
      return false;
    }
    var fields = field.partOf.fieldsArray;
    return Array.isArray(fields) ? fields.length > 1 : true;
  }

  function buildSampleValue(field, depth, protobufLib) {
    if (field.map) {
      return {};
    }
    if (field.resolvedType) {
      if (field.resolvedType instanceof protobufLib.Type) {
        if (depth >= 2) {
          return {};
        }
        return buildSampleMessage(field.resolvedType, depth + 1, protobufLib);
      }
      if (field.resolvedType instanceof protobufLib.Enum) {
        var keys = Object.keys(field.resolvedType.values || {});
        return keys.length ? keys[0] : 0;
      }
    }
    switch (field.type) {
      case "string":
      case "bytes":
        return "";
      case "bool":
        return false;
      default:
        return 0;
    }
  }

  // 按消息定义生成请求 JSON 示例：标量给默认值、嵌套消息展开、repeated/map 给空集合，oneof 字段留空
  function buildSampleMessage(type, depth, protobufLib) {
    var out = {};
    depth = depth || 0;
    type.fieldsArray.forEach(function (field) {
      if (isRealOneof(field)) {
        return;
      }
      if (field.repeated) {
        out[field.name] = [];
        return;
      }
      out[field.name] = buildSampleValue(field, depth, protobufLib);
    });
    return out;
  }

  function describeFields(type) {
    return type.fieldsArray
      .map(function (field) {
        var typeName = field.resolvedType
          ? String(field.resolvedType.fullName || field.resolvedType.name).replace(/^\./, "")
          : field.type;
        var kind = field.repeated ? "repeated " : field.map ? "map<" + field.keyType + ", " : "";
        var suffix = field.map ? ">" : "";
        var oneof = isRealOneof(field) ? "（oneof " + field.partOf.name + "）" : "";
        return field.name + " : " + kind + typeName + suffix + oneof;
      })
      .join("\n");
  }

  function decodeResponseMessage(type, bytes) {
    var message = type.decode(bytes);
    return type.toObject(message, {
      longs: String,
      enums: String,
      bytes: String,
      defaults: true,
      oneofs: true,
    });
  }

  // ==================== 面板交互 ====================

  function elements() {
    return {
      service: document.getElementById("grpcService"),
      method: document.getElementById("grpcMethod"),
      internalToken: document.getElementById("grpcInternalToken"),
      send: document.getElementById("grpcSend"),
      clear: document.getElementById("grpcClear"),
      request: document.getElementById("grpcRequest"),
      response: document.getElementById("grpcResponse"),
      status: document.getElementById("grpcStatus"),
      endpoint: document.getElementById("grpcEndpoint"),
      fields: document.getElementById("grpcFields"),
    };
  }

  function selectedProviderService() {
    var provider = state.provider;
    var services = state.services.filter(function (item) {
      return item.provider === provider;
    });
    return services;
  }

  function fillServiceOptions(els) {
    els.service.innerHTML = "";
    PROVIDERS.forEach(function (provider) {
      var option = document.createElement("option");
      option.value = provider.key;
      option.textContent = provider.label;
      els.service.appendChild(option);
    });
    els.service.value = state.provider;
  }

  function fillMethodOptions(els) {
    var previous = state.methodKey;
    els.method.innerHTML = "";
    selectedProviderService().forEach(function (item) {
      var group = document.createElement("optgroup");
      group.label = item.service;
      item.methods.forEach(function (method) {
        var option = document.createElement("option");
        option.value = item.service + "::" + method.name;
        option.textContent = method.name;
        group.appendChild(option);
      });
      els.method.appendChild(group);
    });
    var options = Array.prototype.slice.call(els.method.options);
    var matched = options.filter(function (option) {
      return option.value === previous;
    })[0];
    els.method.value = matched ? matched.value : options.length ? options[0].value : "";
    state.methodKey = els.method.value;
  }

  function selectedMethod() {
    var value = state.methodKey || "";
    var parts = value.split("::");
    if (parts.length !== 2) {
      return null;
    }
    var service = state.services.filter(function (item) {
      return item.service === parts[0];
    })[0];
    if (!service) {
      return null;
    }
    var method = service.methods.filter(function (item) {
      return item.name === parts[1];
    })[0];
    if (!method) {
      return null;
    }
    return { provider: service.provider, service: service.service, method: method };
  }

  function refreshMethodView(els) {
    var selection = selectedMethod();
    if (!selection || !state.root) {
      els.request.value = "";
      els.fields.textContent = "";
      els.endpoint.textContent = "";
      return;
    }
    var requestType = state.root.lookupType(selection.method.requestType);
    var protobufLib = root.protobuf;
    els.endpoint.textContent =
      "POST /grpc-web/" + selection.provider + "/" + selection.service + "/" + selection.method.name;
    els.request.value = JSON.stringify(
      buildSampleMessage(requestType, 0, protobufLib),
      null,
      2,
    );
    els.fields.textContent = describeFields(requestType);
  }

  function setStatus(text, isError) {
    var els = elements();
    els.status.textContent = text || "";
    els.status.className = "grpc-debug-status" + (isError ? " error" : text ? " ok" : "");
  }

  function showError(text) {
    setStatus(text, true);
    var els = elements();
    els.response.textContent = "";
  }

  function setResponse(resultText) {
    var els = elements();
    var view = root.MixJsonView;
    if (view) {
      view.render(els.response, resultText);
    } else {
      els.response.textContent = resultText;
    }
  }

  function showResponse(outputs, hasError) {
    if (hasError) {
      setResponse(
        outputs.length
          ? JSON.stringify(outputs.length === 1 ? outputs[0] : outputs, null, 2)
          : "",
      );
      return;
    }
    setStatus("调用成功（grpc-status=0）", false);
    if (!outputs.length) {
      setResponse("（响应无消息帧）");
      return;
    }
    setResponse(JSON.stringify(outputs.length === 1 ? outputs[0] : outputs, null, 2));
  }

  function sendRequest() {
    var els = elements();
    var selection = selectedMethod();
    if (!selection || !state.root) {
      showError("尚未加载 gRPC 描述符或未选择方法");
      return;
    }
    var protobufLib = root.protobuf;
    if (!protobufLib) {
      showError("protobuf 库未加载，请检查 /swagger-ui/protobuf.min.js");
      return;
    }
    var requestType = state.root.lookupType(selection.method.requestType);
    var responseType = state.root.lookupType(selection.method.responseType);
    var envApi = root.MixSwaggerEnv;
    var rawRequest = els.request.value.trim() || "{}";
    if (envApi) {
      rawRequest = envApi.replace(rawRequest);
    }
    var parsed;
    try {
      parsed = JSON.parse(rawRequest);
    } catch (error) {
      showError("请求 JSON 解析失败（未定义变量会保留 {{变量}} 原样）: " + error.message);
      return;
    }
    var bytes;
    try {
      var message = requestType.fromObject(parsed);
      bytes = requestType.encode(message).finish();
    } catch (error) {
      showError("请求字段与消息定义不匹配: " + error.message);
      return;
    }

    function bearer(value) {
      var text = String(value || "").trim();
      if (!text) {
        return "";
      }
      return /^Bearer\s+/i.test(text) ? text : "Bearer " + text;
    }

    var grpcPath =
      "/grpc-web/" + selection.provider + "/" + selection.service + "/" + selection.method.name;
    var url = envApi && envApi.gatewayUrl ? envApi.gatewayUrl(grpcPath) : grpcPath;
    var headers = {
      "Content-Type": "application/grpc-web+proto",
      "X-Grpc-Web": "1",
    };
    var gatewayToken = state.getGatewayToken ? String(state.getGatewayToken() || "").trim() : "";
    if (gatewayToken) {
      headers["Authorization"] = bearer(gatewayToken);
    }
    var internalToken = els.internalToken.value.trim();
    if (envApi) {
      internalToken =
        envApi.replace(internalToken).trim() || String(envApi.get("internalToken") || "").trim();
    }
    if (internalToken) {
      headers["internal-token"] = bearer(internalToken);
    }

    els.send.disabled = true;
    setStatus("请求中...", false);
    els.response.textContent = "";
    fetch(url, { method: "POST", headers: headers, body: encodeGrpcWebFrame(bytes) })
      .then(function (res) {
        return res.arrayBuffer().then(function (buffer) {
          return { res: res, buffer: buffer };
        });
      })
      .then(function (result) {
        var body = new Uint8Array(result.buffer);
        var frames = decodeGrpcWebMessages(body);
        var trailerText = frames.trailers.join("\n");
        var trailer = parseTrailerText(trailerText);
        var headerStatus = result.res.headers.get("grpc-status");
        var headerMessage = result.res.headers.get("grpc-message");
        var status = headerStatus !== null ? headerStatus : trailer["grpc-status"];
        var grpcMessage = headerMessage || trailer["grpc-message"] || "";

        var contentType = result.res.headers.get("content-type") || "";
        if (result.res.status !== 200 || /text\/html/i.test(contentType)) {
          var text = new TextDecoder("utf-8").decode(body);
          if (/^\s*<(?:!doctype|html)/i.test(text)) {
            showError(
              "HTTP " +
                result.res.status +
                "：响应是 HTML 页面而不是 gRPC-Web：当前访问域名可能未把 /grpc-web/ 反代到网关（可在环境变量 gatewayBase 填网关地址）" +
                (text ? "\n" + text.slice(0, 500) : ""),
            );
            return;
          }
          if (result.res.status !== 200) {
            var hint =
              result.res.status === 401
                ? "（网关鉴权未通过，请确认顶部网关 Token 是登录后的 devToken；内部令牌另填 ./mix token 生成值）"
                : result.res.status === 403
                  ? "（无权限：请确认已登录管理员账号）"
                  : "";
            showError("HTTP " + result.res.status + hint + (text ? "\n" + text : ""));
            return;
          }
        }

        var outputs = frames.messages.map(function (chunk) {
          return decodeResponseMessage(responseType, chunk);
        });
        if (status !== null && status !== undefined && String(status) !== "0") {
          var decoded = "";
          try {
            decoded = decodeURIComponent(grpcMessage);
          } catch (error) {
            decoded = grpcMessage;
          }
          showError("gRPC 错误 grpc-status=" + status + (decoded ? "：" + decoded : ""));
          if (outputs.length) {
            setResponse(JSON.stringify(outputs.length === 1 ? outputs[0] : outputs, null, 2));
          }
          return;
        }
        showResponse(outputs, false);
      })
      .catch(function (error) {
        showError("请求失败: " + (error && error.message ? error.message : String(error)));
      })
      .then(function () {
        els.send.disabled = false;
      });
  }

  function ensureDescriptors() {
    if (state.root || state.loading) {
      return state.loading || Promise.resolve();
    }
    var protobufLib = root.protobuf;
    if (!protobufLib) {
      setStatus("protobuf 库未加载，请检查 /swagger-ui/protobuf.min.js", true);
      return Promise.resolve();
    }
    state.loading = fetch(DESCRIPTOR_URL)
      .then(function (res) {
        if (!res.ok) {
          throw new Error("HTTP " + res.status);
        }
        return res.json();
      })
      .then(function (json) {
        var protoRoot = protobufLib.Root.fromJSON(json);
        protoRoot.resolveAll();
        state.root = protoRoot;
        state.services = indexServices(protoRoot, protobufLib);
        var els = elements();
        fillServiceOptions(els);
        fillMethodOptions(els);
        refreshMethodView(els);
        setStatus("已加载 " + state.services.length + " 个 gRPC 服务定义", false);
      })
      .catch(function (error) {
        state.loading = null;
        setStatus("加载 gRPC 描述符失败: " + (error && error.message ? error.message : error), true);
      });
    return state.loading;
  }

  function init(options) {
    if (state.initialized) {
      return;
    }
    options = options || {};
    state.getGatewayToken = options.getGatewayToken || null;
    var els = elements();
    if (!els.service) {
      return;
    }
    state.initialized = true;
    fillServiceOptions(els);
    els.service.addEventListener("change", function () {
      state.provider = els.service.value;
      state.methodKey = "";
      fillMethodOptions(els);
      refreshMethodView(els);
    });
    els.method.addEventListener("change", function () {
      state.methodKey = els.method.value;
      refreshMethodView(els);
    });
    els.send.addEventListener("click", sendRequest);
    els.clear.addEventListener("click", function () {
      els.response.textContent = "";
      setStatus("", false);
    });
    // 内部令牌与顶部环境变量 internalToken 双向绑定，手动输入 ./mix token 生成值后两处同步
    var envApi = root.MixSwaggerEnv;
    if (envApi && els.internalToken) {
      els.internalToken.value = envApi.get("internalToken") || "";
      els.internalToken.addEventListener("input", function () {
        envApi.set("internalToken", els.internalToken.value.trim());
      });
      envApi.subscribe(function () {
        if (document.activeElement !== els.internalToken) {
          els.internalToken.value = envApi.get("internalToken") || "";
        }
      });
    }
  }

  function show() {
    init(state.getGatewayToken ? { getGatewayToken: state.getGatewayToken } : {});
    ensureDescriptors();
  }

  function hide() {}

  function setGatewayToken() {}

  root.MixGrpcDebug = {
    init: init,
    show: show,
    hide: hide,
    setGatewayToken: setGatewayToken,
    indexServices: indexServices,
    encodeGrpcWebFrame: encodeGrpcWebFrame,
    decodeGrpcWebMessages: decodeGrpcWebMessages,
    parseTrailerText: parseTrailerText,
    buildSampleMessage: buildSampleMessage,
    describeFields: describeFields,
    decodeResponseMessage: decodeResponseMessage,
  };
})(typeof window !== "undefined" ? window : globalThis);
