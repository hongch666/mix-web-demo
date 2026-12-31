---
name: mix-fastapi
description: mix-web-demo 的 FastAPI + SQLAlchemy async 服务专项编码规范，覆盖依赖注入三层、全异步、Agent 工具权限与上下文预算。修改 fastapi/ 下代码时加载
---

# mix-fastapi FastAPI 服务规范

## FastAPI 服务（fastapi/）

聊天路由只保留请求绑定与 `StreamingResponse`：模型选择、用户身份兜底、LangSmith 生命周期、聊天历史保存、流式累计状态和 SSE 帧格式转换归 `ChatApplicationService`，路由直接调用该服务的 `stream_frames`。流式格式测试与聊天用例测试统一放在 `tests/internal/services/chat/chatApplicationService_test.py`。模型失败以异常或明确状态传递，不能通过回复文本是否含“错误”“失败”等词判断。手动任务路由只登记后台任务，同步模式选择归 `tasks/logic/`；缓存清理清单与并发执行由注入的分析 Service 负责，导出并上传等连续业务步骤也由 Service 封装

### 目录组织

```
app/core/         基础设施：auth、base(Logger)、client(远程调用)、config、constants、db、errors、decorators、middleware（contextvars 上下文中间件）
app/internal/api        路由（按业务分 router）
app/internal/services   业务服务（类组织 + 工厂函数）
app/internal/crud       数据访问 Mapper（含 ClickHouse 查询）
app/internal/models     SQLAlchemy 模型
app/internal/schemas    Pydantic 模型
app/internal/clients    按服务封装的远程客户端（SpringClient、NestjsClient、GozeroClient）
app/internal/cache      两级缓存（L1 内存 + L2 Redis + 版本号失效）
app/internal/tasks      APScheduler 调度任务（scheduler.py + logic/）
app/internal/agents     LangChain Agent 与工具
```

### 硬性约定

- **依赖清单同步与锁版本边界**：本地 dev/测试走 `pyproject.toml` + `uv.lock`（`uv sync` 默认含 `dev` 组），Docker builder 与发布包回退安装只装 `requirements.txt`（由 `uv.lock` 导出的生产依赖精确锁版本清单，`pytest`/`pytest-cov`/`ruff`/`pyright`/`grpcio-tools` 等开发依赖统一放 `[dependency-groups].dev`，不进运行镜像）。新增或变更依赖必须先改 `pyproject.toml` 再执行 `python script/exportRequirements.py`（内部只做 `uv lock` 与 `uv export --frozen --no-dev --no-hashes` 生成 `requirements.txt`，不改动本地 `.venv`），**禁止手工修改 `requirements.txt`**——曾因只改 `pyproject.toml` 漏同步 `requirements.txt` 导致镜像缺包 unhealthy。因本机 `.venv` 含 dev 包，复核生产清单需在干净 Linux 容器内装 `requirements.txt` 后跑 `python -c 'import main'`
- 依赖注入分三层，各有固定登记处：
  - 定义层 `internal/{clients,crud,cache}/` 各文件底部：类 + 构造 + `@lru_cache` 工厂三位一体
  - 注册层 `app/dependencies/` 包（`database.py`、`mappers.py`、`caches.py`、`clients.py`、`services.py`、`tools.py`、`llm.py`）：集中定义 `Annotated` 别名（`DbSession`、`XxxServiceDep`、`XxxToolDep`），由包 `__init__.py` 统一导出
  - 装配层 `dependencies/services.py` / `tools.py` / `llm.py`：`provide_xxx(...)` 函数，**参数即依赖别名**，函数体调用底层工厂；服务与工具的构造依赖必须由这里显式传入，构造函数内不得自建依赖
  - **文件内顺序固定为「装配函数 → 依赖别名」**：`app/dependencies/` 下每个文件先集中写 `provide_*` / `resolve_*` 函数，再把全部依赖别名（`XxxDep = Annotated[...]`，含 `DbSession`、`ClickHouseSession` 这类会话别名）集中在文件末尾构成连续区块，中间不再夹装配函数。由此装配函数的参数不能引用本文件定义的别名（`def` 时注解即求值，别名排在后面会变成前向引用），需要注入另一个服务的实例时写内联 `Annotated[XxxService, Depends(provide_xxx_service)]`。该约定由 `./mix lint fastapi` 里的 `scripts/quality/dependency-aliases.py` 检查，`./mix format fastapi` 会把散落的别名搬到文件末尾；引用本文件别名的装配函数不做自动改写，脚本报出位置后人工改成内联
- 注册范围只含**路由函数签名里直接出现**的依赖（DB 会话 + 服务 + agent 工具）；Client / Mapper / Cache 工厂不注册，只被 `provide_*` 与 `get_*_service` 消费
- `@lru_cache` 工厂是承重墙：`provide_*` 每次请求都会执行，底层工厂漏 `@lru_cache` 会让 `get_xxx_service` 的缓存按新键无界累积
- 非请求链路（APScheduler 任务）用 `resolve_xxx_service()` 复用同一组单例工厂，禁止 `cls(...)` 直接 new（会造出第二个实例、内部状态不共享）
- **AI 调用记录器走装配层注入**：`internal/services/llm/aiCallRecorder.py` 提供 `@lru_cache` 工厂 `get_ai_call_recorder(session_factory)`，`dependencies/llm.py` 的 `provide_ai_call_recorder(session_factory: DbSessionFactoryDep)` 装配单例，并以 `Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)]` 参数传给六个 `provide_*_service`，再由构造参数传入各模型服务；服务内部禁止自行实例化记录器，未注入时跳过记录
- **新增 MySQL 模型必须登记自动建表引用**：除了在 `internal/models/__init__.py` 导出，还要在 `app/lifespan.py` 的 `SQLALCHEMY_MODELS` 中保留模型引用（例如 `AiCallRecord` 对应 `ai_call`），否则 `create_all` 启动时不会注册该表；SQL 镜像脚本同步放 `db/mysql/fastapi/<table>.sql`
- **任务执行记录**：定时任务与手动 `/task/*` 任务统一用 `internal/tasks/taskRecord.py` 的 `run_recorded_task` 包装，手动任务通过 `TaskService` 的 `BackgroundTasks` 投递并从 contextvars 读取操作人，调度器任务复用 `resolve_*` 单例；记录经 `RabbitQueues.TASK_RUN_RECORD` 投递，失败只记录告警
- **RabbitMQ 队列自动声明**：所有 MQ 发送必须走 `app/core/db/rabbitmq.py` 的 `RabbitMQClient.send_message_async`，该方法在发布前执行 `await self.channel.declare_queue(queue_name, durable=True)`，确保发送方自动创建持久队列；队列名统一在 `app/core/constants/rabbitQueues.py` 维护并与其它服务对齐（当前 `API_LOG = api-log-queue`、`TASK_RUN_RECORD = task-record-queue`）；新增队列不得绕过该入口直接用底层 channel publish
- **同步事件 MQ 消费**：`app/internal/mq/syncEventConsumer.py` 的 `SyncEventConsumerManager` 在 `lifespan` 中随 RabbitMQ 连接启动，监听 `vector/neo4j/warehouse-sync-queue`；监听方启动/重连必须先经 `declare_sync_topology` 声明三个持久主队列（与 Spring 发送方双重创建），再按目标分发事件；当前不启用死信交换机、死信队列与绑定；消息契约 `SyncEventMessage`（`schema_version`、`event_id`、`target`、`resource`、`change_type`、`ids`、`action`、`trigger_user_id`、`trigger_username`、`occurred_at`）校验失败直接丢弃，锁等待超时 `DistributedLockTimeoutError`（业务 handler 尚未执行）始终 `requeue=True` 重投不丢弃，其余业务异常首次重投、重投仍失败丢弃；`/task/vector`、`/task/sync-neo4j`、`/task/sync-warehouse` 不再接收增量事件参数，仅触发对应兜底同步（Neo4j 可保留全量开关 `force_full`）
- 全异步：接口必须 `async def`；优先用 asyncio 生态；同步阻塞库（clickhouse_driver、连接池同步接口）用 `asyncio.to_thread(...)` 包裹后 `await`
- 并行：独立 IO 用 `asyncio.gather`；循环内并行把每次迭代封装为内部 async 函数后 gather
- `__init__.py` 导出：包内有 `__init__.py` 导出的功能，导入一律走包路径（`from app.internal.crud import UserAnalysisMapper`），禁止深入到文件路径；新增模块必须同步更新 `__init__.py` 导出。该约定由 `./mix lint` 里的 `scripts/quality/package-imports.py` 检查（目标目录没有 `__init__.py`、与目标同包、或导入方位于目标包导入链上时不受约束），历史违规可执行 `python scripts/quality/package-imports.py --fix fastapi` 批量整理
- `internal/services` 每个业务子目录及 `llm/extend` 都在自身 `__init__.py` 导出公开类和工厂；顶层 `services/__init__.py` 只从子包聚合导出，避免跨层直接指向具体服务文件。新增业务服务时同步维护子包与顶层两级导出
- 类型标注全覆盖；**`import` / `from ... import` 一律写在文件顶部，禁止出现在函数体、类体或条件分支里**（`if TYPE_CHECKING:` 块不受约束，它不参与运行时导入）；确认无法上移的只有两类，必须在导入语句行尾或上一行写 `# lazy-import: 原因`：循环依赖（`app.core.db` 的建表/装图函数导入 `app.internal.models`，models 反向依赖 `core.db`）与明确的延迟加载（`app/__init__.py` 的 `create_app` 门面，避免导入工具模块时初始化数据库驱动与遥测 SDK）。该约定由 `./mix lint fastapi` 里的 `scripts/quality/local-imports.py` 检查，`./mix format fastapi` 会把可整理的导入搬到顶部对应分组（标准库 / 第三方 / `app` 与相对导入各自成组、组内按模块名字典序）；多名字导入、多行括号导入、带行尾注释（如 `# noqa`）与分支内的导入只报位置，需人工处理；生成后检查并删除未使用的 import
- **入参校验用 Pydantic 模型**（放 `internal/schemas/`，文件名 `xxxDTO.py`）：字段用 `Field(...)` 声明，单字段规则用 `@field_validator` + `PydanticCustomError`（中文消息，参考 `createHistoryDTO.py`），请求体禁止用裸 `dict` / `Any` 接收；新增接口必须带校验（通用规则 13）
- **`Field(description=...)` 直接写中文字面量**，实际参与调用的还有 Agent 工具参数模型与结构化输出模型（如 `internal/agents/tools/*.py` 的 `args_schema`、`routing/intentRouter.py` 的 `StructuredIntent`）：不抽 `Messages.*` / `IntentConstants.*` 常量；含变量时用 f-string 或字符串拼接把字面量与变量组合
- **Agent 工具入参 schema 集中放 `internal/agents/tools/toolSchemas.py`**，不进 `internal/schemas/`（那层只放 HTTP 契约 DTO）：多个工具共用的参数模型（`EmptyInput`、`TableSchemaInput`、`SqlQueryInput` 等）写成模块级类直接复用，描述文案依赖运行时清单的（图谱预定义查询名、数仓数据集）写成 `type[BaseModel]` 工厂函数；不要再在 `get_langchain_tools()` 内部定义局部 Pydantic 类，四个 SQL 工具与 MongoDB、数仓、Neo4j 均已收口到该模块
- **统一响应模型使用泛型**：`core/base/response.py` 的 `ApiResponse[T]` 负责声明 `code`、`msg` 和 `data`，路由必须通过 `response_model=ApiResponse[具体类型]` 暴露返回结构。已知结构使用领域 DTO、列表或字典泛型；只有运行时结构确实不固定时才使用 `ApiResponse[object]`，禁止退回不带类型参数的 `ApiResponse`
- **FastAPI 响应结构必须可展开**：已知返回字段必须定义 Pydantic 响应 DTO，并在路由使用 `response_model=ApiResponse[具体 DTO]`；禁止用 `ApiResponse[object]` 隐藏可确定的 `data` 结构。DTO 的每个字段、嵌套对象和列表项都要用 `Field(description=...)` 写明含义。
- **DTO 字段内部驼峰、对外蛇形，统一用 `app.core.base` 的 `Alias` 声明**（同时写 `validation_alias` 与 `serialization_alias`，配合 `model_config = {"populate_by_name": True}` 让驼峰与蛇形两种写法都能入参；`to_snake` 一并导出供外部复用）；`internal/schemas/` 只放业务 DTO（`xxxDTO.py`），通用的 Pydantic 工具与响应外壳（`ApiResponse`、`ListResponse`、`Alias`、`streamFrame`）统一放 `core/base/`。
- SQL：ClickHouse 查询用 `%(name)s` 参数化；SQL 模板集中在 `core/constants/scripts.py` 与 `warehouse.py`，业务代码不内联 SQL 字符串
- 缓存：使用 `internal/cache` 的两级缓存体系（L1 内存 5 分钟 + L2 Redis 1 天 + ClickHouse 版本号失效），新统计接口优先接入而非自造缓存
- 定时任务：APScheduler 注册在 `internal/tasks/scheduler.py`，任务逻辑放 `tasks/logic/`；多实例互斥用 Redis `try_lock`/`unlock`（key 进 `RedisKeys` 常量）
- 非请求任务也必须显式传递依赖：向量同步使用 `VectorSyncDependencies` 传入 Spring、VectorMapper 和 Redis；Neo4j 同步 Service 构造函数接收 Neo4j/Spring Client，由工厂负责装配；禁止在任务逻辑内部临时获取或创建基础设施
- 权限装饰器保留 `@requireAdmin` / `@requireSelf` 语法，同时支持传入 `admin_checker` 检查器；检查器通过 `build_admin_checker(client)` 从外部 Client 创建，禁止让装饰器绕过依赖装配直接固定 Client
- 远程调用：统一 `core/client/call_remote_service`（httpx 共享连接池 + SimpleCircuitBreaker 熔断 + tenacity 重试 + 上下文头自动注入），按服务在 `internal/clients/` 封装 Client 类。两个共享 `AsyncClient`（内网 `trust_env=False`、外部抓取走系统代理）在 `lifespan.py` 创建、`yield` 之后 `aclose()` 释放，**新增客户端必须走同一处创建与释放**，不要另建模块级客户端
- ClickHouse ORM 会话的唯一入口是 `core/db/clickhouse.py` 的 `clickhouse_session()`（`get_clickhouse_db` 复用它）。**粒度保持"每查询一个会话"**：`crud/user.py` 有 `asyncio.gather` 并发跑两条 CH 查询，而 `AsyncSession` 不支持并发复用；非请求链路用引擎级 `execute_clickhouse_query` / `execute_clickhouse_sql`
- Agent 工具经 `internal/agents/toolFactories.py` 的 `AgentToolFactories` 注入 `BaseAiService`（**传工厂而非实例**，以保留线程池并行加载与单组失败隔离）
- Agent 工具权限：`internal/agents/toolScope.py` 的 contextvars 作用域（**fail-closed**）——`intentRouter` 在路由前统一写入 `ToolScope(user_id, is_admin)`，SQL 与 MongoDB 工具执行前校验行级范围（查询必须含 `user_id` 且绑定值等于当前用户，admin 放行）。禁止把请求态写进 `@lru_cache` 单例的实例字段
- 日志：`from app.core.base import Logger`，`Logger.info/warning/error/debug`
- 接口日志：`@log("操作描述")` / `@logWithConfig("操作描述", exclude_fields=[...])` 的描述直接写字面量；**测试接口（`/test` 前缀）与带 `@requireInternalToken` 的内部接口加 `skip_mq=True`**，装饰器仍打印请求日志与耗时（流式与非流式两个上报点都已短路），只是不向 `api-log-queue` 投递；日志装饰器覆盖与 `skip_mq` 语义由 `./mix lint fastapi` 强制检查
- 上下文：`core/middleware/contextMiddleware.py` 的 contextvars（`get_current_user_id` 等），深层函数免参读取用户信息
- **OpenAPI 文档定制放 `core/swagger/` 包**（实现 `openapi.py`，由 `__init__.py` 导出 `setup_openapi`，调用方只 `from app.core.swagger import setup_openapi`），在 `create_app()` 里紧随 `instrument_fastapi(app)` 调用；由它覆写 `app.openapi`，使用 `SwaggerConfig.OPENAPI_VERSION` 生成并缓存到 `app.openapi_schema`。禁止在 `app.py` 内联 `custom_openapi`（与 NestJS `app/swagger.ts`、GoZero `boot/swagger.go`、Spring `config/SwaggerConfig` 对齐）
- **HTTP 中间件一律放 `core/middleware/`（`XxxMiddleware` 继承 `BaseHTTPMiddleware`），在 `core/middleware/__init__.py` 的 `middlewares` 列表统一注册，禁止在 `app.py` 用 `@app.middleware("http")` 内联**：`add_middleware` 会把后注册的放到最外层，列表因此按「内层 → 外层」声明（当前为 `[MetricsMiddleware, ContextMiddleware]`，跑出来 `Context → Metrics`）；现有两个中间件分别是 `contextMiddleware.py`（上下文/contextvars）与 `metricsMiddleware.py`（Prometheus `mix_http_*` 指标，路由取自 `request.scope["route"]`，必须在 `call_next` 之后读取）
- **类与函数必须带单行中文 docstring**（风格参考 `internal/models/warehouse/base.py`）：类说明职责，方法/函数说明做什么，`__init__` 说明注入了哪些依赖；常量类 `@staticmethod` 用一句话概括消息/常量用途，SQL 模板常量概括查询目的；单行书写、结尾不加中文句号（对齐通用规则 13）；私有方法（`_` 前缀）与嵌套类同样要求，已存在的 docstring 不改写。新增类和函数遗漏 docstring 视同未完成；交付前可用 AST 复核（遍历 `ClassDef` / `FunctionDef` / `AsyncFunctionDef`，`ast.get_docstring` 为 None 的清单必须为空）。**docstring 必须是函数体的第一条语句，实现/步骤注释写在 docstring 之后的空行下面**——禁止把 `# 1. xxx` 之类的注释放在 docstring 上方（注释不参与 `body[0]` 判断，但会让 docstring 位置错乱、IDE 提示与阅读顺序都变形）；复核脚本可扩展为「`body[0]` 是 docstring 且其前面没有纯注释行」

## FastAPI gRPC 开发规范

- **生成物与手写包隔离**：`app/internal/rpc/`（FastAPI 自身业务 gRPC 域根包）及 `app/internal/rpc/{spring,nestjs,gozero}/`（下游 proto 子包）下所有 `*Pb2.py`、`*Pb2.pyi`、`*Pb2Grpc.py` 都是 `gen-grpc.sh` 生成的代码（`DO NOT EDIT`、驼峰模块名如 `searchPb2.py`、`from . import xxxPb2` 相对导入），禁止手改；自身域（FastAPI 作为被调服务）的生成文件直接位于 `app/internal/rpc/` 根下，下游域的生成文件按 provider 位于 `app/internal/rpc/{spring,nestjs,gozero}/`，不得出现孤立的 `*Pb2*` 文件，`scripts/quality/proto-layout.py` 会在四个服务的 `./mix lint <service>` 中统一校验所有 proto 的 `go_package` 与这类生成物目录布局，不合规范直接失败；ruff / pyright / coverage / `package-imports.py` 已按 `*Pb2*` 或 `DO NOT EDIT` 豁免。手写的 `app/internal/rpc/__init__.py` 必须保留 PEP 562 `__getattr__` 懒导出 Servicer/工厂，避免 `app.internal.clients` 导入下游 pb 子包时触发根包 `__init__` 循环导入
- **服务端实现（`app/internal/rpc/servicer.py` 与 `server.py`）**：
  - FastAPI 自身 3 个业务 Servicer 类（`SearchInternalServicer`、`AiInternalServicer`、`AnalyzeInternalServicer`；定时任务触发无内部 gRPC 客户端调用，定时任务触发已改为对外管理员 HTTP 接口（`@requireAdmin` + 网关 `forward-auth`/限流），不实现 `TaskInternalService` gRPC）继承对应 `*Pb2Grpc` 基类实现 RPC，并在 `server.py` 的 `create_grpc_server` 中注册；内部令牌拦截器（读 metadata `internal-token` / `x-internal-token`、兼容 `Bearer ` 前缀）与 OTel、访问日志拦截器统一挂在 `server.py` 拦截器链中，不要在单个方法里手工鉴权
  - 方法实现保持薄适配层：从强类型 `request` 平铺字段与 `request.body` 读取参数组装原 Pydantic DTO，调用对应业务 Service（工厂 `resolve_*` / 注入的单例，复用 HTTP 路由的业务逻辑；业务方法在请求上下文内直接调用）；响应直接构造强类型 `pb2.XxxResponse(data=...)`（复杂嵌套结构用 `grpcCodec` 的 `value_to_pb` / `fill_pb` 转换，按字段 `json_name` 映射键名），不套 HTTP `{code,msg,data}` 包装；捕获异常统一交给 `_abort_with_error(context, exc)` 映射 gRPC 状态码，禁止裸 `raise Exception` 变成 `UNKNOWN` 掩盖业务状态码
  - **生命周期**：gRPC server 的启动与停止收口在 `app/lifespan.py`（启动顺序为数据库初始化完成后启动 gRPC server、再 `start_nacos` 注册 `grpc_port`；`yield` 后依次 `grpc_server.stop` → 关闭客户端连接池 → 释放数据库连接池），不要在模块顶层 `run()` 起一个不可回收的 Server
- **客户端调用（`app/core/client/` 与 `app/internal/clients/`）**：
  - 出站统一走 `app/core/client/grpcClient.py` 的 `GrpcInternalClient`（底层 `GrpcChannelPool` 缓存 `grpc.aio` channel、单次 `timeout` deadline 与 `idempotent` 回退判定）配合 `app/core/client/grpcCodec.py`（`build_request` 构造强类型 Request Message、`pb_to_value` / `response_to_data` 把响应转回业务 dict，`int64` 保持 Python `int` 不丢精度）；调用前传 `idempotent=False` 标记非幂等写：非幂等写仅在寻址无 `grpc_port` 目标失败（请求未发出）且 `fallback_http` 开启时回退，已发出的超时/`UNAVAILABLE`/`RESOURCE_EXHAUSTED` 绝不回退；幂等读支持 `UNAVAILABLE`/`DEADLINE_EXCEEDED`/`RESOURCE_EXHAUSTED` 回退。批量同步接口须显式传与 HTTP 对齐的 `timeout_seconds`（默认取 `remote_call.timeout`），普通轻量 RPC 才用默认短超时；`pb_to_value` 对未设置 presence 的 `optional` 字段不输出键以保留 `.get(k, default)` 语义；客户端与服务端默认消息上限均为 32 MiB
  - `app/internal/clients/{springClient,nestjsClient,gozeroClient}.py` 的业务方法只负责「gRPC 优先 + 原 HTTP `call_remote_service` 兜底」的分支封装，Logic/Service 层照旧注入原 Client 单例，不直接持有 channel 或裸写 `grpc.aio.insecure_channel`
- **OTel 与 `grpc.aio` 的关键约束（已踩坑根因）**：Python OTel 的 `GrpcInstrumentorServer` / `GrpcInstrumentorClient` **只拦截同步 `grpc`，对 `grpc.aio` 完全无效**！必须使用 `opentelemetry-instrumentation-grpc`（锁定 `~=0.65b0`，核心包保持 `1.44.0`）中的 **`GrpcAioInstrumentorServer` / `GrpcAioInstrumentorClient`**（封装在 `app/core/telemetry/instrumentation.py`；`GrpcAioInstrumentorServer` 会把服务端拦截器插到最外层以覆盖后续拦截器的 `context.abort`）。改遥测代码或升级 OTel 版本后必须跑 `instrumentation_test.py` 验证真实 `trace_id` 非空且非全 0
- **配置**：`application.yaml` 的 `grpc` 段（`enabled`/`port`/`access_log` 与嵌套 `client.*`），环境变量统一为 `GRPC_SERVER_ENABLED` / `GRPC_SERVER_PORT`（默认 `18084`）/ `GRPC_SERVER_ACCESS_LOG` 与 `GRPC_CLIENT_ENABLED` / `GRPC_CLIENT_FALLBACK_HTTP` / `GRPC_CLIENT_ACCESS_LOG`；超时 `client.timeout`（`grpc.client.timeout`）在 yaml 固定写 `30000`ms 不走 `.env`，消息上限在 `grpc.server.max_message_size` 与 `grpc.client.max_message_size` 固定写 `33554432`；改环境变量键时同步更新 `fastapi/.env.example` 与 `fastapi/tests/conftest.py` 的测试默认值

## FastAPI 并发安全

- **单例不存请求态**：`IntentRouter` 等 `@lru_cache` 服务禁止在实例字段保存 `user_id` / `db` 等请求态，`route_with_permission_check_async` 把 `user_id`/`db` 按参数传入 `_check_intent_permission_async`；请求态走 contextvars（`ToolScope`）
- **后台任务跟踪与停机排空**：后台投递用 `spawn_tracked_background_task(coro)` 创建独立 Task 并入 `inflight_background_tasks` 强引用集合（`add_done_callback` 自动摘除，嵌套/顺序执行互不误删），`taskRecord` 与调度任务均已接入；`track_inflight_background_task` 保留引用计数兼容旧包装。禁止裸 `asyncio.create_task` 无追踪
- **停机顺序（`lifespan` 固定顺序）**：先 `scheduler` shutdown 与指标采集器取消 → `sync_event_consumer.stop()`（先取消消费 tag 停止接收新消息，有界等在途回调完成后再关 channel，部分打开失败必须回滚 `_consumers` 并允许重试 `start()`）与缓存广播订阅 → `drain_inflight_background_tasks()`（超时取消剩余任务后用有界 `asyncio.wait` 收尾，禁止无超时 `gather` 永久挂死）→ `grpc_server.stop` → 关闭 `GrpcInternalClient`（必须在 drain 之后，避免排空中的任务用已关闭客户端）→ 释放数据库/HTTP 连接池
- **统一任务锁封装与顺序（防 AB-BA 死锁红线）**：手动与定时任务一律使用 `serialLock.py` 的 `task_lock_context(redis_client, lock_key, expire_seconds, retry_interval, scheduled=..., max_wait_seconds=...)`，内部顺序固定为「本地进程内锁（`task_serial_locks`）→ Redis 分布式锁 → 心跳续期」，退出逆序释放；**禁止在任何调用处自行嵌套 `(distributed_lock_heartbeat, task_serial_locks.locked)` 反转顺序**。`scheduled=True` 本地非阻塞 + Redis 单次 `try_lock` 任一失败 yield False 跳过；`scheduled=False`（`manual_task_lock` 亦委托它）本地 `locked_for` 与 Redis 均有限等待，超时抛 `DistributedLockTimeoutError`
- **分布式锁有限等待与持有者校验**：`acquire_distributed_lock`/`distributed_lock_waiting` 默认有限等待（`Defaults.LOCK_DEFAULT_WAIT_SECONDS`），MQ 精确同步路径显式用 `Defaults.LOCK_SYNC_EVENT_WAIT_SECONDS` 有限等待，禁止隐式无限 `while True`；超时/取消抢锁必须经 `shield` 补偿 `unlock` 不留孤儿锁；心跳续期 `renew_lock` 返回 False 或连续失败达 `LOCK_HEARTBEAT_MAX_FAILURES` 标记锁丢失，正常完成退出时抛 `DistributedLockLostError`；所有解锁经 Lua 校验持有者且 unlock 异常只记日志
- **同步阻塞库隔离**：`jieba`、`clickhouse_driver`、同步连接池接口用 `asyncio.to_thread(...)`；第三方方法签名不明确时包一层带类型注解的同步函数再 `to_thread`
- **连接单例加锁防重复建连**：`Neo4jClient.connect` 用 `self._connect_lock`，`install_schema` 用独立 `_schema_lock`（`close` 重置 `_schema_installed`），`RabbitMQClient.connect` / `_on_reconnect` 用 `_connect_lock`、`_get_sender_channel` 与 `_sender_channels` 清理统一在 `_channel_lock` 下（锁序 `_connect_lock → _channel_lock`）；发送通道按队列独立缓存；`run_write_query` 写失败直接抛异常不返回 None 假成功
- **MQ 消费按目标独立通道**：`SyncEventConsumerManager` 每个 `sync queue` 一个 channel + `prefetch_count=1`，启动/重连/停止用 `_start_lock` 串行化并以显式 `_started` 标志判状态；禁止三个队列共用单 channel + `prefetch_count=1`
- **临时文件隔离**：并发可能处理同一资源时路径加 `uuid4().hex`（如 `Defaults.TEMP_PDF_PATH_TEMPLATE.format(hash(pdf_url), uuid.uuid4().hex)`），禁止共享固定路径
- **唯一键并发写入**：`AiUserSummaryMapper.upsert_async` 在 `async with db.begin_nested():` savepoint 内插入，捕获 `IntegrityError` 仅回滚嵌套事务后重查并更新，禁止直接 `db.rollback()` 回滚调用方外层事务
- **独立 I/O 并行化**：数据库初始化、分析缓存刷新等用 `asyncio.gather`；Redis 批量读写用 `MGet`/`Pipeline`（MGet 优先），**向量内容 hash 缓存必须在向量库写库全部成功后再写入**，写库失败保持旧 hash 以便重投不跳过
- **数据库初始化与调度器顺序**：`lifespan` 先创建共享 `AsyncClient` 再 `start_scheduler`
- 并发测试用 `asyncio.Event` / `Future` 屏障与可控 Promise，禁止 `sleep` 等待结果（`asyncio.wait_for` 仅作失败超时保护）；参考 `serialLock_test.py`、`backgroundTaskTracker_test.py`、`vectorSyncTask_test.py`
