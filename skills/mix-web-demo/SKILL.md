---
name: mix-web-demo
description: mix-web-demo 多语言微服务仓库的编码规范总入口，含适用范围、项目内配套技能索引、任务路由与四服务通用规则。在本仓库生成或修改任何代码时必须先加载本入口，再按任务加载对应 mix-* 专项技能；与通用 skills 冲突时以本项目实证约定为准。
---

# mix-web-demo 项目专属编码规范（总入口）

## 适用范围

本仓库包含四个业务服务与一个网关，生成代码前必须先确认目标服务：

| 目录       | 技术栈                                                   | 端口 |
| ---------- | -------------------------------------------------------- | ---- |
| `spring/`  | Spring Boot 3 WebFlux + R2DBC + WebClient + Resilience4j | 8081 |
| `gozero/`  | go-zero 1.10 + rest/httpc + validator + sqlx             | 8082 |
| `nestjs/`  | NestJS + Fastify + Mongoose/TypeORM + opossum            | 8083 |
| `fastapi/` | FastAPI + SQLAlchemy async + contextvars + APScheduler   | 8084 |
| `gateway/` | Apache APISIX（配置驱动，无业务代码）                    | 8080 |

## 项目内配套技能

本规范已按主题拆分为多个 `mix-*` 技能，全部随仓库版本管理并经 `./mix skills` 同步到本机 Agent 技能目录。本入口只保留跨服务通用规则，专项细节按任务加载下列技能：

| 技能              | 何时加载                                                     |
| ----------------- | ------------------------------------------------------------ |
| `mix-db`          | 建表、查询、索引设计与变更、`db/**` 脚本                     |
| `mix-spring`      | 修改 `spring/` 下代码                                        |
| `mix-gozero`      | 修改 `gozero/` 下代码，含 `.api`/goctl 生成、搜索与实时链路  |
| `mix-nestjs`      | 修改 `nestjs/` 下代码                                        |
| `mix-fastapi`     | 修改 `fastapi/` 下代码                                       |
| `mix-gateway`     | 修改 `gateway/` 下 APISIX 配置                               |
| `mix-engineering` | 仓库工程、工具链、`mix` 命令、令牌与本地依赖环境             |
| `mix-docker`      | Dockerfile、`.dockerignore`、镜像构建与分发                  |
| `mix-workflow`    | 接口变更收尾、内部接口清理、验证命令、测试、格式化与交付顺序 |

补充路由：**`proto/**`、`buf.yaml`、内部接口 gRPC 改造或新增内部 gRPC 方法** → 本文件通用规则 26（Proto 契约通用规范）+ 对应被调/调用服务技能（`mix-spring`/`mix-gozero`/`mix-nestjs`/`mix-fastapi`各自的 gRPC 开发规范小节）+`mix-workflow`（契约变更收尾、Buf 门禁与 Apifox 双通道同步）

配套通用 skills（本仓库规范未覆盖的细节查阅它们，冲突时以本仓库专项技能为准）：

**Spring / Java**

- `springboot-patterns`、`spring-boot-engineer`：Spring WebFlux 响应式模式
- `java-spring-boot`、`java-springboot`：Spring Boot 模块划分与最佳实践

**NestJS / Node.js**

- `nestjs-patterns`、`nestjs-best-practices`、`nestjs-expert`：NestJS 模块、DI 与架构模式
- `nodejs-backend-typescript`：Node.js + TypeScript 后端通用约定

**FastAPI / Python**

- `fastapi-patterns`、`fastapi-expert`、`fastapi-python`：FastAPI 依赖注入与异步模式
- `python-backend`：Python 后端安全与代码质量
- `sqlalchemy-postgres`：SQLAlchemy 2.0 + Pydantic + PostgreSQL（FastAPI 侧的 ORM 与 pgvector 访问）

**Go / GoZero**

- `golang-design-patterns`、`golang-pro`：Go 组合根与并发模式
- `golang-code-style`：Go 代码风格与可读性约定
- `golang-database`：Go 数据库访问（sqlx 参数化查询、事务、连接池）
- `golang-error-handling`：Go 错误创建、包装与结构化日志
- `golang-testing`：Go 表驱动测试与 testify
- `golang-security`：Go 安全实践（注入防护、密钥管理、日志安全）

**数据库**

- `database-schema-design`、`database-migration`：Schema 设计与迁移（MySQL / PostgreSQL / MongoDB）

**AI / LLM**

- `langchain`、`llm-application-dev-langchain-agent`：LangChain Agent、工具调用与多模型编排
- `rag`：RAG 检索增强（pgvector 向量库与语义检索）

**工程化**

- `devops`：Docker / Docker Compose 部署与 CI/CD

## 任务路由

- 创建、修改、删除或评审测试，以及修复需要回归测试的缺陷：加载 `mix-workflow`，并完整读取其 `references/unit-testing.md`
- 接口新增/修改/删除：加载目标服务技能 + `mix-workflow`（文档生成与 Apifox 收尾）+ `mix-db`（若涉及表或索引）
- 改 Dockerfile / `.dockerignore` / 镜像发布：加载 `mix-docker`
- 改网关路由与插件：加载 `mix-gateway`
- 测试规范只约束测试边界与质量，不要求为了覆盖率测试生成代码、DTO、getter 或第三方库内部行为
- 查看或产出测试覆盖率报告并校验覆盖率门禁：执行 `./mix coverage [service...]`（省略服务名时跑四个服务，默认行/语句覆盖率 80%、分支 70%，GoZero 分支由第三方 go-bcov 统计），报告位置与排除项见 `mix-workflow` 及其 `references/unit-testing.md`

## 通用规则（全部服务）

1. 使用中文回复；代码注释与字符串信息使用中文；注释与说明不含任何 emoji 与标志
2. 不主动生成任何文档，除非明确要求
3. SQL 一律参数化，禁止字符串拼接用户值。各服务占位风格：Spring R2DBC 用 `:param`；FastAPI ClickHouse 用 `%(name)s`；GoZero sqlx 用 `?`；NestJS 走 ORM 方法 API
4. **每次生成或修改代码后必须执行代码格式化与格式检查**：先跑 `./mix format <service>` 自动格式化，再跑 `./mix lint <service>` 确认检查通过，不允许把未格式化的代码交付；省略服务名时处理 spring、gozero、nestjs、fastapi 全部，`gateway` 为配置驱动不参与
5. **交付前必须验证编译通过**：格式与 lint 之后跑 `./mix compile <service>`（只编译校验，不产出打包目录），未通过不得交付；该步骤与「验证命令」章节里各服务的编译命令等价，省略服务名时处理四个服务全部。`./mix compile` 与打包命令 `./mix dist build` 职责不同，不要用后者替代前者（后者会清理 dist 并产出可运行产物）。对应工具未安装时该服务返回码 2 自动跳过，不允许据此判定通过
   - **Windows 环境下所有 `./mix` 命令与项目脚本统一用 Git Bash 执行**：从 PowerShell 启动时用 `& "C:\Program Files\Git\bin\bash.exe" -c "./mix format spring"`；不要直接用 PowerShell 跑 `./mix`，也不要用 WSL 的 `bash`（WSL 侧没有各服务工具链，会导致 gozero/fastapi 等被「工具未安装」跳过、NestJS 的 `tsc` 找不到 `node_modules/.bin` shim 而误报失败）。Git Bash 不可用时改用本机服务工具链直接验证（如 `go build ./...`、`node node_modules/typescript/bin/tsc --noEmit`、`python -m compileall`），并如实说明未跑 mix
6. 常量抽取：四个服务均有常量类，消息类字符串必须进常量类引用
   - Spring：`common/constants/`（`Messages`、`Defaults`、`RedisKeys`、`Scripts`、`SqlTools`、`HttpCode`、`HeaderNames`、`MetricNames`、`RabbitQueues`、`SyncResource`、`SyncAction`、`SyncChangeType`、`TelemetryConstants`、`WarehouseResources`）
   - NestJS：`common/constants/`（`Messages`、`HttpCode`、`Defaults`、`ErrorIds`、`RedisKey`、`SqlTools`、`MongoTools`、`Swagger`、`Telemetry`、`MetricNames`、`ExportTemplate`）
   - FastAPI：`core/constants/`（`Messages`、`Defaults`、`HttpCode`、`ErrorCodes`、`RedisKeys`、`RabbitQueues`、`Scripts`、`WarehouseScripts`、`Prompts`、`Algorithm`、`Intent`、`Vector`、`AiUsers`、`SwaggerConfig`、`Telemetry`、`MetricNames`）
   - GoZero：`app/common/constants/`（`messages.go`、`defaults.go`、`validations.go`、`httpCode.go`、`remoteCall.go`、`redisKeys.go`、`scripts.go`、`sqlTools.go`、`queues.go`）
   - 语言支持字符串模板时（Python f-string、TS 模板串、Go fmt），动态部分用模板拼接常量，不把整句抽离
   - **常量类内部成员顺序：函数型成员必须全部排在普通常量之前**（NestJS 为 `static readonly NAME = (...) => ...` 形式的静态属性，FastAPI 为 `@staticmethod` 方法），新增常量时先写函数成员再写普通常量；该约定由 `./mix lint` 里的 `scripts/quality/constants.py` 检查并报错，`./mix format` 不做任何常量整理（Spring 与 GoZero 的常量前缀与其配套方法成对书写，只检查注释与分类，不参与顺序检查）
   - **常量注释与分类（四个服务统一）**：每个常量与每个函数型成员都必须带能被 IDE 悬停展示的注释，注释写在成员的声明处而不是集中写一块
     - Spring：成员上方 `/** 单行说明 */`（Javadoc），字段用单行形式，不需要 `@param` 之类的标签
     - NestJS：成员上方 `/** 单行说明 */`（JSDoc），与类、方法的 JSDoc 同一风格
     - GoZero：成员上方 `// 单行说明`，逐行注释，与 gofmt 对齐后的列宽无关
     - FastAPI：普通常量写在**变量下方**的三双引号字符串里（PEP 257 属性文档串，Pylance 与 PyCharm 会作为悬停说明展示），形如 `ARTICLE_TOP10: str = "article:top10"` 下一行写 `"""文章阅读量前十榜单的缓存 key"""`；`@staticmethod` 方法仍写在函数体内第一行
     - 成员按用途分类摆放，每个分类以单行分类注释开头：Java / NestJS / GoZero 用 `// ===== 分类名 =====`，FastAPI 用 `# ===== 分类名 =====`；分类注释与下方的成员注释之间空一行，分类内部不再拆散不相干的常量，Go 的 `const` / `var` 块把分类注释写在 `const (` 上方或块内首行均可
     - 注释内容说明该常量的用途、取值来源或与其它服务的对齐关系（如「需与 GoZero 侧 `SEARCH_GRAPH_CANDIDATE_LIMIT` 保持一致」），不复述常量名与字面值；结尾不加中文句号（见通用规则 13）
     - 该约定由 `./mix lint` 里的 `scripts/quality/constants.py` 检查：缺少成员注释、成员未归入任何分类都会报错并打印文件与行号
   - **常量成员必须被服务代码引用**：未被引用的常量、枚举常量、静态方法或常量包内顶层声明属于死代码，`./mix lint` 里的 `scripts/quality/unused-constants.py` 会按服务源码与测试代码统计引用并报错；`./mix format` 会自动删除未引用成员（连同其注释、Javadoc/JSDoc、文档串与注解）并清理随之产生的空分类注释、空 Go const/var 块与未使用导入，确需保留的常量应改为在业务代码中真实引用而不是绕过检查
   - 注解 / 装饰器的字符串参数**不抽常量**，直接写字面量：这类字符串只在声明处使用一次，抽到常量类后需跳转查看，反而降低可读性
     - Spring：`@Operation(summary, description)`、`@Tag`、`@ApiLog("操作描述")`
     - NestJS：`@ApiOperation({ summary, description })`、`@ApiTags`、`@ApiLog("操作描述")`
     - FastAPI：`@router.get/post(..., summary=, description=)`、`@log("操作描述")`、`logWithConfig("操作描述")`、Pydantic `Field(description="...")`（含 Agent 工具参数模型与结构化输出模型），动态部分用 f-string / 字符串拼接把字面量与变量组合（如 `f"聚合结果返回条数上限，最大 {Defaults.MONGODB_AGGREGATE_MAX_DOCS}，服务端会强制收敛"`）
     - GoZero：`ApplyApiLog(rabbitPublisher, logger, handler, "操作描述")` 与 `ApplyApiLogSkipMq` 的描述参数同样直接写字面量，**不再新增 `API_LOG_*` 描述常量**；handler 模板生成时留下 `"待补充接口描述"` 占位，必须替换为具体文案
7. 相互独立的 IO 调用（RPC/HTTP/DB/Redis/ES/MQ）必须并行化，禁止串行等待；各服务并行原语见对应章节
8. 日志遵循各服务现有封装（见各服务章节），禁止绕过封装直接 print/console/logx 散用
9. 远程调用统一走各服务封装的客户端，自动透传用户上下文头：`X-User-Id`、`X-Username`、`X-Session-Id`、`Authorization`、`X-Internal-Token`；无登录用户时内部令牌 `userId=-1` 表示系统调用。禁止在新代码里裸用 httpx/axios/WebClient/http.Client 直连其他服务。各服务的唯一入口与底层 HTTP 客户端：
   - Spring：`infra/client/ServiceWebClient`（**WebClient** + `@LoadBalanced` 按服务名寻址 + Resilience4j 熔断/重试），按目标服务加方法
   - GoZero：`app/common/client` 的 `ServiceDiscovery.CallService`（**go-zero `rest/httpc`** + Nacos 轮询 + 退避重试），按目标服务在 `internal/client/` 封装
   - NestJS：`module/common/nacos/nacos.service.ts` 的 `call(opts)`（**axios** + axios-retry + opossum），按目标服务在调用方封装 Client 类
   - FastAPI：`app/core/client/client.py` 的 `call_remote_service`（**httpx** 共享连接池 + SimpleCircuitBreaker + tenacity），按服务在 `internal/clients/` 封装
   - **客户端只保留有生产调用方的方法（四个服务统一要求）**：不要照下游接口清单成批包装；只为单测存在或完全无引用的方法直接删掉，连同只服务于它的请求/响应类型、解析函数与测试桩一起清。成批包装留下的死代码没人维护，下游契约变更后响应结构漂移也不会暴露（FastAPI 曾出现 5 个批量统计方法把 Spring 的 `List/VO` 响应当 `Map` 返回值，直到 GoZero 侧同契约 bug 才被连带发现）。新增客户端方法前先确认调用方；确认手段：全仓检索方法名（Spring/GoZero 还要对照「接口 + 实现」两处），区分生产调用与 `*_test.go` / `*.spec.ts` / `src/test` 里的测试调用
   - **内部的「服务间接口」同样按调用方清理（四个服务统一要求）**：被内部令牌保护的接口若无人调用，先判断接口定位再处置——本该服务外部的对外化（去掉内部令牌），确无消费者的连实现一起删。识别方式、判定流程、连带清理范围、已清理清单与产物重生成（含 Spring `target/classes` 残留坑）见 `mix-workflow` 的「服务间内部接口与无效接口清理」一节
10. **HTTP 连接池必须随服务生命周期释放**，不能指望进程退出收尾。现状与要求：

- FastAPI 已规范：两个 `httpx.AsyncClient`（内网 `trust_env=False` 与外部抓取各一个）由 `lifespan` 创建、`yield` 之后 `aclose()`，**新增长连接客户端必须走同一处创建与释放**
- Spring 由容器管理 reactor-netty 全局连接池，无需手工关闭；但禁止在请求路径上反复 `WebClient.builder().build()`，应注入 `WebClient.Builder` 并缓存实例
- GoZero 已收口为单条链路：`ServiceDiscovery.Close()` → 三个业务 Client 的 `Close()` → `ClientContext.Close()` → `ServiceContext.Close()`，新增客户端必须接进来
- NestJS 已收口：`NacosService` 实现 `OnModuleDestroy`，注销 Nacos 实例 + `shutdown()` 熔断器 + `destroy()` 专用 agent；新增持有的连接资源挂同一处，不要另建包级 stop 函数

11. 服务发现基于 Nacos；新服务接入需注册实例并在 metadata 声明能力
    - **注册地址必须是网关容器能回连的本机 IP**：显式配置 `SERVER_IP`（Spring 为 `SERVER_ADDRESS`）时以它为准，未指定（空、`127.0.0.1`、`0.0.0.0`）则自动探测本机 IP；**禁止在 dev 模式下固定注册 `127.0.0.1`**。`./mix dev` 的网关跑在 Docker 里，容器内的 `127.0.0.1` 是容器自身，会让网关 `connect() failed (111: Connection refused)` 返回 502，且下游服务一条日志都没有（请求根本没到）
    - 同理，服务监听地址也不能只绑 `127.0.0.1`，dev 下的 `SERVER_IP` 应为 `0.0.0.0`，否则容器无论如何都连不上
12. 生成代码时参考目标服务同类文件的命名与组织方式；已有成熟风格优先
13. 注释说明：注释的结尾一律不带中文句号 `。`，直接留空；**散文式说明默认写成一行的单行注释**（IDE 悬停会把连续的行注释拼接成一段，一句话拆成多行等于没有换行），单行控制在 150 字符内；**内容结构化或一句话讲不完时才用多行**：多条并列、分步流程、参数或字段逐项说明、需要段落分隔或小节标题（如 `// ===== 缓存 TTL =====`）时分行书写，每行承载一条完整信息，只在语义边界处断行而不是按长度硬切；**把多行并成一行时必须用逗号、分号或冒号等标点衔接**，禁止用空格把两句话直接粘在一起（`// 启动读写处理，ctx 取请求上下文` 而不是 `// 启动读写处理 ctx 取请求上下文`）；`/** */` 块注释（Javadoc/JSDoc）不受此限制

- **单行注释结尾一律不带中文句号 `。`（四个服务统一，新增、修改与历史遗留的注释都按此清理）**：句末直接留空，改由换行、逗号、分号或冒号承担分隔
  - 纳入约束的注释形态：Spring / NestJS / GoZero 的 `// 单行说明` 与单行 `/** 单行说明 */`（Javadoc / JSDoc），FastAPI 的 `# 单行说明`、单行 `"""说明"""` 与多行 docstring 的最后一行
  - 多行注释只约束整体结尾那一行；中间行的句号是句子分隔，保留，删掉会让上下两句直接粘连
  - 不适用：字符串字面量、Prompt 模板、消息与提示文案，这类句号属于业务文本而不是注释
  - 交付前自查：`grep -rnE '(//|#|\*).*。\s*(\*/)?\s*$|。"""' spring gozero nestjs fastapi --include='*.java' --include='*.go' --include='*.ts' --include='*.py' --exclude-dir=node_modules --exclude-dir=dist --exclude-dir=target --exclude-dir=__pycache__`，命中行末句号删除后重跑 `./mix format <service>`

14. **日志采集必须排除敏感字段**：请求体进入日志后会被投递到 `api-log-queue`，最终落在 MongoDB `apilogs` 与 ClickHouse `ods_api_log`，因此凡是携带密码、验证码、令牌、授权码的接口都要显式排除。各服务能力：Spring `@ApiLog(excludeFields = {...})`、NestJS `@ApiLog({ excludeFields: [...] })`、FastAPI `@logWithConfig(exclude_fields = [...])`（`@log` 不支持）；GoZero 通过可变参传入——`ApplyApiLog(rabbitPublisher, logger, handler, "操作描述", "password", "captcha")`，中间件内部用 `sanitizeBody` / `sanitizeQueryParams` 递归把命中字段（字段名大小写不敏感）替换为 `******`
    - **测试接口与内部令牌接口不投递 MQ**：`/test` 前缀的测试接口，以及用内部令牌保护的接口（Spring `@RequireInternalToken`、NestJS `@RequireInternalToken()`、FastAPI `@requireInternalToken`、GoZero 挂在 `InternalServiceMiddleware` 路由组上的 handler），一律只保留本地日志与耗时记录，不写入 `api-log-queue`，避免运维探活与服务间调用淹没接口日志
    - 开关写法：Spring `@ApiLog(value = "操作描述", skipMq = true)`、NestJS `@ApiLog({ message: "操作描述", skipMq: true })`、FastAPI `@log("操作描述", skip_mq=True)` 或 `logWithConfig(..., skip_mq=True)`、GoZero `ApplyApiLogSkipMq(rabbitPublisher, logger, handler, "操作描述")`；默认值均为「投递 MQ」，新增普通接口不需要显式声明
    - **每个 HTTP 接口必须有对应的日志标注**，缺失或内部接口漏写跳过 MQ 开关由 `./mix lint <service>` 里的 `scripts/quality/api-log-annotation.py` 强制检查：Spring/NestJS 看 Controller 方法上的 `@ApiLog`，FastAPI 看路由函数上的 `@log` / `@logWithConfig`，GoZero 看 `.api` 路由对应 handler 的 `ApplyApiLog` / `ApplyApiLogSkipMq`
15. **新增接口必须带参数校验**，任何接收请求参数的接口都要声明校验规则，不得只靠业务层兜底。各服务写法见对应章节；**GoZero 的校验标签写在 `.api` 文件里**（随 goctl 生成进 `types.go`），漏写标签等于该参数没有校验，不会报错也不会告警
16. **新增、修改或删除对外接口后，必须重新生成静态 OpenAPI 文档并同步 Apifox**：先 `./mix swag <service>`，产物（`openapi.json` + `openapi.yaml`）与服务代码同一次提交；再 `./mix apifox <service>` 同步到 Apifox 并把更新后的 `.apifox/<service>.schemas.sha256` 一并提交，未配置令牌时跳过并说明。交付前用 `./mix swag-check <service>` 自校验产物与 Apifox 基线是否同步，CI 的 `docs-consistency` job 会拦截未同步的提交（`apifox-sync.yml` 在 prod 的同步只作兜底）。完整流程见 `mix-workflow` 的接口文档收尾流程
17. **业务配置统一经 YAML 导入环境变量**：服务配置值在对应 `application.yaml` 中声明 `${ENV_NAME:default}`，业务代码通过项目配置加载器或框架配置服务读取；禁止在业务模块直接调用 `os.getenv`、`process.env`、`System.getenv`、`os.LookupEnv` 等绕过 YAML。环境变量直接读取仅保留在配置加载器/启动引导，以及第三方库必须从标准进程环境读取且 YAML 无法替代的场景（如 HTTP 代理变量），新增例外需说明原因。可选变量当前不启用时，在 `.env`、`.env.example`、`.env.docker` 中注释变量行，并注明未配置时的默认行为；不要用空值赋值伪装成已配置
18. **接口响应必须使用具名结构，禁止匿名 Map**：控制器/路由的返回类型要有明确的结构定义并携带字段说明，便于 Swagger 呈现与下游解析。各服务落地：Spring 用 `entity/vo/` 下的 VO（字段加 `@Schema`）、NestJS 用 `common/utils/swaggerResponse.ts` 的 `SchemaObject` 加响应 DTO、FastAPI 用 `internal/schemas/` 的 Pydantic 模型、GoZero 用 `.api" 里的具名 `type`。**Spring 额外硬性要求**：禁止 `Map<String, Object>`（含 `java.util.Map`）作为控制器返回类型，`./mix lint spring`会检测；用于替换匿名 Map 的 VO 必须保持原有下划线字段名（类上加`@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)`），否则下游 FastAPI/GoZero 会解析不到字段；确实只能使用 Map 的场景（如列由运行时决定的动态查询结果）必须显式豁免：方法或其注解上方写 `// vo-exempt: 原因`，整个控制器写 `// vo-exempt-class: 原因`

19. **接口层只处理协议边界**：Controller、Handler、Router 负责参数绑定与校验、读取请求身份、调用面向用例的 Service/Logic、包装响应；可保留分页包装、简单 DTO/VO 转换、重定向和连接升级。关联查询、业务条件判断、多个业务服务的顺序编排、落库决策、缓存批量操作和异步任务执行放在应用服务、Logic 或任务组件。检查方法体内多个业务依赖调用、直接访问 Repository/Model/Cache、手工创建 DB 会话或自行维护聊天状态的情况

20. **YAML 配置注释规范（四个服务的 `application.yaml` 与 `bootstrap.yaml`）**：配置文件是运维与排查的第一入口，注释按下面的统一格式书写，键与值本身不做风格改造

- **段标题**：每个顶层配置组上方写一行 `# 段名`，段与段之间空一行；段名用中文加通用缩写（`# MySQL 配置`、`# RabbitMQ 配置`、`# OpenTelemetry 链路追踪`）。GoZero 的配置是扁平结构（`Name`、`Host`、`Port` 同为顶层键），一组连续顶层键共用一个段标题即可
- **行内注释优先**：单行说明写成 `key: value # 说明`，`#` 前后各一个空格，不写 `value  # 说明` 或 `value#说明`；需要并列多条规则、分步流程或逐个字段说明时才改用上方注释，且与配置项紧邻
- **只注释有信息量的项**：单位、默认行为、关闭后的效果、与其他服务的对齐关系必须写清（`# 慢查询阈值（毫秒）`、`# 关闭后不注册本地 @Scheduled 任务`）；`host`、`port`、`username`、`password`、`uri` 这类自解释字段不逐行复述字段名
- **标点与空格**：中文与英文或数字之间留一个空格（`# 是否打印 SQL 语句`、`# 每次取连接前 ping 检查`），括号用全角，注释结尾不写中文句号（与通用规则 13 一致）
- **占位符**：FastAPI 与 GoZero 先对 YAML 文本做 `${ENV:default}` 替换再解析，注释中禁止出现 `${...}`，否则加载时会被替换成空值
- 该规范由 `./mix lint <service>` 里的 `scripts/quality/yaml-comments.py` 检查，覆盖四个服务对应的配置文件；新增段、调整注释后必须跑一次 lint，检查项含段标题缺失、段间缺空行、行内注释格式、半角括号、结尾句号、中英文未加空格与注释内占位符

21. **内部接口路径统一写成 `/<资源>/internal/<子路径>`**：`internal` 紧跟资源前缀成为内部命名空间，例如 `/articles/internal/batch`、`/users/internal/ai`、`/likes/internal/statistics/user/{userId}`、`/category/internal/reference/sub/{id}`、`/sql-tools/internal/query`、`/graph-search/internal/enhance`、`/upload/internal`。`internal` 不能只加在第三段（`/category/reference/internal/sub` 这种写法按本规则应为 `/category/internal/reference/sub`）

- 判定内部接口只看鉴权标记，不看路径：Spring `@RequireInternalToken`、NestJS `@RequireInternalToken()`、FastAPI `@requireInternalToken`、GoZero 挂在 `InternalServiceMiddleware` 路由组上的 handler
- `/task/*` 是面向外部管理员的手动运维触发通道（手动补跑、修数据、紧急刷缓存），保持不带 `internal`，但鉴权已从内部令牌改为网关登录态 + 服务侧管理员权限校验；网关 `forward-auth` 回调的 `/users/auth/validate` 只校验访问令牌、不校验内部令牌，同样不带 `internal`
- 网关 `block-internal` 按资源前缀整体拦截，不再逐条列具体路径：`/articles/internal/*`、`/users/internal/*`、`/comments/internal/*`、`/category/internal/*`、`/likes/internal/*`、`/collects/internal/*`、`/focus/internal/*`、`/warehouse/internal/*`、`/sql-tools/internal/*`、`/mongo-tools/internal/*`、`/api-logs/internal/*`、`/article-logs/internal/*`、`/log-deletions/internal/*`、`/email/internal/*`、`/sms/internal/*`、`/upload/internal`、`/oss/internal/*`、`/analyze/internal/*`，再加历史专用的 `/logs`、`/ai_history`（`/task/*` 已改为外部管理员接口并从 `block-internal` 移除）
- 新增或调整内部接口时四处同步：接口声明、调用方客户端封装（FastAPI `internal/clients/`、Spring `infra/client/`、NestJS `module/common/client/`、GoZero `internal/client/`）、网关黑名单、`docs/` 与 Apifox；改完跑 `./mix swag` 与 `./mix swag-check`
- `internal` 只写进接口路径，不要写进路由前缀：GoZero 的 `@server prefix` 只写资源名（`prefix: /sql-tools` + `get /internal/tables`），FastAPI 的 `APIRouter(prefix=...)` 与 NestJS 的 `@Controller(...)`、Spring 的类级 `@RequestMapping` 同样只写资源名，否则同资源后续新增对外接口时前缀被锁死

22. **HTTP 接口路径参数统一放在末尾**：动作、状态或子资源写成固定路径段在前，资源 ID 作为最后一段收尾，例如 `/users/status/{id}`、`/users/force-logout/{user_id}`、`/articles/publish/{id}`、`/search/history/:user_id`、`/article-logs/internal/search-history/:user_id`；不要写成 `/users/{id}/status`、`/ai-users/{user_id}/enabled` 这种 ID 在中间、动作在后面的形式，多个固定段可叠加（`/ai-users/config/binding/{config_id}`）。CRUD 主资源路径（如 `PUT /users/{id}`）天然符合本规则

- 四个服务的接口路径已全部收敛为该写法，新增及调整接口一律按此写法，不要再引入参数在中间的形式
- 修改已上线接口路径属于破坏性变更：必须列出新旧路径对照同步给前端并一起发版，再按通用规则 16 重生成 OpenAPI、同步 Apifox；网关按资源前缀通配时无需改动

23. **RabbitMQ 队列自动声明必须收发双方各自具备**：不能依赖接收方先启动；新增或调整队列时，发送方与接收方都要在本服务内幂等声明队列，并保持跨语言队列名与 `durable` 一致；当前不启用死信交换机、死信队列与 `x-dead-letter-*` 参数：

- GoZero：统一走 `gozero/app/common/mq/declarations.go` 的 `topologySpec` / `declareTopology`；`NewPublisher` 声明生产队列（`api-log-queue`、`article-log-queue`、`task-record-queue`），`NewConsumer` 声明文章通知与 ES 同步主队列并关闭库内重复声明；监听生命周期放 `internal/mq`
- Spring：统一在 `RabbitMQConfig` 用 `QueueBuilder.durable(...).build()` 声明全部持久主队列，由 RabbitAdmin 自动声明
- NestJS：统一在 `RabbitMQModule` 声明全部消费队列（`api-log-queue`、`article-log-queue`、`task-record-queue`）
- FastAPI：统一经 `RabbitMQClient.send_message_async` 发送，发送前 `declare_queue(queue_name, durable=True)`；监听 `vector/neo4j/warehouse-sync-queue` 时由 `internal/mq/SyncEventConsumerManager` 声明主队列并在重连后重新声明
- 文档字段或事件命名与跨服务契约不一致时，消费方兼容或发送方显式声明命名策略；新增队列必须补拓扑契约测试

24. **定时任务保留管理员手动触发接口**：所有定时任务必须在 `/task/*` 保留手动触发 HTTP 接口（GoZero `task.api`、Spring `TaskController`、FastAPI task router、NestJS task controller），路径不带 `internal`；**鉴权统一为管理员外部接口而非内部令牌**（Spring `@RequirePermission(roles = { "admin" })`、NestJS `@RequireAdmin()`、FastAPI `@requireAdmin`、GoZero `.api` `RequireAdminMiddleware` 挂 `UserContextMiddleware` 之后），不信任内部令牌头直接调用。网关 `block-internal` 不拦截 `/task/*`，并为 spring/gozero/nestjs/fastapi 各配一条 `task-admin-*` 外部路由（挂 `forward-auth` 注入用户头并挂共享锚点 `&task_admin_limit` 限流：`rate: 1, burst: 2`、按 `$http_authorization$arg_token$remote_addr` 组合 key、`policy: local`）防止重复点击或并发重复调用；限流策略保持 `local` 不接 Redis。手动触发采用后台异步执行并立即返回，记录 `TaskRunRecordMessage`（有任务记录体系的服务），错误只记日志或记录失败状态，不吞掉异常语义。示例：GoZero `/task/syncer`、`/task/realtime-audit-cleanup`，Spring `/task/clean`、`/task/notification-outbox`?`/task/sync-outbox`。同步兜底接口不接收增量事件参数（`ids`/`events`/`change_type`/`resources`），正常增量事件经对应同步 MQ 队列传递（统一 `SyncEventMessage`，snake_case 字段，含 `event_id`、`schema_version`、`target`、`resource`、`change_type`、`ids`、`action`、`trigger_user_id`、`trigger_username`、`occurred_at`）。

25. **存量数据库结构变更不随 `db/mysql/migrations` 分发**：已有库新增列、索引、回填和存量表结构修复不保留在 `db/` 迁移目录，按环境直接执行并验证；`db/mysql/<service>/*.sql` 与 GoZero `gozero/script/sql/*.sql` 仍作为建表 DDL 镜像同步维护。GoZero 新表通过启动期 `CREATE TABLE IF NOT EXISTS` 自动创建，`realtime_user_cursors` 固定使用自增 `id` 主键 + `uk_user_stream (user_id, stream_type)`；已有 `chat_messages` 补列后需回填 `receiver_seq` 并初始化游标。

26. **内部 gRPC 与 Proto 契约通用规范（四服务统一）**：服务间有内部客户端调用的内部令牌接口（94 个）已全量实现强类型 gRPC（`/task/*` 定时任务触发接口已改为仅面向管理员的 HTTP 外部接口，无内部 gRPC 客户端调用，**不纳入 gRPC 契约**）；内部接口枚举由 `gen-proto.py` 直接扫描 OpenAPI 中带 `/internal/` 路径的 operation 自动派生，**不再维护 `grpc-rpc-routes.json` 路由登记表**；新增或修改内部接口/proto 时必须遵守以下跨服务红线：

- **契约唯一源与命名**：根目录 `proto/` 是唯一 `.proto` 契约源。文件路径严格为 `proto/<被调服务名>/<业务域>/<业务域>.proto`（即 `<domain>.proto`），**不加 `_internal` 后缀、不加 `v1` 版本目录**；被调服务目录仅限 `spring`、`gozero`、`nestjs`、`fastapi`。`package` 为 `<被调服务名>.<业务域>`（如 `spring.user`），service 名沿用 `<业务>InternalService`（如 `UserInternalService`），RPC 全路径 `/<package>.<Service>/<Method>` 发布后不得改名或换包名
- **字段级强类型与 `json_name` 映射**：每个 RPC 使用独立 `<RpcName>Request` / `<RpcName>Response`，禁止退回 JSON 字符串信封或 `Struct` 万能载荷。proto 字段名统一 `lower_snake_case`，并通过 `[json_name = "<原HTTP键名>"]` 保留原 HTTP 键名（如 `rowCount` → 字段 `row_count [json_name = "rowCount"]`，`_id` → 字段 `mongo_id [json_name = "_id"]`）。`<Rpc>Request` 中路径/查询参数平铺为强类型标量（HTTP 非必填查询参数用 `optional` 保留 presence），HTTP 请求体放在唯一的强类型 `body` 消息字段里；`<Rpc>Response` 业务结果放在唯一的强类型 `data` 字段（HTTP `data` 恒为 `null` 时声明空消息 `message XxxResponse {}`）。嵌套 VO/DTO 生成具名 `message`；只有天然运行时动态的子字段允许使用 `google.protobuf` WKT（`map<string, Value>`、`repeated Value`、`map<string, string>`、`repeated ListValue` 二维行等）。`int64` 以原生整数传递，不走 proto3 JSON 字符串格式。**BSON/非 JSON 原始值归一化**：NestJS 等桥接层直接处理 Service 返回值，必须在 `toProtoMessage`/`wrapGrpcValue` 等编码入口把 `Date` 统一转为 ISO 字符串（`toISOString()`，禁止走 `String(Date)` 的 GMT 格式导致下游解析失败）、`ObjectId` 转 hex 字符串、`Buffer` 转 base64 字符串；动态 map/消息收到非预期标量时显式抛编码错误，禁止静默吞成 `{}`
- **代码生成与生成物边界**：`gen-proto.py` 直接扫描四服务 `docs/openapi.json` 中带 `/internal/` 路径（或以 `/internal` 结尾）的 operation 自动派生全部 18 个 `.proto`（含 `proto/fastapi/search/search.proto` 搜索域 5 个 RPC，统一为 `body`/`data` 标准契约），**不再需要 `grpc-rpc-routes.json` 路由登记表**；已发布 RPC 名、service 名与 service 块内 RPC 声明顺序从 proto 快照提取冻结，新增接口按各服务 operationId 约定推导 RPC 名（Spring 首字母大写、NestJS 去 `Controller_` 前缀、GoZero 去 `Handler` 后缀、FastAPI 在 `FASTAPI_RPC_NAME_OVERRIDES` 登记语义化名称）；业务域映射 `DOMAIN_BY_PREFIX`、只读 POST 白名单 `READONLY_POST_PATHS` 与个别响应覆盖 `RESPONSE_TYPE_OVERRIDES`/`REQUIRED_SERVICE_NAMES` 为生成器内唯一需要人工维护的常量；`bash scripts/codegen/gen-grpc.sh`（支持 `--service <provider>`）一键完成 proto 生成与各语言代码/描述符的**按使用状态自动裁剪**：由 `scripts/codegen/grpc_usage.py` 从源码静态扫描推导各服务需要的下游 proto 域（服务端自身 provider 域全量保留；GoZero 扫描 import、FastAPI 扫描 import、Spring/NestJS 扫描 `<provider>.<domain>.` 字面量，不维护手工依赖表），分别产出 Go `.pb.go`（按域分文件）、Python 驼峰 `<camel>Pb2.py/.pyi`（按域分文件）、Spring 按 provider 拆分的 `spring/src/main/resources/grpc/<provider>.protoset`、NestJS 聚合文件 `grpcDescriptors.ts` + 按 provider 拆分的 `grpcDescriptorModules/<provider>.ts`；Swagger gRPC 调试描述符 `gateway/swagger-ui/grpc-descriptors.json` 保持全量。动态拼接的跨服务调用不在扫描范围内，调用方应写静态服务/路径字面量。带 `DO NOT EDIT` 的文件一律不改手、不手删后忘记重生成；连续运行两次 `gen-grpc.sh` 产物必须 0 差异；四个服务的 `./mix lint <service>` 均执行 `scripts/quality/proto-layout.py`，检查所有 proto 的 `go_package`、Go 包目录及各服务生成产物布局，不合规范直接失败
- **Proto 治理门禁**：`buf.yaml` lint 为 `STANDARD` + `except: [PACKAGE_VERSION_SUFFIX]`，CI 只强制 `buf lint`，不再执行 `buf breaking`；内部 proto 契约以 OpenAPI 为单一源随接口演进，允许既有字段类型、`optional`、`json_name` 与删除随接口同步变化，但必须在同一次提交中重新生成全部 proto、各语言生成代码、描述符与 FastAPI 客户端/服务端适配并同步 Apifox。`gen-proto.py` 的字段编号策略：自动读取已提交同名 `.proto` 中的 `字段名=编号` 与字段顺序，同名已有字段严格保留原编号与原顺序输出，新字段按名称顺序复用当前未占用的最小正整数编号；被删字段释放编号可复用，不再写 `reserved`（严禁恢复按字段名字典序 `enumerate` 直接覆盖同名已有字段编号的做法）。CI `docs-consistency` job 会固定 `protoc 4.33.2` 与 Go 插件版本重跑 `buf lint` 与 `gen-grpc.sh` 并做零 diff 检查
- **运行期双协议并存与回退红线**：原 HTTP `/internal/*` 接口与内部令牌鉴权**长期保留**，作为 gRPC 的回退/兜底通道（`/task/*` 已对外化为管理员接口且不走内部 gRPC）；新增内部接口默认要求同步具备 gRPC（含服务端实现与有调用方的客户端接入）与 HTTP。出站 gRPC 回退按「请求是否可能已被服务端执行」区分：① **寻址失败（Nacos 无健康 `grpc_port` 实例或查询不到目标）** 属于请求未发出，只要客户端回退开关开启（含对端 gRPC bind 失败降级纯 HTTP、滚动升级窗口），**允许非幂等写与只读一起回退原 HTTP**；② **请求可能已发出的失败（`UNAVAILABLE`/`DEADLINE_EXCEEDED`/`RESOURCE_EXHAUSTED` 等）** 仅对**只读幂等接口**且回退开关开启时允许回退（`RESOURCE_EXHAUSTED` 为 32 MiB 消息超限兜底），非幂等写（发送邮件/短信、绑定、任务触发、上传、删除等）绝不回退或重发；4xx 业务错误码绝不回退。四服务 gRPC 服务端与客户端默认消息上限均为 32 MiB
- **统一 gRPC 环境变量与配置粒度**：四个服务共用**同一套无服务名前缀**的 gRPC 环境变量（与各服务 `.env.example` 的 `# gRPC 配置` 段一致），不要写成 `SPRING_GRPC_*` / `GOZERO_GRPC_*`：
  - 服务端（统一对应 yaml 的 `grpc.server` 段，四服务层级一致）：`GRPC_SERVER_ENABLED`（默认 `true`）、`GRPC_SERVER_PORT`（默认 Spring `18081` / GoZero `18082` / NestJS `18083` / FastAPI `18084`）、`GRPC_SERVER_ACCESS_LOG`（默认 `true`）
  - 出站客户端（统一对应 yaml 的 `grpc.client` 段，每个服务只有一套出站配置，不按下游拆分独立开关）：`GRPC_CLIENT_ENABLED`、`GRPC_CLIENT_FALLBACK_HTTP`、`GRPC_CLIENT_ACCESS_LOG`。注意 **gRPC 单次调用超时 `timeout` 与消息大小上限不走 `.env`**，直接在四个服务的 yaml 中写固定数值：`timeout` 四服务统一为 `30000`ms（毫秒），消息上限固定为 `33554432`（32 MiB，Spring yaml 键 `grpc.max-inbound-message-size`/`grpc.client.max-inbound-message-size`；GoZero 用 `maxMessageSize`、NestJS 用 `maxMessageSize`、FastAPI 用 `max_message_size`，均显式写在各服务 yaml 的服务端 `grpc.server` 段与客户端 `grpc.client` 子段，环境变量 `${GRPC_*}` 占位键保持不变）
- **服务发现与 Nacos 元数据**：内部 gRPC 寻址走 Nacos 服务名（或配置的寻址地址），服务实例 `port` 元数据保持 HTTP 端口，额外写 `grpc_port`；`grpc_port` 仅在本地 gRPC 端口同步 bind 成功后写入，gRPC 启动失败降级纯 HTTP 不影响 HTTP 启动。服务端默认监听 `0.0.0.0`（不能写死 `127.0.0.1`）
- **鉴权、日志与链路追踪**：gRPC 服务端从 Metadata 读取内部令牌（主键 `internal-token`、兼容 `x-internal-token`，值兼容 `Bearer ` 前缀与裸令牌），鉴权失败返回 `UNAUTHENTICATED`；内部令牌 gRPC 调用不投递 `api-log-queue`。gRPC 成功访问日志统一带 `[gRPC]` 标识受 `access_log`/`accessLog` 开关控制，异常/鉴权失败/回退日志常开。**日志输出必须携带请求 `ctx`** 以保留 `trace_id`（详见各服务技能的具体 OTel 接入约束）。内部 gRPC 流量不经过 APISIX 网关，新增或调整内部 gRPC 接口**不要改 `gateway/` 的 `block-internal` 名单**（避免污染 HTTP OpenAPI 的 403 描述导致 `swag-check` 失败）
- **Prometheus 指标与告警联动（四服务统一）**：gRPC 客户端每次真实尝试都会写入现有 `mix_client_requests_total`/`mix_client_request_duration_seconds`（`target_service` 为下游服务名、`method` 固定为 `"gRPC"`、`outcome` 为 `success`/`failure`），确保原有 `MixDownstreamFailures` 下游失败告警对 gRPC 不失明；同时统一导出 5 个专属指标：`mix_grpc_client_requests_total{target_service,rpc_method,grpc_code}`、`mix_grpc_client_request_duration_seconds{target_service,rpc_method}`、`mix_grpc_fallback_total{target_service,rpc_method}`、`mix_grpc_server_requests_total{rpc_method,grpc_code}`、`mix_grpc_server_request_duration_seconds{rpc_method}`（`rpc_method` 为完整 RPC 路径 `/pkg.Service/Method`，`grpc_code` 为小写状态码如 `ok`/`unavailable`）。Prometheus 已配 `MixGrpcDownstreamFailures`、`MixGrpcFallbackHigh`、`MixGrpcServerInternalErrors` 三条告警；改指标或告警规则必须同步更新 `observability/prometheus/rules.test.yml` 并用 `promtool test rules` 验证

27. **并发安全红线（四服务统一，新增代码与重构必须逐条对照）**：以下规则是 2026-12 并发加固后固化的底线，各服务专项写法见对应技能「并发安全」小节

- **单例不存请求态**：`@lru_cache` 服务、NestJS `@Injectable()` 单例、Spring `@Component`、GoZero Hub/Client 等长生命周期实例禁止保存 `user_id` / `db` / `session` 等请求级字段；身份与会话按参数传递，或用 contextvars / CLS / Reactor Context 传递；请求态写进单例会在并发请求间串扰
- **分布式锁三件套与锁顺序**：等待必须有上限（超时返回明确繁忙错误或跳过，禁止 `while(true)` 无限重试，包括默认参数省略的场景）；持有期间必须有心跳续期（锁丢失必须可感知/兜底，不能仅静默继续）；释放必须用 Lua 比较持有者 value 后删除，且在任务完成、异常、取消时都释放。锁顺序统一「若有进程内串行锁，必须先本地后 Redis」，手动、定时任务共用同一锁 key；禁止各处散写反向嵌套造成 AB-BA 死锁
- **缓存一致性**：带本地/inFlight 缓存的服务，evict 必须递增失效代际号（generation），慢回源发现代际变化不得回填 L1/L2，inFlight 复用也必须校验代际一致（防新请求复用 evict 前的旧 Promise），且清理 inFlight 不得误删新任务；失效顺序必须先删 L2 Redis 成功后再清本机 L1 并广播，L2 删除失败不得清 L1/广播（防其他实例回源读到残留 L2 旧值）
- **后台任务**：必须登记在途引用并在停机时 drain（超时取消后有界收尾），禁止裸 `create_task` / `go func()` 无追踪（FastAPI 用 `spawn_tracked_background_task` 投递独立受跟踪 Task；GoZero 手动 `/task/*` 用 `ManualTaskExecutor` 满槽拒新返回繁忙；Spring `TaskServiceImpl` 与 NestJS `TaskService` 登记在途句柄/Promise）；停机顺序为先停消息消费者/调度器停止接收新任务，再 drain 后台任务，最后释放连接池与出站客户端
- **连接与通道单例**：Neo4j / RabbitMQ / Nacos 实例缓存 / gRPC client 等按需建连入口必须加锁防并发重复建连；gRPC channel 淘汰必须等待在途请求结束（延迟关闭）；MQ 不同队列使用独立发送通道，禁止所有队列共用单 channel 串行发布
- **日志写入**：文件日志必须异步有界队列 + 单写线程/串行队列，禁止在请求路径同步写文件（`appendFileSync` / 同步 `FileWriter`）阻塞事件循环；进程关闭前必须排空队列
- **一次性凭证原子消费**：OAuth state、登录 ticket、验证码等一次性令牌必须原子消费（Redis `GETDEL` 或 Lua 脚本），禁止 `GET` 后 `DEL` 两步操作，否则并发回调可重复消费
- **临时文件隔离**：并发请求可能处理同一资源时，临时文件路径必须附带 UUID/请求唯一标识，禁止共享固定路径（写删会互相覆盖）
- **共享容器**：多线程/多协程写入同一集合时使用并发安全容器（`ConcurrentHashMap`、`sync.Map`、不可变副本），禁止 `HashMap` 跨线程 put
- **独立 IO 并行化**：见通用规则 7；并行调用中出现部分失败可容忍时用各服务的部分失败语义（NestJS `Promise.allSettled`、GoZero `mr.Finish` 任务内吞错、Spring `Mono.zip` 需显式降级、FastAPI `asyncio.gather(return_exceptions=True)`），必选依赖失败仍要抛出
