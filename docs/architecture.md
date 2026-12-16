# 项目结构与流程说明

本文档说明项目的整体分层结构，设计图统一存放在 `docs/diagrams/`，根目录 `README.md` 的「设计图」章节直接展示系统架构图。

## 整体结构

### 系统架构图

![系统架构图](diagrams/architecture.drawio.png)

按调用方向自上而下分为七层：

| 层次         | 内容                                                                                                                                                           |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 客户端层     | 安卓端页面、React 前端页面、微信小程序页面、PC端页面                                                                                                          |
| API网关层    | APISIX 网关路由与端口资源校验（调用 Spring 内部接口完成鉴权）                                                                                                  |
| 微服务通信层 | Nacos 注册中心、Restful API 远程调用、RabbitMQ 异步消息队列                                                                                                    |
| 服务层       | Spring（用户/文章/分类/评论/关注/互动）、GoZero（搜索/聊天/通知）、NestJS（文章日志/API 日志/上传下载/用户设置/邮件/GitHub）、FastAPI（AI/生成/数据分析/算法） |
| 第三方服务层 | LLM（LangChain API + MCP）、LangSmith 日志监控、阿里云 OSS、阿里云短信服务、OAuth2 授权（Github/Google）、微信服务、SMTP 邮件服务                              |
| 监控层       | OpenTelemetry、Tempo、Promtail、Loki、Prometheus、Grafana                                                                                                      |
| 数据库持久层 | MySQL（核心数据）、Redis（热点缓存）、ElasticSearch（文章搜索）、MongoDB（日志）、ClickHouse（OLAP 分析）、PostgreSQL 向量库（RAG 向量）、Neo4j（知识图谱）    |

图中另外标注了服务之间的 RPC 调用链（Spring ↔ GoZero ↔ NestJS ↔ FastAPI），以及 MySQL 向 ES、ClickHouse、Postgres、Neo4j 的数据同步关系。
