import { createRequire } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const { buildQuery, endpoint, formatResponse, interpolate, selectedFields } = require("./graphql-debug.js");

test("generates variables and nested selection for a published query", () => {
  const root = { name: "article", type: "Article", args: [{ name: "id", type: "ID!" }] };
  const types = { Article: [{ name: "id", type: "ID!", args: [] }] };
  const selected = selectedFields("query ArticleDetailQuery($id: ID!) { article(id: $id) { id } }");
  assert.deepEqual([...selected], ["article", "article.id"]);
  assert.deepEqual(buildQuery("ArticleDetailQuery", root, types, selected), {
    query: "query ArticleDetailQuery($id: ID!) {\n  article(id: $id) {\n    id\n  }\n}",
    variables: { id: "1" },
  });
});

test("interpolates only configured variables and derives both endpoint modes", () => {
  const base = (path) => "https://example.com/api" + path;
  assert.equal(endpoint(base, "", "dev"), "https://example.com/api/graphql");
  assert.equal(endpoint(base, "spring", "compose"), "https://example.com/api/internal-proxy/spring/_graphql");
  assert.equal(endpoint(base, "fastapi", "dev"), "http://localhost:8084/_graphql");
  assert.equal(endpoint((path) => "https://example.com" + path, "", "compose"), "https://example.com/graphql");
  assert.equal(interpolate('{"id":"{{userId}}"}', () => "43"), '{"id":"43"}');
  assert.throws(() => interpolate("{{missing}}", () => undefined), /missing/);
});

test("pretty prints JSON responses and keeps non-JSON bodies as-is", () => {
  const payload = '{"errors":[{"message":"文章不存在","extensions":{"httpStatus":404}}],"data":{"article":null}}';
  assert.equal(
    formatResponse(payload),
    JSON.stringify(JSON.parse(payload), null, 2),
  );
  assert.match(formatResponse(payload), /\n  "errors": \[\n/);
  assert.equal(formatResponse("<html>bad gateway</html>"), "<html>bad gateway</html>");
  assert.equal(formatResponse(""), "");
});
