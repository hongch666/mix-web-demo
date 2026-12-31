/**
 * Swagger UI 通用 JSON 展示：格式化 + 语法高亮
 *
 * - format(text)：能解析为 JSON 时按 2 空格缩进重排，否则原样返回
 * - highlight(text)：JSON 输出带高亮 span 的转义 HTML，非 JSON 仅做 HTML 转义
 * - render(el, text)：JSON 写入高亮 HTML，非 JSON 写入纯文本（textContent）
 */
(function (root) {
  "use strict";

  const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const TOKEN =
    /("(?:\\.|[^"\\])*")(\s*:)?|\b(?:true|false)\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[{}\[\],:]/g;
  const PUNCTUATION = /^[{}\[\],:]$/;

  function toText(value) {
    if (typeof value === "string") return value;
    if (value === null || value === undefined) return "";
    return String(value);
  }

  function escapeHtml(value) {
    return toText(value).replace(/[&<>"']/g, (ch) => ESCAPES[ch]);
  }

  function parse(value) {
    const text = toText(value);
    if (!text.trim()) return null;
    try {
      return JSON.stringify(JSON.parse(text), null, 2);
    } catch (error) {
      return null;
    }
  }

  function format(value) {
    const text = toText(value);
    const pretty = parse(text);
    return pretty === null ? text : pretty;
  }

  function highlightTokens(source) {
    let html = "";
    let last = 0;
    let match;
    TOKEN.lastIndex = 0;
    while ((match = TOKEN.exec(source)) !== null) {
      html += escapeHtml(source.slice(last, match.index));
      if (match[1] !== undefined) {
        if (match[2] !== undefined) {
          html += '<span class="json-key">' + escapeHtml(match[1]) + "</span>";
          html += '<span class="json-punctuation">' + escapeHtml(match[2]) + "</span>";
        } else {
          html += '<span class="json-string">' + escapeHtml(match[1]) + "</span>";
        }
      } else {
        const raw = match[0];
        let kind = "json-number";
        if (raw === "true" || raw === "false") kind = "json-boolean";
        else if (raw === "null") kind = "json-null";
        else if (PUNCTUATION.test(raw)) kind = "json-punctuation";
        html += '<span class="' + kind + '">' + escapeHtml(raw) + "</span>";
      }
      last = TOKEN.lastIndex;
    }
    return html + escapeHtml(source.slice(last));
  }

  function highlight(value) {
    const text = toText(value);
    const pretty = parse(text);
    return pretty === null ? escapeHtml(text) : highlightTokens(pretty);
  }

  function render(element, value) {
    if (!element) return;
    const text = toText(value);
    const pretty = parse(text);
    if (pretty === null) {
      element.textContent = text;
      return;
    }
    element.innerHTML = highlightTokens(pretty);
  }

  const api = { escapeHtml, format, highlight, render };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.MixJsonView = api;
})(typeof window !== "undefined" ? window : globalThis);
