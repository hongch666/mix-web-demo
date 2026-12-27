import type * as grpc from "@grpc/grpc-js";
import { Types } from "mongoose";
import { transformResponseKeys } from "src/common/utils";
import {
  fromProtoMessage,
  getGrpcPackageDefinition,
  normalizeBsonValue,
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
      toProtoMessage("spring.user.GetUserByIdRequest", { id: 34 }),
    ).toEqual({ id: 34 });

    // map<string, Value>
    const mps = toProtoMessage(
      "gozero.sqltools.GozeroSqlToolsInternalQueryPostRequest",
      { params: { a: "1", b: 2 } },
    );
    expect(mps.params).toEqual({
      a: { stringValue: "1" },
      b: { numberValue: 2 },
    });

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

  it("json_name 映射：row_count 与 mongo_id ↔ _id", () => {
    expect(
      toProtoMessage("gozero.sqltools.ExecuteQueryData", {
        row_count: 42,
        columns: ["id"],
      }),
    ).toMatchObject({ row_count: 42 });
    const fromRowCount = fromProtoMessage("gozero.sqltools.ExecuteQueryData", {
      row_count: 42,
      columns: [],
    });
    expect(fromRowCount.row_count).toBe(42);
    expect("rowCount" in fromRowCount).toBe(false);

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

  it("4 个 NestJS 服务端 service 共 16 个 RPC 描述符与索引齐全且真实二进制往返成功", () => {
    expect(SERVER_RPC_CASES).toHaveLength(16);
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

describe("BSON/Date/Buffer 生产管道归一化与防静默吞数据", () => {
  const ISO_PATTERN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

  it("SyncArticleLogs 经真实 responseSerialize/Deserialize 管道后 Date 为合法 ISO、ObjectId 为 hex 且 content 无损", () => {
    const pkg = getGrpcPackageDefinition();
    const svc = pkg["nestjs.log.LogInternalService"] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = svc.SyncArticleLogs as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const createdDate = new Date("2026-12-24T10:20:30.000Z");
    const objectId = new Types.ObjectId();
    const content1 = { title: "标题", count: 2, nested: { ok: true } };
    const content2 = { tags: ["a", "b"] };

    // 模拟生产服务端完整链路：transformResponseKeys → toProtoMessage → responseSerialize/Deserialize → fromProtoMessage
    const data = {
      list: [
        {
          _id: objectId,
          article_id: 9,
          content: content1,
          createdAt: createdDate,
        },
        {
          _id: new Types.ObjectId().toHexString(),
          content: content2,
          createdAt: "2026-12-25T00:00:00.000Z",
        },
      ],
      next_cursor: "cursor-2",
    };
    const transformedData = transformResponseKeys(data) as Record<
      string,
      unknown
    >;
    const wireResp = toProtoMessage("nestjs.log.SyncArticleLogsResponse", {
      data: {
        list: transformedData.list,
        next_cursor: transformedData.next_cursor,
      },
    });
    const buf = md.responseSerialize(wireResp);
    const decodedWire = md.responseDeserialize(buf);
    const decoded = fromProtoMessage(
      "nestjs.log.SyncArticleLogsResponse",
      decodedWire,
    );
    const list = (decoded.data as Record<string, unknown>).list as Array<
      Record<string, unknown>
    >;

    expect(typeof list[0]?.created_at).toBe("string");
    const iso = list[0]?.created_at as string;
    expect(iso).toContain("T");
    expect(iso).toContain("Z");
    expect(iso).not.toContain("GMT");
    expect(ISO_PATTERN.test(iso)).toBe(true);
    // 模拟 FastAPI datetime.fromisoformat 解析：非 ISO 会回落 1970-01-01 纪元时间
    const fastApiParsed = ISO_PATTERN.test(iso)
      ? new Date(iso)
      : new Date("1970-01-01T00:00:00.000Z");
    expect(fastApiParsed.toISOString()).toBe(createdDate.toISOString());
    expect(fastApiParsed.getFullYear()).toBe(2026);
    expect(list[0]?._id).toBe(objectId.toHexString());
    expect(list[0]?.content).toEqual(content1);
    expect(list[1]?.content).toEqual(content2);
    expect((decoded.data as Record<string, unknown>).next_cursor).toBe(
      "cursor-2",
    );
  });

  it("ExecuteSqlQuery rows（ListValue）真实二进制管道中 Date/ObjectId/Buffer 分别还原为 ISO/hex/base64 字符串", () => {
    const pkg = getGrpcPackageDefinition();
    const svc = pkg["nestjs.tool.ToolInternalService"] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = svc.ExecuteSqlQuery as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const dt = new Date("2026-06-01T08:30:00.000Z");
    const oid = new Types.ObjectId();
    const raw = Buffer.from("hello-blob", "utf8");
    const base64 = raw.toString("base64");

    const rows = [
      [1, dt, oid, raw],
      [{ at: dt, owner: oid, bin: raw, nestedArr: [dt, oid, raw] }],
    ];
    const wire = toProtoMessage("nestjs.tool.ExecuteSqlQueryResponse", {
      data: {
        columns: ["id", "created_at", "_id", "blob"],
        row_count: 2,
        rows,
      },
    });
    const decoded = fromProtoMessage(
      "nestjs.tool.ExecuteSqlQueryResponse",
      md.responseDeserialize(md.responseSerialize(wire)),
    );
    const outRows = (decoded.data as Record<string, unknown>)
      .rows as unknown[][];
    expect(outRows[0]?.[1]).toBe(dt.toISOString());
    expect(outRows[0]?.[2]).toBe(oid.toHexString());
    expect(outRows[0]?.[3]).toBe(base64);
    expect(outRows[0]?.[3]).not.toBe("");

    const nested = outRows[1]?.[0] as Record<string, unknown>;
    expect(nested.at).toBe(dt.toISOString());
    expect(nested.owner).toBe(oid.toHexString());
    expect(nested.bin).toBe(base64);
    expect(nested.nestedArr).toEqual([
      dt.toISOString(),
      oid.toHexString(),
      base64,
    ]);

    // 直接 wrapGrpcValue 也验证不为空对象或数字键对象
    expect(wrapGrpcValue(dt)).toEqual({ stringValue: dt.toISOString() });
    expect(wrapGrpcValue(oid)).toEqual({ stringValue: oid.toHexString() });
    expect(wrapGrpcValue(raw)).toEqual({ stringValue: base64 });
    expect(unwrapGrpcValue(wrapGrpcValue(oid))).toBe(oid.toHexString());
    const lv = wrapGrpcListValue([dt, oid, raw]);
    expect(unwrapGrpcListValue(lv)).toEqual([
      dt.toISOString(),
      oid.toHexString(),
      base64,
    ]);
  });

  it("normalizeBsonValue 递归处理普通对象、数组、Map、跨 realm ObjectId 与普通 string 字段中的特殊类型", () => {
    const dt = new Date("2026-01-02T03:04:05.000Z");
    const hex = "507f1f77bcf86cd799439011";
    const crossRealmId = { _bsontype: "ObjectId", toHexString: () => hex };
    const buf = Buffer.from("ab");
    const source = new Map<string, unknown>([
      ["d", dt],
      ["list", [crossRealmId, buf, { inner: dt }]],
    ]);
    const normalized = normalizeBsonValue(source) as Record<string, unknown>;
    expect(normalized.d).toBe(dt.toISOString());
    expect(normalized.list).toEqual([
      hex,
      buf.toString("base64"),
      { inner: dt.toISOString() },
    ]);

    // Map 作为 map 字段值也可编码
    const mapField = toProtoMessage("nestjs.tool.ExecuteSqlQueryData", {});
    expect(mapField).toEqual({});
    const sqlReq = toProtoMessage(
      "gozero.sqltools.GozeroSqlToolsInternalQueryPostRequest",
      {
        params: new Map<string, unknown>([
          ["k", dt],
          ["oid", crossRealmId],
        ]),
      },
    );
    expect(sqlReq.params).toEqual({
      k: { stringValue: dt.toISOString() },
      oid: { stringValue: hex },
    });

    // 非 string 目标或 default 分支中的特殊值归一化
    expect(toScalarDefaultCheck(dt, crossRealmId, buf)).toEqual([
      dt.toISOString(),
      hex,
      buf.toString("base64"),
    ]);
  });

  it("mps/mpv 收到字符串等非普通对象时显式抛错而不是静默编码成空对象，message 字段同理", () => {
    // content 是 map<string, Value>（mpv），传入字符串必须抛错
    expect(() =>
      toProtoMessage("nestjs.log.SyncArticleLogsDataListItem", {
        content: "oops-string",
      }),
    ).toThrow(/map 字段期望普通对象/);
    expect(() =>
      toProtoMessage("nestjs.log.SyncArticleLogsDataListItem", {
        content: [1, 2],
      }),
    ).toThrow(/map 字段期望普通对象/);

    // map<string, Value> 传入非对象必须抛错
    expect(() =>
      toProtoMessage("gozero.sqltools.GozeroSqlToolsInternalQueryPostRequest", {
        params: "not-an-object",
      }),
    ).toThrow(/map 字段期望普通对象/);
    expect(
      toProtoMessage("gozero.sqltools.GozeroSqlToolsInternalQueryPostRequest", {
        params: null,
      }),
    ).toEqual({});

    // m: 嵌套 message 收到原始字符串抛错
    expect(() =>
      toProtoMessage("nestjs.tool.QueryMongodbRequest", {
        body: "raw-string-body",
      }),
    ).toThrow(/message 字段期望对象/);
    // rm: repeated message 元素为非对象抛错
    expect(() =>
      toProtoMessage("nestjs.log.SyncArticleLogsData", {
        list: ["bad-item"],
      }),
    ).toThrow(/message 字段期望对象/);

    // Map 与 null 在 map 字段中正常工作
    expect(
      toProtoMessage("nestjs.log.SyncArticleLogsDataListItem", {
        content: new Map([["k", 1]]),
      }),
    ).toEqual({ content: { k: { numberValue: 1 } } });
  });
});

function toScalarDefaultCheck(dt: Date, oid: unknown, buf: Buffer): unknown[] {
  const wire = toProtoMessage("nestjs.log.SyncArticleLogsDataListItem", {
    created_at: dt,
    updated_at: oid,
    msg: buf,
  });
  return [wire.created_at, wire.updated_at, wire.msg];
}
