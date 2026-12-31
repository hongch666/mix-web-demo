/**
 * Swagger UI 长连接调试面板（WebSocket / SSE 通知 / AI 聊天流）
 *
 * - WebSocket `/ws`：GoZero 聊天连接，query token 鉴权（浏览器 WS 不能自定义请求头），文本帧为 ChatWsMessage JSON
 * - SSE `/sse`：GoZero 通知/聊天流，fetch + Authorization 头流式读取，帧为 ChatSSEMessage JSON
 * - AI 聊天 POST `/ai-chat/stream`：fetch + Authorization 头（不在 query token 白名单），支持 native 与 openai 两种帧格式，
 *   正文使用 marked 实时渲染 Markdown，thinking 折叠展示
 */
(function (root) {
  "use strict";

  // 与 gozero/api/chat/stream.api 的 ChatWsMessage 对齐的发送帧模板
  var WS_TEMPLATES = {
    message: {
      type: "message",
      receiver_id: 0,
      content: "hello",
      client_msg_id: "web-debug-1",
    },
    ping: { type: "ping" },
    pong: { type: "pong" },
    read: { type: "read", message_id: 0 },
    read_ack: { type: "read_ack", message_id: 0 },
  };

  var state = {
    initialized: false,
    getGatewayToken: null,
    ws: { socket: null, logCount: 0 },
    sse: { controller: null, frames: [], running: false },
    ai: { controller: null, active: false },
  };

  // ==================== 纯函数（浏览器与 Node 测试共用） ====================

  // 解析 SSE 文本缓冲：按空行切帧，返回完整帧与尚未结束的残留文本
  function parseSseBuffer(buffer) {
    var normalized = String(buffer == null ? "" : buffer).replace(/\r\n/g, "\n");
    var blocks = normalized.split("\n\n");
    var rest = blocks.pop();
    var frames = [];
    blocks.forEach(function (block) {
      if (!block.trim()) {
        return;
      }
      var event = "message";
      var id = null;
      var dataLines = [];
      block.split("\n").forEach(function (line) {
        if (!line || line.charAt(0) === ":") {
          return;
        }
        var idx = line.indexOf(":");
        var field = idx >= 0 ? line.slice(0, idx) : line;
        var value = idx >= 0 ? line.slice(idx + 1) : "";
        if (value.charAt(0) === " ") {
          value = value.slice(1);
        }
        if (field === "data") {
          dataLines.push(value);
        } else if (field === "event") {
          event = value || "message";
        } else if (field === "id") {
          id = value;
        }
      });
      if (dataLines.length) {
        frames.push({ event: event, id: id, data: dataLines.join("\n") });
      }
    });
    return { frames: frames, rest: rest };
  }

  function createAiStreamState(format) {
    return {
      format: format === "openai" ? "openai" : "native",
      thinking: "",
      content: "",
      error: "",
      done: false,
      conversationId: "",
      chatId: "",
      service: "",
      model: "",
    };
  }

  // 按帧格式把一条 SSE data 内容合并进流状态；返回本帧分类：thinking/content/error/done/finish/chunk
  function applyAiStreamFrame(streamState, dataText, format) {
    format = format || streamState.format;
    if (dataText === "[DONE]") {
      streamState.done = true;
      return "done";
    }
    var obj;
    try {
      obj = JSON.parse(dataText);
    } catch (error) {
      streamState.error = String(dataText || "无法解析的流帧");
      return "error";
    }
    // 自动识别帧格式：openai 分片带 choices 数组 / object=chat.completion.chunk；native 帧带 data 对象
    // 这样即使 streamFormat 选错或后端返回与所选不一致的格式，也能正确渲染思考与正文
    var isOpenAI = Array.isArray(obj.choices) || obj.object === "chat.completion.chunk";
    var isNative =
      !isOpenAI &&
      obj.data !== undefined &&
      obj.data !== null &&
      typeof obj.data === "object";
    if (isOpenAI) {
      format = "openai";
    } else if (isNative) {
      format = "native";
    }
    if (obj.error && obj.data === undefined && !isOpenAI) {
      streamState.error =
        (obj.error && (obj.error.message || obj.error.msg)) || JSON.stringify(obj.error);
      return "error";
    }
    if (format === "openai") {
      if (obj.error) {
        streamState.error =
          (obj.error && (obj.error.message || obj.error.msg)) || JSON.stringify(obj.error);
        return "error";
      }
      var choice = (obj.choices || [])[0] || {};
      var delta = choice.delta || {};
      if (delta.reasoning_content) {
        streamState.thinking += String(delta.reasoning_content);
      }
      if (delta.content) {
        streamState.content += String(delta.content);
      }
      if (obj.model) {
        streamState.model = obj.model;
      }
      return choice.finish_reason ? "finish" : "chunk";
    }

    if (obj.code !== undefined && obj.code !== null && Number(obj.code) !== 200) {
      streamState.error = obj.msg || "code=" + obj.code;
      return "error";
    }
    var data = obj.data || {};
    if (data.conversation_id) {
      streamState.conversationId = data.conversation_id;
    }
    if (data.chat_id) {
      streamState.chatId = data.chat_id;
    }
    if (data.service) {
      streamState.service = data.service;
    }
    var kind = data.message_type || "content";
    if (kind === "thinking") {
      streamState.thinking += data.chunk || "";
      return "thinking";
    }
    if (kind === "content") {
      if (data.message !== undefined && data.message !== null && data.message !== "") {
        streamState.content = String(data.message);
      } else if (data.chunk) {
        streamState.content += String(data.chunk);
      }
      return "content";
    }
    if (kind === "error") {
      streamState.error = data.chunk || data.message || obj.msg || "未知错误";
      return "error";
    }
    if (kind === "done") {
      if (data.message) {
        streamState.content = String(data.message);
      }
      streamState.done = true;
      return "done";
    }
    return "other";
  }

  function escapeHtml(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  // 先转义再交给 marked 渲染，避免模型输出原始 HTML 被执行
  function renderMarkdown(text) {
    var escaped = escapeHtml(text);
    var markedLib = root.marked;
    if (markedLib && typeof markedLib.parse === "function") {
      try {
        return markedLib.parse(escaped);
      } catch (error) {
        // 解析失败退回纯文本
      }
    }
    return escaped.replace(/\n/g, "<br>");
  }

  // 递归读取 fetch 响应流并交给 SSE 解析器，返回在流结束时完成的 Promise
  function pumpReader(reader, decoder, buffer, onFrame) {
    return reader.read().then(function (result) {
      if (result.done) {
        var tail = buffer + decoder.decode();
        parseSseBuffer(tail).frames.forEach(onFrame);
        return;
      }
      var text = buffer + decoder.decode(result.value, { stream: true });
      var parsed = parseSseBuffer(text);
      parsed.frames.forEach(onFrame);
      return pumpReader(reader, decoder, parsed.rest, onFrame);
    });
  }

  // ==================== 通用 DOM 辅助 ====================

  function byId(id) {
    return document.getElementById(id);
  }

  function nowText() {
    var now = new Date();
    function pad(value, width) {
      return String(value).padStart(width || 2, "0");
    }
    return (
      pad(now.getHours()) +
      ":" +
      pad(now.getMinutes()) +
      ":" +
      pad(now.getSeconds()) +
      "." +
      pad(now.getMilliseconds(), 3)
    );
  }

  function replaceVars(text) {
    var envApi = root.MixSwaggerEnv;
    if (!envApi || text === undefined || text === null) {
      return text === undefined || text === null ? "" : text;
    }
    return envApi.replace(String(text));
  }

  function tokenText() {
    var token = state.getGatewayToken ? state.getGatewayToken() : "";
    var text = token ? String(token).trim() : "";
    // 环境变量 devToken 可能手动填入了带 Bearer 前缀的值，这里统一剥离后按场景使用
    return text.replace(/^Bearer\s+/i, "").trim();
  }

  function buildQuery(pairs) {
    var params = [];
    pairs.forEach(function (pair) {
      if (pair[1] !== undefined && pair[1] !== null && String(pair[1]).trim() !== "") {
        var value = String(replaceVars(pair[1])).trim();
        if (value !== "") {
          params.push(encodeURIComponent(pair[0]) + "=" + encodeURIComponent(value));
        }
      }
    });
    return params;
  }

  function appendChildAndScroll(container, element, maxItems) {
    container.appendChild(element);
    while (maxItems && container.children.length > maxItems) {
      container.removeChild(container.firstChild);
    }
    container.scrollTop = container.scrollHeight;
  }

  // ==================== WebSocket 聊天 ====================

  function renderJsonBody(element, text) {
    var view = root.MixJsonView;
    if (view) {
      view.render(element, typeof text === "string" ? text : JSON.stringify(text, null, 2));
      return;
    }
    var pretty = text;
    if (typeof text === "string") {
      try {
        pretty = JSON.stringify(JSON.parse(text), null, 2);
      } catch (error) {
        pretty = text;
      }
    } else {
      pretty = JSON.stringify(pretty, null, 2);
    }
    element.textContent = pretty;
  }

  function wsLog(direction, text, level) {
    var logEl = byId("rtWsLog");
    if (!logEl) {
      return;
    }
    var line = document.createElement("div");
    line.className = "rt-log-line rt-log-" + (level || "info");
    var head = document.createElement("span");
    head.className = "rt-log-head";
    head.textContent = "[" + nowText() + "] " + direction + " ";
    line.appendChild(head);
    var body = document.createElement("pre");
    body.className = "rt-log-body";
    renderJsonBody(body, text);
    line.appendChild(body);
    appendChildAndScroll(logEl, line, 400);
  }

  function wsCurrentUrl() {
    var pairs = [
      ["token", tokenText()],
      ["user_id", byId("rtWsUserId").value],
      ["last_message_seq", byId("rtWsLastMsgSeq").value],
      ["last_notification_seq", byId("rtWsLastNtfSeq").value],
    ];
    var query = buildQuery(pairs).join("&");
    var path = "/ws" + (query ? "?" + query : "");
    var envApi = root.MixSwaggerEnv;
    if (envApi && envApi.gatewayWsUrl) {
      return envApi.gatewayWsUrl(path);
    }
    var scheme = root.location.protocol === "https:" ? "wss:" : "ws:";
    return scheme + "//" + root.location.host + path;
  }

  function wsSetStatus(text, isError) {
    var el = byId("rtWsStatus");
    if (!el) {
      return;
    }
    el.textContent = text || "";
    el.className = "rt-status" + (isError ? " error" : text ? " ok" : "");
  }

  function wsUpdateButtons() {
    var connectBtn = byId("rtWsConnect");
    var sendBtn = byId("rtWsSend");
    var urlEl = byId("rtWsUrl");
    var socket = state.ws.socket;
    var connected = socket && socket.readyState === 1;
    if (urlEl) {
      urlEl.textContent = wsCurrentUrl().replace(/token=[^&]+/, "token=***");
    }
    if (connectBtn) {
      connectBtn.textContent = connected || (socket && socket.readyState === 0) ? "断开" : "连接";
    }
    if (sendBtn) {
      sendBtn.disabled = !connected;
    }
  }

  function wsClose(reason) {
    var socket = state.ws.socket;
    state.ws.socket = null;
    if (socket) {
      try {
        socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
        if (socket.readyState === 0 || socket.readyState === 1) {
          socket.close();
        }
      } catch (error) {
        // 忽略关闭异常
      }
    }
    wsSetStatus(reason || "已断开", false);
    wsUpdateButtons();
  }

  function wsConnect() {
    var socket = state.ws.socket;
    if (socket && (socket.readyState === 0 || socket.readyState === 1)) {
      wsClose("已手动断开");
      wsLog("系统", "主动断开连接", "system");
      return;
    }
    if (!tokenText()) {
      wsSetStatus("请先填写顶部网关 Token（WS 走 query token 鉴权）", true);
      return;
    }
    var url = wsCurrentUrl();
    wsLog("系统", "连接 " + url.replace(/token=[^&]+/, "token=***"), "system");
    wsSetStatus("连接中...", false);
    var ws;
    try {
      ws = new WebSocket(url);
    } catch (error) {
      wsSetStatus("创建 WebSocket 失败: " + (error && error.message ? error.message : error), true);
      return;
    }
    state.ws.socket = ws;
    ws.onopen = function () {
      wsSetStatus("已连接", false);
      wsLog("系统", "WebSocket 已连接", "system");
      wsUpdateButtons();
    };
    ws.onmessage = function (event) {
      var text = typeof event.data === "string" ? event.data : "[二进制帧]";
      var level = "recv";
      try {
        var parsed = JSON.parse(text);
        if (parsed && parsed.type === "ping") level = "ping";
        if (parsed && parsed.type === "pong") level = "ping";
        if (parsed && parsed.type === "read") level = "read";
        if (parsed && (parsed.type === "message" || parsed.type === "read_ack")) level = "recv";
      } catch (error) {
        // 非 JSON 文本按普通帧展示
      }
      wsLog("<-", text, level);
    };
    ws.onerror = function () {
      wsLog("系统", "WebSocket 错误（请检查网关/登录态/后端状态）", "error");
    };
    ws.onclose = function (event) {
      var text = "连接关闭 code=" + event.code + (event.reason ? " reason=" + event.reason : "");
      wsLog("系统", text, "system");
      state.ws.socket = null;
      wsSetStatus(text, false);
      wsUpdateButtons();
    };
    wsUpdateButtons();
  }

  function wsSend() {
    var socket = state.ws.socket;
    if (!socket || socket.readyState !== 1) {
      wsSetStatus("尚未连接", true);
      return;
    }
    var payloadEl = byId("rtWsPayload");
    var text = String(replaceVars(payloadEl.value.trim())).trim();
    if (!text) {
      wsSetStatus("请输入要发送的帧内容", true);
      return;
    }
    try {
      socket.send(text);
      wsLog("->", text, "send");
      wsSetStatus("已发送", false);
    } catch (error) {
      wsSetStatus("发送失败: " + (error && error.message ? error.message : error), true);
    }
  }

  function wsApplyTemplate() {
    var typeEl = byId("rtWsType");
    var payloadEl = byId("rtWsPayload");
    if (!typeEl || !payloadEl) {
      return;
    }
    var template = WS_TEMPLATES[typeEl.value];
    if (template) {
      payloadEl.value = JSON.stringify(template, null, 2);
    }
  }

  // ==================== SSE 通知流 ====================

  function sseCurrentUrl() {
    var pairs = [
      ["user_id", byId("rtSseUserId").value],
      ["last_message_seq", byId("rtSseLastMsgSeq").value],
      ["last_notification_seq", byId("rtSseLastNtfSeq").value],
    ];
    var query = buildQuery(pairs).join("&");
    var path = "/sse" + (query ? "?" + query : "");
    var envApi = root.MixSwaggerEnv;
    if (envApi && envApi.gatewayUrl) {
      return envApi.gatewayUrl(path);
    }
    return path;
  }

  function sseSetStatus(text, isError) {
    var el = byId("rtSseStatus");
    if (!el) {
      return;
    }
    el.textContent = text || "";
    el.className = "rt-status" + (isError ? " error" : text ? " ok" : "");
  }

  function renderSseLog() {
    var logEl = byId("rtSseLog");
    var filterEl = byId("rtSseFilter");
    if (!logEl) {
      return;
    }
    var keyword = filterEl ? filterEl.value.trim().toLowerCase() : "";
    var frames = state.sse.frames;
    if (frames.length > 300) {
      frames = frames.slice(frames.length - 300);
    }
    logEl.innerHTML = "";
    frames.forEach(function (frame) {
      var type = (frame.parsed && frame.parsed.type) || frame.event || "message";
      if (keyword && (type + " " + frame.data).toLowerCase().indexOf(keyword) < 0) {
        return;
      }
      var line = document.createElement("div");
      line.className = "rt-log-line rt-log-sse";
      var head = document.createElement("span");
      head.className = "rt-log-head";
      head.textContent = "[" + frame.time + "] [" + type + "] ";
      line.appendChild(head);
      var body = document.createElement("pre");
      body.className = "rt-log-body";
      renderJsonBody(body, frame.parsed ? JSON.stringify(frame.parsed, null, 2) : frame.data);
      line.appendChild(body);
      logEl.appendChild(line);
    });
    logEl.scrollTop = logEl.scrollHeight;
  }

  function appendSseFrame(frame) {
    var parsed = null;
    try {
      parsed = JSON.parse(frame.data);
    } catch (error) {
      parsed = null;
    }
    state.sse.frames.push({ event: frame.event, data: frame.data, parsed: parsed, time: nowText() });
    renderSseLog();
  }

  function sseUpdateButtons() {
    var connectBtn = byId("rtSseConnect");
    if (connectBtn) {
      connectBtn.textContent = state.sse.running ? "断开" : "连接";
    }
    var urlEl = byId("rtSseUrl");
    if (urlEl) {
      urlEl.textContent = sseCurrentUrl();
    }
  }

  function sseConnect() {
    if (state.sse.running) {
      if (state.sse.controller) {
        state.sse.controller.abort();
      }
      state.sse.running = false;
      sseSetStatus("已断开", false);
      sseUpdateButtons();
      return;
    }
    var token = tokenText();
    if (!token) {
      sseSetStatus("请先填写顶部网关 Token（/sse 经 forward-auth 鉴权）", true);
      return;
    }
    var controller = new AbortController();
    state.sse.controller = controller;
    state.sse.running = true;
    sseSetStatus("连接中...", false);
    sseUpdateButtons();
    var headers = { Accept: "text/event-stream", Authorization: "Bearer " + token };
    fetch(sseCurrentUrl(), { headers: headers, signal: controller.signal, cache: "no-store" })
      .then(function (res) {
        if (!res.ok) {
          return res.text().then(function (text) {
            throw new Error("HTTP " + res.status + (text ? "：" + text.slice(0, 300) : ""));
          });
        }
        var contentType = (res.headers.get("content-type") || "").toLowerCase();
        if (contentType.indexOf("text/event-stream") < 0) {
          return res.text().then(function (text) {
            if (/^\s*<(?:!doctype|html)/i.test(text)) {
              throw new Error(
                "响应是 HTML 页面而不是 SSE：当前访问域名可能未把 /sse 反代到网关（可在环境变量 gatewayBase 填网关地址）",
              );
            }
            throw new Error("响应类型不是 text/event-stream：" + (text ? text.slice(0, 300) : contentType));
          });
        }
        if (!res.body) {
          throw new Error("当前浏览器不支持流式读取");
        }
        sseSetStatus("已连接", false);
        var reader = res.body.getReader();
        var decoder = new TextDecoder("utf-8");
        return pumpReader(reader, decoder, "", appendSseFrame);
      })
      .then(function () {
        state.sse.running = false;
        sseSetStatus("连接已结束", false);
        sseUpdateButtons();
      })
      .catch(function (error) {
        state.sse.running = false;
        if (error && error.name === "AbortError") {
          sseSetStatus("已断开", false);
        } else {
          sseSetStatus("连接失败: " + (error && error.message ? error.message : error), true);
        }
        sseUpdateButtons();
      });
  }

  // ==================== AI 聊天流 ====================

  function aiSetStatus(text, isError) {
    var el = byId("rtAiStatus");
    if (!el) {
      return;
    }
    el.textContent = text || "";
    el.className = "rt-status" + (isError ? " error" : text ? " ok" : "");
  }

  function aiUpdateButtons() {
    var sendBtn = byId("rtAiSend");
    var stopBtn = byId("rtAiStop");
    if (sendBtn) {
      sendBtn.disabled = state.ai.active;
    }
    if (stopBtn) {
      stopBtn.disabled = !state.ai.active;
    }
  }

  function aiScrollBottom() {
    var box = byId("rtAiMessages");
    if (box) {
      box.scrollTop = box.scrollHeight;
    }
  }

  function aiAppendBubble(role) {
    var box = byId("rtAiMessages");
    var bubble = document.createElement("div");
    bubble.className = "rt-msg rt-msg-" + role;
    var roleEl = document.createElement("div");
    roleEl.className = "rt-msg-role";
    roleEl.textContent = role;
    bubble.appendChild(roleEl);
    if (role === "assistant") {
      var thinking = document.createElement("details");
      thinking.className = "rt-thinking";
      thinking.hidden = true;
      var summary = document.createElement("summary");
      summary.textContent = "思考过程";
      var thinkingText = document.createElement("pre");
      thinkingText.className = "rt-thinking-text";
      thinking.appendChild(summary);
      thinking.appendChild(thinkingText);
      bubble.appendChild(thinking);
    }
    var body = document.createElement("div");
    body.className = "rt-msg-body";
    bubble.appendChild(body);
    if (role === "assistant") {
      var errorEl = document.createElement("div");
      errorEl.className = "rt-msg-error";
      errorEl.hidden = true;
      bubble.appendChild(errorEl);
    }
    box.appendChild(bubble);
    aiScrollBottom();
    return bubble;
  }

  function aiUpdateBubble(bubble, streamState) {
    var thinkingEl = bubble.querySelector(".rt-thinking");
    var thinkingText = bubble.querySelector(".rt-thinking-text");
    var bodyEl = bubble.querySelector(".rt-msg-body");
    var errorEl = bubble.querySelector(".rt-msg-error");
    if (thinkingEl && thinkingText) {
      if (streamState.thinking) {
        thinkingEl.hidden = false;
        thinkingText.textContent = streamState.thinking;
        // 思考内容首次出现时自动展开，之后尊重用户手动折叠/展开
        if (!thinkingEl.dataset.autoOpened) {
          thinkingEl.open = true;
          thinkingEl.dataset.autoOpened = "1";
        }
      }
    }
    if (bodyEl) {
      if (streamState.content) {
        bodyEl.innerHTML = renderMarkdown(streamState.content);
      } else if (!streamState.error && !streamState.thinking) {
        bodyEl.textContent = "等待模型输出...";
      } else if (!streamState.content) {
        bodyEl.innerHTML = "";
      }
    }
    if (errorEl) {
      if (streamState.error) {
        errorEl.hidden = false;
        errorEl.textContent = "错误：" + streamState.error;
      } else {
        errorEl.hidden = true;
        errorEl.textContent = "";
      }
    }
    aiScrollBottom();
  }

  function aiSend() {
    if (state.ai.active) {
      return;
    }
    var inputEl = byId("rtAiInput");
    var message = String(replaceVars(inputEl.value.trim())).trim();
    if (!message) {
      aiSetStatus("请输入聊天消息", true);
      return;
    }
    var token = tokenText();
    if (!token) {
      aiSetStatus("请先填写顶部网关 Token（AI 聊天必须用 Authorization 头，不走 query token）", true);
      return;
    }
    var format = byId("rtAiFormat").value === "openai" ? "openai" : "native";
    var service = String(replaceVars((byId("rtAiService").value || "").trim())).trim();
    var userId =
      String(replaceVars(byId("rtAiUserId").value.trim() || "default")).trim() || "default";
    var conversationId = String(replaceVars(byId("rtAiConversation").value.trim())).trim();
    var payload = { message: message, userId: userId, streamFormat: format };
    if (service) {
      payload.service = service;
    }
    if (conversationId) {
      payload.conversationId = conversationId;
    }

    var userBubble = aiAppendBubble("user");
    userBubble.querySelector(".rt-msg-body").textContent = message;
    inputEl.value = "";
    var assistantBubble = aiAppendBubble("assistant");
    var streamState = createAiStreamState(format);
    var controller = new AbortController();
    state.ai.controller = controller;
    state.ai.active = true;
    aiSetStatus("生成中...", false);
    aiUpdateButtons();

    var renderScheduled = false;
    function scheduleRender() {
      if (renderScheduled) {
        return;
      }
      renderScheduled = true;
      var requestFrame =
        root.requestAnimationFrame ||
        function (fn) {
          return setTimeout(fn, 16);
        };
      requestFrame(function () {
        renderScheduled = false;
        aiUpdateBubble(assistantBubble, streamState);
      });
    }

    var envApi = root.MixSwaggerEnv;
    var aiUrl =
      envApi && envApi.gatewayUrl ? envApi.gatewayUrl("/ai-chat/stream") : "/ai-chat/stream";
    fetch(aiUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    })
      .then(function (res) {
        if (!res.ok) {
          return res.text().then(function (text) {
            throw new Error("HTTP " + res.status + (text ? "：" + text.slice(0, 400) : ""));
          });
        }
        var contentType = (res.headers.get("content-type") || "").toLowerCase();
        if (contentType.indexOf("text/event-stream") < 0) {
          return res.text().then(function (text) {
            if (/^\s*<(?:!doctype|html)/i.test(text)) {
              throw new Error(
                "响应是 HTML 页面而不是 SSE：当前访问域名可能未把 /ai-chat/ 反代到网关（可在环境变量 gatewayBase 填网关地址）",
              );
            }
            throw new Error(
              "响应类型不是 text/event-stream：" + (text ? text.slice(0, 400) : contentType),
            );
          });
        }
        if (!res.body) {
          throw new Error("当前浏览器不支持流式读取");
        }
        var reader = res.body.getReader();
        var decoder = new TextDecoder("utf-8");
        return pumpReader(reader, decoder, "", function (frame) {
          applyAiStreamFrame(streamState, frame.data, format);
          scheduleRender();
        });
      })
      .then(function () {
        if (!streamState.error && !state.ai.active) {
          aiSetStatus("已停止生成", false);
        } else if (!streamState.error) {
          aiSetStatus("生成完成", false);
        }
      })
      .catch(function (error) {
        if (error && error.name === "AbortError") {
          aiSetStatus("已停止生成", false);
        } else {
          streamState.error = error && error.message ? error.message : String(error);
          aiSetStatus("生成失败：" + streamState.error, true);
        }
      })
      .then(function () {
        aiUpdateBubble(assistantBubble, streamState);
        if (streamState.conversationId && !byId("rtAiConversation").value.trim()) {
          byId("rtAiConversation").placeholder = "conversationId（上次：" + streamState.conversationId + "）";
        }
        state.ai.active = false;
        aiUpdateButtons();
      });
  }

  function aiStop() {
    if (state.ai.controller) {
      state.ai.controller.abort();
    }
    state.ai.active = false;
    aiUpdateButtons();
  }

  function aiClear() {
    var box = byId("rtAiMessages");
    if (box) {
      box.innerHTML = "";
    }
    aiSetStatus("", false);
  }

  // ==================== 初始化 ====================

  function bindSubTabs() {
    var tabs = document.querySelectorAll(".realtime-tab");
    var panels = document.querySelectorAll(".realtime-panel");
    Array.prototype.forEach.call(tabs, function (tab) {
      tab.addEventListener("click", function () {
        var target = tab.getAttribute("data-rt");
        Array.prototype.forEach.call(tabs, function (item) {
          item.classList.toggle("active", item === tab);
        });
        Array.prototype.forEach.call(panels, function (panel) {
          panel.hidden = panel.getAttribute("data-panel") !== target;
        });
      });
    });
  }

  function init(options) {
    if (state.initialized) {
      if (options && options.getGatewayToken) {
        state.getGatewayToken = options.getGatewayToken;
      }
      return;
    }
    options = options || {};
    state.getGatewayToken = options.getGatewayToken || null;
    if (!byId("realtime-debug")) {
      return;
    }
    state.initialized = true;
    bindSubTabs();

    var wsConnectBtn = byId("rtWsConnect");
    if (wsConnectBtn) {
      wsConnectBtn.addEventListener("click", wsConnect);
      byId("rtWsSend").addEventListener("click", wsSend);
      byId("rtWsClear").addEventListener("click", function () {
        byId("rtWsLog").innerHTML = "";
        state.ws.logCount = 0;
      });
      byId("rtWsType").addEventListener("change", wsApplyTemplate);
      ["rtWsUserId", "rtWsLastMsgSeq", "rtWsLastNtfSeq"].forEach(function (id) {
        var el = byId(id);
        if (el) {
          el.addEventListener("input", wsUpdateButtons);
        }
      });
      wsApplyTemplate();
      wsUpdateButtons();
    }

    var sseConnectBtn = byId("rtSseConnect");
    if (sseConnectBtn) {
      sseConnectBtn.addEventListener("click", sseConnect);
      byId("rtSseClear").addEventListener("click", function () {
        state.sse.frames = [];
        renderSseLog();
      });
      var filterEl = byId("rtSseFilter");
      if (filterEl) {
        filterEl.addEventListener("input", renderSseLog);
      }
      ["rtSseUserId", "rtSseLastMsgSeq", "rtSseLastNtfSeq"].forEach(function (id) {
        var el = byId(id);
        if (el) {
          el.addEventListener("input", sseUpdateButtons);
        }
      });
      sseUpdateButtons();
    }

    var aiSendBtn = byId("rtAiSend");
    if (aiSendBtn) {
      aiSendBtn.addEventListener("click", aiSend);
      byId("rtAiStop").addEventListener("click", aiStop);
      byId("rtAiClear").addEventListener("click", aiClear);
      byId("rtAiInput").addEventListener("keydown", function (event) {
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
          event.preventDefault();
          aiSend();
        }
      });
      aiUpdateButtons();
    }
  }

  function show() {
    init();
  }

  function hide() {}

  root.MixRealtimeDebug = {
    init: init,
    show: show,
    hide: hide,
    parseSseBuffer: parseSseBuffer,
    createAiStreamState: createAiStreamState,
    applyAiStreamFrame: applyAiStreamFrame,
    escapeHtml: escapeHtml,
    renderMarkdown: renderMarkdown,
  };
})(typeof window !== "undefined" ? window : globalThis);
