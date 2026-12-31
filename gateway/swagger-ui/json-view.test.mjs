import { createRequire } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const { escapeHtml, format, highlight, render } = require("./json-view.js");

test("formats valid JSON and leaves non-JSON text unchanged", () => {
  assert.equal(format('{"b":1,"a":[true,null]}'), '{\n  "b": 1,\n  "a": [\n    true,\n    null\n  ]\n}');
  assert.equal(format("<html>bad gateway</html>"), "<html>bad gateway</html>");
  assert.equal(format(""), "");
  assert.equal(format(null), "");
});

test("highlights JSON tokens and escapes HTML in text", () => {
  const html = highlight('{"name":"<img src=x>","count":3,"ok":false,"empty":null}');
  assert.match(html, /<span class="json-key">&quot;name&quot;<\/span>/);
  assert.match(html, /<span class="json-string">&quot;&lt;img src=x&gt;&quot;<\/span>/);
  assert.match(html, /<span class="json-number">3<\/span>/);
  assert.match(html, /<span class="json-boolean">false<\/span>/);
  assert.match(html, /<span class="json-null">null<\/span>/);
  assert.ok(!html.includes("<img"));
  assert.equal(escapeHtml("<&>\"'"), "&lt;&amp;&gt;&quot;&#39;");
});

test("escapes non-JSON output without adding highlight spans", () => {
  const html = highlight("<html>bad gateway 502</html>");
  assert.equal(html, "&lt;html&gt;bad gateway 502&lt;/html&gt;");
  assert.ok(!html.includes("json-number"));
});

test("renders JSON as highlighted HTML and plain text as textContent", () => {
  const jsonEl = { innerHTML: "", textContent: "" };
  render(jsonEl, '{"id":1}');
  assert.match(jsonEl.innerHTML, /json-key/);
  assert.equal(jsonEl.textContent, "");

  const textEl = { innerHTML: "", textContent: "" };
  render(textEl, "plain <text>");
  assert.equal(textEl.innerHTML, "");
  assert.equal(textEl.textContent, "plain <text>");
});
