---
name: mix-spring
description: mix-web-demo 的 Spring Boot 3 WebFlux + R2DBC 服务专项编码规范，覆盖目录组织、响应式分层与硬性约定。修改 spring/ 下代码时加载
---

# mix-spring Spring 服务规范

## Spring 服务（spring/，WebFlux 响应式栈）

### 目录组织（入口、应用、基础设施与横切）

```
web/controller   HTTP 接口层（返回 Mono/Flux）
web/filter|exception  请求过滤与异常映射
web/security/annotation|aspect  权限注解与切面
web/logging/annotation|aspect  接口日志注解与切面
web/sync/annotation|aspect  变更同步注解与切面
application/service      业务接口
application/service/impl 业务实现
application/task  定时调度
infra/repository R2DBC Repository
entity/po|vo|dto|event|projection  实体、视图对象、领域事件与投影（跨服务变更事件放 entity/event）
entity/assembler 实体到 VO 的装配器（依赖 infra/repository，供 service/impl 复用，跨包调用需 public）
infra/client     远程调用客户端（ServiceWebClient）
bootstrap       启动环境与初始化（Starter、DotenvInitializer、InitMessageInitializer、DatabaseInitializer）
config|config/properties  Bean 配置与配置属性
observability   指标记录（MetricsRecorder）
common/constants|utils  常量与工具（RedisUtil、JwtUtil、UserContext）
```

测试文件按被测类的包路径放在 `spring/src/test/java/com/hcsy/spring/` 下，例如 `web/logging/aspect/ApiLogAspectTest.java`、`web/security/aspect/RequirePermissionAspectTest.java` 与 `application/service/impl/ArticleServiceImplTest.java`

### 硬性约定

- **Java 类型统一导入**：生产和测试源码使用文件顶部的 `import` 引入类型，代码中使用短类名。同包类型与 `java.lang` 类型直接使用短类名。注解、泛型、类字面量和静态成员引用同样适用。`./mix lint spring` 检查全限定类型名并报告文件与行号
- **Maven 与 Gradle 双构建清单必须同步**：`pom.xml` 是 CI 与 Docker 实际使用的构建文件，`build.gradle` 是 `./mix dev --java-build gradle` 的备用构建文件，两者都要声明相同的运行期/测试依赖、BOM 版本、Spotless 规则与 JaCoCo 排除项（当前 JaCoCo 版本 0.8.12）。新增依赖（含 `testImplementation` 与 `@Test` 用到的 SDK）时两处都要加，否则 CI/Docker 全绿而 Gradle 启动或测试直接 `ClassNotFoundException` / 编译失败（2026-12 新增 GraphQL 联邦子图时只改了 `pom.xml`，漏了 `build.gradle` 的 `spring-boot-starter-graphql`、`federation-graphql-java-support`、`graphql-java-extended-scalars`，与 FastAPI `pyproject.toml`/`requirements.txt` 漂移属同一类问题）

- **控制器返回类型禁止匿名 Map**：一律用 `entity/vo/` 下的 VO 并给字段加 `@Schema`，`./mix lint spring` 会检查（`scripts/quality/controller-vo.py`）。把原先的 `Map<String, Object>` 换成 VO 时，类上必须加 `@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)` 保持 `user_id`、`create_time` 这类下划线字段名，否则 FastAPI/GoZero 按原字段名解析会取不到值；只有运行时结构不固定（动态列、动态键）时才允许 Map，并在方法或其注解上方写 `// vo-exempt: 原因`，整类场景写 `// vo-exempt-class: 原因`
- **依赖方向**：`web` 调用 `application/service`，应用服务使用 `infra` 的客户端与 Repository；`application/task` 调用业务服务，`web/sync` 的切面调用同步服务。`common` 不依赖 `web` 或 `application`；`entity/assembler` 现有实现依赖 `infra/repository`，新增跨层组件前先确认依赖方向
- 文章创建/更新的作者解析、评论创建/更新的关联规则与评论列表补全由应用服务执行；Controller 只映射原接口的成功或缺失响应。定时任务的异步订阅由任务组件启动，Controller 只触发任务。保留 `@ArticleSync` / `@DataSync` 所需的创建主键与成功结果形态
- **Service 接口与实现分离**：`application/service/` 放接口，`application/service/impl/` 放同名 `*Impl` 实现并标注 `@Service`。Controller、切面、任务及其他 Service 通过构造器注入接口。通知 Outbox 与同步 Outbox 同样遵循此规则，行为测试放在对应实现类的包下
- **Repository 与数据库表一一对应**：`infra/repository/` 中每个业务表只使用一个继承 Spring Data R2DBC `ReactiveCrudRepository<实体, 主键>` 的接口。同一张表的查询、写入和更新放在同一接口。跨表业务由 Service 调用对应表的多个 Repository 编排，归属明确的关联查询与投影放在主表接口。禁止创建融合多表的 Repository、拆分同表操作或使用 Repository 实现类、Fragment、`R2dbcEntityTemplate` 与 `DatabaseClient` 仓储封装
- **数据库访问集中在 Repository**：Service 通过构造器注入表 Repository，负责编排业务、筛选条件与事务。优先使用 R2DBC CRUD、派生查询与投影。框架无法表达的查询和更新通过对应接口的 `@Query` 与 `:param` 绑定参数，单个查询使用的 SQL 直接写在 `@Query` 中，写操作加 `@Modifying`。需要一组写入原子提交时，由 Service 在事务内组合接口操作
- **SQLTools 例外**：`SqlToolsServiceImpl` 原有的白名单只读 SQL 转发和元数据查询可继续直接使用 `DatabaseClient`，保留原校验与参数绑定。此例外仅适用于 SQLTools 的既有用途
- **事务与校验**：业务事务仍由 Service 通过 `TransactionalOperator.transactional()` 编排。动态查询字段使用受控映射，数仓水位线等属性在启动期校验。启动建表与预置数据脚本由 `bootstrap/DatabaseInitializer` 执行
- Controller 返回 `Mono<Result<T>>` / `Flux<Result<T>>`，Service 返回 `Mono<T>` / `Flux<T>`；禁止返回裸类型、禁止调用 `.block()`
- 请求上下文走 Reactor Context：`UserContextWebFilter` 用 `.contextWrite()` 写入，业务用 `Mono.deferContextual(ctx -> ...)` 读取 `UserContext.getUserId(ctx)`；禁止 `ThreadLocal`、`RequestContextHolder`、`OncePerRequestFilter`、`HandlerInterceptor`
- 并行独立 IO 用 `Mono.zip()` / `Mono.when()`，禁止 `CompletableFuture.allOf()`
- 阻塞操作（加密、验证码图片等）用 `Mono.fromCallable(() -> ...).subscribeOn(Schedulers.boundedElastic())` 隔离
- 全局异常：`@RestControllerAdvice` + `@ExceptionHandler` 返回 `Mono<ResponseEntity<Result<?>>>`，通过 ResponseEntity 设置 HTTP 状态码；`ResponseBodyAdvice` 在 WebFlux 不可用
- **WebFlux 的请求体校验失败抛的是 `WebExchangeBindException`（继承 `ServerWebInputException`），不是 MVC 的 `MethodArgumentNotValidException` / `org.springframework.validation.BindException`**。`@ExceptionHandler` 未声明它就会被 `@ExceptionHandler(Exception.class)` 兜底吞成 500，必须显式声明；畸形 JSON 与参数类型不匹配抛 `ServerWebInputException`，一并声明。字段消息取 `getBindingResult().getFieldError().getDefaultMessage()`
- **请求 DTO 用 jakarta 注解声明约束（放 `entity/dto/`），控制器参数用 `@Valid` 触发**；新增接口必须带校验（通用规则 13），只有 `@RequestParam` / `@PathVariable` 这类无 DTO 的入参属于例外，那种情况控制器**没有**类级 `@Validated`，需要在 service 层手工校验
- 微服务调用用 `ServiceWebClient`（WebClient + `@LoadBalanced` 服务名寻址 + Resilience4j 熔断/重试），新增远程接口在该类中加方法，通过 `deferContextual` 注入上下文头；禁止 OpenFeign。**WebClient 在构造时构建一次并缓存为 final 字段复用**（WebClient 不可变且线程安全），不要在请求路径上反复 `build()`
- Redis 用 `ReactiveStringRedisTemplate`，封装在 `common/utils/RedisUtil`；缓存读写走 Mono 链式 `switchIfEmpty(Mono.defer(...))` 模式，禁止 `@Cacheable`
- AOP 切面中 `pjp.proceed()` 返回 `Mono<?>` 时必须在 Mono 链内操作（`.flatMap()` / `.doOnSuccess()`），上下文用 `.deferContextual()` 获取
- 横切能力由 AOP 实现：`ApiLogAspect`（接口日志）、`RequirePermissionAspect`（`@RequirePermission` 声明式权限）、`RequireInternalTokenAspect`（`@RequireInternalToken` 内部令牌）、`ArticleSyncAspect`（文章变更同步 MQ / ES / 向量）、`DataSyncAspect`（图谱与数仓同步）。切面类与注解同名（注解去 `@` 加 `Aspect` 后缀），新增切面沿用该命名。新增写接口时确认是否需要权限注解与同步触发，同步入队失败只记日志，已入队记录由后台任务确认投递和退避重试
- 验证码状态只存 Redis，验证码实际发送成功/失败记录由 NestJS 写入 `verification_code`，Spring 不建验证码审计表；定时与手动任务通过 `RabbitQueues.TASK_RUN_RECORD` 投递 `TaskRunRecordMessage`，投递失败只记录告警、不影响任务主流程
- 接口日志：`@ApiLog("操作描述")` 的描述与 `excludeFields` 字段名直接写字面量；**测试接口（`/test` 前缀）与带 `@RequireInternalToken` 的内部接口加 `skipMq = true`**（`@ApiLog(value = "操作描述", skipMq = true)`），切面仍打印起始日志与耗时，只是不投递 `api-log-queue`；`@ApiLog` 覆盖与 `skipMq` 语义由 `./mix lint spring` 强制检查
- **响应式切面的固定写法**：`pjp.proceed()` 返回的是**未订阅的冷流**（业务代码此时尚未执行），且 Reactor Context 只在订阅时可见。所以切面必须把校验 / 日志 / 同步挂到 Mono 链上（`Mono.deferContextual(ctx -> ...)`）：校验类用 `validate(ctx).then(businessMono)` 保证「校验先于业务」，副作用类用 `monoResult.doOnSuccess(...)` 发后即忘；副作用里若需要用户身份，必须用 `UserContext.writeContext(Context.empty(), ...)` 重建 Context 再 `contextWrite`，否则异步链上读不到。**禁止用同步代码在 `proceed()` 之前读上下文**，那时 ctx 不可见，只会拿到 null
- **方法可见性顺序**：类（含嵌套类）的实例方法按可见性分组排列，public / protected 方法在前，private 方法在后，private 方法不得穿插在 public / protected 方法之间。static 方法不参与排序（常量类与工具类的 static 方法常与 static 字段成对书写）；字段、构造器、静态初始化块与嵌套类型声明不受约束；只识别带 public / protected / private 修饰符的方法，无修饰符的包私有方法不参与。该约定由 `./mix lint spring` 里的 `scripts/quality/java-method-order.py` 检查，`./mix format spring` 会把 private 方法自动移到 public / protected 之后
- 注入风格：`@Service` + `@RequiredArgsConstructor` + `private final` 字段（构造器注入），禁止字段 `@Autowired`
- 外部基础设施统一由 Spring Bean 提供：`PasswordEncryptor` 注入 `BCryptPasswordEncoder`，禁止在工具或 Service 内部直接 `new` 加密器、客户端或连接资源；新增同类依赖放入 `config` 的 `@Configuration` Bean
- Swagger 用 springdoc：`@Operation(summary, description)`、`@Tag`，注解参数直接写字面量，不抽常量
- 日志：`common/utils/SimpleLogger` 实例注入使用
- **配置项一律声明为 `config/properties/` 下的 `@ConfigurationProperties` record，读取配置只能通过注入这些类，禁止 `@Value` 字段**（main 侧当前已无 `@Value`：`logging.include-timestamp` / `logging.file.path` 由 `LoggingProperties` / `LoggingFileProperties` 承接，`server.mode` / `server.port` 由 `ServerProperties` 承接，`SimpleLogger`、`InitMessageInitializer`、`SwaggerConfig` 均走构造器注入）；配置元数据由 `spring-boot-configuration-processor` 自动生成：类 Javadoc 用 `@param` 写描述（续行不能以 `@` 开头，否则描述会被截断），原始类型组件的默认值必须用 `@DefaultValue` 显式声明（不写会落成 `0` / `false`，与 YAML 的 `${ENV:default}` 漂移），`@ConfigurationPropertiesScan` 负责注册；`META-INF/additional-spring-configuration-metadata.json` 当前不存在，只有确实无法建模的键才新建，补了绑定类后必须同步删掉手写条目；`server` 这类 Boot 自带前缀也能建绑定类，与 Boot 自身的 `ServerProperties` 同前缀共存时双方各绑各的字段、未知键忽略，但自定义配置优先用独立前缀；离线文档切片测试 `OpenApiDocGenerator` 不加载 `@ConfigurationPropertiesScan`，给被 `@Import` 的配置类新增配置依赖时要在 `MockConfiguration` 里补对应 Bean；新增或修改配置键后跑 `./mix compile spring` 并核对 `target/classes/META-INF/spring-configuration-metadata.json` 的 `description` 与 `defaultValue`
- **类（含接口、抽象类、枚举、记录、注解类型）与方法（含构造器）必须带 Javadoc 注释**（风格参考 `infra/client/ServiceRequestOptions.java` 的三行 `/** 微服务请求的可选参数 */`）：类/接口/注解类型说明职责，方法说明做什么及关键语义（响应式语义与下游用途可提及）；单句简体中文、结尾不加中文句号；带注解的声明注释写在首个注解上方；`src/test` 不要求，已存在的注释不改写。新增声明遗漏注释视同未完成
- **RabbitMQ 队列自动声明统一在 `config/RabbitMQConfig`**：所有队列使用 `QueueBuilder.durable(...).build()` 声明，由 Spring Boot `RabbitAdmin` 在连接建立时幂等创建；`RabbitMQConfig` 声明文章通知主队列与同步队列（`es/vector/neo4j/warehouse-sync-queue`），当前不启用死信交换机、死信队列与 `x-dead-letter-*` 参数；常量放 `common/constants/RabbitQueues.java`，跨服务队列名与 `durable` 必须与 GoZero `common/constants/queues.go`、NestJS `Defaults`、FastAPI `RabbitQueues` 保持一致。新增队列必须补 `RabbitMQConfigTest` 校验，且队列声明需与监听方双重创建（收发双方各自声明同一持久主队列）
- **Spring MQ 消息字段与全局 Jackson 命名冲突**：`application.yaml` 全局 Jackson 为 `SNAKE_CASE`，但 GoZero 文章通知消费者按驼峰字段解析；事件类（如 `ArticlePublishedNotificationEvent`）必须显式加 `@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)` 或逐字段 `@JsonProperty`，并补序列化契约测试；同步增量事件 `SyncEventMessage` 使用 snake_case 契约（`@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)`），`ChangeEvent` 必须携带 `event_id`，文章与数据切面经 `AsyncSyncService` 入队，由 `SyncOutboxTask` 投递对应队列
- **同步任务 `/task/*` 接口不承载增量事件**：Spring `AsyncSyncServiceImpl` 只负责把变更事件发布到 MQ，不再调用 GoZero/FastAPI 的 `/task/*` HTTP 接口；GoZero `/task/syncer`、FastAPI `/task/vector`、`/task/sync-neo4j`、`/task/sync-warehouse` 仅保留全量或默认兜底扫描，正常增量参数通过 MQ 传递
- **R2DBC 投影映射不能只依赖 `AS camelCase`**：实测 `FocusRepository` 查询 `SELECT id, user_id AS userId FROM focus ...` 映射到 `FocusFollowerCursorVO{id,userId}` 时 `userId` 为 `null`，导致内部粉丝接口返回 `ids:[null]`，GoZero 通知消费者过滤后不写通知；多列投影优先直接返回实体（如 `Flux<Focus>` 用 `SELECT *` 映射）或使用构造器/接口投影，并补真实 MySQL/R2DBC 集成验证，不能只靠 mock 仓储单测
- **定时任务保留 `/task/*` 管理员手动触发接口**：Spring `TaskController` 为所有定时任务提供 `@PostMapping` 手动触发接口，挂 `@RequirePermission(roles = { "admin" })` 与 `@ApiLog(value = "操作描述")`（不再使用 `@RequireInternalToken` 或 `skipMq = true`），后台异步执行并立即返回；网关 `forward-auth` 校验登录态并注入用户头，配 `task-admin-spring` 严格限流防重复调用；现有 `/task/clean` 与 `/task/notification-outbox`?`/task/sync-outbox` 均使用 `TaskService` 触发；`ArticleNotificationOutboxTask` 通过 Redis 分布式锁避免多实例重复扫描，失败重试达到最大次数后状态标记 `failed`
- **存量库结构修复**：`focus` 关注粉丝游标查询使用 `idx_focus_id_id (focus_id, id)`；`article_notification_outbox` 建表 DDL 同步维护在 `common/constants/Scripts.java` 与 `db/mysql/spring/article_notification_outbox.sql`，已有库变更按环境手工执行并校验索引/表存在

## Spring gRPC 开发规范

- **无 Java 生成源码、禁止改 `.protoset` 手值**：Spring 侧契约来自 `spring/src/main/resources/grpc/<provider>.protoset`（由 `bash scripts/codegen/gen-grpc.sh` 生成，勿手改：按 `scripts/codegen/grpc_usage.py` 扫描 Spring Java 源码中的 `<provider>.<domain>.` 字面量自动推导下游需要的域 + 自身 `spring.*` 全部域，每个 provider 一个 `protoc --include_imports` 描述符集；**不得在 Spring 源码目录复制 `.proto` 文件**，唯一契约源是仓库根 `proto/`）。运行期通过 `rpc/GrpcDescriptorRegistry.java` 扫描 `classpath*:grpc/*.protoset` 合并并多轮拓扑解析 `Descriptors.FileDescriptor`，经 `rpc/GrpcMessageConverter.java` 在强类型 `DynamicMessage` 与 `JsonNode` 间递归转换（严格按 `field.getJsonName()`、`has_presence`、map entry、WKT 全名描述符处理，保留 `int64` 原生整数精度）；不要引入 `protobuf-java-util` 另写一套转换或绕开 `GrpcMessageConverter` 直传字符串 JSON 信封
- **服务端实现（新增/调整 RPC）**：
  - 按域在 `src/main/java/com/hcsy/spring/rpc/server/` 的 5 个 `*RpcEndpointProvider`（`UserRpcEndpointProvider`、`ArticleRpcEndpointProvider`、`CategoryRpcEndpointProvider`、`CommunityRpcEndpointProvider`、`SyncTaskRpcEndpointProvider`）中维护：实现 `GrpcEndpointProvider.endpoints()` 返回 `"/<package>.<Service>/<Method>" -> Function<GrpcRequestContext, Mono<JsonNode>>` 映射（value 输出业务 `data` 的 `JsonNode`，不包 HTTP `Result` 外壳）
  - `SpringGrpcServerFactory` 启动时会强校验 Spring 的 69 个 RPC handler 集合与 `grpc/*.protoset` 中 `spring.*` 方法集合**精确相等**（多一个或少一个都会拒绝启动），所以新增/删除 Spring proto RPC 后必须在对应 Provider 同步登记；`scripts/quality/proto-layout.py` 会在四个服务的 `./mix lint <service>` 中统一校验所有 proto 的 `go_package` 与生成产物目录布局，不合规范直接失败
  - 适配器内**调用原 Controller 的 Spring AOP 代理 Bean**，保留 `@RequireInternalToken`、`@RequirePermission`、`@DataSync`/`@ArticleSync` 切面及 `User`→`UserVO` 等 VO 映射，不在 gRPC 层重写业务逻辑；绕过 MVC 参数解析器时统一用 `GrpcRequestContext` 的辅助方法取参与校验：请求体用 `ctx.validatedBody(XxxDTO.class)`（内部走 `jakarta.validation.Validator` 显式校验约束），平铺路径/查询参数用 `ctx.requireLong(...)` 等参数读取方法，不手工 `objectMapper.convertValue` 后不校验
  - 响应式上下文：身份与内部令牌通过 `GrpcRequestContext` / `GrpcCallContexts` 读取并写入 Reactor Context（`contextWrite`），禁止 `ThreadLocal` 或阻塞 `.block()`；业务异常用 `GrpcStatusMapper` / `GrpcResults` 映射为 gRPC 状态码
  - 拦截器链已统一装配 `GrpcOtelServerInterceptor`、`GrpcAuthServerInterceptor`（metadata `internal-token` / `x-internal-token`，剥 `Bearer `）与访问日志/异常日志组件，新增 Provider 不要自建 Server 或重复挂鉴权
- **客户端调用（新增内部调用方）**：在 `infra/client/FastAPIClient.java` 或 `NestjsClient.java` 中通过 `rpc/client/GrpcJsonClient.java` 的 `call(serviceName, fullMethodPath, params, body, 响应类型, httpFallbackSupplier)` 发起 gRPC 优先调用，`params` 传平铺路径/查询参数对象、`body` 传 DTO 请求体（无对应项传 `null`）；`httpFallbackSupplier` 提供原 HTTP 请求 Mono。是否回退 HTTP 由 `GrpcJsonClient` 控制：寻址失败（`targets` 为空或 Nacos 查询异常，请求未发出）在回退开关开启时允许非幂等与只读回退；`UNAVAILABLE`/`DEADLINE_EXCEEDED`/`RESOURCE_EXHAUSTED` 仅幂等读回退；业务代码不要自行捕获后无条件重发 HTTP（尤其非幂等写）。Channel 复用 `GrpcChannelFactory`（带 10 分钟空闲 channel 淘汰），OTel 头注入走 `GrpcOtelClientInterceptor`（父 `Context` 经 Reactor Context 显式传递，禁止跨线程依赖 ThreadLocal 丢链路），不要 `ManagedChannelBuilder` 裸建连接
- **配置与关闭**：配置绑定类为 `config/properties/GrpcProperties.java`（前缀 `grpc`，拆分为嵌套 `GrpcServer server` 对应 `grpc.server` 与 `GrpcClient client` 对应 `grpc.client`），对应环境变量统一为 `GRPC_SERVER_ENABLED` / `GRPC_SERVER_PORT` / `GRPC_SERVER_ACCESS_LOG`与 `GRPC_CLIENT_ENABLED` / `GRPC_CLIENT_FALLBACK_HTTP` / `GRPC_CLIENT_ACCESS_LOG`；**超时 `grpc.client.timeout`（固定 `30000`ms）与入站消息上限 `grpc.server.max-inbound-message-size` / `grpc.client.max-inbound-message-size`（固定 `33554432` = 32 MiB）直接在 `application.yaml` 写固定数值，不进 `.env`**，gRPC 默认端口 `18081`。新增/修改其他环境变量配置字段时同步更新 `GrpcProperties` record（保留 `@DefaultValue` 与 Javadoc）、`application.yaml` 占位与 `spring/.env.example`；服务端与 Channel 生命周期已挂接 Spring 容器关闭（`GrpcServerLifecycle` 限时优雅停止），新增长生命周期资源挂到同一关闭链

## Spring 并发安全

- **`@Scheduled` 任务体必须包在 `Mono.defer(...)` 里**：定时方法每次被调度调用重新构建顶层链，避免冷流复用已完成 Mono，参考 `TokenCleanupTask`；手动触发同理
- **分布式锁三件套与释放兜底**：`RedisDistributedLock` 提供 `renewLock`（Lua `REDIS_RENEW_LOCK` 持有者校验续期）、`withHeartbeat`（`Flux.interval` 周期为 `max(1, expireSeconds*0.33)`，任务结束自动停 ticker，续期失败只告警）与 `usingLock(lockKey, expireSeconds, maxWaitMs, taskSupplier)`（有限等待 + `Mono.usingWhen` 完成/异常/取消四态释放，释放经 `releaseQuietly` 只记日志不覆盖原异常）。手动任务与定时任务共用同一 Redis 锁 key：定时任务用本地 `Semaphore(1)` 非阻塞许可 + Redis `tryLock` 抢不到跳过；手动任务本地许可占用立即返回 429 `LOCK_BUSY` 不排队，Redis 等待上限 `Defaults.LOCK_ACQUIRE_MAX_WAIT_MS`
- **手动 `/task/*` 后台在途登记与停机 drain**：`TaskServiceImpl` 用并发集合登记 `Disposable` + 完成 `CountDownLatch`，后台在 `boundedElastic` 订阅并在抢锁成功回调后即刻返回 HTTP；**锁繁忙 429 必须向上透传给 `TaskController`（不得 `onErrorResume` 吞掉恒返成功）**，锁后后台异常只记日志；`@PreDestroy shutdown()` 设置停机标记拒绝新任务（返回 429）、`dispose()` 触发 `usingWhen` 取消释放锁并在 `Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS` 内有界等待
- **缓存一致性（`CacheUtil`）**：`evict`/`evictAll` 先递增按缓存名的代际号（`generations`）再删 L2 Redis，**L2 删除成功后才清本机 L1 并广播失效**；L2 删除抛异常时向上抛错、不清 L1、不广播（禁止吞错后仍广播让其他实例回填残留 L2 旧值）；慢 loader 回源前后与写 L1/L2 前校验代际，代际已变不缓存但把结果返回当前调用方；收到失效广播 `evictLocalByChannel` 也先增代际再清 L1
- **日志文件写入异步与停机排空**：`SimpleLogger` 用 `ArrayBlockingQueue`（容量 `LOG_QUEUE_CAPACITY=16384`）+ 单守护写线程；`enqueue` 的 `stopped` 检查与入队、`shutdown` 的 `stopped=true` 与毒丸入队在同一 `enqueueLock` 下原子完成（毒丸用带超时 `offer`，锁外 `CountDownLatch` 等待 + 有超时 `join`），杜绝毒丸后仍入队滞留；写循环按条 `catch (Throwable)` 记录并继续消费、latch 在 `finally` 释放
- **Reactor 链上的阻塞调用全部隔离到 `Schedulers.boundedElastic()`**：`ObjectMapper` 序列化/反序列化、`CacheUtil` 读写、`RabbitMQUtil` 出站、`NotificationOutboxServiceImpl`、`UserServiceImpl` 的 ticket JSON 处理等，禁止在事件循环线程上同步执行
- **多线程共享容器**：并发回调写入共享集合用 `ConcurrentHashMap`/`ConcurrentHashMap.newKeySet()`，禁止 `HashMap` 跨线程 put
- **独立校验并行且公开短路可靠**：`RequirePermissionAspect` 在 `allowPublished` 场景把公开可读与角色校验都经 `Mono.materialize` 转值后用 `Flux.merge` 并行，`takeUntil` 在公开可读为 true 时立即完成并取消角色订阅（公开为 true 时角色报错/挂起不得拖累放行），公开 false 时再按角色结果走 `authorizeWithRole`（角色异常 fail-closed）；批量归属校验用 `listByIds` + `collectMap` 一次查库
- **Nacos 目标缓存单飞**：`GrpcJsonClient.resolveTargets` 按服务 `targetLoadLocks` `synchronized` 双检锁，TTL 到期并发请求只打一次 Nacos
- **连接/通道关闭**：长生命周期资源挂 `GrpcServerLifecycle` 等同一关闭链，`GrpcChannelFactory` 停机优雅关闭
- 并发测试用 `CountDownLatch` / `StepVerifier` / `VirtualTimeScheduler` / 屏障，禁止 `Thread.sleep` 与 `.block()`；参考 `RedisDistributedLockTest`、`TokenCleanupTaskTest`、`CacheUtilTest`
