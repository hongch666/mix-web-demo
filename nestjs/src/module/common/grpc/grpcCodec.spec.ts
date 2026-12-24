import type * as grpc from "@grpc/grpc-js";
import {
  fromProtoMessage,
  getGrpcPackageDefinition,
  resolveGrpcMessageNames,
  toProtoMessage,
  unwrapGrpcListValue,
  unwrapGrpcValue,
  wrapGrpcListValue,
  wrapGrpcValue,
} from "./grpcCodec";
import { GRPC_FIELD_TYPES } from "./grpcDescriptors";

interface RpcSampleCase {
  fullServiceName: string;
  rpcName: string;
  requestObj: Record<string, unknown>;
  responseData?: unknown;
}

const SERVER_RPC_CASES: RpcSampleCase[] = [
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "SyncApiLogs",
    requestObj: { params: { cursor: "c1", limit: "10" } },
    responseData: {
      list: [
        {
          _id: "m1",
          api_path: "/a",
          request_body: { name: "张三", n: 1 },
          path_params: { id: "9" },
        },
      ],
      next_cursor: "c2",
    },
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "GetApiAverageSpeed",
    requestObj: {},
    responseData: [{ api_path: "/a", avg_response_time: 12.5, count: 3 }],
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "GetCalledCount",
    requestObj: {},
    responseData: [{ api_path: "/a", call_count: 7, api_method: "GET" }],
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "SyncArticleLogs",
    requestObj: { params: { cursor: "", limit: "20" } },
    responseData: {
      list: [{ _id: "a1", content: { keepCamelKey: true, count: 2 } }],
      next_cursor: "",
    },
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "GetSearchHistory",
    requestObj: { params: { user_id: "42" } },
    responseData: { keywords: ["go", "java"] },
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "GetArticleViewDistribution",
    requestObj: { params: { user_id: "42" } },
    responseData: {
      articles: [{ article_id: 1, title: "t", views: 5 }],
      total_views: 5,
    },
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "GetSearchKeywords",
    requestObj: {},
    responseData: [{ count: 2, keyword: "golang" }],
  },
  {
    fullServiceName: "nestjs.log.LogInternalService",
    rpcName: "SyncLogDeletions",
    requestObj: { params: { cursor: "cur", limit: "50" } },
    responseData: {
      list: [{ event_id: "e1", mongo_id: "d1", log_type: "api" }],
      next_cursor: "cur2",
    },
  },
  {
    fullServiceName: "nestjs.tool.ToolInternalService",
    rpcName: "ListMongodbCollections",
    requestObj: {},
    responseData: [
      { name: "apilogs", document_count: 10, sample_fields: ["action"] },
    ],
  },
  {
    fullServiceName: "nestjs.tool.ToolInternalService",
    rpcName: "QueryMongodb",
    requestObj: {
      body: {
        collection_name: "apilogs",
        filter: {
          action: "view",
          nested: { list: [1, true, null], zero: 0 },
        },
        limit: 5,
      },
    },
    responseData: [{ _id: "doc1", nested: { a: [1, "x", false] } }],
  },
  {
    fullServiceName: "nestjs.tool.ToolInternalService",
    rpcName: "AggregateMongodb",
    requestObj: {
      body: {
        collection_name: "apilogs",
        pipeline: [{ $match: { response_time: { $gt: 100 } } }, { $limit: 5 }],
        limit: 5,
      },
    },
    responseData: [{ _id: "p1", count: 2 }],
  },
  {
    fullServiceName: "nestjs.tool.ToolInternalService",
    rpcName: "GetSqlTables",
    requestObj: { params: { table: "users" } },
    responseData: [
      { table: "users", row_count: 2, columns: [{ name: "id", type: "int" }] },
    ],
  },
  {
    fullServiceName: "nestjs.tool.ToolInternalService",
    rpcName: "ExecuteSqlQuery",
    requestObj: {
      body: {
        query: "SELECT * FROM users WHERE id = :id",
        params: { id: 7, active: true },
      },
    },
    responseData: {
      columns: ["id", "name"],
      row_count: 2,
      rows: [
        [1, "alice"],
        ["2", 0, false],
      ],
    },
  },
  {
    fullServiceName: "nestjs.message.MessageInternalService",
    rpcName: "SendEmailCode",
    requestObj: {
      body: {
        email: "a@b.com",
        code: "123456",
        type: "login",
        expire_minutes: 5,
      },
    },
    responseData: undefined,
  },
  {
    fullServiceName: "nestjs.message.MessageInternalService",
    rpcName: "SendSmsCode",
    requestObj: { body: { phone: "13800000000", type: "login" } },
    responseData: { code: "654321" },
  },
  {
    fullServiceName: "nestjs.file.FileInternalService",
    rpcName: "UploadFile",
    requestObj: {
      body: { local_file: "/tmp/a.docx", oss_file: "docs/a.docx" },
    },
    responseData: "https://oss.example.com/docs/a.docx",
  },
  {
    fullServiceName: "nestjs.task.TaskInternalService",
    rpcName: "TriggerApiLogCleanup",
    requestObj: {},
    responseData: undefined,
  },
  {
    fullServiceName: "nestjs.task.TaskInternalService",
    rpcName: "TriggerOssCleanup",
    requestObj: {},
    responseData: undefined,
  },
];

const OUTBOUND_RPC_CASES: RpcSampleCase[] = [
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "GetUserById",
    requestObj: { params: { id: 7 } },
    responseData: { id: 7, name: "alice", age: 20 },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "GetUsersByIds",
    requestObj: { body: { ids: [1, 2] } },
    responseData: [{ id: 1, name: "a" }],
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "GetUsersByName",
    requestObj: { params: { name: "alice" } },
    responseData: [{ id: 2, name: "alice2" }],
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "FindOrCreateGithubUser",
    requestObj: {
      body: { github_id: "gh-1", github_login: "alice", email: "a@b.com" },
    },
    responseData: { id: 3, name: "alice" },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "FindOrCreateGoogleUser",
    requestObj: { body: { provider_user_id: "g-1", email: "g@b.com" } },
    responseData: { id: 4, name: "g" },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "BindGithubAccount",
    requestObj: {
      body: {
        user_id: 7,
        identity: { provider_user_id: "gh", provider_login: "gh-user" },
      },
    },
    responseData: undefined,
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "BindGoogleAccount",
    requestObj: {
      body: { user_id: 7, identity: { provider_user_id: "gg" } },
    },
    responseData: undefined,
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "BindWechatAccount",
    requestObj: {
      body: { user_id: 7, identity: { provider_user_id: "wx" } },
    },
    responseData: undefined,
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "FindOrCreateWechatUser",
    requestObj: { body: { provider_user_id: "wx-openid" } },
    responseData: { id: 8, name: "wx" },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "CreateWechatTokenTicket",
    requestObj: { body: { user_id: 7, username: "alice" } },
    responseData: { ticket: "tk-wx", expires_in: 300 },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "ExchangeWechatToken",
    requestObj: { body: { ticket: "tk-wx" } },
    responseData: { access_token: "at", user_id: 7, username: "alice" },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "CreateGoogleTokenTicket",
    requestObj: { body: { user_id: 7, username: "alice" } },
    responseData: { ticket: "tk-g", expires_in: 300 },
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "IsAdminUser",
    requestObj: { params: { id: 7 } },
    responseData: true,
  },
  {
    fullServiceName: "spring.oss.OssInternalService",
    rpcName: "ListOssReferenceUrls",
    requestObj: {},
    responseData: ["https://oss/a.png", "https://oss/b.png"],
  },
  {
    fullServiceName: "spring.user.UserInternalService",
    rpcName: "CreateGithubTokenTicket",
    requestObj: { body: { user_id: 7, username: "张三 alice" } },
    responseData: { ticket: "tk-gh", expires_in: 300 },
  },
  {
    fullServiceName: "spring.article.ArticleInternalService",
    rpcName: "GetArticleById",
    requestObj: { params: { id: 3 } },
    responseData: { id: 3, title: "标题", content: "正文" },
  },
  {
    fullServiceName: "spring.article.ArticleInternalService",
    rpcName: "GetArticlesByIds",
    requestObj: { body: { ids: [3, 4] } },
    responseData: [
      { id: 3, title: "a" },
      { id: 4, title: "b" },
    ],
  },
  {
    fullServiceName: "spring.article.ArticleInternalService",
    rpcName: "GetArticlesByTitle",
    requestObj: { params: { title: "Go" } },
    responseData: [{ id: 5, title: "Go 实战" }],
  },
  {
    fullServiceName: "fastapi.analyze.AnalyzeInternalService",
    rpcName: "GetWordcloudUrl",
    requestObj: {},
    responseData: "https://oss/wordcloud.png",
  },
];

function roundtripRpc(
  methodDef: grpc.MethodDefinition<
    Record<string, unknown>,
    Record<string, unknown>
  >,
  requestObj: Record<string, unknown>,
  responseData: unknown,
): {
  reqNames: { requestFullName: string; responseFullName: string };
  decodedReq: Record<string, unknown>;
  decodedResp: Record<string, unknown>;
} {
  const names = resolveGrpcMessageNames(methodDef);
  const wireReq = toProtoMessage(names.requestFullName, {
    ...((requestObj.params as Record<string, unknown> | undefined) ?? {}),
    ...(requestObj.body !== undefined ? { body: requestObj.body } : {}),
  });
  const reqBuf = methodDef.requestSerialize(wireReq);
  const decodedWireReq = methodDef.requestDeserialize(reqBuf);
  const decodedReq = fromProtoMessage(names.requestFullName, decodedWireReq);

  const respInput = responseData === undefined ? {} : { data: responseData };
  const wireResp = toProtoMessage(names.responseFullName, respInput);
  const respBuf = methodDef.responseSerialize(wireResp);
  const decodedWireResp = methodDef.responseDeserialize(respBuf);
  const decodedResp = fromProtoMessage(names.responseFullName, decodedWireResp);
  return { reqNames: names, decodedReq, decodedResp };
}

describe("grpcCodec 基础转换器", () => {
  it("wrapGrpcValue / unwrapGrpcValue 覆盖 null、布尔、数字、字符串、嵌套数组与对象", () => {
    const source = {
      s: "hello",
      n: 3.5,
      i: 7,
      b: true,
      f: false,
      nil: null,
      arr: ["a", 1, true, null],
      nested: { deep: { k: "v", zero: 0 } },
    };
    const wrapped = wrapGrpcValue(source);
    expect(wrapped.structValue).toBeDefined();
    const unwrapped = unwrapGrpcValue(wrapped);
    expect(unwrapped).toEqual(source);
    expect(wrapGrpcValue(null)).toEqual({ nullValue: 0 });
    expect(wrapGrpcValue(undefined)).toEqual({ nullValue: 0 });
  });

  it("wrapGrpcListValue / unwrapGrpcListValue 支持 ListValue 与空输入", () => {
    const lv = wrapGrpcListValue(["s", 0, false, null]);
    expect(lv).toEqual({
      values: [
        { stringValue: "s" },
        { numberValue: 0 },
        { boolValue: false },
        { nullValue: 0 },
      ],
    });
    expect(unwrapGrpcListValue(lv)).toEqual(["s", 0, false, null]);
    expect(unwrapGrpcListValue(undefined)).toEqual([]);
    expect(unwrapGrpcListValue({})).toEqual([]);
  });

  it("unwrapGrpcValue 优先按 kind 分支，numberValue=0、boolValue=false、空字符串在多默认值下不串字段", () => {
    expect(
      unwrapGrpcValue({
        stringValue: "",
        numberValue: 0,
        boolValue: false,
        kind: "numberValue",
      }),
    ).toBe(0);
    expect(
      unwrapGrpcValue({
        stringValue: "",
        numberValue: 5,
        boolValue: false,
        kind: "boolValue",
      }),
    ).toBe(false);
    expect(
      unwrapGrpcValue({
        stringValue: "",
        numberValue: 9,
        boolValue: true,
        kind: "stringValue",
      }),
    ).toBe("");
    expect(
      unwrapGrpcValue({
        stringValue: "",
        numberValue: 1,
        kind: "nullValue",
        nullValue: 0,
      }),
    ).toBeNull();
    // 无 kind 时回退属性检查
    expect(unwrapGrpcValue({ numberValue: 0 })).toBe(0);
    expect(unwrapGrpcValue({ boolValue: false })).toBe(false);
    expect(unwrapGrpcValue({ stringValue: "" })).toBe("");
    expect(unwrapGrpcValue({})).toBeNull();
  });

  it("真实二进制解码后的 Value（defaults:true + oneofs:true）对 0/false/空串/null 不串分支", () => {
    const pkg = getGrpcPackageDefinition();
    const service = pkg["nestjs.tool.ToolInternalService"] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = service.QueryMongodb as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const originalFilter = {
      zero: 0,
      fals: false,
      empty: "",
      nul: null,
      str: "abc",
      arr: [0, false, ""],
    };
    const wire = toProtoMessage("nestjs.tool.QueryMongodbRequest", {
      body: { collection_name: "apilogs", filter: originalFilter },
    });
    const decoded = md.requestDeserialize(md.requestSerialize(wire));
    const restored = fromProtoMessage(
      "nestjs.tool.QueryMongodbRequest",
      decoded,
    );
    expect((restored.body as Record<string, unknown>).filter).toEqual(
      originalFilter,
    );
  });

  it("toProtoMessage / fromProtoMessage 支持标量、optional 缺省、body 嵌套、repeated、map 与二维 ListValue", () => {
    // optional 标量缺省不写键
    expect(toProtoMessage("nestjs.tool.GetSqlTablesRequest", {})).toEqual({});
    expect(fromProtoMessage("nestjs.tool.GetSqlTablesRequest", {})).toEqual({});

    // 标量参数
    expect(
      toProtoMessage("spring.user.GetUserByIdRequest", { id: 12 }),
    ).toEqual({ id: 12 });
    expect(
      toProtoMessage("fastapi.task.TriggerNeo4jSyncRequest", {
        force_full: false,
      }),
    ).toEqual({ force_full: false });

    // map<string, string>
    const mps = toProtoMessage(
      "gozero.sqltools.GozeroSqlToolsInternalQueryPostRequest",
      { params: { a: "1", b: "x" } },
    );
    expect(mps.params).toEqual({ a: "1", b: "x" });

    // body 嵌套与 repeated 标量
    const idsWire = toProtoMessage("spring.article.GetArticlesByIdsRequest", {
      body: { ids: [3, 4, 5] },
    });
    expect(idsWire).toEqual({ body: { ids: [3, 4, 5] } });
    expect(
      fromProtoMessage("spring.article.GetArticlesByIdsRequest", idsWire),
    ).toEqual({ body: { ids: [3, 4, 5] } });

    // 二维 ListValue rows 与 json_name row_count
    const sqlData = {
      columns: ["a", "b"],
      row_count: 2,
      rows: [
        ["s1", 1],
        [0, false],
      ],
    };
    const pkg = getGrpcPackageDefinition();
    const svc = pkg["nestjs.tool.ToolInternalService"] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = svc.ExecuteSqlQuery as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const respWire = toProtoMessage("nestjs.tool.ExecuteSqlQueryResponse", {
      data: sqlData,
    });
    const decodedWire = md.responseDeserialize(md.responseSerialize(respWire));
    const decoded = fromProtoMessage(
      "nestjs.tool.ExecuteSqlQueryResponse",
      decodedWire,
    );
    expect(decoded.data).toEqual(sqlData);
  });

  it("json_name 双向映射：row_count ↔ rowCount 与 mongo_id ↔ _id", () => {
    expect(
      toProtoMessage("gozero.sqltools.ExecuteQueryData", {
        rowCount: 42,
        columns: ["id"],
      }),
    ).toMatchObject({ row_count: 42 });
    const fromRowCount = fromProtoMessage("gozero.sqltools.ExecuteQueryData", {
      row_count: 42,
      columns: [],
    });
    expect(fromRowCount.rowCount).toBe(42);
    expect("row_count" in fromRowCount).toBe(false);

    const mongoItem = fromProtoMessage("nestjs.log.SyncApiLogsDataListItem", {
      mongo_id: "mongo-1",
    });
    expect(mongoItem._id).toBe("mongo-1");
    expect(
      toProtoMessage("nestjs.log.SyncApiLogsDataListItem", { _id: "mongo-2" }),
    ).toMatchObject({ mongo_id: "mongo-2" });
  });

  it("未知消息名或非对象输入安全返回空对象", () => {
    expect(toProtoMessage("no.such.Msg", { a: 1 })).toEqual({});
    expect(fromProtoMessage("no.such.Msg", { a: 1 })).toEqual({});
    expect(toProtoMessage("nestjs.tool.GetSqlTablesRequest", null)).toEqual({});
  });
});

describe("强类型 gRPC 契约二进制编解码自洽性", () => {
  const pkg = getGrpcPackageDefinition();

  it("5 个 NestJS 服务端 service 共 18 个 RPC 描述符与索引齐全且真实二进制往返成功", () => {
    expect(SERVER_RPC_CASES).toHaveLength(18);
    for (const item of SERVER_RPC_CASES) {
      const service = pkg[item.fullServiceName] as unknown as Record<
        string,
        grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
      >;
      expect(service?.[item.rpcName]).toBeDefined();
      const methodDef = service[item.rpcName] as grpc.MethodDefinition<
        Record<string, unknown>,
        Record<string, unknown>
      >;
      const { reqNames, decodedReq, decodedResp } = roundtripRpc(
        methodDef,
        item.requestObj,
        item.responseData,
      );
      expect(GRPC_FIELD_TYPES[reqNames.requestFullName]).toBeDefined();
      expect(GRPC_FIELD_TYPES[reqNames.responseFullName]).toBeDefined();

      // 请求参数与 body 字段往返后保持原业务键值（非 optional 缺省字段可能被 defaults 补零值）
      const expectedParams = item.requestObj.params ?? {};
      for (const [k, v] of Object.entries(expectedParams)) {
        expect(decodedReq[k]).toEqual(v);
      }
      if (item.requestObj.body !== undefined) {
        const decodedBody = decodedReq.body as Record<string, unknown>;
        for (const [k, v] of Object.entries(
          item.requestObj.body as Record<string, unknown>,
        )) {
          expect(decodedBody[k]).toEqual(v);
        }
      }

      const respSpec = GRPC_FIELD_TYPES[reqNames.responseFullName];
      expect(respSpec).toBeDefined();
      if (!respSpec || !("data" in respSpec)) {
        expect(decodedResp).toEqual({});
        continue;
      }
      if (item.responseData === undefined) {
        expect("data" in decodedResp).toBe(false);
      } else if (Array.isArray(item.responseData)) {
        expect(Array.isArray(decodedResp.data)).toBe(true);
        expect((decodedResp.data as unknown[]).length).toBe(
          item.responseData.length,
        );
      } else {
        expect(decodedResp.data).toBeDefined();
      }
    }
  });

  it("SpringClientService 与 FastapiClientService 使用的全部出站 RPC 真实二进制往返成功", () => {
    expect(OUTBOUND_RPC_CASES.length).toBeGreaterThanOrEqual(18);
    for (const item of OUTBOUND_RPC_CASES) {
      const service = pkg[item.fullServiceName] as unknown as Record<
        string,
        grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
      >;
      const methodDef = service?.[item.rpcName] as grpc.MethodDefinition<
        Record<string, unknown>,
        Record<string, unknown>
      >;
      expect(methodDef).toBeDefined();
      const { reqNames, decodedReq, decodedResp } = roundtripRpc(
        methodDef,
        item.requestObj,
        item.responseData,
      );
      expect(GRPC_FIELD_TYPES[reqNames.requestFullName]).toBeDefined();
      expect(GRPC_FIELD_TYPES[reqNames.responseFullName]).toBeDefined();

      for (const [k, v] of Object.entries(item.requestObj.params ?? {})) {
        expect(decodedReq[k]).toEqual(v);
      }
      if (item.requestObj.body !== undefined) {
        const decodedBody = decodedReq.body as Record<string, unknown>;
        for (const [k, v] of Object.entries(
          item.requestObj.body as Record<string, unknown>,
        )) {
          expect(decodedBody[k]).toEqual(v);
        }
      }

      if (item.responseData === undefined) {
        expect("data" in decodedResp).toBe(false);
      } else if (Array.isArray(item.responseData)) {
        expect(decodedResp.data).toHaveLength(item.responseData.length);
      } else if (
        typeof item.responseData === "object" &&
        item.responseData !== null
      ) {
        expect(decodedResp.data).toEqual(
          expect.objectContaining(item.responseData as Record<string, unknown>),
        );
      } else {
        expect(decodedResp.data).toEqual(item.responseData);
      }
    }
  });

  it("Spring VO 响应解码后 json_name 为下划线键名，GetWordcloudUrl 未设置时返回 null 语义", () => {
    const pkgInst = getGrpcPackageDefinition();
    const userSvc = pkgInst[
      "spring.user.UserInternalService"
    ] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = userSvc.GetUserById as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const wireResp = toProtoMessage("spring.user.GetUserByIdResponse", {
      data: { id: 9, name: "bob", login_status: 1 },
    });
    const decoded = fromProtoMessage(
      "spring.user.GetUserByIdResponse",
      md.responseDeserialize(md.responseSerialize(wireResp)),
    );
    const user = decoded.data as Record<string, unknown>;
    expect(user.id).toBe(9);
    expect(user.login_status).toBe(1);

    const analyzeSvc = pkgInst[
      "fastapi.analyze.AnalyzeInternalService"
    ] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const wcMd = analyzeSvc.GetWordcloudUrl as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const wcDecoded = fromProtoMessage(
      "fastapi.analyze.GetWordcloudUrlResponse",
      wcMd.responseDeserialize(wcMd.responseSerialize({})),
    );
    expect(wcDecoded.data ?? null).toBeNull();
  });
});
