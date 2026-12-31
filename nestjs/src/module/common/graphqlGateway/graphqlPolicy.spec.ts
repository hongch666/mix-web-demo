import { Messages } from "src/common/constants";
import { validateGraphqlRequest } from "./graphqlPolicy";

/** 断言请求被策略拒绝并返回对应中文提示 */
function expectRejected(body: unknown, message: string): void {
  expect(() => validateGraphqlRequest(body)).toThrow(message);
}

describe("GraphQL gateway request policy", () => {
  it("accepts registered names with their corresponding root fields", () => {
    expect(
      validateGraphqlRequest({
        operationName: "ArticleDetailQuery",
        query: "query ArticleDetailQuery { article(id: 1) { id } }",
      }),
    ).toBe("ArticleDetailQuery");
  });

  it.each([
    [
      "unregistered operation",
      "Unregistered",
      "query Unregistered { article(id: 1) { id } }",
    ],
    [
      "mismatched root",
      "ArticleDetailQuery",
      "query ArticleDetailQuery { wordCloudQuery }",
    ],
    [
      "duplicated roots",
      "ArticleDetailQuery",
      "query ArticleDetailQuery { a: article(id: 1) { id } b: article(id: 2) { id } }",
    ],
    [
      "cyclic fragment",
      "ArticleDetailQuery",
      "query ArticleDetailQuery { article(id: 1) { ...A } } fragment A on Article { ...A }",
    ],
    [
      "mutation",
      "ArticleDetailQuery",
      "mutation ArticleDetailQuery { article(id: 1) { id } }",
    ],
  ])("rejects %s", (_, operationName, query) => {
    expect(() => validateGraphqlRequest({ operationName, query })).toThrow();
  });

  it.each([[null], [[]], ["query"], [42]])(
    "rejects non-object request body: %p",
    (body) => {
      expectRejected(body, Messages.GRAPHQL_BODY_INVALID);
    },
  );

  it("rejects missing or non-string query and operationName", () => {
    expectRejected(
      { operationName: "ArticleDetailQuery" },
      Messages.GRAPHQL_QUERY_NOT_ALLOWED,
    );
    expectRejected(
      { query: "query ArticleDetailQuery { article(id: 1) { id } }" },
      Messages.GRAPHQL_QUERY_NOT_ALLOWED,
    );
    const query = "query ArticleDetailQuery { article(id: 1) { id } }";
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query: `${query}${" ".repeat(65536)}`,
      },
      Messages.GRAPHQL_QUERY_NOT_ALLOWED,
    );
  });

  it("rejects query with multiple operations", () => {
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query:
          "query ArticleDetailQuery { article(id: 1) { id } } query Other { article(id: 2) { id } }",
      },
      Messages.GRAPHQL_OPERATION_INVALID,
    );
  });

  it("rejects operation name that does not match the document", () => {
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query: "query Other { article(id: 1) { id } }",
      },
      Messages.GRAPHQL_OPERATION_INVALID,
    );
  });

  it("rejects missing fragment definition", () => {
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query: "query ArticleDetailQuery { article(id: 1) { ...Missing } }",
      },
      Messages.GRAPHQL_FRAGMENT_INVALID,
    );
  });

  it("rejects queries deeper than max depth", () => {
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query:
          "query ArticleDetailQuery { article(id: 1) { a { b { c { d { e { f { g { h { i } } } } } } } } } }",
      },
      Messages.GRAPHQL_COMPLEXITY_EXCEEDED,
    );
  });

  it("rejects queries with too many fields", () => {
    const fields = Array.from({ length: 161 }, (_, index) => `f${index + 1}`);
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query: `query ArticleDetailQuery { article(id: 1) { ${fields.join(" ")} } }`,
      },
      Messages.GRAPHQL_FIELDS_EXCEEDED,
    );
  });

  it("rejects queries with too many aliases", () => {
    const aliases = Array.from(
      { length: 13 },
      (_, index) => `a${index + 1}: id`,
    );
    expectRejected(
      {
        operationName: "ArticleDetailQuery",
        query: `query ArticleDetailQuery { article(id: 1) { ${aliases.join(" ")} } }`,
      },
      Messages.GRAPHQL_FIELDS_EXCEEDED,
    );
  });

  it("rejects query that has syntax error", () => {
    expect(() =>
      validateGraphqlRequest({
        operationName: "ArticleDetailQuery",
        query: "query ArticleDetailQuery { article(id: 1) { id ",
      }),
    ).toThrow();
  });
});
