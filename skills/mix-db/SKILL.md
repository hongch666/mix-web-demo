---
name: mix-db
description: mix-web-demo 仓库数据库与索引设计专项规范，覆盖 MySQL/MongoDB/ClickHouse/ES/pgvector 的建表位置、索引登记、逻辑外键、设计约束与验证方法。涉及建表、查询、索引变更时加载
---

# mix-db 数据库与索引设计

## 数据库与索引设计（全部存储）

**新增表、新增或修改查询时，必须在同一次改动里给出索引方案**：索引按真实的 `WHERE` / `JOIN` / `ORDER BY` / `GROUP BY` 设计，等值过滤列在前、范围与排序列在后，能覆盖查询时优先覆盖索引；没有查询依据的索引不建。已有复合索引左前缀能覆盖的单列索引要一并删除，避免重复写入开销。

索引写在哪里取决于建表方式，两类存储的约定不同；两者的共同前提是**启动只建缺失的表，已有表的结构与索引一律不再自动变更**，索引调整走人工 DDL。

### 手写 DDL（索引内联，服务启动不补索引）

| 服务                | 建表与索引位置                                                                                             |
| ------------------- | ---------------------------------------------------------------------------------------------------------- |
| Spring              | `spring/.../common/constants/Scripts.java` 的 `CREATE_*_TABLE`，同步 `db/mysql/spring/*.sql`               |
| GoZero              | `gozero/app/common/constants/scripts.go` 的 `CREATE_CHAT_MESSAGES_TABLE_SQL`，同步 `db/mysql/gozero/*.sql` |
| ClickHouse 兜底脚本 | `db/clickhouse/**/*.sql` 的 `ORDER BY` / `PARTITION BY` / 跳数 `INDEX` / `TTL`                             |

- 索引直接写在 `CREATE TABLE` 里（`KEY` / `INDEX` / 跳数 `INDEX`），**不要再写启动期 `ALTER TABLE ADD INDEX` 逻辑**：项目已刻意移除该逻辑，表已存在时启动不会修改索引，索引不一致由运维处理
- 改了索引必须同步 `db/mysql/**` / `db/clickhouse/**` 里对应的脚本，这是同一份 DDL 的第二处来源
- **GoZero 新表双份脚本**：`model/<table>` 使用 goctl 生成 `*_gen.go` + `vars.go`，自定义 `<table>Model.go` 放业务 SQL；每张新表必须同时维护 `gozero/script/sql/<table>.sql`（goctl model 生成输入）与 `db/mysql/gozero/<table>.sql`（镜像脚本），并同步 `gozero/app/common/constants/scripts.go` 启动期 `CREATE TABLE IF NOT EXISTS`。`realtime_user_cursors` 采用自增 `id` 主键 + `uk_user_stream (user_id, stream_type)`（避免复合主键导致 goctl 无法生成模型）；`realtime_connections` 包含 `idx_instance_status (instance_id, status)` 等查询索引
- **存量库手工变更**：已有数据库的补列、索引新增与数据回填（如 `chat_messages` 补 `client_msg_id` / `receiver_seq` 与索引并回填序号、`focus` 补 `idx_focus_id_id`、创建 `user_notifications` / `realtime_connections` / `realtime_user_cursors` / `article_notification_outbox`）不在 `db/mysql/migrations` 中保留，按环境直接执行并在 `db/mysql/<service>/*.sql` 保持 DDL 一致；`realtime_user_cursors` 回填按 `(user_id, stream_type)` 幂等写入最大序号，执行后校验游标与 `receiver_seq` 一致

### 框架建表（索引只在建表时同步）

| 存储               | 登记位置                                                                              | 说明                                                                                                                |
| ------------------ | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| NestJS MySQL       | 实体上的 `@Index` / `@Unique`（随建表创建）+ `db/mysql/nestjs/*.sql` 镜像脚本          | `synchronize` 已关闭，`module/common/database` 的 `DatabaseService` 只补建缺失表；已有表的新增索引走人工 DDL                             |
| FastAPI MySQL      | `fastapi/app/internal/models/mysql/*.py` 的 `__table_args__` 里 `Index(...)`            | `create_all` 只建缺失表，索引随建表创建；已有表的新增索引走人工 DDL                                                 |
| FastAPI ClickHouse | `fastapi/app/core/constants/indexes.py` → `ClickHouseIndexes`                          | 只在本次新建表时同步跳数索引与 TTL；改 `ORDER BY` / `PARTITION BY` 要同步 `warehouse/base.py` 的 `WAREHOUSE_ENGINE_CONFIG` |
| FastAPI pgvector   | 无启动期入口，仅由 `PostgreSQLExtension` 启用扩展                                      | 表由 LangChain 创建，ANN 与表达式索引走人工 DDL                                                                     |
| NestJS MongoDB     | `*.schema.ts` 的 `Schema.index()` 声明 + `db/mongodb/*.js` 镜像脚本                   | `autoIndex` / `autoCreate` 已关闭，`DatabaseService` 只对不存在的集合建集合与索引；已有集合的索引走人工 DDL          |
| GoZero ES          | `db/es/init.es` 与 `gozero/app/common/constants/scripts.go` 的 `ES_INDEX_MAPPING`    | 两处保持一致；字段类型不可原地修改，变更需重建索引                                                                  |

- 新增审计表同样遵循上述建表入口：NestJS 实体必须通过被根模块加载的模块 `TypeOrmModule.forFeature` 注册，FastAPI 模型必须加入 `app/lifespan.py` 的 `SQLALCHEMY_MODELS`，否则启动自动建表不会创建；SQL 镜像脚本按 `db/mysql/<service>/<table>.sql` 同步维护

### 外键（逻辑外键）

**所有 MySQL 表之间的关联一律使用逻辑外键，禁止声明物理外键**：

- 建表 DDL、框架实体与迁移脚本中都不得出现 `FOREIGN KEY` / `REFERENCES` 约束（含 `CONSTRAINT ... FOREIGN KEY`），也不使用 `ON DELETE CASCADE`
- 关联列按真实查询设计索引，复合索引左前缀能覆盖时不再额外建单列索引
- 完整性由应用层在业务事务中保证：新增或修改子记录前校验被引用记录存在，不存在返回 404 业务异常；删除被引用记录时先按依赖顺序清理下游记录（含再下一层引用）再删除自身，不依赖数据库级联
- 已有库若存在物理外键，用人工 DDL 执行 `ALTER TABLE ... DROP FOREIGN KEY ...` 删除，并清理外键自动生成的冗余单列索引（已被复合索引左前缀覆盖时）

### 各存储的设计约束

- **MySQL**：避免 `%LIKE%`（B-tree 结构性无效）；`ORDER BY` 列要进索引，否则 filesort；列表接口避免 `SELECT *` 带出 `LONGTEXT`
- **MongoDB**：`sort` 字段必须进复合索引，否则退化为内存排序；`$regex` 只有前缀锚定 `^kw` 能用索引；深分页用 `_id` 游标而不是 `skip`
- **ClickHouse**：`ReplacingMergeTree` 的 `ORDER BY` 就是去重键，**不能为了查询把 `event_id` 移出排序键**；查询侧写分区谓词（`action_date >= toDate(...)`，不要 `toString(toYYYYMM(...)) = ...` 这种函数包裹），再配合跳数索引；高频聚合考虑物化视图或预聚合表
- **Elasticsearch**：过滤用 `keyword` + `term`，全文检索用 `text` 分词；`text` 不能聚合与排序；避免前后通配 `*kw*`
- **pgvector**：检索算子必须与索引 ops 匹配（余弦 `<=>` 对应 `vector_cosine_ops`）

### 改完索引的验证

- MySQL：`EXPLAIN` 确认不再出现 `Using filesort` / `Using temporary`
- MongoDB：`explain("executionStats")` 确认 `totalKeysExamined ≈ nReturned` 且无 `SORT` 阶段
- ClickHouse：`EXPLAIN indexes = 1` 看 Granules 的裁剪比例
- Elasticsearch / pgvector：`profile: true`、`EXPLAIN (ANALYZE, BUFFERS)` 确认命中索引

完整清单与迁移步骤见根目录《索引优化执行手册.md》
