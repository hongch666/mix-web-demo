/**
 * Swagger UI 环境变量存储（类似 Apifox 环境变量，内置本项目登录/验证码/二维码提取规则）
 *
 * - 变量持久化在浏览器 localStorage（key: mix-swagger-env-v1），面板中可手动新增、编辑、替换、清空
 * - 请求文本支持 {{变量名}} 语法（同时兼容 Swagger UI 对路径/查询参数编码后的 %7B%7B变量%7D%7D）
 * - 响应自动提取：图形验证码 captchaId、微信小程序码 ticket/scene、扫码状态与登录票据、
 *   登录/刷新/OAuth 兑换返回的 devToken/referenceToken/userId/username/sessionId、登出清空令牌
 * - 图片预览：验证码/小程序码 base64 在页面浮层直接显示
 */
(function (root) {
  "use strict";

  var STORAGE_KEY = "mix-swagger-env-v1";

  var BUILTIN_VARS = [
    {
      name: "devToken",
      description: "网关登录访问令牌，登录/刷新后自动写入；公共请求头 Authorization 自动使用（别名 token / accessToken）",
      secret: true,
    },
    {
      name: "refreshToken",
      description: "刷新令牌，登录/刷新后自动写入；POST /users/token/refresh 请求体可用 {{refreshToken}}",
      secret: true,
    },
    {
      name: "internalToken",
      description: "内部服务令牌，手动粘贴 ./mix token 生成值；内部接口 X-Internal-Token 与 gRPC metadata 自动使用",
      secret: true,
    },
    { name: "userId", description: "当前登录用户 ID，登录后自动写入（别名 user_id）" },
    { name: "username", description: "当前登录用户名，登录后自动写入" },
    { name: "sessionId", description: "当前登录会话 ID，登录/刷新后自动写入（别名 session_id）" },
    {
      name: "captchaId",
      description: "图形验证码 ID，GET /users/captcha 后自动写入；登录接口可用 {{captchaId}}（别名 captcha_id）",
    },
    {
      name: "githubTicket",
      description: "GitHub 登录一次性票据，签发后自动写入；兑换登录可用 {{githubTicket}}",
      secret: true,
    },
    {
      name: "googleTicket",
      description: "Google 登录一次性票据，签发后自动写入；兑换登录可用 {{googleTicket}}",
      secret: true,
    },
    {
      name: "wechatTicket",
      description: "微信小程序登录一次性票据，签发后自动写入；兑换登录可用 {{wechatTicket}}",
      secret: true,
    },
    {
      name: "wxTicket",
      description: "微信扫码会话标识，GET /wechat/qrcode 后自动写入；状态轮询可用 {{wxTicket}}（别名 wx_ticket）",
    },
    { name: "wxScene", description: "微信小程序码 scene，GET /wechat/qrcode 后自动写入（别名 wx_scene）" },
    { name: "wxStatus", description: "微信扫码状态，GET /wechat/qrcode/status 后自动写入（别名 wx_status）" },
    {
      name: "wxLoginTicket",
      description: "微信扫码确认后一次性登录票据，确认态自动写入；兑换登录可用 {{wxLoginTicket}}",
      secret: true,
    },
    {
      name: "wxConfirmToken",
      description: "微信小程序扫码确认令牌，POST /wechat/miniprogram/login 后自动写入",
      secret: true,
    },
    {
      name: "gatewayBase",
      description:
        "网关访问基地址，留空使用当前页面同源；页面域名未反代 /internal-proxy、/grpc-web、/ai-chat 时填浏览器可达的网关地址（如 https://gw.example.com）",
    },
  ];

  // 变量别名：支持 Apifox 常用名与后端字段原名（snake_case）
  var ALIASES = {
    token: "devToken",
    accessToken: "devToken",
    access_token: "devToken",
    refresh_token: "refreshToken",
    internal_token: "internalToken",
    user_id: "userId",
    session_id: "sessionId",
    captcha_id: "captchaId",
    github_ticket: "githubTicket",
    google_ticket: "googleTicket",
    wechat_ticket: "wechatTicket",
    wx_ticket: "wxTicket",
    wx_scene: "wxScene",
    wx_status: "wxStatus",
    wx_login_ticket: "wxLoginTicket",
    wx_confirm_token: "wxConfirmToken",
  };

  var LOGIN_PATHS = [
    "/users/login",
    "/users/token/refresh",
    "/users/github/token",
    "/users/google/token",
    "/users/wechat-miniprogram/token",
    "/wechat-miniprogram/token",
    "/wechat/miniprogram/direct-login",
  ];

  var TICKET_RULES = [
    ["/github/token-ticket", "githubTicket"],
    ["/google/token-ticket", "googleTicket"],
    ["/wechat-miniprogram/token-ticket", "wechatTicket"],
  ];

  var BUILTIN_MAP = {};
  BUILTIN_VARS.forEach(function (item) {
    BUILTIN_MAP[item.name] = item;
  });

  var state = {
    values: {},
    customNames: [],
    listeners: [],
    onApply: null,
    loaded: false,
    uiInitialized: false,
    editing: false,
  };

  // ==================== 存储 ====================

  function getStorage() {
    try {
      return root.localStorage || null;
    } catch (error) {
      return null;
    }
  }

  function hasOwn(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function initValues() {
    var values = {};
    BUILTIN_VARS.forEach(function (item) {
      values[item.name] = "";
    });
    return values;
  }

  function load() {
    state.values = initValues();
    state.customNames = [];
    state.loaded = true;
    var storage = getStorage();
    if (!storage) {
      return;
    }
    try {
      var raw = storage.getItem(STORAGE_KEY);
      if (!raw) {
        return;
      }
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        return;
      }
      var savedValues = parsed.values && typeof parsed.values === "object" ? parsed.values : {};
      Object.keys(savedValues).forEach(function (key) {
        if (!key || typeof savedValues[key] !== "string") {
          return;
        }
        state.values[key] = savedValues[key];
      });
      if (Array.isArray(parsed.customNames)) {
        parsed.customNames.forEach(function (name) {
          if (
            typeof name === "string" &&
            name &&
            !BUILTIN_MAP[name] &&
            state.customNames.indexOf(name) < 0
          ) {
            state.customNames.push(name);
            if (!hasOwn(state.values, name)) {
              state.values[name] = "";
            }
          }
        });
      }
    } catch (error) {
      // 损坏的本地数据忽略，保留内置空值
    }
  }

  function save() {
    var storage = getStorage();
    if (!storage) {
      return;
    }
    try {
      storage.setItem(
        STORAGE_KEY,
        JSON.stringify({ version: 1, values: state.values, customNames: state.customNames }),
      );
    } catch (error) {
      // 忽略配额或隐私模式写入失败
    }
  }

  function notify() {
    if (typeof state.onApply === "function") {
      try {
        state.onApply();
      } catch (error) {
        // 回调异常不影响存储
      }
    }
    state.listeners.forEach(function (listener) {
      try {
        listener();
      } catch (error) {
        // 忽略订阅者异常
      }
    });
  }

  function subscribe(listener) {
    if (typeof listener === "function") {
      state.listeners.push(listener);
    }
    return function () {
      state.listeners = state.listeners.filter(function (item) {
        return item !== listener;
      });
    };
  }

  // ==================== 变量读写 ====================

  function resolveAlias(name) {
    if (hasOwn(ALIASES, name)) {
      return ALIASES[name];
    }
    var lower = String(name).toLowerCase();
    var matched = "";
    Object.keys(ALIASES).some(function (key) {
      if (key.toLowerCase() === lower) {
        matched = ALIASES[key];
        return true;
      }
      return false;
    });
    return matched;
  }

  function resolveKey(name) {
    var raw = String(name == null ? "" : name).trim();
    if (!raw) {
      return raw;
    }
    if (hasOwn(state.values, raw) || BUILTIN_MAP[raw]) {
      return raw;
    }
    var aliased = resolveAlias(raw);
    if (aliased) {
      return aliased;
    }
    var lower = raw.toLowerCase();
    var keys = Object.keys(state.values);
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].toLowerCase() === lower) {
        return keys[i];
      }
    }
    return raw;
  }

  function ensureLoaded() {
    if (!state.loaded) {
      load();
    }
  }

  function get(name) {
    ensureLoaded();
    var key = resolveKey(name);
    if (hasOwn(state.values, key)) {
      return state.values[key];
    }
    return "";
  }

  function set(name, value) {
    ensureLoaded();
    var key = String(name == null ? "" : name).trim();
    if (!key) {
      return;
    }
    if (!BUILTIN_MAP[key] && state.customNames.indexOf(key) < 0) {
      state.customNames.push(key);
    }
    state.values[key] = value == null ? "" : String(value);
    save();
    notify();
  }

  function setMany(mapping) {
    ensureLoaded();
    if (!mapping || typeof mapping !== "object") {
      return;
    }
    var changed = false;
    Object.keys(mapping).forEach(function (rawKey) {
      var key = String(rawKey == null ? "" : rawKey).trim();
      if (!key) {
        return;
      }
      var resolved = BUILTIN_MAP[key] ? key : resolveAlias(key) || key;
      if (!BUILTIN_MAP[resolved] && state.customNames.indexOf(resolved) < 0) {
        state.customNames.push(resolved);
      }
      var next = mapping[rawKey] == null ? "" : String(mapping[rawKey]);
      if (state.values[resolved] !== next) {
        state.values[resolved] = next;
        changed = true;
      }
    });
    if (changed) {
      save();
      notify();
    }
  }

  function remove(name) {
    ensureLoaded();
    var key = resolveKey(name);
    if (BUILTIN_MAP[key]) {
      return false;
    }
    if (hasOwn(state.values, key)) {
      delete state.values[key];
    }
    state.customNames = state.customNames.filter(function (item) {
      return item !== key;
    });
    save();
    notify();
    return true;
  }

  function reset() {
    state.values = initValues();
    state.customNames = [];
    save();
    notify();
  }

  function all() {
    ensureLoaded();
    var list = BUILTIN_VARS.map(function (item) {
      return {
        name: item.name,
        value: state.values[item.name] || "",
        description: item.description || "",
        secret: Boolean(item.secret),
        builtin: true,
      };
    });
    state.customNames.forEach(function (name) {
      list.push({
        name: name,
        value: state.values[name] || "",
        description: "自定义变量",
        secret: false,
        builtin: false,
      });
    });
    return list;
  }

  function resolveValue(name) {
    ensureLoaded();
    var key = resolveKey(name);
    if (hasOwn(state.values, key)) {
      return state.values[key];
    }
    return undefined;
  }

  // ==================== {{变量}} 替换 ====================

  function replace(text, options) {
    options = options || {};
    if (text === undefined || text === null) {
      return text;
    }
    var source = String(text);
    if (
      source.indexOf("{{") < 0 &&
      source.indexOf("%7B%7B") < 0 &&
      source.indexOf("%7b%7b") < 0
    ) {
      return source;
    }
    function encodeValue(value) {
      return options.urlEncode ? encodeURIComponent(value) : value;
    }
    // 未编码形式：{{var}}
    source = source.replace(/\{\{\s*([^{}]+?)\s*\}\}/g, function (match, name) {
      var value = resolveValue(name);
      if (value === undefined) {
        return match;
      }
      return encodeValue(value);
    });
    // Swagger UI 对路径/查询参数值编码后的形式：%7B%7Bvar%7D%7D
    source = source.replace(/%7B%7B\s*([^%\s]+?)\s*%7D%7D/gi, function (match, name) {
      var decoded = name;
      try {
        decoded = decodeURIComponent(name);
      } catch (error) {
        decoded = name;
      }
      var value = resolveValue(decoded);
      if (value === undefined) {
        return match;
      }
      return encodeValue(value);
    });
    return source;
  }

  // ==================== 密码前置摘要（纯 JS 同步 SHA-256，兼容 http 非安全上下文） ====================

  var SHA256_K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ]);

  function rotr(value, bits) {
    return ((value >>> bits) | (value << (32 - bits))) >>> 0;
  }

  function utf8Bytes(input) {
    var text = String(input == null ? "" : input);
    if (typeof root.TextEncoder === "function") {
      return new root.TextEncoder().encode(text);
    }
    var encoded = unescape(encodeURIComponent(text));
    var bytes = new Uint8Array(encoded.length);
    for (var i = 0; i < encoded.length; i++) {
      bytes[i] = encoded.charCodeAt(i);
    }
    return bytes;
  }

  function sha256Hex(input) {
    var bytes = utf8Bytes(input);
    var bitLength = bytes.length * 8;
    var paddedLength = ((bytes.length + 9 + 63) >> 6) << 6;
    var padded = new Uint8Array(paddedLength);
    padded.set(bytes);
    padded[bytes.length] = 0x80;
    var view = new DataView(padded.buffer);
    view.setUint32(paddedLength - 8, Math.floor(bitLength / 4294967296), false);
    view.setUint32(paddedLength - 4, bitLength % 4294967296, false);

    var h0 = 0x6a09e667;
    var h1 = 0xbb67ae85;
    var h2 = 0x3c6ef372;
    var h3 = 0xa54ff53a;
    var h4 = 0x510e527f;
    var h5 = 0x9b05688c;
    var h6 = 0x1f83d9ab;
    var h7 = 0x5be0cd19;
    var w = new Uint32Array(64);

    for (var offset = 0; offset < padded.length; offset += 64) {
      for (var i = 0; i < 16; i++) {
        w[i] = view.getUint32(offset + i * 4, false);
      }
      for (var j = 16; j < 64; j++) {
        var s0 = (rotr(w[j - 15], 7) ^ rotr(w[j - 15], 18) ^ (w[j - 15] >>> 3)) >>> 0;
        var s1 = (rotr(w[j - 2], 17) ^ rotr(w[j - 2], 19) ^ (w[j - 2] >>> 10)) >>> 0;
        w[j] = (w[j - 16] + s0 + w[j - 7] + s1) >>> 0;
      }
      var a = h0;
      var b = h1;
      var c = h2;
      var d = h3;
      var e = h4;
      var f = h5;
      var g = h6;
      var h = h7;
      for (var k = 0; k < 64; k++) {
        var S1 = (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) >>> 0;
        var ch = ((e & f) ^ (~e & g)) >>> 0;
        var temp1 = (h + S1 + ch + SHA256_K[k] + w[k]) >>> 0;
        var S0 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) >>> 0;
        var maj = ((a & b) ^ (a & c) ^ (b & c)) >>> 0;
        var temp2 = (S0 + maj) >>> 0;
        h = g;
        g = f;
        f = e;
        e = (d + temp1) >>> 0;
        d = c;
        c = b;
        b = a;
        a = (temp1 + temp2) >>> 0;
      }
      h0 = (h0 + a) >>> 0;
      h1 = (h1 + b) >>> 0;
      h2 = (h2 + c) >>> 0;
      h3 = (h3 + d) >>> 0;
      h4 = (h4 + e) >>> 0;
      h5 = (h5 + f) >>> 0;
      h6 = (h6 + g) >>> 0;
      h7 = (h7 + h) >>> 0;
    }
    return [h0, h1, h2, h3, h4, h5, h6, h7]
      .map(function (value) {
        return ("00000000" + value.toString(16)).slice(-8);
      })
      .join("");
  }

  // 需要前置 SHA256 摘要的接口与密码字段（与 Spring DTO 的 64 位摘要校验一一对应）
  var PASSWORD_RULES = [
    { method: "POST", pattern: /\/users\/login$/, fields: ["password"] },
    { method: "POST", pattern: /\/users\/register$/, fields: ["password"] },
    { method: "POST", pattern: /\/users\/?$/, fields: ["password"] },
    { method: "PUT", pattern: /\/users\/?$/, fields: ["password"] },
    { method: "POST", pattern: /\/users\/email\/reset-password$/, fields: ["newPassword"] },
    { method: "POST", pattern: /\/users\/sms\/reset-password$/, fields: ["newPassword"] },
    { method: "POST", pattern: /\/users\/admin\/reset-all-passwords$/, fields: ["password"] },
    { method: "POST", pattern: /\/users\/admin\/reset-password\/[^/]+$/, fields: ["password"] },
  ];

  function normalizeRequestPath(url) {
    var raw = String(url == null ? "" : url).split("?")[0].split("#")[0];
    raw = raw.replace(/^[a-z]+:\/\/[^/]+/i, "");
    raw = raw.replace(/^\/internal-proxy\/[^/]+/, "");
    return raw || "/";
  }

  function passwordFieldsForRequest(method, url) {
    var upper = String(method || "post").toUpperCase();
    var path = normalizeRequestPath(url);
    for (var i = 0; i < PASSWORD_RULES.length; i++) {
      var rule = PASSWORD_RULES[i];
      if (rule.method === upper && rule.pattern.test(path)) {
        return rule.fields.slice();
      }
    }
    return [];
  }

  function isSha256Digest(value) {
    return /^[a-fA-F0-9]{64}$/.test(String(value == null ? "" : value));
  }

  // 对请求体 JSON 中的密码字段做前置处理：明文密码转为 64 位小写 SHA256 摘要；空值或已是摘要保持原样
  function hashPasswordPayload(method, url, bodyText) {
    if (typeof bodyText !== "string" || !bodyText) {
      return bodyText;
    }
    var fields = passwordFieldsForRequest(method, url);
    if (!fields.length) {
      return bodyText;
    }
    var payload;
    try {
      payload = JSON.parse(bodyText);
    } catch (error) {
      return bodyText;
    }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      return bodyText;
    }
    var changed = false;
    fields.forEach(function (field) {
      var value = payload[field];
      if (typeof value === "string" && value !== "" && !isSha256Digest(value)) {
        payload[field] = sha256Hex(value);
        changed = true;
      }
    });
    return changed ? JSON.stringify(payload) : bodyText;
  }

  // ==================== 响应自动提取 ====================

  function pickField(data, keys) {
    for (var i = 0; i < keys.length; i++) {
      var value = data[keys[i]];
      if (value !== undefined && value !== null && value !== "") {
        return value;
      }
    }
    return undefined;
  }

  function normalizeImageDataUrl(value) {
    var text = String(value == null ? "" : value).trim();
    if (!text) {
      return "";
    }
    if (/^data:/i.test(text)) {
      return text;
    }
    return "data:image/png;base64," + text;
  }

  function endsWithPath(path, suffix) {
    return path === suffix || (path.length > suffix.length && path.slice(-suffix.length) === suffix);
  }

  function extractFromResponse(url, status, payload) {
    var result = { updates: {}, image: null, message: "" };
    if (typeof status === "number" && (status < 200 || status >= 300)) {
      return result;
    }
    var path = String(url == null ? "" : url).split("?")[0].split("#")[0];
    path = path.replace(/^[a-z]+:\/\/[^/]+/i, "");
    var body = payload;
    if (typeof body === "string") {
      try {
        body = JSON.parse(body);
      } catch (error) {
        body = null;
      }
    }
    if (!body || typeof body !== "object") {
      return result;
    }
    if (body.code !== undefined && body.code !== null && Number(body.code) !== 200) {
      return result;
    }
    // 登出：清空令牌与会话变量（登出响应 data 为 null，不依赖 data 对象）
    if (endsWithPath(path, "/users/logout")) {
      result.updates = { devToken: "", refreshToken: "", sessionId: "" };
      result.message = "已退出登录，已清空 devToken、refreshToken、sessionId";
      return result;
    }
    var data = body.data;
    if (!data || typeof data !== "object") {
      return result;
    }

    // 图形验证码：captcha_id + image_base64
    if (endsWithPath(path, "/users/captcha")) {
      var captchaId = pickField(data, ["captcha_id", "captchaId"]);
      var imageBase64 = pickField(data, ["image_base64", "imageBase64"]);
      if (captchaId !== undefined) {
        result.updates.captchaId = String(captchaId);
      }
      if (imageBase64 !== undefined) {
        result.image = {
          kind: "图形验证码",
          dataUrl: normalizeImageDataUrl(imageBase64),
          caption: captchaId !== undefined ? "captchaId=" + captchaId : "",
        };
      }
      result.message =
        captchaId !== undefined ? "已自动写入变量 captchaId（登录请求可用 {{captchaId}}）" : "";
      return result;
    }

    // 微信小程序码：ticket + scene + qrcode(data URL)
    if (endsWithPath(path, "/wechat/qrcode")) {
      var wxTicketValue = pickField(data, ["ticket"]);
      var wxSceneValue = pickField(data, ["scene"]);
      var qrcodeValue = pickField(data, ["qrcode"]);
      if (wxTicketValue !== undefined) {
        result.updates.wxTicket = String(wxTicketValue);
      }
      if (wxSceneValue !== undefined) {
        result.updates.wxScene = String(wxSceneValue);
      }
      if (qrcodeValue !== undefined) {
        result.image = {
          kind: "微信小程序码",
          dataUrl: normalizeImageDataUrl(qrcodeValue),
          caption: wxTicketValue !== undefined ? "wxTicket=" + wxTicketValue : "",
        };
      }
      var wxKeys = Object.keys(result.updates);
      result.message = wxKeys.length ? "已自动写入变量 " + wxKeys.join("、") : "";
      return result;
    }

    // 微信扫码状态：status + 确认态一次性登录票据 ticket
    if (endsWithPath(path, "/wechat/qrcode/status")) {
      var wxStatusValue = pickField(data, ["status"]);
      var wxLoginTicketValue = pickField(data, ["ticket"]);
      if (wxStatusValue !== undefined) {
        result.updates.wxStatus = String(wxStatusValue);
      }
      if (wxLoginTicketValue !== undefined) {
        result.updates.wxLoginTicket = String(wxLoginTicketValue);
      }
      var statusKeys = Object.keys(result.updates);
      result.message = statusKeys.length ? "已自动写入变量 " + statusKeys.join("、") : "";
      return result;
    }

    // 小程序扫码换取确认令牌
    if (endsWithPath(path, "/wechat/miniprogram/login")) {
      var confirmToken = pickField(data, ["confirm_token", "confirmToken"]);
      if (confirmToken !== undefined) {
        result.updates.wxConfirmToken = String(confirmToken);
        result.message = "已自动写入变量 wxConfirmToken";
      }
      return result;
    }

    // OAuth 一次性登录票据（内部签发接口）
    for (var r = 0; r < TICKET_RULES.length; r++) {
      if (endsWithPath(path, TICKET_RULES[r][0])) {
        var ticket = pickField(data, ["ticket"]);
        if (ticket !== undefined) {
          result.updates[TICKET_RULES[r][1]] = String(ticket);
          result.message = "已自动写入变量 " + TICKET_RULES[r][1];
        }
        return result;
      }
    }

    // 登录 / 刷新 / OAuth 兑换：写入令牌与用户信息
    for (var i = 0; i < LOGIN_PATHS.length; i++) {
      if (endsWithPath(path, LOGIN_PATHS[i])) {
        var updates = {
          devToken: pickField(data, ["access_token", "accessToken"]),
          refreshToken: pickField(data, ["refresh_token", "refreshToken"]),
          userId: pickField(data, ["user_id", "userId"]),
          username: pickField(data, ["username"]),
          sessionId: pickField(data, ["session_id", "sessionId"]),
        };
        var keys = [];
        Object.keys(updates).forEach(function (key) {
          if (updates[key] !== undefined) {
            result.updates[key] = String(updates[key]);
            keys.push(key);
          }
        });
        result.message = keys.length ? "已自动写入变量 " + keys.join("、") : "";
        return result;
      }
    }

    return result;
  }

  // ==================== 网关基地址与请求路径拼接 ====================

  function gatewayBase() {
    ensureLoaded();
    var base = String(state.values.gatewayBase || "").trim().replace(/\/+$/, "");
    if (!base && root.location && root.location.origin) {
      base = String(root.location.origin).replace(/\/+$/, "");
    }
    return base;
  }

  // 拼接网关 HTTP 请求地址：gatewayBase 为空时使用当前页面同源地址
  function gatewayUrl(path) {
    var raw = String(path == null ? "" : path);
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(raw)) {
      return raw;
    }
    var target = raw.charAt(0) === "/" ? raw : "/" + raw;
    var base = gatewayBase();
    return base ? base + target : target;
  }

  // 拼接网关 WebSocket 地址：http/https 自动转换为 ws/wss
  function gatewayWsUrl(path) {
    var raw = String(path == null ? "" : path);
    if (/^wss?:\/\//i.test(raw)) {
      return raw;
    }
    var target = raw.charAt(0) === "/" ? raw : "/" + raw;
    var base = gatewayBase();
    if (!base) {
      return target;
    }
    return base.replace(/^http:/i, "ws:").replace(/^https:/i, "wss:") + target;
  }

  // ==================== 参数 {{变量}} 校验放宽 ====================

  // Swagger UI 会按 OpenAPI 参数类型校验 Path/Query/Header 输入值，integer/number/boolean/enum 等类型
  // 输入 {{变量}} 会被拦下；这里仅针对传给 Swagger UI 的展示规范，把这些标量参数放宽为 string 并保留原类型说明
  function relaxParameterSchemasForVariables(spec) {
    if (!spec || typeof spec !== "object" || !spec.paths || typeof spec.paths !== "object") {
      return spec;
    }
    var nextPaths = {};
    Object.keys(spec.paths).forEach(function (path) {
      var pathItem = spec.paths[path];
      if (!pathItem || typeof pathItem !== "object") {
        nextPaths[path] = pathItem;
        return;
      }
      var nextItem = Object.assign({}, pathItem);
      Object.keys(pathItem).forEach(function (method) {
        var operation = pathItem[method];
        if (!operation || typeof operation !== "object" || !Array.isArray(operation.parameters)) {
          return;
        }
        var nextParams = operation.parameters.map(function (param) {
          if (
            !param ||
            typeof param !== "object" ||
            !param.schema ||
            typeof param.schema !== "object" ||
            param.in === "body"
          ) {
            return param;
          }
          var schema = param.schema;
          if (schema.$ref || schema.type === "array" || schema.type === "object" || schema.items) {
            return param;
          }
          var rawType = schema.type;
          var scalarType = Array.isArray(rawType)
            ? rawType
                .filter(function (type) {
                  return type && type !== "null";
                })
                .join("|")
            : typeof rawType === "string"
              ? rawType
              : "";
          var hasEnum = Array.isArray(schema.enum) && schema.enum.length > 0;
          var hasComposite = Boolean(schema.anyOf || schema.oneOf || schema.allOf);
          if (!scalarType && !hasEnum && !hasComposite) {
            return param;
          }
          if (scalarType === "string" && !hasEnum && !hasComposite) {
            return param;
          }
          var nextParam = Object.assign({}, param);
          var hints = [];
          if (scalarType) {
            hints.push("原类型 " + scalarType);
          }
          if (hasEnum) {
            hints.push("可选值 " + schema.enum.join(" / "));
          }
          var description = String(param.description || "");
          if (hints.length && description.indexOf("支持 {{变量}}") < 0) {
            description = (description ? description + "；" : "") + hints.join("；") + "；支持 {{变量}}";
          }
          nextParam.description = description;
          nextParam.schema = { type: "string" };
          return nextParam;
        });
        nextItem[method] = Object.assign({}, operation, { parameters: nextParams });
      });
      nextPaths[path] = nextItem;
    });
    return Object.assign({}, spec, { paths: nextPaths });
  }

  // ==================== 页面 UI（变量面板 / 图片预览 / Toast） ====================

  var toastTimer = null;
  var maxToastTimer = null;

  function doc() {
    return root.document || null;
  }

  function showToast(message) {
    var documentRef = doc();
    if (!documentRef || !message) {
      return;
    }
    var el = documentRef.getElementById("envToast");
    if (!el) {
      return;
    }
    el.textContent = message;
    el.classList.add("show");
    if (toastTimer) {
      clearTimeout(toastTimer);
    }
    toastTimer = setTimeout(function () {
      el.classList.remove("show");
    }, 3200);
  }

  function showImage(image) {
    var documentRef = doc();
    if (!documentRef || !image || !image.dataUrl) {
      return;
    }
    var box = documentRef.getElementById("imagePreview");
    var img = documentRef.getElementById("imagePreviewImg");
    var title = documentRef.getElementById("imagePreviewTitle");
    var caption = documentRef.getElementById("imagePreviewCaption");
    if (!box || !img) {
      return;
    }
    img.src = image.dataUrl;
    if (title) {
      title.textContent = image.kind || "图片预览";
    }
    if (caption) {
      caption.textContent = image.caption || "";
    }
    box.hidden = false;
  }

  function hideImage() {
    var documentRef = doc();
    if (!documentRef) {
      return;
    }
    var box = documentRef.getElementById("imagePreview");
    if (box) {
      box.hidden = true;
    }
    var img = documentRef.getElementById("imagePreviewImg");
    if (img) {
      img.removeAttribute("src");
    }
  }

  function handleResponse(url, status, payload) {
    var extracted = extractFromResponse(url, status, payload);
    if (Object.keys(extracted.updates || {}).length) {
      setMany(extracted.updates);
    }
    if (extracted.image) {
      showImage(extracted.image);
    }
    if (extracted.message) {
      showToast(extracted.message);
    }
    return extracted;
  }

  function initUi(options) {
    options = options || {};
    state.onApply = options.onApply || null;
    ensureLoaded();
    var documentRef = doc();
    if (!documentRef || state.uiInitialized) {
      renderCount();
      return;
    }
    var panel = documentRef.getElementById("envPanel");
    if (!panel) {
      return;
    }
    state.uiInitialized = true;
    var toggle = documentRef.getElementById("envToggle");
    var backdrop = documentRef.getElementById("envBackdrop");
    var closeBtn = documentRef.getElementById("envClose");
    var rowsEl = documentRef.getElementById("envRows");
    var addBtn = documentRef.getElementById("envAddBtn");
    var resetBtn = documentRef.getElementById("envResetBtn");
    var imageClose = documentRef.getElementById("imagePreviewClose");

    function openPanel() {
      renderRows();
      panel.classList.add("open");
      if (backdrop) {
        backdrop.classList.add("show");
      }
    }

    function closePanel() {
      panel.classList.remove("open");
      if (backdrop) {
        backdrop.classList.remove("show");
      }
    }

    function makeRow(item) {
      var row = documentRef.createElement("div");
      row.className = "env-row";
      row.setAttribute("data-var", item.name);

      var head = documentRef.createElement("div");
      head.className = "env-row-head";
      if (item.builtin) {
        var nameCode = documentRef.createElement("code");
        nameCode.className = "env-row-name";
        nameCode.textContent = item.name;
        head.appendChild(nameCode);
      } else {
        var nameInput = documentRef.createElement("input");
        nameInput.type = "text";
        nameInput.className = "env-row-name-input";
        nameInput.value = item.name;
        nameInput.setAttribute("aria-label", "变量名");
        nameInput.addEventListener("change", function () {
          renameVar(item.name, nameInput.value.trim());
          renderRows();
        });
        head.appendChild(nameInput);
        var delBtn = documentRef.createElement("button");
        delBtn.type = "button";
        delBtn.className = "env-row-del";
        delBtn.textContent = "删除";
        delBtn.addEventListener("click", function () {
          remove(item.name);
          renderRows();
        });
        head.appendChild(delBtn);
      }
      var desc = documentRef.createElement("span");
      desc.className = "env-row-desc";
      desc.textContent = item.description || "";
      head.appendChild(desc);
      row.appendChild(head);

      var inputWrap = documentRef.createElement("div");
      inputWrap.className = "env-row-input";
      var input = documentRef.createElement("input");
      input.type = item.secret ? "password" : "text";
      input.value = item.value || "";
      input.placeholder = "值（支持 {{其他变量}}）";
      input.autocomplete = "off";
      input.spellcheck = false;
      input.setAttribute("aria-label", item.name + " 的值");
      input.addEventListener("focus", function () {
        state.editing = true;
      });
      input.addEventListener("blur", function () {
        state.editing = false;
      });
      input.addEventListener("input", function () {
        state.editing = true;
        set(item.name, input.value);
        renderCount();
      });
      inputWrap.appendChild(input);
      if (item.secret) {
        var eye = documentRef.createElement("button");
        eye.type = "button";
        eye.className = "env-row-eye";
        eye.textContent = "显示";
        eye.addEventListener("click", function () {
          var showing = input.type === "password";
          input.type = showing ? "text" : "password";
          eye.textContent = showing ? "隐藏" : "显示";
        });
        inputWrap.appendChild(eye);
      }
      row.appendChild(inputWrap);
      return row;
    }

    function renderRows() {
      if (!rowsEl) {
        return;
      }
      rowsEl.innerHTML = "";
      all().forEach(function (item) {
        rowsEl.appendChild(makeRow(item));
      });
      renderCount();
    }

    function renderCount() {
      var countEl = documentRef.getElementById("envCount");
      if (!countEl) {
        return;
      }
      var items = all();
      var filled = items.filter(function (item) {
        return String(item.value || "").trim() !== "";
      }).length;
      countEl.textContent = filled + "/" + items.length;
    }

    function renameVar(oldName, newName) {
      if (!newName || newName === oldName) {
        return;
      }
      if (BUILTIN_MAP[newName] || hasOwn(state.values, newName)) {
        showToast("变量名已存在或与内置变量冲突：" + newName);
        return;
      }
      var value = state.values[oldName] || "";
      delete state.values[oldName];
      state.customNames = state.customNames.map(function (name) {
        return name === oldName ? newName : name;
      });
      state.values[newName] = value;
      save();
      notify();
      renderRows();
    }

    if (toggle) {
      toggle.addEventListener("click", openPanel);
    }
    if (closeBtn) {
      closeBtn.addEventListener("click", closePanel);
    }
    if (backdrop) {
      backdrop.addEventListener("click", closePanel);
    }
    if (imageClose) {
      imageClose.addEventListener("click", hideImage);
    }
    if (addBtn) {
      addBtn.addEventListener("click", function () {
        var index = 1;
        var name = "custom" + index;
        while (hasOwn(state.values, name)) {
          index += 1;
          name = "custom" + index;
        }
        state.customNames.push(name);
        state.values[name] = "";
        save();
        renderRows();
        var row = rowsEl ? rowsEl.querySelector('[data-var="' + name + '"] input') : null;
        if (row) {
          row.focus();
        }
      });
    }
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        if (root.confirm && !root.confirm("确定清空全部环境变量并删除自定义变量？")) {
          return;
        }
        reset();
        renderRows();
        showToast("环境变量已清空");
      });
    }
    // 变量面板打开且未在编辑时同步最新值（例如自动提取后），避免输入过程中重建 DOM 打断光标
    subscribe(function () {
      renderCount();
      if (panel.classList.contains("open") && !state.editing) {
        renderRows();
      }
    });
    renderCount();
  }

  root.MixSwaggerEnv = {
    BUILTIN_VARS: BUILTIN_VARS,
    ALIASES: ALIASES,
    load: load,
    get: get,
    set: set,
    setMany: setMany,
    remove: remove,
    reset: reset,
    all: all,
    subscribe: subscribe,
    replace: replace,
    sha256Hex: sha256Hex,
    passwordFieldsForRequest: passwordFieldsForRequest,
    isSha256Digest: isSha256Digest,
    hashPasswordPayload: hashPasswordPayload,
    gatewayBase: gatewayBase,
    gatewayUrl: gatewayUrl,
    gatewayWsUrl: gatewayWsUrl,
    relaxParameterSchemasForVariables: relaxParameterSchemasForVariables,
    normalizeImageDataUrl: normalizeImageDataUrl,
    extractFromResponse: extractFromResponse,
    handleResponse: handleResponse,
    initUi: initUi,
    showImage: showImage,
    hideImage: hideImage,
    showToast: showToast,
  };
})(typeof window !== "undefined" ? window : globalThis);
