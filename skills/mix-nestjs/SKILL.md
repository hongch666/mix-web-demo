---
name: mix-nestjs
description: mix-web-demo 的 NestJS + Fastify 服务专项编码规范，覆盖模块组织、双 ORM 分工、CLS、校验与命名转换。修改 nestjs/ 下代码时加载
---

# mix-nestjs NestJS 服务规范

## NestJS 服务（nestjs/，Fastify + Mongoose/TypeORM）

### 目录组织

```
config/           YAML 配置与 index.ts 加载器
common/constants  常量（Messages、HttpCode、Defaults、ErrorIds）
common/exceptions 全局异常与错误结构
common/utils      工具类（response、swaggerResponse 响应 Schema、snakeCase 命名转换原语）
framework/        全局横切：decorators、guards、interceptors、filters、middleware
module/common/    通用能力模块（nacos、logger、redis、cache、client、telemetry、word、rabbitmq）
module/integration/ 外部集成模块（github、google、mail、sms、wechat、oss、oauth2）
module/system/    系统运维模块（logDeletion、mongoTools、ossObject、sqlTools、task、test、verificationCode）
module/business/  用户业务模块（apiLog、articleLog、download、tableSettings、upload）
```

### 包导出与 import 约定

- 聚合目录必须通过 `index.ts` 具名导出公开成员：`common/{exceptions,interfaces,utils}`、`framework/{decorators,explorer,filters,guards,interceptors,middleware}`、`module/common/{cache,client,database,logger,nacos,rabbitmq,redis,telemetry,word}`、`module/integration/{github,google,mail,oauth2,oss,sms,wechat}`、`module/system/{logDeletion,mongoTools,ossObject,sqlTools,task,test,verificationCode}`、`module/business/{apiLog,articleLog,download,tableSettings,upload}`。新增实现文件时同步更新所属目录的 `index.ts`，禁止无意义地建空入口或用 `export *` 模糊公开边界
- 跨目录引用一律从目录入口导入（`import { LoggerService } from "src/module/common/logger"`），禁止指向具体文件（`import { LoggerService } from "src/module/common/logger/logger.service"`）；同目录实现互引保留 `./xxx` 相对路径，`index.ts` 自身直接引用实现文件属于必要写法
- **接口类型文件单独拆出**：模块自有的类型声明放模块目录的 `xxx.interface.ts`（如 `module/common/redis/redis.interface.ts`、`module/integration/oss/oss.interface.ts`），跨模块复用的通用类型放 `src/common/interfaces/xxxx.interface.ts` 并从 `common/interfaces` 入口导出；禁止把 `interface` / 类型别名内联在 `*.service.ts`、`*.controller.ts` 等实现文件中，`index.ts` 从 interface 文件重导出需要公开的类型
- 例外：`module/common/common.module.ts`、`module/integration/integration.module.ts`、`module/system/system.module.ts` 与 `module/business/business.module.ts` 是 Nest 顶层聚合点，不再套 `index.ts`；`app/index.ts` 是带遥测副作用的应用工厂，`config/index.ts` 是配置加载入口，两者都不是 barrel；`module/common/telemetry/instrumentation.ts` 必须保持直接副作用导入；导入方位于目标 `index.ts` 的导入链上时允许保留具体文件引用以避开循环依赖，例如 `framework/explorer/cache.explorer.ts` 直接引用 `cache.service`
- 副作用导入（`import "xxx"`）、动态 `import()` 与 `.d.ts` 的三斜线引用不受上述约束
- 该约定由 `./mix lint nestjs` 里的 `scripts/quality/ts-package-imports.py` 检查；`./mix format nestjs` 会把深层导入改为目录入口、合并同一目标的重复具名 import，名字按首次出现顺序保留

### 模块内组织与约定

- 每个业务模块：`xxx.module.ts` + `xxx.controller.ts` + `xxx.service.ts`，辅以 `dto/` 与 `schema/`（Mongoose）或 `entities/`（TypeORM）
- ORM 按模块现状选择：日志类用 Mongoose（`@Schema` + `SchemaFactory`，`@InjectModel`）；结构化表用 TypeORM（`@InjectRepository`）。新模块先参考同类模块，禁止凭空引入新 ORM
- **MySQL 与 MongoDB 结构只增不改**：`synchronize` 保持 `false`、`autoIndex` / `autoCreate` 保持 `false`，`module/common/database` 的 `DatabaseService` 启动时只补建缺失的 MySQL 表与 MongoDB 集合（索引随首次创建一并创建），已有表与集合的列、索引、约束一律不动；结构演进与新增索引走人工 DDL，并同步 `db/mysql/nestjs/*.sql` 与 `db/mongodb/*.js` 镜像脚本。新增实体必须被某个被根模块加载的模块通过 `TypeOrmModule.forFeature` 注册，否则 `DatabaseService` 扫描不到该表
- **入参校验走全局 `ValidationPipe`（`app/index.ts` 注册，`transform` + `enableImplicitConversion`），DTO 用 class-validator 注解**；新增接口必须带校验（通用规则 13），每个 `@Body()` / `@Query()` / `@Param()` 都要有对应 DTO 与约束注解，直接用裸参数接请求等于没有校验。自定义 `exceptionFactory` 把错误包成 `BusinessException(400, PARAM_PARSE_FAILED)`，最终由 `AllExceptionsFilter` 输出统一结构。**当前未开 `whitelist` / `forbidNonWhitelisted`**，未声明字段既不剥离也不报错，不要依赖"多余字段会被拒"
- 请求上下文用 nestjs-cls：`ClsMiddleware` 写入（userId/username/sessionId/token/internalToken），业务注入 `ClsService` 读取；gRPC 或脱离 HTTP 异步链的场景必须用 `ClsService.run` 手动开启上下文
  - **未登录语义注意**：`parseUserId` 要求 `Number.isInteger(userId) && userId > 0`，所以 ≤0 的值（含约定的系统调用 `-1`）在 CLS 里是 `undefined`；出站头由 `NacosService.call` 生成（`X-User-Id: String(userId || 0)`，内部令牌按 `userId > 0 ? userId : -1`）。需要区分"未登录 / 系统调用"时不要直接依赖 CLS 的值
- 顶层聚合分四类：`module/common/common.module.ts` 的 `CommonModule` 只加载通用能力模块（Telemetry、Logger、Redis、Cache、Nacos、Client），让 Redis 客户端、缓存订阅与全量扫描、Nacos 注册、遥测停机钩子等生命周期逻辑只在一处触发；`exports` 导出 ClientModule 与 NacosModule，前者供根模块 `RequireAdminGuard`/`RequireSelfGuard` 注入 `SpringClientService`，后者供根模块 `InternalTokenGuard` 注入 `InternalTokenUtil`，缺一会导致 DI 解析失败。`module/common/rabbitmq` 的 `RabbitMQModule` 由根模块直接引入并全局导出 `AmqpConnection`，统一声明 `api-log-queue`、`article-log-queue`、`task-record-queue` 队列。`module/integration/integration.module.ts` 的 `IntegrationModule` 聚合 Github、Google、Mail、Sms、Wechat、Oss，其中 `OAuth2Module` 在 `module/integration/oauth2` 注册 `OAuth2` 回调记录实体并导出仓库。`module/system/system.module.ts` 的 `SystemModule` 聚合日志删除、对象账本、验证码发送记录、定时任务与数据库工具等系统模块，`module/business/business.module.ts` 的 `BusinessModule` 聚合 ApiLog、ArticleLog、Download、TableSettings、Upload；业务聚合与系统聚合平级，不新增二级子聚合模块
- 业务模块用到公共能力（word、redis、nacos 等）或外部集成模块（oss 等）仍由消费方**自行 import 对应模块**，依赖关系保持显式；CommonModule 的 `imports` 只负责实例化、不替业务模块中转 provider，禁止把它当成"全量中转池"（那会让模块边界形同虚设）；定时任务（TaskModule）属系统业务，放 `module/system/task`，不进 CommonModule；**`module/integration` 只放带接口性质的外部服务封装（oss、mail、sms、github、google、wechat、oauth2），没有 controller 也算；纯第三方库封装（word 依赖的 docx）不算 SDK，留在 `module/common`**；**同时提供对外业务接口与内部接口、MQ 消费、定时加工的模块按业务算，整模块放 `module/business`（apiLog、articleLog 即此类）**；`module/system` 只放纯内部接口工具（sqlTools、mongoTools、test）与纯内部加工（logDeletion、ossObject、task、verificationCode），避免 common 层反向依赖上层
- **审计记录能力并入对应业务/集成/系统模块**：验证码发送记录放 `module/system/verificationCode`，OAuth2 回调记录并入 `module/integration/oauth2`，下载记录并入 `module/business/download`，任务执行记录并入 `module/system/task`；不再单独拆 `*Record` / `*Audit` 模块或 `xxxAudit.service.ts` 这类不同名服务文件。同一模块的 service 文件统一使用模块名前缀（如 `download.service.ts`、`oauth2.service.ts`、`task.service.ts`、`task.consume.service.ts`、`verificationCode.service.ts`），审计写入直接复用对应服务的方法与实体仓库

- 依赖方向 `Business → System → Integration → Common`；**唯一豁免的反向边是 `system/task → business/apiLog`**（过期日志清理复用 `ApiLogService.cleanupOldLogs`），这是已评估的显式例外，**不要再改成 system 子模块、端口 token、ModuleRef 运行时查找或事件/MQ 解耦**；其余任何 `system → business` 依赖都不允许，新增时优先把被复用的能力下沉到 integration/common，或让消费方留在 business 侧
- 外部客户端必须通过模块 Provider 注入：Mail 的 Nodemailer Transporter 使用 `MAIL_TRANSPORTER` Provider，OSS 的 ali-oss 客户端使用 `OSS_CLIENT` Provider；Service 构造函数只接收抽象依赖，禁止直接调用 `nodemailer.createTransport()` 或 `new ali-oss(...)`
- `LoggerModule` 是 `@Global`，日志能力全模块可直接注入，无需 import
- 用户可控字符串在拼接存储 key 前必须清洗（长度 + 字符白名单）：`upload` 模块的 `customFilename` 走 `@Query` 原样拼 OSS key，属需要加固的写法
- 远程调用统一走 `module/common/nacos/nacos.service.ts` 的 `call(opts: CallOptions)`（Nacos 发现 + 轮询 + opossum 熔断 + axios-retry + 自动上下文头/内部令牌），按目标服务在调用方封装 Client 类。**`NacosService` 自持专用 `http`/`https` Agent（keepAlive）并传给每次 `axios.request`**，不再依赖 `http.globalAgent`；`onModuleDestroy` 负责注销 Nacos 实例、`shutdown()` 全部熔断器、`destroy()` 两个 agent。新增远程调用必须复用同一个 agent，不要在模块里另建 axios 实例。两个坑：**`NacosNamingClient._close()` 不可用**（私有方法且内部调用的是不存在的 `this._beatReactor.close()`，beat_reactor 只定义了 `_close`，调用会抛错），所以只做 `deregisterInstance`；**`src/types/nacos.d.ts` 是项目自建的类型声明**，用到新的 SDK 方法要在这里补声明，否则编译不过
- 独立异步调用用 `Promise.all` 并行；条件不满足时用 `Promise.resolve(空值)` 占位保证数组结构一致
- 并行调用中存在「部分失败可容忍」时用 `Promise.allSettled`，逐项判断 `status` 决定降级或抛出，避免单个失败拖垮整体；不要用 `Promise.all` + `catch` 吞异常来模拟降级，会丢失失败项与输入项的对应关系
  - 批量任务逐项降级（参考 `module/system/sqlTools/sqlTools.service.ts` 并行查多表行数）：`results.map((r, i) => r.status === "fulfilled" ? r.value : 降级值)`，用索引 `i` 关联回输入项
  - 多个独立调用中区分必选与可选（参考 `module/integration/github/github.service.ts` 并行拉 profile 与 email）：解构后分别判断，必选项 `rejected` 直接 `throw reason`，可选项 `fulfilled` 才取值、否则走兜底
- 尽可能使用 TypeScript 类型标注（接口、泛型、联合类型），即使编译通过也补全类型
- **RabbitMQ 队列声明统一在 `module/common/rabbitmq/rabbitmq.module.ts`**：`GolevelupRabbitMQModule` 的 `queues` 声明全部消费队列（`api-log-queue`、`article-log-queue`、`task-record-queue`），固定 `options: { durable: true }`；新增消费队列必须同步 `common/constants/defaults.constants.ts` 与 `RabbitMQModule`，队列名与 Spring `RabbitQueues` / GoZero `queues.go` / FastAPI `rabbitQueues.py` 保持一致；生产方与消费方的自动声明契约见 `mix-web-demo` 通用规则 23
- 遵循项目 `eslint.config.mjs`，提交前通过 lint
- Swagger 用 `@nestjs/swagger`：`@ApiOperation({ summary, description })`、`@ApiTags`，注解参数直接写字面量，不抽常量
- **响应模型必须显式声明**：TypeScript 泛型会在运行时擦除，不能只依赖 `Promise<ApiResponse<T>>` 生成 Swagger schema。对统一响应使用 `common/utils/swaggerResponse.ts` 的 `ApiResponseModel`，为 `data` 传入具体的 `SchemaObject`；空响应使用 `SwaggerNullData`，字符串、数组和对象响应分别声明对应结构。OAuth 重定向等非 JSON 响应使用 `ApiRedirectResponse`，不要套统一响应包装体
- **内联响应会在文档构建阶段提升为具名模型**：`app/swagger.ts` 的 `hoistInlineSchemas` 把每个接口的内联请求体与响应搬进 `components.schemas`，命名 `<Nestjs><路径><方法>[状态码]Response/Request`，因此 Apifox 里每个接口都有独立可复用的数据模型；`text/event-stream` 事件流响应与 `multipart/form-data` 请求体保持内联（Apifox 靠内联帧的 `title` 渲染流式响应、按原生方式处理文件字段）
- **响应 Schema 必须统一抽离**：业务响应的 `SchemaObject`（包括分页、同步、统计、上传和查询结果）统一定义在 `common/utils/swaggerResponse.ts`，控制器中的 `@ApiResponseModel` 只引用命名常量，禁止在控制器内重复编写内联 `data: { ... }`。除 `data: null` 外，必须为实际字段、数组项和嵌套对象补充 `description`；不能用无字段的 `SwaggerObjectData` 代替已知结构。
- **路径和查询参数命名必须与实际 URL 一致**：本项目 OpenAPI 会将字段转换为 snake_case。路径参数统一使用 snake_case，并让路由、`@Param`、`@ApiParam` 三处名称完全一致，例如 `:user_id` + `@Param("user_id")`、`:table_key` + `@Param("table_key")`。查询参数也必须统一，例如 `custom_filename` + `@Query("custom_filename")`，禁止同时出现 camelCase 与 snake_case。
- **Swagger 参数重复检查**：修改接口后重新生成 OpenAPI，检查每个 operation 的 `parameters` 是否存在重复语义或同时存在大小写不同的参数；重点排查 `userId/user_id`、`tableKey/table_key`、`customFilename/custom_filename` 等组合。
- **对外字段命名转换只在 `common/utils/snakeCase.ts` 一处维护**：请求 DTO 用 `@ExposeName()` 把驼峰属性声明为下划线键名（依赖全局 `ValidationPipe` 的 `transform`），响应由 `framework/interceptors/fieldNaming.interceptor.ts` 全局递归转换，Swagger 文档由 `common/utils/swaggerSnakeCase.ts` 的 `applySwaggerSnakeCase` 转换，三者共用同一个 `toSnakeCase`。新增或调整命名规则一律改该文件，禁止在拦截器、DTO 或 Swagger 后处理里另写正则——三处规则漂移会让文档、请求、响应对不上，且没有任何机制会告警。已知边界：连续大写字母会被逐个拆分（`myAPIKey` → `my_a_p_i_key`）；拦截器对 `content` 键的值不做递归转换（业务数据内部键由写入方决定，避免 MongoDB 驼峰与数仓下划线落成两套键名）
- 日志：注入 `LoggerService`（`module/common/logger`）
- 接口日志：`@ApiLog("操作描述")` 或 `@ApiLog({ message, excludeFields })`，描述与字段名直接写字面量；**测试接口（`/test` 前缀）与带 `@RequireInternalToken()` 的内部接口写 `@ApiLog({ message: "操作描述", skipMq: true })`**，`ApiLogInterceptor` 仍记录本地请求日志与耗时，只是不向 `api-log-queue` 投递；`@ApiLog` 覆盖与 `skipMq` 语义由 `./mix lint nestjs` 强制检查
- **类、接口、函数与方法必须带 JSDoc 注释**（风格参考 `common/utils/batchBuffer.ts` 的三行 `/** 攒批配置选项 */`）：Service/Controller/Module/DTO/接口说明职责，方法说明做什么及关键语义；单句简体中文、结尾不加中文句号；带装饰器的声明注释写在首个装饰器上方；`*.spec.ts` 不要求，已存在的注释不改写。新增声明遗漏注释视同未完成

## NestJS gRPC 开发规范

- **严禁在 `nestjs/` 内复制 `.proto` 或改 `nest-cli.json` assets**：唯一 `.proto` 源是仓库根 `proto/`。由于 Docker 构建上下文是 `./nestjs`（容器内读不到 `../proto`），NestJS 使用编译期生成的 `src/module/common/grpc/grpcDescriptors.ts`（聚合入口，导出的 `GRPC_DESCRIPTOR_MODULES` 与聚合 `GRPC_FIELD_TYPES` 只取决于 provider 列表）与按 provider 拆分的模块目录 `grpcDescriptorModules/<provider>.ts`（内嵌各 provider 的 `GRPC_PROTO_ROOT_JSON_BASE64` 与字段映射）。`scripts/codegen/grpc_usage.py` 自动扫描 NestJS 源码字面量中的 `<provider>.<domain>.` 引用与自身 `nestjs.*` 得出需要保留的域，不维护手工依赖表；模块由根目录 `bash scripts/codegen/gen-grpc.sh` 生成并 Prettier 格式化，禁止手改或另存 proto 文件；`scripts/quality/proto-layout.py` 会在四个服务的 `./mix lint <service>` 中统一校验所有 proto 的 `go_package`、各服务生成产物目录及 `nestjs/src/` 下无复制 `.proto` 文件，不合规范直接失败）。运行期由 `grpcCodec.ts` 用 `protoLoader.fromJSON` 在内存中加载（`keepCase: true`、`longs: Number`），通过 `GRPC_FIELD_TYPES` 与 `json_name` 做强类型转换；`google.protobuf.Value` 解码优先依据 `wire.kind` 判断分支，不能依赖 `oneofs` 默认值（多默认值串分支）
- **服务端实现（业务模块 `xxx.grpc.ts`）**：
  - 每个承载内部接口的业务模块目录下写 `xxx.grpc.ts` 导出 `XxxGrpcRegistrar`（`@Injectable()`），构造函数注入 `GrpcHandlerRegistry`（来自 `src/module/common/grpc` barrel）与对应业务 Service，并在该模块 `.module.ts` 的 `providers` 中登记、确保导入 `GrpcModule` 所在模块可解析
  - 在构造函数中用 `registry.register("<Rpc方法名>", async (params, body) => ...)` 注册：`params` 是平铺的路径/查询参数对象（snake_case 键），`body` 是强类型请求体对象；有 DTO 时用类字段 `private readonly validationPipe = createGrpcValidationPipe()` 调 `validationPipe.transform(..., { type: "body", metatype: XxxDto })` 做参数校验（对齐 HTTP `ValidationPipe` 语义，不裸信入参）
  - 直接调用原业务 Service 方法（保留权限/内部令牌语义），**返回业务 `data` 本身**（对象/数组/标量），不要手工包 `{ code, msg, data }` 的 HTTP 外壳（外壳与强类型字段转换由 `grpc.server.service.ts` 和 `grpcCodec.ts` 的 `toProtoMessage`/`fromProtoMessage` 统一处理；`grpcCodec` 会把 `Date` 转 ISO 字符串、`ObjectId` 转 hex、`Buffer` 转 base64，禁止绕过该归一化把原始 BSON 值直接塞进 string 字段）；异常由 `grpc.errors.ts` / 服务端拦截器映射为 gRPC 状态码
  - 鉴权、OTel 与日志拦截在 `grpc.server.service.ts` 统一挂载（metadata `internal-token` / `x-internal-token`）。gRPC handler 执行在 HTTP 异步链之外，涉及 `ClsService` 读写时必须在 `ClsService.run` 中开启上下文（统一在 `grpc.server.service.ts` 的 handler 包装中开启并写入 `userId`/`username` 等键）
- **客户端调用（`module/common/client/`）**：
  - 下游 Client 类（`springClient.service.ts`、`fastapiClient.service.ts`）注入 `module/common/grpc` 的 `GrpcClientService` 调用 `callJson` 等方法实现 gRPC 优先，HTTP 回退保留在原 `NacosService.call` 路径上；回退由客户端封装控制：寻址无 `grpc_port` 目标失败时非幂等与只读均可回退（请求未发出），已发出的 `UNAVAILABLE`/`DEADLINE_EXCEEDED`/`RESOURCE_EXHAUSTED` 仅只读回退，调用方 Service 只注入业务 Client 类（并从 `module/common/client` barrel 导入）
  - Channel 与 gRPC Client 实例由 `grpc.client.service.ts` 统一管理，禁止在业务 Service 中 `loadPackageDefinition` 或直接 `new Client` 另建连接；由 `GrpcServerService` 与 `GrpcClientService` 各自实现的 `OnModuleDestroy` 负责服务端与客户端连接关闭
- **配置**：`src/config/application.yaml` 的 `grpc` 段（服务端在 `grpc.server` 子段 `enabled`/`port`/`accessLog`/`maxMessageSize`，客户端在 `grpc.client` 子段），环境变量统一为 `GRPC_SERVER_ENABLED` / `GRPC_SERVER_PORT`（默认 `18083`）/ `GRPC_SERVER_ACCESS_LOG` 与 `GRPC_CLIENT_ENABLED` / `GRPC_CLIENT_FALLBACK_HTTP` / `GRPC_CLIENT_ACCESS_LOG`，通过 NestJS 配置加载器读取；超时 `client.timeout` 在 yaml 固定写 `30000`ms 不走 `.env`；消息上限在 yaml 固定写 `maxMessageSize`（服务端 `grpc.server.maxMessageSize`、客户端 `grpc.client.maxMessageSize`，均默认 `33554432` 即 32 MiB），不走 `.env`；布尔配置统一用 `toBooleanFlag` 解析（支持 `1/yes/true`）。改键同步更新 `nestjs/.env.example`，禁止代码里直接 `process.env` 读取业务 gRPC 开关

## NestJS 并发安全

- **文件日志异步有界与双阶段排空**：`LoggerService` 用 `writeQueue: Promise<void>` 链式串行 `fs.promises.appendFile` + `directoryReady` 缓存目录；`pendingWrites` 计数超过 `Defaults.LOG_PENDING_LIMIT` 时跳过文件队列并 `nestLogger.warn` 降级保证有界；`drainWriteQueue()` 循环等待队列引用稳定，`onModuleDestroy()` 与 `onApplicationShutdown()` 共用（保证 shutdown 收尾日志也能落盘）
- **分布式锁有界等待、心跳与锁丢失感知**：`RedisService.acquireLock` 默认 `maxWaitMs = Defaults.LOCK_DEFAULT_MAX_WAIT_MS` 有限等待，禁止无限重试；`withLockHeartbeat` 用 `renewing` 防慢续期重叠、`lockLost` 标记锁丢失（`extendLock` 返回 false 或抛错时告警并停止续期），task 正常完成但曾丢锁时抛锁丢失错误（task 自身异常优先保留），`finally` 清定时器；`runWithLock` 的 `unlock` try/catch 记日志不掩盖任务异常；所有持锁任务（含 API 日志清理等）按需开启 `options.heartbeat`
- **手动 `/task/*` 后台任务跟踪与停机 drain**：`TaskService` 手动后台 Promise 登记 `Set<Promise<void>>` 并在解锁完成后移除，`onModuleDestroy` 用 `Promise.race` + 定时器有界等待在途 Promise 完成，管理员拿锁失败抛 `BusinessException.conflict(..., 409)`
- **缓存一致性**：`CacheExplorer` 的 `inFlight` 存 `{ promise, generation }`，未命中仅复用 `entry.generation` 等于当前 `generations` 的 entry（防止 evict 后新读复用写前旧 Promise），`finally` 仅当 `this.inFlight.get(key) === entry` 才删除（防旧任务误删新 entry），`loadAndFill` 仅代际未变回填；`CacheService.deleteMany` **先 `deleteRedisKeys` 成功后再 `publishInvalidation`**，`deleteRedisKeys` 抛错时不广播（异常向上传递），禁止 `Promise.all` 并行删与广播
- **OAuth state 原子消费与兼容降级**：`OAuth2Service.consumeState` 优先 `getdel`，`getdel` 不存在或调用抛错时降级 `eval(RedisKeys.GETDEL_SCRIPT, ...)` Lua 原子消费；禁止 `GET` 后 `DEL` 两步
- **gRPC 客户端保护在途请求与连接状态**：`GrpcClientService` 用 `clientInFlight` + `pendingCloseTargets` 延迟关闭；target 恢复健康或复用时清除过期 `pendingCloseTargets` 防止误关健康连接；`executeUnary` 同步 throw 必须释放 inFlight 计数；`onModuleDestroy` 无在途立即关、有在途标记待关并在 `SHUTDOWN_TIMEOUT_MS` 内等待释放归零，超时强制关闭
- **独立 I/O、建表幂等与 CLS**：`Promise.all` 并行独立调用（部分失败用 `Promise.allSettled` 逐项判定），`DatabaseService` 建表/索引/外键与集合创建对重复 DDL 按错误码/errno（`MYSQL_DUPLICATE_DDL_CODES`/`MYSQL_DUPLICATE_DDL_ERRNOS`/`MONGO_DUPLICATE_DDL_CODES`，禁止匹配错误文案）容错，其余错误向上抛；定时任务/MQ/`@Cron` 脱离 HTTP 异步链必须用 `ClsService.run` 开启上下文
- **批量删除有界并发**：OSS 删除按 `OSS_DELETE_CONCURRENCY` / `OSS_CLEANUP_DELETE_CONCURRENCY` 分批 `Promise.allSettled`
- **MQ 消费确认以落库为准**：日志消费者用 `BatchBuffer.enqueueConfirmed(item)` 等待所在批次真正落库成功才返回成功触发 ack；落库重试超限或停机丢弃时 reject 并返回 `Nack(true)` 重投（非法 JSON/字段缺失毒丸仍确认忽略防死循环）；消费者 `onModuleDestroy` 提前 shutdown `BatchBuffer`（早于 MQ 连接关闭），`onApplicationShutdown` 幂等兜底
- 并发测试用可控 deferred Promise / 手动触发捕获的定时器回调 / `Promise.allSettled`，禁止真实 `setTimeout` sleep 等待；**spec 必须同时通过 Jest 与 `bun test`**（避免在 Promise 未 reject 时提前创建 `expect(p).rejects` 未 await 导致 Bun 悬挂，建议用 `.then(onOk, onErr)` 捕获后断言；不碰 `jest.requireActual`/`unmock` 等 Jest 专有 API）
