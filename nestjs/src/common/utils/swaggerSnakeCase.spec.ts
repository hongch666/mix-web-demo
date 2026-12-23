/* eslint-disable @typescript-eslint/no-explicit-any */
import { applySwaggerSnakeCase } from "./swaggerSnakeCase";

describe("applySwaggerSnakeCase", () => {
  // Verify the expected behavior of this unit test，验证该测试场景的预期行为
  it("验证该测试场景的预期行为", () => {
    const document = {
      components: {
        schemas: {
          Article: {
            properties: {
              userId: { type: "number" },
              metadata: { properties: { createdAt: { type: "string" } } },
            },
            required: ["userId"],
            example: { userId: 1, nestedValue: [{ createdAt: "now" }] },
          },
        },
      },
      paths: {
        "/articles": {
          get: {
            parameters: [
              {
                name: "userId",
                schema: { properties: { pageSize: { type: "number" } } },
                example: { pageSize: 10 },
              },
            ],
            responses: {
              "200": {
                content: {
                  "application/json": {
                    schema: { properties: { totalCount: { type: "number" } } },
                  },
                },
              },
            },
          },
        },
      },
    } as any;

    const result = applySwaggerSnakeCase(document) as any;
    expect(result.components.schemas.Article.properties.user_id).toBeDefined();
    expect(
      result.components.schemas.Article.properties.metadata.properties
        .created_at,
    ).toBeDefined();
    expect(result.components.schemas.Article.required).toEqual(["user_id"]);
    expect(result.components.schemas.Article.example).toEqual({
      user_id: 1,
      nested_value: [{ created_at: "now" }],
    });
    expect(result.paths["/articles"].get.parameters[0].name).toBe("user_id");
    expect(
      result.paths["/articles"].get.responses["200"].content["application/json"]
        .schema.properties.total_count,
    ).toBeDefined();
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", () => {
    const reference = { $ref: "#/components/schemas/User" };
    const document = {
      components: { schemas: { User: reference } },
      paths: {},
    } as any;
    expect(
      (applySwaggerSnakeCase(document) as any).components.schemas.User,
    ).toBe(reference);
  });
});

describe("applySwaggerSnakeCase 完整分支", () => {
  // 验证 schema 嵌套结构、默认值与引用参数均被正确处理
  it("转换嵌套 schema 与参数示例", () => {
    const document = {
      components: {
        schemas: {
          User: {
            type: "object",
            properties: {
              userName: { type: "string", example: { innerKey: 1 } },
              refProp: { $ref: "#/components/schemas/Other" },
              listProp: {
                type: "array",
                items: {
                  type: "object",
                  properties: { itemName: { type: "string" } },
                },
              },
              refItems: {
                type: "array",
                items: { $ref: "#/components/schemas/Other" },
              },
              mapProp: {
                type: "object",
                additionalProperties: {
                  type: "object",
                  properties: { mapKey: { type: "string" } },
                },
              },
              boolMap: { type: "object", additionalProperties: true },
              composed: {
                allOf: [{ properties: { allProp: { type: "string" } } }],
                anyOf: [{ properties: { anyProp: { type: "string" } } }],
                oneOf: [{ properties: { oneProp: { type: "string" } } }],
                not: { properties: { notProp: { type: "string" } } },
              },
              notRef: { not: { $ref: "#/components/schemas/Other" } },
              plain: { type: "string" },
              defaulted: {
                type: "object",
                default: { defaultKey: 1 },
                example: { exampleKey: null, list: [{ deepKey: "v" }] },
              },
            },
            required: ["userName"],
          },
          Empty: null,
          RefOnly: { $ref: "#/components/schemas/User" },
        },
      },
      paths: {
        "/test": null,
        "/users/:id": {
          get: {
            parameters: [
              { $ref: "#/components/parameters/UserId" },
              {
                name: "filterName",
                schema: { $ref: "#/components/schemas/Filter" },
                example: { filterKey: 1 },
                examples: {
                  plain: { value: { exampleKey: 2 } },
                  refOnly: { $ref: "#/components/examples/Foo" },
                  nil: null,
                },
              },
              {
                name: "pageNum",
                schema: {
                  type: "object",
                  properties: { pageSize: { type: "number" } },
                },
              },
            ],
            requestBody: {
              content: {
                "application/json": {
                  schema: {
                    type: "object",
                    properties: { bodyField: { type: "string" } },
                  },
                  example: { bodyKey: 1 },
                  examples: {
                    valid: { value: { validKey: 1 } },
                    invalid: { summary: "no value" },
                    nil: null,
                  },
                },
              },
            },
            responses: {
              "200": {
                content: {
                  "application/json": {
                    schema: {
                      type: "object",
                      properties: { dataField: { type: "string" } },
                    },
                    example: { dataKey: 1 },
                    examples: {
                      valid: { value: { exampleValue: 1 } },
                      refOnly: { $ref: "#/components/examples/Foo" },
                    },
                  },
                },
              },
              "204": { $ref: "#/components/responses/Empty" },
              "400": undefined,
              "500": {},
            },
          },
          post: {
            requestBody: { $ref: "#/components/requestBodies/Body" },
          },
        },
      },
    } as any;

    const result = applySwaggerSnakeCase(document) as any;
    const user = result.components.schemas.User;
    expect(user.properties.user_name.example).toEqual({ inner_key: 1 });
    expect(user.properties.ref_prop).toEqual({
      $ref: "#/components/schemas/Other",
    });
    expect(user.properties.list_prop.items.properties.item_name).toBeDefined();
    expect(user.properties.ref_items.items).toEqual({
      $ref: "#/components/schemas/Other",
    });
    expect(
      user.properties.map_prop.additionalProperties.properties.map_key,
    ).toBeDefined();
    expect(user.properties.bool_map.additionalProperties).toBe(true);
    expect(user.properties.composed.allOf[0].properties.all_prop).toBeDefined();
    expect(user.properties.composed.anyOf[0].properties.any_prop).toBeDefined();
    expect(user.properties.composed.oneOf[0].properties.one_prop).toBeDefined();
    expect(user.properties.composed.not.properties.not_prop).toBeDefined();
    expect(user.properties.not_ref.not).toEqual({
      $ref: "#/components/schemas/Other",
    });
    expect(user.properties.defaulted.default).toEqual({ default_key: 1 });
    expect(user.properties.defaulted.example).toEqual({
      example_key: null,
      list: [{ deep_key: "v" }],
    });
    expect(result.components.schemas.Empty).toBeNull();
    expect(result.components.schemas.RefOnly).toEqual({
      $ref: "#/components/schemas/User",
    });

    const operation = result.paths["/users/:id"].get;
    expect(operation.parameters[0]).toEqual({
      $ref: "#/components/parameters/UserId",
    });
    expect(operation.parameters[1].name).toBe("filter_name");
    expect(operation.parameters[1].example).toEqual({ filter_key: 1 });
    expect(operation.parameters[1].examples.plain.value).toEqual({
      example_key: 2,
    });
    expect(operation.parameters[1].examples.refOnly).toEqual({
      $ref: "#/components/examples/Foo",
    });
    expect(operation.parameters[2].name).toBe("page_num");
    expect(operation.parameters[2].schema.properties.page_size).toBeDefined();

    const requestMedia = operation.requestBody.content["application/json"];
    expect(requestMedia.schema.properties.body_field).toBeDefined();
    expect(requestMedia.example).toEqual({ body_key: 1 });
    expect(requestMedia.examples.valid.value).toEqual({ valid_key: 1 });
    expect(requestMedia.examples.invalid).toEqual({ summary: "no value" });
    expect(requestMedia.examples.nil).toBeNull();

    const responseMedia =
      operation.responses["200"].content["application/json"];
    expect(responseMedia.schema.properties.data_field).toBeDefined();
    expect(responseMedia.example).toEqual({ data_key: 1 });
    expect(responseMedia.examples.valid.value).toEqual({
      example_value: 1,
    });
    expect(operation.responses["204"]).toEqual({
      $ref: "#/components/responses/Empty",
    });
    expect(result.paths["/users/:id"].post.requestBody).toEqual({
      $ref: "#/components/requestBodies/Body",
    });
  });

  // 验证缺少 components 与 paths 时原样返回文档
  it("缺少 components 与 paths 时直接返回", () => {
    const document = {} as any;

    const result = applySwaggerSnakeCase(document) as any;

    expect(result).toBe(document);
  });
});
