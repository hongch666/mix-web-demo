import { validateGraphqlRequest } from "./graphqlPolicy";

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
});
