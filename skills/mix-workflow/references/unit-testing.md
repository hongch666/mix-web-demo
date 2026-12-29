# mix-web-demo 单元测试规范

## 适用范围

创建、修改、删除或评审测试，以及修复需要回归测试的缺陷时使用本规范

目标是稳定验证权限、核心业务规则、状态迁移、远程调用契约和异常分支，不以测试数量或覆盖率数字代替有效断言

## 测试工具与运行命令

各服务的测试工具、配置位置与运行入口固定如下，不要引入第二套测试框架：

| 服务       | 测试工具                                                                                          | 配置位置                                                      | 默认命令                                             |
| ---------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------- | ---------------------------------------------------- |
| `spring/`  | JUnit 5（Jupiter）+ Mockito + AssertJ；响应式链用 `reactor-test` 的 `StepVerifier`，Controller 用 `WebTestClient` | `spring/pom.xml`（`spring-boot-starter-test`、`reactor-test`） | `cd spring && mvn test`                              |
| `nestjs/`  | Jest + ts-jest                                                                                    | `nestjs/package.json` 的 `jest` 段                            | `cd nestjs && bun run test -- --runInBand`           |
| `fastapi/` | pytest，异步用例用 anyio 插件的 `@pytest.mark.anyio`                                               | `fastapi/pyproject.toml` 的 `[tool.pytest.ini_options]`       | `cd fastapi && uv run pytest -q`（Windows + WSL 场景改用自带解释器） |
| `gozero/`  | Go 标准库 `testing` + `net/http/httptest`，断言可用 `github.com/stretchr/testify/assert`（已引入，仅用 `assert`，未引入 `mock` / `suite` / `sqlmock`） | 测试与被测包同目录，命名 `xxx_test.go`                         | `cd gozero/app && go test ./... -count=1`            |
| `gateway/` | 无单元测试（配置驱动）                                                                            | -                                                             | `./mix test gateway` 直接跳过                        |

统一入口是 `./mix test <service>`（省略服务名时跑 spring、gozero、nestjs、fastapi，底层 `scripts/quality/test.sh` 的实际命令与上表一致）。对应工具未安装时该服务返回码 2 并跳过，「跳过」不能当成「通过」；每个服务的 test 入口与 format、lint、compile 一样是交付前必跑项

**Windows + WSL 场景下不要用 WSL 的 bash 跑 fastapi 的测试**（只在 Windows 主机装了 WSL、且用 WSL bash 执行时出现；Linux/macOS 与 Windows 侧 Git Bash 均不受影响）：`scripts/quality/test.sh` 优先走 `uv run pytest`，WSL 里的 Linux uv 会清空并重建 Windows 创建的 `fastapi/.venv`，属禁止操作；此时改用 `cd fastapi && .venv/Scripts/python.exe -m pytest -q`，或在不带服务名执行 `./mix test` 时明确只列其它服务

### NestJS 双运行器约束（Jest 与 bun test）

NestJS 的测试文件必须同时能被 Jest 和 `bun test` 执行：

- 仓库基线是 **Jest**：`package.json` 的 `test` 脚本是 `jest`（`ts-jest` 转换），`./mix test nestjs` 走 `bun run test -- --runInBand`（无 bun 时回退 `npm test`），执行的都是 Jest
- 直接跑 `bun test` 时用的是 Bun 内置 `bun:test` 与一层 `jest` 兼容层，**不是** Jest：同名 API 的行为与可选项并不完全一致
- spec 里只使用两个运行器都提供的 API：`jest.mock`、`jest.fn`、`jest.spyOn`、`jest.mockReturnValue` 等 mock 方法链、`jest.clearAllMocks`、`jest.restoreAllMocks` 与 `expect.*` 断言
- **禁止只有 Jest 提供的 API**：`jest.requireActual`、`jest.requireMock`、`jest.unmock`、`jest.deepUnmock`。需要 mock 系统边界（如 `node:http`、`fs`）时，在工厂里显式返回被测代码真正用到的成员，不要用 `requireActual` 展开真实模块
- 禁止 `import { test, expect } from "bun:test"`，也禁止为兼容而新增双导出或 `bun:test` 兼容层，仓库不维护两套测试入口
- 报错 `TypeError: jest.requireActual is not a function` 说明用 `bun test` 跑到了含 Jest 专有 API 的 spec，修改 spec 去掉该 API，而不是换运行器

## 测试分层

### 单元测试

单元测试验证一个类、函数或较小业务单元，必须满足：

- 不连接真实数据库、Redis、MQ、Nacos、Elasticsearch、ClickHouse、Neo4j、pgvector、OSS 或外部 HTTP 服务
- 不读取真实 `.env`、`application.yaml`、开发者本地文件或云凭据
- 不监听真实端口，不依赖本机网络状态、操作系统错误文案或测试执行顺序
- 时间、随机数、UUID、HTTP 客户端和持久化依赖可替换
- 默认可并行、可重复执行，单条测试通常在 200ms 内完成
- 允许使用内存对象、Fake、Stub、Mock、`httptest` 和框架轻量测试工具

### 真实第三方组件一律不进单元测试

外部基础设施与第三方 SDK 都是系统边界，只能通过 Fake、Mock 或注入窄接口替换，禁止让被测代码自己解析地址、拨号、等待超时。典型症状是「用例不失败但很慢」：连接超时被 `except` 吞掉只打日志，每条用例凭空多出 5~20 秒

- 被测函数内部调用 `get_xxx_cache()` / `get_xxx_client()` 这类 `@lru_cache` 单例时，必须在模块级打桩（如 `monkeypatch.setattr(task, "invalidate_vector_query_cache", AsyncMock())`）：这些单例自带客户端，替换调用方的客户端不会生效
- FastAPI 侧 `tests/conftest.py` 的 `block_real_redis` 已把 `RedisClient._ensure_client` 固定成返回 `None`，缓存失效、分布式锁与 Pub/Sub 一律走降级分支；新增测试不要绕过它去连真实实例，需要断言 Redis 交互时注入 Fake 客户端
- 数据库、MQ、Nacos、Neo4j、ClickHouse、pgvector、OSS、HTTP 与模型 SDK 同理：默认测试集不得出现真实拨号或真实网络请求，真实语义放集成测试
- 第三方组件自身的重试、退避、熔断算法不重复测试，只验证项目配置与可观察行为；等待用虚拟时钟或可注入的 Sleeper

### 组件测试

组件测试允许启动框架上下文，但所有外部基础设施必须替换为测试实现。适用场景：

- Spring `WebTestClient` 验证 Controller、校验和异常映射
- NestJS `TestingModule` 验证 Guard、Pipe、Filter 和 Controller
- FastAPI `TestClient` / `httpx.AsyncClient` 验证路由与依赖注入
- Go `httptest` 验证 Handler 与 Middleware 链
- WebSocket/SSE 从连接接入、消息处理到本地 Hub 状态的链路

### 集成测试

以下行为依赖真实协议或数据库语义，不要伪装成单元测试：

- R2DBC、sqlx、SQLAlchemy、TypeORM、Mongoose 的真实查询、事务、锁和回滚
- Redis 锁、缓存与 Pub/Sub 跨实例行为
- RabbitMQ 确认、重投和重复消费
- Elasticsearch、ClickHouse、Neo4j、pgvector 查询
- Nacos 服务发现、代理和连接池行为
- OSS 上传、下载和删除
- 浏览器 WebSocket 到数据库已读状态的完整链路

集成测试必须与默认单元测试命令分离，明确环境变量，并优先使用 Testcontainers 或独立测试环境

## 通用编写规则

- 使用 Arrange、Act、Assert 结构；一个测试只描述一个业务行为
- 测试名同时表达条件和结果，例如 `should_not_retry_on_downstream_400`
- 参数边界使用表驱动或参数化测试，禁止 `test1`、`normalCase`、`shouldWork` 等模糊名称
- 至少断言返回关键字段、异常类型/错误码、状态变化或关键依赖参数之一；禁止只断言“不抛异常”或“结果非空”
- 只 Mock 系统边界：Repository、Model、Mapper、Session、缓存、MQ、OSS、服务发现、远程 Client、时钟、随机数和文件系统
- 不 Mock 被测对象自身的私有方法；若业务类因具体依赖无法测试，先提取窄接口
- 不断言普通日志文本、私有方法调用次数或第三方库内部实现，除非日志本身是审计要求
- 默认测试不得输出 Token、密码、密钥、完整连接串或用户隐私数据
- 安全测试使用固定假密钥，例如 `unit-test-secret`，不得加载真实配置
- 修改环境变量、contextvars、全局缓存或单例后必须恢复；临时文件使用临时目录并注册清理

## 异步与并发

- 禁止使用任意时长的 `sleep` 等待异步结果
- 使用事件、Channel、Latch、虚拟时钟、Fake Timer 或可控 Promise 同步
- 所有异步调用必须被 `await`、订阅或消费
- 测试结束后清理定时器、连接、协程、goroutine、线程池和熔断器
- 并发逻辑覆盖部分失败、取消、超时和资源释放
- Go 共享状态包在 Linux CI 定期执行 `go test -race`；本机未启用 CGO 不应阻塞普通单元测试
- **并发修复必须配并发测试，不能只测单次调用**：缓存 single-flight 用屏障/可控 Promise 验证并发未命中只回源一次且代际变化时不回填；分布式锁覆盖等待上限超时、心跳续期与持有者校验解锁；后台任务覆盖停机 drain 与超时取消；一次性凭证（OAuth state）覆盖并发重放只有一次成功；连接单例覆盖并发 `connect` 只建一次；gRPC channel 覆盖有在途请求时淘汰延迟关闭。先写并发场景再改实现，参考 `realtimesync_test.go` 的 channel 屏障并发测试、`intentRouter_test.py` 的 `asyncio.Event` 串扰测试、`cache.explorer.spec.ts` 的并发未命中测试

## 必测矩阵

### 权限与认证

新增或修改权限注解、Decorator、Guard、Middleware 或资源归属规则时，至少覆盖：

| 场景 | 预期 |
| --- | --- |
| 未登录或上下文缺失 | 401 或项目约定的未登录错误 |
| 当前用户访问自身资源 | 放行，且不额外查询管理员权限 |
| 管理员访问其他用户资源 | 放行 |
| 普通用户访问其他用户资源 | 403 |
| 目标用户或资源参数缺失 | 400，禁止默认放行 |
| 目标资源不存在 | 404 或项目约定错误 |
| 批量资源属于不同用户 | 整体拒绝，禁止部分放行 |
| 管理员校验服务异常 | fail-closed |
| 内部 Token 缺失、过期、篡改或服务名不匹配 | 拒绝访问 |

### 跨服务调用

修改统一远程调用封装时，根据实际分支覆盖：

- 首次调用成功
- 网络超时、连接失败、HTTP 5xx 按配置重试
- HTTP 4xx 和业务错误不重试
- 达到最大次数后返回最后一次错误或约定降级结果
- 调用方 Context 取消后停止退避和后续请求
- 熔断打开时执行约定降级
- 透传 `X-User-Id`、`X-Username`、`X-Session-Id`、`Authorization`
- 生成并发送 `X-Internal-Token`；未登录系统调用使用 `userId=-1`
- 非法 JSON、响应体读取失败和服务发现失败

退避使用虚拟时间、零退避配置或可注入 Sleeper，不真实等待。不要重复测试 Resilience4j、axios-retry、tenacity、opossum 等第三方库自身算法，只验证项目配置和可观察行为

### 数据写入与状态迁移

根据业务风险覆盖正常写入、目标不存在、重复请求幂等、并发更新、失败回滚、用户/资源范围、批量空集/重复 ID/部分不存在，以及依赖报错时不得报告成功

复杂 SQL、事务和数据库方言使用集成测试；单元测试验证 Service/Logic 对依赖结果的处理。sqlmock 只验证关键条件与参数，不把完整 SQL 文本格式当业务契约

### 实时消息

本地可单测连接注册、多连接替换和清理、`ping/pong`、目标用户隔离、已读回执绑定当前连接用户、持久化失败不确认、`lastMessageId` 边界以及 WebSocket/SSE 回退

Redis Pub/Sub 跨实例去重、真实断线重连、浏览器持续打开窗口到数据库已读的完整行为属于组件或集成测试

## 各服务约定

### Spring WebFlux

- 测试工具：JUnit 5（Jupiter）+ Mockito + AssertJ；响应式链用 `reactor-test` 的 `StepVerifier`，Controller、校验与异常映射用 `WebTestClient`
- 测试放在 `spring/src/test/java/<生产包路径>/XxxTest.java`，**包名与类名都必须与生产类一一对应**（`Xxx.java` ↔ `XxxTest.java`）；不允许存在没有生产对应物的测试类，跨多个生产类的契约/结构测试要按类拆分（如序列化契约测试按 VO/事件类拆成各自的 `XxxTest`）
- Reactor 链使用 `StepVerifier`，禁止 `.block()`
- Reactor Context 用 `contextWrite` 显式构造
- Controller、参数校验和异常映射使用 `WebTestClient`
- Service 依赖使用 Mockito 或小型 Fake；保持 Mockito 严格模式，不用宽松 stub 掩盖无关依赖
- R2DBC SQL 和事务使用 Testcontainers 集成测试
- AOP 测试必须订阅 Mono 并验证订阅后的行为
- 默认命令：`cd spring && mvn test`（等价 `./mix test spring`）

### NestJS

- 测试工具：Jest + ts-jest（配置在 `package.json` 的 `jest` 段）
- 单元测试放在 `nestjs/src/**/xxx.spec.ts`，**spec 必须与同目录的生产文件一一对应**（`xxx.service.ts` ↔ `xxx.service.spec.ts`）；不允许存在没有生产对应物的 spec（如 `app.spec.ts` 应改名 `app.module.spec.ts` 对齐 `app.module.ts`）
- 组件/集成测试放在 `nestjs/test/integration/**/*.integration-spec.ts`，端到端测试放在 `nestjs/test/e2e/**/*.e2e-spec.ts`
- Service、Guard、Filter、Middleware 使用 `TestingModule` 或直接构造；外部 Provider 用 `useValue`、`useFactory` 或 Token 替换
- **`AppModule` 冒烟测试必须替换全部「在 provider 工厂里建连」的基础设施**：TypeORM `getDataSourceToken()`、Mongoose `getConnectionToken()`、Redis `RedisKeys.REDIS_CLIENT`、RabbitMQ `AmqpConnectionManager` 与 `AmqpConnection`。RabbitMQ 最容易漏且症状不直观：`@golevelup/nestjs-rabbitmq` 把 `new AmqpConnection()` + `connection.init()` 放在 `AmqpConnectionManager` 的 `useFactory` 里，`compile()` 实例化 provider 时就会真实拨号，`connectionInitOptions.timeout` 为 10s、直接超过 jest 默认 5s 超时，同时 amqplib 进入后台重连循环，表现为「测试超时 + ETIMEDOUT + Jest did not exit」。只替换 `AmqpConnection` 不够（建连的工厂仍会执行），必须连同 `AmqpConnectionManager` 一起替换；`AmqpConnection` 也要替换，因为 `ApiLogInterceptor` 注入了它
- 每个测试恢复 Mock；定时器、批处理和重试使用 Fake Timers
- 默认测试禁止加载真实应用配置或触发连接外部服务的 `onModuleInit`
- 仓库基线是 Jest：`./mix test nestjs` 与 `bun run test -- --runInBand` 执行的都是 Jest，不要新增第二套测试入口
- spec 必须同时能被 `bun test` 执行：只使用两个运行器都有的 API，禁止 `jest.requireActual`、`jest.requireMock`、`jest.unmock`、`jest.deepUnmock` 与 `bun:test` 导入，详见「NestJS 双运行器约束」
- 默认命令：`cd nestjs && bun run test -- --runInBand`（等价 `./mix test nestjs`）

### FastAPI

- 测试工具：pytest，异步用例用 anyio 插件的 `@pytest.mark.anyio`（配置在 `pyproject.toml` 的 `[tool.pytest.ini_options]`）
- 测试沿用 `fastapi/tests/<应用包路径>/xxx_test.py`，**路径与文件名都镜像 `app/` 下的生产模块**（`app/internal/agents/langsmith/client.py` ↔ `tests/internal/agents/langsmith/client_test.py`）；`pyproject.toml` 已配置 `--import-mode=importlib`，允许不同目录下出现同名测试模块，不要为避开重名而破坏镜像关系
- 异步测试使用 pytest/AnyIO，异步依赖使用 `AsyncMock`
- 路由组件测试使用 `dependency_overrides`
- 每个测试清理 dependency override、contextvars、`lru_cache` 单例和共享熔断器状态
- SQLAlchemy Session、HTTP Client、Redis 和 MQ 不得在单元测试中真实连接
- 后台任务直接调用核心 async 函数，不依赖 APScheduler 触发
- 默认命令：`cd fastapi && uv run pytest -q`（等价 `./mix test fastapi`）；**Windows + WSL 场景下改用自带解释器 `cd fastapi && .venv/Scripts/python.exe -m pytest -q`**：`uv run` 在 WSL 的 bash 里会由 Linux uv 清空并重建 Windows 创建的 `.venv`，等价于重建本地依赖环境，属禁止操作（细节见 SKILL.md 的「仓库工程约束」）。此约束只针对 Windows + WSL，Linux/macOS 上 `uv` 与 `.venv` 同平台，直接跑默认命令即可

### GoZero

- 测试工具：Go 标准库 `testing` + `net/http/httptest`；断言可用已引入的 `github.com/stretchr/testify/assert`，但只允许 `assert` 做断言，未引入也不得引入 `mock`、`suite`、`sqlmock` 等，新增测试依赖前先确认
- 测试文件必须与生产文件一一对应（`xxx.go` ↔ `xxx_test.go`），**不允许存在没有生产对应物的 `_test.go` 脚手架文件**（如 `chatTestSupport_test.go`）；跨包复用的测试脚手架一律放进普通包：`_test.go` 里定义的 helper 无法被其它包导入，按依赖选包——只依赖 `common/*` 的放 `app/common/testkit`，依赖 `internal/*`（`svc`、`hub`、`model`）的放 `app/internal/testkit`，不要把依赖 `internal` 的脚手架塞进 `common/testkit`（会形成 `common → internal` 反向依赖）
- 测试与生产包同目录，命名 `xxx_test.go`
- 边界和错误分类优先表驱动；资源使用 `t.Cleanup` 回收
- HTTP 使用 `httptest.Server` 或注入 `RoundTripper`
- sqlx Model 的参数与条件用轻量 Fake 或窄接口注入验证（仓库未引入 `sqlmock`，确需使用时先补依赖）；关键 SQL 另加 MySQL 集成测试
- Logic 通过窄 Model/Client 接口注入依赖，不为测试在 Logic 中增加 SQL
- Middleware 使用 `httptest.NewRecorder` 验证状态码、响应体、Context 和 Body 恢复
- goctl 生成的 DTO、Handler 脚手架不要求逐文件覆盖，但手写 `Validate()` 和路由中间件绑定必须测试
- 默认命令：`cd gozero/app && go test ./... -count=1`（等价 `./mix test gozero`）

## OSS 专项边界

NestJS 默认 OSS 单元测试必须使用显式假配置、Mock OSS Client/Adapter 和临时文件或 Buffer，不读取 `.env`、静态图片或真实凭据，不执行真实上传

真实 OSS 测试放到独立 integration 测试集，仅在显式环境开关与专用测试 Bucket 可用时运行，Object Key 使用测试前缀，结束后删除对象

## 覆盖率与取舍

覆盖率统计统一入口是 `./mix coverage [service...]`（省略服务名时跑 spring、gozero、nestjs、fastapi，底层 `scripts/quality/coverage.sh` 与 `scripts/quality/coverage-gate.py`）。该命令运行单元测试、生成报告并校验硬门禁：**行/语句覆盖率不低于 80%、分支覆盖率不低于 70%**（GoZero 的语句覆盖率来自 `go cover`，分支覆盖率由第三方 `go-bcov` 统计 `if`/基础 `switch` 分支，需先执行 `go install github.com/alx99/go-bcov@v1.0.4`；阈值可用 `COVERAGE_MIN_LINE` / `COVERAGE_MIN_BRANCH` 临时覆盖）。脚本整体退出码：0 全部通过、2 有服务因工具缺失被跳过、1 未达标或测试失败；退出码 2 在 `CI_STRICT=1` 下转为失败（返回 1）。注意这与 `./mix test` 本地跳过返回 0 不同，`./mix coverage` 跳过不会被当成验证通过：

| 服务    | 工具                                | 覆盖率口径              | 报告产物                                                                 |
| ------- | ----------------------------------- | ----------------------- | ------------------------------------------------------------------------ |
| Spring  | JaCoCo Maven Plugin（`pom.xml`）    | 行 + 分支               | `spring/target/site/jacoco/index.html`、`jacoco.xml`                     |
| GoZero  | Go 内置 `cover` + 第三方 `go-bcov`  | 语句 + `if`/基础 `switch` 分支 | `gozero/app/coverage/index.html`、`coverage.out`、`coverage-branch.xml`、`coverage.xml`（Cobertura，供 `diff-cover`），统一放在 `gozero/app/coverage/` 目录内 |
| NestJS  | Jest 内置 Istanbul                  | 语句 + 分支 + 函数      | `nestjs/coverage/index.html`、`coverage-final.json`、`cobertura-coverage.xml`      |
| FastAPI | pytest-cov（dev 依赖，`pyproject.toml`） | 行 + 分支（`--cov-branch`） | 终端缺失行报告、`fastapi/coverage/index.html`、`fastapi/coverage/coverage.xml`（统一在 `fastapi/coverage/` 目录内） |

- 排除项：Spring 排除 `com/hcsy/spring/entity/**`、`com/hcsy/spring/common/constants/**` 与 `Main.class`；GoZero 统计时排除 goctl 生成/脚手架文件（文件头含 `Code generated by goctl` / `Code scaffolded by goctl`，含 `internal/handler/**`、`*_gen.go`、`internal/config/config.go`、`routes.go`、`types.go`）、`main.go`、`common/constants/**` 与 `testkit` 测试辅助包，同一份过滤后的 profile 交给 `go-bcov` 生成 `coverage-branch.xml` 并生成 Cobertura `coverage.xml`（控制台只打印过滤后的门禁口径，不再打印未过滤 `go tool cover` 合计值）；NestJS 排除 `*.spec.ts`、`*.d.ts`、`main.ts`、`app/**`、`script/**`、`**/dto/**`；FastAPI 排除 `app/internal/models/*`、`app/internal/schemas/*`、`app/**/__init__.py`、`app/main.py`、`app/lifespan.py`
- 报告清理规则：每次都会重新生成，本地四个服务在算完覆盖率后统一自动删除报告目录（`target/site/jacoco`、`gozero/app/coverage/`、`nestjs/coverage/`、`fastapi/coverage/`），不论门禁通过或失败；CI（`CI_STRICT=1`/`CI=true`）保留给 `upload-artifact`，本地需打开 HTML 查缺失行时设 `COVERAGE_KEEP_REPORT=1` 保留
- 报告有效性：解析出的可统计行（或 Go 过滤后可统计语句）数为 0 时按报告为空/损坏失败（返回 1），拒绝按 100% 放行；分支总数为 0 时分支覆盖率仍按 100% 计
- 门禁口径：全仓行/语句覆盖率不低于 80%，分支覆盖率不低于 70%（GoZero 分支覆盖来自 `go-bcov`，覆盖 `if` 与基础 `switch`，不区分 `&&`/`||` 短路操作数，也不统计类型 switch `switch x.(type)`、`select` 与循环分支；权限、认证、重试、幂等和状态迁移相关代码的行与分支覆盖率不低于 90% 作为质量目标）。默认不强制增量门禁以免一次性卡死历史代码，需要时显式设置 `COVERAGE_DIFF_BASE`（如 `origin/prod`）开启增量行覆盖率检查：在全仓门禁通过后调用本地 `diff-cover`（需提前 `uv tool install diff-cover` 或 `pipx install diff-cover`，缺工具报失败返回 1），阈值取 `COVERAGE_MIN_LINE`，只统计新增行不统计增量分支；CI 开启需 `fetch-depth: 0`，默认 CI 不开启。手动调用 `diff-cover` 时四个服务分别传 `jacoco.xml`、`cobertura-coverage.xml`、`fastapi/coverage/coverage.xml`、GoZero 的 `gozero/app/coverage/coverage.xml`（`coverage.out` 与 Sonar `coverage-branch.xml` 仍不直接被 `diff-cover` 解析）
- CI 门禁顺序：`ci.yml` 的 quality job 执行 `lint.sh → compile.sh → coverage.sh`，`coverage.sh` 已完整运行单元测试，不再重复调用 `test.sh`；`go-bcov` 固定按 `GO_BCOV_VERSION` 安装且不回退 `@latest`，固定版本拉不到直接失败
- FastAPI 覆盖率加速：`coverage.sh` 在 pytest-cov 启动前预加载 `jieba`、`jieba.analyse`、`jieba.posseg`、`jieba.finalseg`，绕开 coverage tracing 对数万行数据字典导入的严重拖慢；请统一使用 `./mix coverage fastapi`（约 30 到 40 秒），不要直接用未预加载的 `pytest --cov=app`（可能耗时数分钟）
- 生成代码、DTO、PO、Schema 字段、常量、启动入口和迁移可排除
- 不为 getter、响应包装参数排列、薄 Controller 转发或第三方库内部行为增加低价值测试
- Bug 修复必须包含能在修复前失败、修复后通过的回归测试

## 提交前检查

- 默认测试在无 Docker、无云凭据、无真实 `.env` 的环境通过
- 全量默认测试在没有 Redis/DB/MQ 的环境下应为秒级完成，出现单条用例数秒级耗时先查是否漏了第三方组件打桩
- 断言覆盖失败分支和状态变化，不只是成功路径
- 权限测试覆盖本人、管理员、其他用户和依赖异常
- 远程调用覆盖重试、取消、4xx 不重试、内部 Token 和降级
- 异步测试没有固定 `sleep`，资源已清理
- 测试日志没有凭据和隐私数据
- 没有为了覆盖率测试生成代码、DTO、getter 或第三方库实现
- 只运行受影响服务的格式、静态检查、构建和全量单元测试；外部基础设施场景进入独立集成测试
- **新增业务 logic / notification / task 接口与模型必须同步补对应 `*_test.go` 或服务单测**：参照同类现有测试，覆盖成功、参数/状态异常、存储失败与模型未初始化降级；GoZero 新增 MQ 拓扑声明需补 `common/mq/topology_test.go` 这类纯数据/参数测试，新增实时逻辑需覆盖连接 context 取消后仍可用、补发分页与 `FormatSSEMessage` 指针/值帧；Spring 新增队列配置需补配置 Bean 测试，避免只依赖真实 MQ/DB 的集成环境；同步事件 MQ 消费需用 fake channel/queue/message 覆盖监听方主队列声明、非法消息丢弃、重连重新声明，以及各服务重投契约（GoZero：临时错误含锁竞争始终重投、仅 `discard=true` 丢弃；FastAPI：锁超时始终重投不丢弃、业务异常首次重投/重投失败丢弃），发送方 Spring 单测校验队列与 `SyncEventMessage` 字段
- **测试替身写法**：GoZero 模型测试替身可嵌入对应生成的 model 接口以只实现被测方法（参考 `internal/testkit` 与 `audit_test.go`）；事务测试需要 `sqlx.Session` 时让 fake conn 实现 `TransactCtx` 并调用回调，验证 `txModel` 行为；不得在单测中连接真实 RabbitMQ/MySQL/Redis
- **新增模型/迁移校验**：`realtimeConnectionsModel.go` / `realtimeUserCursorsModel.go` 等自定义模型保持生成文件与 `gozero/script/sql` 一致，修改 DDL 后需跑 `./mix lint gozero` 的生成产物校验；新增表或字段时同步更新 DDL 镜像与启动建表常量
