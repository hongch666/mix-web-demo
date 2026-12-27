import { applyDecorators } from "@nestjs/common";
import { ApiResponse as SwaggerApiResponse } from "@nestjs/swagger";
import type { SchemaObject } from "@nestjs/swagger/dist/interfaces/open-api-spec.interface";
import { SwaggerConfig } from "src/common/constants";

/**
 * ApiResponseModel 装饰器的配置项，指定响应 data 的 schema、描述文案与 HTTP 状态码
 */
export interface SwaggerResponseOptions {
  data?: SchemaObject;
  description?: string;
  status?: number;
}

/**
 * 递归为 schema 及其嵌套属性、数组项补充中文 description，使 Swagger 文档中 data 结构可读
 */
function describeSchema(
  schema: SchemaObject,
  fieldName = SwaggerConfig.SCHEMA_DATA_DESCRIPTION,
): SchemaObject {
  const properties = schema.properties as
    | Record<string, SchemaObject>
    | undefined;
  return {
    ...schema,
    description: schema.description ?? `${fieldName}`,
    ...(properties
      ? {
          properties: Object.fromEntries(
            Object.entries(properties).map(([name, property]) => [
              name,
              describeSchema(property, `${name}字段`),
            ]),
          ),
        }
      : {}),
    ...(schema.items &&
    typeof schema.items === "object" &&
    !Array.isArray(schema.items)
      ? { items: describeSchema(schema.items as SchemaObject, "列表项") }
      : {}),
  };
}

/** 为统一响应包装体声明可见的 data schema */
export function ApiResponseModel(
  options: SwaggerResponseOptions = {},
): MethodDecorator & ClassDecorator {
  const data: SchemaObject = options.data ?? { type: "object" };
  const responseSchema: SchemaObject = {
    type: "object",
    description: SwaggerConfig.SUCCESS_SCHEMA_DESCRIPTION,
    properties: {
      code: {
        type: "integer",
        format: "int32",
        example: 200,
        description: SwaggerConfig.SCHEMA_CODE_DESCRIPTION,
      },
      msg: {
        type: "string",
        example: "success",
        description: SwaggerConfig.SCHEMA_MSG_DESCRIPTION,
      },
      data: describeSchema(data),
    },
    required: ["code", "msg", "data"],
  };

  return applyDecorators(
    SwaggerApiResponse({
      status: options.status ?? 200,
      description: options.description ?? "成功",
      schema: responseSchema,
    }),
  );
}

/** 声明通过 Location 响应头完成跳转的 HTTP 响应 */
export function ApiRedirectResponse(
  description = "重定向",
  status = 302,
): MethodDecorator & ClassDecorator {
  return applyDecorators(
    SwaggerApiResponse({
      status,
      description,
      headers: {
        Location: {
          description: "重定向地址",
          schema: { type: "string" },
        },
      },
    }),
  );
}

export const SwaggerNullData: SchemaObject = { type: "null" };
export const SwaggerStringData: SchemaObject = { type: "string" };
export const SwaggerObjectData: SchemaObject = { type: "object" };

export const SwaggerGithubAuthorizeData: SchemaObject = {
  type: "object",
  description: "GitHub OAuth 授权信息",
  properties: {
    authorizeUrl: { type: "string", description: "GitHub OAuth 授权地址" },
    state: { type: "string", description: "OAuth 防跨站请求伪造状态值" },
  },
};

export const SwaggerSmsVerifyCodeData: SchemaObject = {
  type: "object",
  description: "阿里云短信认证返回的验证码信息",
  properties: {
    code: {
      type: "string",
      description: "平台生成的验证码，由调用方写入缓存并负责校验",
    },
  },
  required: ["code"],
};

export const SwaggerUploadResultData: SchemaObject = {
  type: "object",
  description: "上传文件结果",
  properties: {
    originalFilename: { type: "string", description: "原始文件名" },
    ossFilename: { type: "string", description: "OSS 文件名" },
    ossUrl: { type: "string", description: "OSS 文件访问地址" },
  },
  required: ["originalFilename", "ossFilename", "ossUrl"],
};

export const SwaggerArticleSearchHistoryData: SchemaObject = {
  type: "object",
  description: "用户最近搜索关键词",
  properties: {
    keywords: {
      type: "array",
      description: "去重后的搜索关键词列表",
      items: { type: "string", description: "搜索关键词" },
    },
  },
};

export const SwaggerSearchKeywordsData: SchemaObject = {
  type: "array",
  description: "所有去重后的搜索关键词及搜索次数，按次数降序",
  items: {
    type: "object",
    properties: {
      keyword: { type: "string", description: "搜索关键词" },
      count: { type: "integer", description: "该关键词的搜索次数" },
    },
  },
};

export const SwaggerTableSettingsListData: SchemaObject = {
  type: "array",
  description: "当前用户保存的表格列配置列表",
  items: {
    $ref: "#/components/schemas/TableSettings",
    description: "单条表格列配置",
  },
};

export const SwaggerTableSettingsData: SchemaObject = {
  description: "当前用户在指定页面保存的列配置",
  oneOf: [{ $ref: "#/components/schemas/TableSettings" }, { type: "null" }],
};

const stringField = (description: string): SchemaObject => ({
  type: "string",
  description,
});
const numberField = (description: string): SchemaObject => ({
  type: "number",
  description,
});
const integerField = (description: string): SchemaObject => ({
  type: "integer",
  format: "int64",
  description,
});

const articleLogItem: SchemaObject = {
  type: "object",
  description: "文章日志记录",
  properties: {
    _id: stringField("日志 ID"),
    userId: numberField("用户 ID"),
    username: stringField("用户名"),
    articleId: numberField("文章 ID"),
    articleTitle: stringField("文章标题"),
    action: stringField("操作类型"),
    content: { type: "object", description: "操作内容" },
    msg: stringField("操作说明"),
    createdAt: stringField("创建时间"),
    updatedAt: stringField("更新时间"),
  },
};

export const SwaggerArticleLogPageData: SchemaObject = {
  type: "object",
  description: "文章日志分页结果",
  properties: {
    total: numberField("日志总数"),
    list: { type: "array", description: "日志列表", items: articleLogItem },
    nextCursor: stringField("下一页游标，为空时表示没有更多数据"),
  },
};

export const SwaggerArticleLogSyncData: SchemaObject = {
  type: "object",
  description: "文章日志增量同步结果",
  properties: {
    list: { type: "array", description: "日志列表", items: articleLogItem },
    nextCursor: stringField("下一页游标"),
  },
};

export const SwaggerArticleViewDistributionData: SchemaObject = {
  type: "object",
  description: "文章浏览次数分布",
  properties: {
    total_views: numberField("总浏览次数"),
    articles: {
      type: "array",
      description: "文章浏览统计列表",
      items: {
        type: "object",
        properties: {
          article_id: numberField("文章 ID"),
          title: stringField("文章标题"),
          views: numberField("浏览次数"),
        },
      },
    },
  },
};

const apiLogItem: SchemaObject = {
  type: "object",
  description: "API 日志记录",
  properties: {
    _id: stringField("日志 ID"),
    userId: numberField("用户 ID"),
    username: stringField("用户名"),
    apiDescription: stringField("接口描述"),
    apiPath: stringField("接口路径"),
    apiMethod: stringField("请求方法"),
    queryParams: { type: "object", description: "查询参数" },
    pathParams: { type: "object", description: "路径参数" },
    requestBody: { type: "object", description: "请求体" },
    responseTime: numberField("响应耗时（毫秒）"),
    createdAt: stringField("创建时间"),
    updatedAt: stringField("更新时间"),
  },
};

export const SwaggerApiLogPageData: SchemaObject = {
  type: "object",
  description: "API 日志分页结果",
  properties: {
    total: numberField("日志总数"),
    list: { type: "array", description: "日志列表", items: apiLogItem },
    nextCursor: stringField("下一页游标，为空时表示没有更多数据"),
  },
};

export const SwaggerApiLogSyncData: SchemaObject = {
  type: "object",
  description: "API 日志增量同步结果",
  properties: {
    list: { type: "array", description: "日志列表", items: apiLogItem },
    nextCursor: stringField("下一页游标"),
  },
};

const logDeletionItem: SchemaObject = {
  type: "object",
  description: "日志删除墓碑记录",
  properties: {
    _id: stringField("墓碑 ID"),
    logType: stringField("日志类型，api 或 article"),
    eventId: stringField("被删除日志的 MongoDB 主键"),
    logCreatedAt: stringField("原日志产生时间"),
  },
};

export const SwaggerLogDeletionSyncData: SchemaObject = {
  type: "object",
  description: "日志删除墓碑增量同步结果",
  properties: {
    list: { type: "array", description: "墓碑列表", items: logDeletionItem },
    nextCursor: stringField("下一页游标"),
  },
};

export const SwaggerApiLogAverageData: SchemaObject = {
  type: "array",
  description: "接口平均响应时间统计",
  items: {
    type: "object",
    properties: {
      api_path: stringField("接口路径"),
      api_method: stringField("请求方法"),
      api_description: stringField("接口描述"),
      avg_response_time: numberField("平均响应时间（毫秒）"),
      count: numberField("调用次数"),
    },
  },
};

export const SwaggerApiLogCalledCountData: SchemaObject = {
  type: "array",
  description: "接口调用次数统计",
  items: {
    type: "object",
    properties: {
      api_path: stringField("接口路径"),
      api_method: stringField("请求方法"),
      api_description: stringField("接口描述"),
      call_count: numberField("调用次数"),
      avg_response_time: numberField("平均响应时间（毫秒）"),
    },
  },
};

export const SwaggerSqlTablesData: SchemaObject = {
  type: "array",
  description: "数据表结构列表，每项包含表名、行数与列信息",
  items: {
    type: "object",
    description: "表结构信息，包含表名、行数与列信息",
    required: ["table", "row_count", "columns"],
    properties: {
      table: stringField("表名"),
      row_count: integerField("表行数，无法统计时为 -1"),
      columns: {
        type: "array",
        description:
          "列信息，按表列顺序排列；每项包含 name（列名）、type（列类型）、key（键类型，如 PRI，无则为空字符串）、comment（列注释，无则为空字符串）",
        items: {
          type: "object",
          description: "列信息，包含 name、type、key、comment",
          required: ["name", "type", "key", "comment"],
          properties: {
            name: stringField("列名"),
            type: stringField("列类型"),
            key: stringField("键类型，如 PRI，无则为空字符串"),
            comment: stringField("列注释，无则为空字符串"),
          },
        },
      },
    },
  },
};

export const SwaggerSqlQueryData: SchemaObject = {
  type: "object",
  description: "SQL 查询结果，包含列名、行值与返回行数",
  required: ["columns", "rows", "row_count"],
  properties: {
    columns: {
      type: "array",
      description: "结果列名，顺序与每行值的顺序一致",
      items: stringField("列名"),
    },
    rows: {
      type: "array",
      description: "结果行，每行按列顺序排列",
      items: { type: "array", description: "行值", items: {} },
    },
    row_count: integerField("返回行数，空结果为 0"),
  },
};

export const SwaggerMongoCollectionsData: SchemaObject = {
  type: "array",
  description: "MongoDB 集合信息列表",
  items: {
    type: "object",
    properties: {
      name: stringField("集合名称"),
      document_count: numberField("文档数量"),
      sample_fields: {
        type: "array",
        description: "示例字段名",
        items: stringField("字段名"),
      },
    },
  },
};

export const SwaggerMongoQueryData: SchemaObject = {
  type: "array",
  description: "MongoDB 查询结果",
  items: { type: "object", description: "MongoDB 文档" },
};

export const SwaggerMongoAggregateData: SchemaObject = {
  type: "array",
  description: "MongoDB 聚合结果，元素结构由聚合管道的 $project/$group 决定",
  items: { type: "object", description: "聚合结果文档" },
};

/** 微信扫码会话响应数据 */
export const SwaggerWechatQrcodeData: SchemaObject = {
  type: "object",
  properties: {
    ticket: { type: "string", description: "扫码会话标识" },
    mode: {
      type: "string",
      description: "出码模式，preview 只返回票据，release 返回小程序码",
      enum: ["preview", "release"],
    },
    qrcode: {
      type: "string",
      description: "base64 编码的 小程序码，带 data URL 前缀，预览模式为 null",
    },
    scene: {
      type: "string",
      description: "仅预览模式返回，供小程序手动输入的扫码场景值",
    },
    expires_in: { type: "number", description: "扫码会话有效期，单位秒" },
  },
};

/** 扫码状态响应数据 */
export const SwaggerWechatStatusData: SchemaObject = {
  type: "object",
  required: ["status"],
  properties: {
    status: {
      type: "string",
      description: "扫码状态，bound 表示绑定成功，failed 表示绑定失败",
      enum: [
        "pending",
        "scanned",
        "confirmed",
        "consumed",
        "bound",
        "failed",
        "cancelled",
        "expired",
      ],
    },
    ticket: {
      type: "string",
      description: "确认态下返回的一次性登录票据，用于兑换 Token",
    },
    reason: {
      type: "string",
      description: "绑定失败原因，conflict 表示该微信已绑定其他账号",
      enum: ["conflict", "oauth_failed"],
    },
  },
};

/** 小程序确认令牌响应数据 */
export const SwaggerWechatSessionData: SchemaObject = {
  type: "object",
  required: ["confirm_token", "expires_in", "intent"],
  properties: {
    confirm_token: { type: "string", description: "扫码确认令牌" },
    intent: {
      type: "string",
      description: "扫码用途，login 表示登录，bind 表示绑定",
      enum: ["login", "bind"],
    },
    expires_in: { type: "number", description: "令牌有效期，单位秒" },
  },
};

/** 微信小程序独立登录响应 */
export const SwaggerWechatLoginData: SchemaObject = {
  type: "object",
  required: [
    "access_token",
    "refresh_token",
    "token_type",
    "expires_in",
    "refresh_expires_in",
    "user_id",
    "username",
    "session_id",
    "online_device_count",
  ],
  properties: {
    access_token: { type: "string", description: "访问令牌" },
    refresh_token: { type: "string", description: "刷新令牌" },
    token_type: { type: "string", description: "令牌类型" },
    expires_in: { type: "number", description: "访问令牌有效期，单位秒" },
    refresh_expires_in: {
      type: "number",
      description: "刷新令牌有效期，单位秒",
    },
    user_id: { type: "integer", description: "用户ID" },
    username: { type: "string", description: "用户名" },
    session_id: { type: "string", description: "会话ID" },
    online_device_count: { type: "integer", description: "在线设备数" },
  },
};
