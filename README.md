# 基于多语言微服务的智能文章平台

![Java](https://img.shields.io/badge/Java-17+-red?logo=java&logoColor=white)
![Spring](https://img.shields.io/badge/Spring-Boot-6DB33F?logo=spring&logoColor=white)
![Go](https://img.shields.io/badge/Go-1.24+-00ADD8?logo=go&logoColor=white)
![GoZero](https://img.shields.io/badge/GoZero-Framework-00ADD8?logo=go&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-20+-339933?logo=node.js&logoColor=white)
![NestJS](https://img.shields.io/badge/NestJS-Framework-E0234E?logo=nestjs&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Framework-009688?logo=fastapi&logoColor=white)

## 目录

<details>
<summary>点击展开目录</summary>

- [项目概览](#项目概览)
  - [描述](#描述)
  - [功能说明](#功能说明)
  - [服务说明](#服务说明)
    - [Spring 服务（端口 8081）](#spring-服务端口-8081)
    - [GoZero 服务（端口 8082）](#gozero-服务端口-8082)
    - [NestJS 服务（端口 8083）](#nestjs-服务端口-8083)
    - [FastAPI 服务（端口 8084）](#fastapi-服务端口-8084)
    - [Apache APISIX 网关（端口 8080）](#apache-apisix-网关端口-8080)
  - [可观测性组件](#可观测性组件)
    - [组件一览](#组件一览)
    - [链路与日志关联](#链路与日志关联)
    - [服务接入方式](#服务接入方式)
    - [指标采集](#指标采集)
    - [开关与访问地址](#开关与访问地址)
  - [设计图](#设计图)
  - [技术栈](#技术栈)
  - [第三方服务](#第三方服务)
- [环境准备与部署](#环境准备与部署)
  - [环境要求](#环境要求)
  - [环境设置](#环境设置)
    - [Spring 部分](#spring-部分)
    - [GoZero 部分](#gozero-部分)
    - [NestJS 部分](#nestjs-部分)
    - [FastAPI 部分](#fastapi-部分)
  - [环境配置脚本](#环境配置脚本)
    - [Linux/macOS 使用方式](#linuxmacos-使用方式)
    - [交互式配置](#交互式配置)
    - [脚本功能特性](#脚本功能特性)
    - [脚本执行流程](#脚本执行流程)
    - [注意事项](#注意事项)
    - [配置完成后](#配置完成后)
  - [Docker 基础中间件容器部署](#docker-基础中间件容器部署)
    - [基础容器部署命令](#基础容器部署命令)
    - [创建的容器服务](#创建的容器服务)
    - [自定义账号密码配置](#自定义账号密码配置)
    - [ElasticSearch IK 分词器](#elasticsearch-ik-分词器)
    - [数据持久化目录](#数据持久化目录)
    - [注意事项](#注意事项-1)
  - [编译和运行项目](#编译和运行项目)
    - [Spring 服务](#spring-服务)
    - [APISIX 网关](#apisix-网关)
    - [GoZero 服务](#gozero-服务)
    - [NestJS 服务](#nestjs-服务)
    - [FastAPI 服务](#fastapi-服务)
  - [测试说明](#测试说明)
    - [使用 mix 快速运行](#使用-mix-快速运行)
    - [测试运行方式](#测试运行方式)
    - [测试代码规范](#测试代码规范)
    - [测试覆盖率（./mix coverage）](#测试覆盖率mix-coverage)
  - [运行脚本配置](#运行脚本配置)
    - [快速启动（推荐）](#快速启动推荐)
      - [Linux/macOS](#linuxmacos)
      - [Windows（Git Bash）](#windowsgit-bash)
    - [直接调用脚本](#直接调用脚本)
      - [Linux/macOS](#linuxmacos-1)
      - [Windows（Git Bash）](#windowsgit-bash-1)
    - [脚本说明](#脚本说明)
    - [服务名称](#服务名称)
    - [注意事项](#注意事项-2)
  - [生产环境部署](#生产环境部署)
    - [脚本说明](#脚本说明-1)
  - [Docker 容器部署](#docker-容器部署)
    - [微服务 Docker 快速开始](#微服务-docker-快速开始)
    - [微服务容器说明](#微服务容器说明)
    - [高级用法](#高级用法)
  - [Docker Compose 部署](#docker-compose-部署)
    - [前置要求](#前置要求)
    - [启动服务](#启动服务)
    - [停止服务](#停止服务)
    - [状态查看](#状态查看)
    - [查看日志](#查看日志)
    - [手动命令（可选）](#手动命令可选)
    - [文件说明](#文件说明)
    - [访问服务](#访问服务)
    - [高级用法](#高级用法-1)
  - [基础服务组件初始化](#基础服务组件初始化)
    - [确保已安装并启动以下数据库服务：](#确保已安装并启动以下数据库服务)
    - [SQL 初始化脚本说明](#sql-初始化脚本说明)
    - [MySQL 表创建](#mysql-表创建)
    - [PostgreSQL 表创建](#postgresql-表创建)
    - [MongoDB 表创建](#mongodb-表创建)
    - [ElasticSearch 索引创建](#elasticsearch-索引创建)
    - [ClickHouse 创建](#clickhouse-创建)
    - [Neo4j 初始化](#neo4j-初始化)
  - [环境变量配置文件](#环境变量配置文件)
    - [各服务配置说明](#各服务配置说明)
      - [NestJS 文件目录解析（`FILES_WORD_PATH`）](#nestjs-文件目录解析files_word_path)
      - [导出文档内容](#导出文档内容)
    - [环境变量使用说明](#环境变量使用说明)
- [接口文档](#接口文档)
  - [Swagger 说明](#swagger-说明)
    - [运行期访问（网关聚合）](#运行期访问网关聚合)
    - [网关 Swagger UI 调试面板](#网关-swagger-ui-调试面板)
    - [静态产物生成（./mix swag）](#静态产物生成mix-swag)
    - [Spring 部分](#spring-部分-1)
    - [GoZero 部分](#gozero-部分-1)
    - [NestJS 部分](#nestjs-部分-1)
    - [FastAPI 部分](#fastapi-部分-1)
  - [Apifox 文档同步](#apifox-文档同步)
    - [前置配置](#前置配置)
    - [使用方式](#使用方式)
    - [gRPC proto 契约导入（./mix apifox --grpc）](#grpc-proto-契约导入mix-apifox---grpc)
    - [GitHub Actions 自动同步（OpenAPI 产物与 README 变更触发）](#github-actions-自动同步openapi-产物与-readme-变更触发)
    - [注意事项](#注意事项-3)
    - [引用完整性检查（./mix apifox-check）](#引用完整性检查mix-apifox-check)
    - [README 同步到指定文档](#readme-同步到指定文档)
  - [CI/CD 工作流](#cicd-工作流)
    - [分支与触发](#分支与触发)
    - [工作流清单](#工作流清单)
    - [需要的仓库配置](#需要的仓库配置)
    - [常用操作](#常用操作)
    - [注意事项](#注意事项-4)
- [CI/CD 与工程规范](#cicd-与工程规范)
  - [项目规范说明](#项目规范说明)
    - [架构与目录概要](#架构与目录概要)
    - [返回与字段命名](#返回与字段命名)
    - [定时任务](#定时任务)
    - [Agent 技能包（skills/mix-\*）](#agent-技能包skillsmix-)
    - [同步到本机 Agent 工具（./mix skills）](#同步到本机-agent-工具mix-skills)
  - [代码规范与格式化工具](#代码规范与格式化工具)
    - [编译校验（./mix compile）](#编译校验mix-compile)
    - [Spring](#spring)
    - [GoZero](#gozero)
    - [NestJS](#nestjs)
    - [FastAPI](#fastapi)
  - [Git 提交钩子](#git-提交钩子)
    - [日志注解/中间件](#日志注解中间件)
    - [权限校验注解/中间件](#权限校验注解中间件)
    - [内部服务令牌注解/中间件](#内部服务令牌注解中间件)
    - [内部服务令牌的获取方式（接口测试用）](#内部服务令牌的获取方式接口测试用)
    - [服务间调用工具](#服务间调用工具)
    - [内部调用客户端（Client）规范](#内部调用客户端client规范)
- [其他说明](#其他说明)
  - [内部 gRPC 调用说明](#内部-grpc-调用说明)
  - [GraphQL 聚合查询说明](#graphql-聚合查询说明)
  - [最小可运行目录生成](#最小可运行目录生成)
  - [GoZero 代码生成](#gozero-代码生成)
  - [生成产物校验](#生成产物校验)
  - [FastAPI MCP 工具扩展说明](#fastapi-mcp-工具扩展说明)
  - [FastAPI Agent 工具说明](#fastapi-agent-工具说明)
    - [1.SQL 数据库工具](#1sql-数据库工具)
    - [2.RAG 向量搜索工具](#2rag-向量搜索工具)
    - [3.MongoDB 日志查询工具](#3mongodb-日志查询工具)
    - [4.Neo4j 知识图谱工具](#4neo4j-知识图谱工具)
    - [5.其他工具](#5其他工具)
  - [FastAPI Agent 上下文压缩说明](#fastapi-agent-上下文压缩说明)
    - [1.记忆摘要表](#1记忆摘要表)
    - [2.历史预算推导](#2历史预算推导)
    - [3.裁剪与触发规则](#3裁剪与触发规则)
    - [4.压缩调用与失败降级](#4压缩调用与失败降级)
    - [5.配置项](#5配置项)
    - [6.相关代码](#6相关代码)
  - [登录相关](#登录相关)
    - [密码摘要处理](#密码摘要处理)
    - [OAuth2 登录流程](#oauth2-登录流程)
    - [前置条件](#前置条件)
    - [令牌与会话管理](#令牌与会话管理)
    - [图形验证码](#图形验证码)
    - [微信登录流程](#微信登录流程)
    - [邮箱验证码登录流程](#邮箱验证码登录流程)
    - [手机号验证码登录流程](#手机号验证码登录流程)
  - [邮箱说明](#邮箱说明)
  - [微信注意事项](#微信注意事项)
  - [手机号验证码注意事项](#手机号验证码注意事项)
  - [词云图说明](#词云图说明)
  - [下载说明](#下载说明)
  - [AI 说明](#ai-说明)
  - [LangSmith 可观测性说明](#langsmith-可观测性说明)
  - [AI 用户说明](#ai-用户说明)
  - [分库分表说明](#分库分表说明)
  - [审计记录说明](#审计记录说明)
  - [接口日志管道说明](#接口日志管道说明)
  - [数据同步与最终一致](#数据同步与最终一致)
  - [两级缓存说明](#两级缓存说明)
  - [Fresh 热启动工具说明](#fresh-热启动工具说明)
  - [搜索算法公式说明](#搜索算法公式说明)
    - [1. ES 候选综合评分](#1-es-候选综合评分)
    - [2. 向量与图谱增强后的最终融合评分](#2-向量与图谱增强后的最终融合评分)
- [许可证](#许可证)

</details>

## 项目概览

### 描述

这是一个基于多语言微服务构建的智能文章平台，涵盖内容社区、融合搜索、RAG 知识问答、知识图谱与数据分析等能力，主要包含以下框架：

- Spring（Java）
- GoZero（Go）
- NestJS（Node.js）
- FastAPI（Python）

所有服务通过 Apache APISIX 统一网关进行访问，实现路由、认证、限流和服务发现。

[前端对应仓库地址](https://gitee.com/chu-shichao/react-web-demo)

### 功能说明

1. 基于 Spring Boot WebFlux 和 Spring Data R2DBC 实现文章发布、修改等操作，文章的创建和显示都支持 Markdown
2. 基于 Spring Boot WebFlux 和 Spring Data R2DBC 实现用户、分类、评论、点赞、收藏、关注等业务模块
3. 基于 Spring Boot WebFlux 和响应式 Redis 进行文章分类缓存、用户状态和 Token 管理
4. 基于 SpringBoot 和 AOP 技术权限校验实现用户端和管理端
5. 基于 Apache APISIX 和 Spring 内部认证接口实现 API 网关的统一认证和用户信息透传
6. 基于 APISIX 的本地计数策略实现网关层限流和防刷功能
7. 基于 WebClient、Nacos 服务发现和 Spring Cloud LoadBalancer 实现微服务间响应式 HTTP 调用
8. 基于 GoZero 聚合 ElasticSearch、PostgreSQL 向量检索和 Neo4j 图谱增强，实现关键词、语义和关系融合的文章搜索
9. 基于 GoZero 和 sqlx 实现文章相关数据获取和同步
10. 基于 GoZero 和 WebSocket/SSE 实现用户实时聊天功能和消息通知
11. 基于 NestJS 和 Mongoose 进行文章操作日志和 API 日志的查看和分析
12. 基于 NestJS、RabbitMQ 和 MongoDB 实现接口日志攒批落库，并由 FastAPI 同步至 ClickHouse 数仓分层表
13. 基于 NestJS 和 TypeORM 实现文章下载的文章和用户数据获取
14. 基于 NestJS 和 Spring 实现 **GitHub OAuth 登录/注册**，NestJS 处理 GitHub 授权回调并创建/关联用户，Spring 生成站内登录票据，支持首次 GitHub 登录自动注册，前端通过一次性 ticket 换取 JWT
15. 基于 NestJS 微信小程序 SDK 和 Spring 实现扫码登录与账号绑定，扫码状态由 Redis Lua 原子流转，票据一次性兑换站内 JWT
16. 基于 Spring、NestJS 邮件服务和阿里云号码认证服务实现邮箱与短信验证码登录，配合图形验证码、令牌刷新和多设备会话管理
17. 基于 FastAPI、ClickHouse 和 SQLAlchemy ORM（clickhouse-sqlalchemy + asynch 异步驱动）实现系统数据的相关分析
18. 基于 FastAPI 和 SQLAlchemy 进行文章相关数据的获取和同步
19. 基于 Spring AOP 精确触发与 GoZero、FastAPI 定时任务兜底实现 ES、向量、图谱和 ClickHouse 数仓的最终一致
20. 基于 FastAPI 和 LangChain 实现 RAG 文章检索增强和 Tools 调用 SQL、MongoDB、Neo4j 及 MCP 外部扩展工具，支持 **GPT/Gemini/GLM/DeepSeek/Claude/Qwen** 进行多模型选择
21. 基于 FastAPI、Neo4j 和 NeoModel（异步 OGM）实现文章、用户、分类、标签、点赞、收藏、评论、关注等实体关系图谱，用于关系查询和图谱推荐
22. 基于 FastAPI 和 LangSmith 实现 LLM 链路可观测性，对 AI 聊天、RAG 检索、Agent Tools 调用和向量同步任务进行全链路 Trace，支持采样率控制与敏感数据脱敏
23. 基于 FastAPI 的上下文预算与用户级记忆摘要实现 Agent 上下文压缩
24. 基于四个服务的两级缓存（本地缓存加 Redis）与 Redis Pub/Sub 实现跨实例失效，并通过 `TASK_ENABLED` 控制本地定时任务
25. 基于 OpenTelemetry 实现网关与四个服务的全链路追踪
26. 基于 Prometheus 采集四个业务的运行指标
27. 基于 OpenAPI 3.1 统一四个服务的接口文档
28. 基于 GitHub Actions 和 GHCR 实现 CI/CD
29. 基于 Docker Compose 一键拉起四个服务、APISIX 网关与基础中间件，并内置 Prometheus、Grafana、Loki、Tempo 可观测栈
30. 基于 MySQL 审计表记录验证码发送结果、AI 调用元数据、OAuth2 回调、文章下载与定时/手动任务执行情况，敏感目标只保存摘要与脱敏值
31. 基于 gRPC 和 Nacos `grpc_port` 实例元数据实现四个服务间的内部调用，契约统一由根目录 `proto/` 生成，`internal-token` metadata 鉴权，只读幂等调用瞬时失败时按规则回退原 HTTP 接口
32. 基于 Apollo Federation 和 Apollo Gateway 聚合四个服务的只读 GraphQL 子图，由 NestJS 统一暴露 `POST /graphql` 入口，按命名查询白名单、复杂度上限与网关限流校验

### 服务说明

> 四个业务服务与网关均已接入 OpenTelemetry 链路追踪，四个业务服务同时暴露 Prometheus 指标端点；组件构成、接入方式与开关见[可观测性组件](#可观测性组件)章节。

#### Spring 服务（端口 8081）

| 项目     | 说明                                                                                                   |
| -------- | ------------------------------------------------------------------------------------------------------ |
| 框架     | Spring Boot 3.x + WebFlux + Spring Data R2DBC                                                          |
| 数据库   | MySQL（user/articles/category/sub_category/category_reference/comments/likes/collects/focus 等核心表） |
| 缓存     | 响应式 Redis（ReactiveStringRedisTemplate）                                                            |
| 消息队列 | RabbitMQ                                                                                               |
| 注册中心 | Nacos（服务发现与配置管理）                                                                            |
| 构建工具 | Maven / Gradle                                                                                         |
| 主要功能 | 用户认证（密码登录/邮箱登录/Token 管理）、文章 CRUD、分类管理、评论点赞收藏关注、权限校验              |
| 代码位置 | `spring/`                                                                                              |

#### GoZero 服务（端口 8082）

| 项目     | 说明                                                                                            |
| -------- | ----------------------------------------------------------------------------------------------- |
| 框架     | GoZero                                                                                          |
| 数据库   | MySQL（`chat_messages`、`realtime_user_cursors`、`user_notifications`、`realtime_connections`） |
| 搜索引擎 | ElasticSearch（文章搜索）                                                                       |
| 实时通信 | WebSocket（用户聊天）/ SSE（消息通知）                                                          |
| 注册中心 | Nacos                                                                                           |
| 构建工具 | Go Modules                                                                                      |
| 主要功能 | 文章搜索引擎、ES 数据同步、用户实时聊天、文章发布与用户互动通知、连接审计                       |
| 代码位置 | `gozero/`                                                                                       |

#### NestJS 服务（端口 8083）

| 项目     | 说明                                                                                                                                                              |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 框架     | NestJS + Fastify                                                                                                                                                  |
| 数据库   | MySQL（TypeORM `user_table_settings`、`oss_object`、`download`、`oauth2`、`task`、`verification_code`）、MongoDB（Mongoose 文章日志/API 日志/日志删除墓碑）       |
| 缓存     | Redis（ioredis）                                                                                                                                                  |
| 消息队列 | RabbitMQ                                                                                                                                                          |
| 注册中心 | Nacos                                                                                                                                                             |
| 运行时   | Node.js / Bun                                                                                                                                                     |
| 主要功能 | 文章/API 操作日志、Word/PDF 下载、文件上传（OSS）、GitHub/Google OAuth 登录、日志清理定时任务、审计记录（验证码发送/OAuth2 回调/下载/任务执行）消费和服务测试接口 |
| 代码位置 | `nestjs/`                                                                                                                                                         |

NestJS 模块按职责划分为四个顶层聚合：

- `src/module/common/`：通用能力模块，由 `CommonModule` 集中实例化 Telemetry、Logger、Redis、Cache、Nacos、Client；`WordModule` 与 `RabbitMQModule` 保留在同目录，其中 `RabbitMQModule` 由根模块直接引入并全局导出 `AmqpConnection`，统一声明 `api-log-queue`、`article-log-queue`、`task-record-queue`。
- `src/module/integration/`：外部集成模块，由 `IntegrationModule` 聚合 GitHub、Google、邮件、短信、微信与 OSS；`OAuth2Module` 注册 `OAuth2` 回调记录实体并导出仓库，`OAuth2Service` 作为 GitHub/Google 的公共基类放在同目录，负责回调处理并写入回调记录。
- `src/module/system/`：系统运维模块，由 `SystemModule` 聚合日志删除、SQL/Mongo 工具、OSS 对象账本、定时任务（含 `TaskConsumerService` 消费任务执行记录）、验证码发送记录 `verificationCode` 和测试接口。
- `src/module/business/`：用户业务模块，由 `BusinessModule` 聚合 API 日志、文章日志、文件上传、文章导出下载（含 `Download` 下载记录实体）和用户表格列配置。

依赖方向为 `Business → System → Integration → Common`，公共层不反向依赖上层。**唯一允许的反向边是 `system/task → business/apiLog`**（定时与 `/task/*` 手动触发的过期日志清理复用 `ApiLogService.cleanupOldLogs`），这条边已评估并在文档中豁免，不再尝试拆分或引入端口/事件解耦；除此之外禁止 `system → business`。四个聚合只做模块注册，不再新增二级子聚合模块。

#### FastAPI 服务（端口 8084）

| 项目     | 说明                                                                                                                                                                                                                                                      |
| -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 框架     | FastAPI + SQLAlchemy（MySQL、ClickHouse 异步 ORM）                                                                                                                                                                                                        |
| 数据库   | MySQL（SQLAlchemy，ai_call/ai_history/ai_user_summary/ai_user_config/mcp_server_config 表）、ClickHouse（SQLAlchemy ORM 数仓分析）、PostgreSQL + pgvector（RAG 向量存储）、Neo4j（NeoModel 异步 OGM 知识图谱）                                            |
| 消息队列 | RabbitMQ                                                                                                                                                                                                                                                  |
| 注册中心 | Nacos                                                                                                                                                                                                                                                     |
| 运行时   | Python 3.12+                                                                                                                                                                                                                                              |
| 主要功能 | 数据分析与统计、RAG 文章检索增强、Neo4j 知识图谱（NeoModel OGM）、AI Agent（SQL/MongoDB/向量搜索/图谱查询/MCP 扩展工具）、多模型（GPT/Gemini/GLM/DeepSeek/Claude/Qwen）、AI 调用记录审计、LangSmith LLM 链路追踪、Agent 上下文压缩（预算裁剪 + 记忆摘要） |
| 代码位置 | `fastapi/`                                                                                                                                                                                                                                                |

#### Apache APISIX 网关（端口 8080）

| 项目     | 说明                                                                                                 |
| -------- | ---------------------------------------------------------------------------------------------------- |
| 框架     | Apache APISIX 3.11（Docker Compose）                                                                 |
| 服务发现 | Nacos，按 `spring`、`gozero`、`nestjs`、`fastapi` 服务名发现上游实例                                 |
| 认证     | `forward-auth` 调用 Spring 的 `/users/auth/validate`，透传 `X-User-Id`、`X-Username`、`X-Session-Id` |
| 限流     | APISIX `limit-req`，`policy: local` 进程内计数，不依赖 Redis                                         |
| 主要功能 | 统一入口、路径路由、公开路由、认证、限流、CORS、WebSocket/SSE、Swagger 聚合                          |
| 配置位置 | `gateway/apisix/config.yaml`、`gateway/apisix/apisix.yaml`                                           |

网关的几条关键约束：

1. **认证外置**：业务路由统一挂 `forward-auth`，回调 Spring 的 `/users/auth/validate`，由网关注入 `X-User-Id`、`X-Username`、`X-Session-Id`，下游服务不自行解析 JWT。
2. **内部接口黑名单**：`block-internal` 路由用 `mocking` 插件对内部接口直接返回 403，按 `/<资源>/internal/*` 资源前缀整体拦截，覆盖 articles、users、comments、category、likes、collects、focus、warehouse、sql-tools、mongo-tools、api-logs、article-logs、log-deletions、email、sms、upload、oss、analyze 等资源，并保留 `/logs`、`/ai_history` 等历史专用路径；`/task/*` 已从黑名单放开给管理员外部手动触发接口。新增内部接口应使用统一路径格式，不要把 `internal` 加在某段路径的第三段；准确清单以 `gateway/apisix/apisix.yaml` 为准。
3. **长连接**：`/ws`、`/sse` 与 `/ai-chat/stream` 使用独立 upstream，读超时放宽到 3600 秒。
4. **业务服务端口收敛**：根 `docker-compose.yml` 只给网关映射宿主机端口，四个业务服务只在容器网络内可达。
5. **限流不依赖 Redis**：`limit-req` 用 `policy: local`，与 `nginx_config.worker_processes: 1` 配套，进程内计数即全局配额；扩多 worker 或多副本时配额会按实例数放大，须改回 `policy: redis` 并补齐 `redis_*` 与密码配置。

### 可观测性组件

系统通过 OpenTelemetry 打通网关与四个服务的链路，日志与 Trace 在 Grafana 中统一检索；四个服务的运行指标由 Prometheus 抓取，同样汇总到 Grafana 查询。

#### 组件一览

| 组件                    | 镜像 / 依赖                                    | 作用                                                                         |
| ----------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------- |
| OpenTelemetry Collector | `otel/opentelemetry-collector-contrib:0.112.0` | 接收 OTLP（gRPC 4317 / HTTP 4318），做报文脱敏后导出到 Tempo                 |
| Grafana Tempo           | `grafana/tempo:2.6.0`                          | Trace 存储与查询，HTTP 接口 3200（仅容器网络内可达）                         |
| Grafana Loki            | `grafana/loki:3.0.0`                           | 日志聚合存储，HTTP 接口 3100                                                 |
| Promtail                | `grafana/promtail:2.9.7`                       | 采集 `logs/`（或 `dist/logs/`）日志，解析行首时间戳与 `trace_id` 后写入 Loki |
| Grafana                 | `grafana/grafana:11.4.0`                       | 统一查询入口，预置 Loki/Tempo/Prometheus 数据源，支持日志与 Trace 互跳       |
| Prometheus              | `prom/prometheus:v2.55.1`                      | 抓取四个服务的指标端点，HTTP 接口 9090                                       |
| APISIX OpenTelemetry    | APISIX 3.11 内置插件                           | 网关侧生成 Trace，并把 `trace_id` 写入 access.log                            |
| Alertmanager            | `prom/alertmanager:v0.31.0`                    | 接收 Prometheus 告警，配置 SMTP 后发送告警与恢复邮件                         |
| Blackbox Exporter       | `prom/blackbox-exporter:v0.26.0`               | 通过 APISIX 探测 Spring 的公开路由                                           |

配置文件位置：

- `observability/otel-collector/otel-collector.yaml`：Receiver、脱敏动作、导出到 Tempo
- `observability/tempo/tempo.yaml`：Tempo 存储与保留策略（block 保留 168 小时）
- `observability/loki/loki.yaml`：Loki 存储与保留策略（compactor 按 `retention_period` 回收，默认 720 小时）
- `observability/promtail/promtail.yaml` / `observability/promtail/promtail-dist.yaml`：分别采集根目录 `logs/` 与 `dist/logs/`
- `observability/grafana/`：Grafana 数据源与面板预置配置
- `observability/prometheus/prometheus.yml` / `observability/prometheus/prometheus-host.yml`：指标抓取配置，分别用于容器编排与独立观测栈；`observability/prometheus/rules/` 存放告警规则；指标保留期由 `--storage.tsdb.retention.time` 控制（默认 30 天）
- `gateway/apisix/config.yaml`：APISIX 开启 `opentelemetry` 插件并调整 access log 格式

观测数据保留：日志、链路、指标与 Grafana 配置分别落在命名卷 `loki-data`、`tempo-data`、`prometheus-data`、`grafana-data` 上，重启容器、重新部署、`./mix compose down` 都不会清空历史数据；过期数据由各自保留策略回收，需要彻底清空时显式执行 `./mix compose down --volumes`（或 `./mix observability delete`）

#### 链路与日志关联

1. 各服务把 Span 以 OTLP 上报到 Collector，容器内地址为 `otel-collector:4318`，本地开发默认 `127.0.0.1:4318`
2. Collector 先删除 `authorization`、`x-internal-token` 等敏感请求头，再全量导出到 Tempo（当前不启用采样，所有链路均可在 Tempo 中查到）
3. Trace 写入 Tempo；Grafana 的 Loki 数据源配置了 `derivedFields`，点击日志中的 TraceID 可跳转到 Tempo，Tempo 数据源也配置了 `tracesToLogsV2` 反向跳回日志
4. 日志中的 `trace_id` 由各服务自身写入，格式统一为 `trace_id=<32 位十六进制>`，无有效链路时记为 `-`：Spring 取 `Span.current()`、GoZero 取 `TraceIDFromContext`、NestJS 与 FastAPI 取当前上下文

#### 服务接入方式

| 服务    | 接入方式                                                                                          |
| ------- | ------------------------------------------------------------------------------------------------- |
| Spring  | OpenTelemetry Java Agent（`2.31.1`，自动埋点）+ `opentelemetry-api` 读取 Trace ID 写入日志        |
| GoZero  | go-zero `Telemetry` 配置（`Batcher: otlphttp`，`OtlpHttpPath: /v1/traces`）                       |
| NestJS  | `@opentelemetry/sdk-node` + `auto-instrumentations-node`，应用启动前初始化并导出 OTLP/HTTP        |
| FastAPI | OpenTelemetry SDK + FastAPI/HTTPX/Redis/SQLAlchemy 埋点，由 `app/core/telemetry` 统一初始化       |
| 网关    | APISIX `opentelemetry` 插件（`global_rules` 中声明）与 `plugin_attr.opentelemetry` 指向 Collector |

#### 指标采集

Prometheus 通过静态配置抓取四个服务的指标端点，抓取间隔 15 秒，按 `service` 标签区分来源：

| 服务    | 指标端点               | 端口 | 说明                                                                     |
| ------- | ---------------------- | ---- | ------------------------------------------------------------------------ |
| Spring  | `/actuator/prometheus` | 9101 | Micrometer Prometheus 注册表，设置 `METRICS_ENABLED=true` 启用，默认关闭 |
| GoZero  | `/metrics`             | 9102 | go-zero 内置 Prometheus 服务                                             |
| NestJS  | `/metrics`             | 9103 | `prom-client`，随 `OTEL_ENABLED` 启用                                    |
| FastAPI | `/metrics`             | 9104 | `prometheus_client`，随 `OTEL_ENABLED` 启用                              |

指标端口由各服务的 `METRICS_PORT` 控制（GoZero 为 `PROMETHEUS_PORT`），Compose 中只 `expose` 给容器网络，不映射宿主机端口。

两份抓取配置对应两种运行方式，目标地址不同：

- `observability/prometheus/prometheus.yml`：根 `docker-compose.yml` 使用，目标为容器服务名（`spring:9101` 等）
- `observability/prometheus/prometheus-host.yml`：`observability/docker-compose.yml` 使用，配合 `host.docker.internal` 抓取宿主机上 `./mix dev` 启动的服务

Grafana 的 Prometheus 数据源预置了 `exemplarTraceIdDestinations`，配置了 Exemplar 的指标可直接跳转到对应 Trace。

#### 告警与 RabbitMQ 监控

`observability/prometheus/rules/mix-recording.yml` 统一记录 HTTP 请求速率、5xx 速率和四个业务服务的 P95/P99 延迟。告警覆盖指标抓取失败、HTTP 5xx 和慢请求、下游调用失败、网关限流、任务超期、聊天流失败、Redis 超时、MySQL 连接池压力及 RabbitMQ 队列状态。

Blackbox Exporter 通过 APISIX 请求 `/swagger/spring.json`，检查网关到 Spring 的转发。Prometheus 将触发和恢复事件交给 Alertmanager，邮件配置见[需要的仓库配置](#需要的仓库配置)。

两套 Prometheus 配置默认从 `http://mq:15692/metrics/per-object` 抓取 RabbitMQ 队列指标。MQ 和 Prometheus 通过 `hcsy` 网络通信，指标端口无需映射到宿主机。仓库脚本创建新 MQ 容器时会启用 `rabbitmq_prometheus`。已有容器可在部署机执行以下命令，容器名按实际情况替换。

```bash
docker exec mq rabbitmq-plugins enable rabbitmq_prometheus
```

启用后在 Prometheus 查询 `up{job="rabbitmq"}`，值为 `1` 表示抓取成功。插件未启用时，消息收发照常，队列积压和无消费者告警缺少指标，连续抓取失败 5 分钟会触发 `MixRabbitMetricsUnavailable`。如果使用独立 MQ，将两套抓取配置的目标改成 Prometheus 可访问的实际地址。

#### 开关与访问地址

- 观测栈与 OTel 由 `./mix observability start` / `./mix observability stop` 同步启停：脚本在 `.otel/` 下维护 `enabled` 标记，dev/dist 模式启动服务时由 `scripts/observability/otel-env.sh` 读取该标记决定是否注入 OTel 配置；Windows 同样在 Git Bash 中执行
- `./mix compose up` 的容器编排固定启用 OTel，无需额外开关
- Grafana：`http://localhost:3000`（匿名 Admin，Loki、Tempo 与 Prometheus 数据源已预置）
- Loki：`http://localhost:3100`
- Prometheus：`http://localhost:9090`（容器内仍为 `http://prometheus:9090`，Grafana 数据源走容器网络）
- OTLP 接收端（独立观测栈映射到宿主机）：`http://localhost:4318`，gRPC 为 4317，仅绑定 `127.0.0.1`
- Tempo 查询接口 3200 只在容器网络内暴露，统一通过 Grafana 查看

### 设计图

- 系统架构图

  ```mermaid
  flowchart TB
      subgraph Android["安卓层"]
          AndroidPage["安卓端页面"]
      end

      subgraph Browser["浏览器层"]
          React["React 前端页面"]
      end

      subgraph MiniProgram["小程序层"]
          MiniProgramPage["微信小程序页面"]
      end

      subgraph PC["PC层"]
          PCPage["PC端页面"]
      end

      subgraph GatewayLayer["API网关层"]
          APISIX["APISIX 网关路由"]
          Auth["端口资源校验 (Spring 内部接口校验)"]
      end

      subgraph CommLayer["微服务通信层"]
          Nacos["Nacos 注册中心"]
          Restful["Restful API 远程调用"]
          RabbitMQ["RabbitMQ 异步消息队列"]
      end

      subgraph SvcLayer["服务层"]
          SpringSvc["Spring 服务 (项目核心骨架)<br/>用户模块 / 文章模块 / 分类模块<br/>评论模块 / 关注模块 / 互动模块"]
          GoZeroSvc["GoZero 服务 (高并发支持)<br/>搜索模块 / 聊天模块 / 通知模块"]
          NestJSSvc["NestJS 服务 (日志和第三方工具功能)<br/>文章日志 / API 日志 / 上传下载<br/>用户设置 / 邮件 / GitHub"]
          FastAPISvc["FastAPI 服务 (AI 算法和数据分析)<br/>AI 模块 / 生成模块<br/>数据分析模块 / 算法模块"]
      end

      subgraph ThirdParty["第三方服务层"]
          LLM["LangChain API + MCP<br/>(GPT/Claude/Gemini/GLM/DeepSeek/Qwen)"]
          LangSmith["LangSmith 日志监控"]
          OSS["阿里云 OSS 对象存储"]
          SMS["阿里云短信服务"]
          OAuth2["OAuth2 授权 (Github/Google)"]
          WeChat["微信服务"]
          Email["SMTP 邮件服务"]
      end

      subgraph Monitor["监控层"]
          Grafana["Grafana 统一查询"]
          OTel["OpenTelemetry 链路追踪"]
          Tempo["Tempo 链路存储"]
          Promtail["Promtail 日志采集"]
          Loki["Loki 日志存储"]
          Prometheus["Prometheus 指标采集和存储"]
      end

      subgraph DataLayer["数据库持久层"]
          Redis["Redis 缓存 (热点数据缓存)"]
          ES["ElasticSearch 搜索引擎 (文章搜索)"]
          MongoDB["MongoDB 文档 (日志存储)"]
          ClickHouse["ClickHouse OLAP (数仓分析)"]
          Postgres["PostgreSQL 向量库 (RAG 向量存储)"]
          Neo4j["Neo4j 图数据库 (知识图谱)"]
          MySQL["MySQL 数据库 (核心数据存储)"]
      end

      AndroidPage <-->|响应/请求| APISIX
      React <-->|响应/请求| APISIX
      MiniProgramPage <-->|响应/请求| APISIX
      PCPage <-->|响应/请求| APISIX
      APISIX <-->|响应/请求| Auth
      Auth -->|鉴权 token| SpringSvc

      GatewayLayer <-->|网关路由| CommLayer
      CommLayer <-->|调度| SvcLayer
      SvcLayer <-->|请求/响应| ThirdParty
      LLM -->|采集| LangSmith

      SpringSvc <-->|RPC 调用| GoZeroSvc
      GoZeroSvc <-->|RPC 调用| NestJSSvc
      NestJSSvc <-->|RPC 调用| FastAPISvc

      SvcLayer -->|链路追踪| OTel
      OTel -->|存储| Tempo
      SvcLayer -->|日志采集| Promtail
      Promtail -->|存储| Loki
      SvcLayer -->|指标监控| Prometheus
      Tempo -->|统一查询| Grafana
      Loki -->|统一查询| Grafana
      Prometheus -->|统一查询| Grafana

      SpringSvc <-->|请求/响应| Redis
      Redis <-->|数据持久化| MySQL
      GoZeroSvc <-->|请求/响应| ES
      NestJSSvc <-->|请求/响应| MongoDB
      FastAPISvc <-->|请求/响应| ClickHouse
      FastAPISvc <-->|请求/响应| Postgres
      FastAPISvc <-->|请求/响应| Neo4j

      MySQL -->|数据同步| ES
      MySQL -->|数仓同步| ClickHouse
      MySQL -->|向量同步| Postgres
      MySQL -->|图谱同步| Neo4j
  ```

### 技术栈

- Spring Boot WebFlux：Java 响应式后端框架，支撑系统核心业务
- Spring Data R2DBC：关系型数据库响应式访问框架
- Resilience4j：Spring 侧远程调用熔断与重试
- Caffeine：Spring 本地一级缓存
- GoZero：Golang 后端框架，支撑系统高并发设计
- NestJS：Node.js 后端框架，支撑系统日志处理和第三方服务
- FastAPI：Python 后端服务，支撑系统数据分析和 Agent 服务
- Apache APISIX：API 网关
- gRPC：四个服务间内部调用协议，契约位于根目录 `proto/`，Nacos `grpc_port` 元数据寻址，失败可回退 HTTP
- Apollo Federation / Apollo Gateway：四个服务各自暴露 GraphQL 子图，由 NestJS 聚合为对外只读查询入口
- JWT：身份验证
- Nacos：服务发现
- MySQL：关系型数据库，系统核心数据库
- PostgreSQL：RAG 向量数据库
- MongoDB：非关系型数据库，系统日志数据库
- Neo4j：图数据库，存储文章、用户、分类、标签等实体关系，FastAPI 侧通过 NeoModel 异步 OGM 访问
- ElasticSearch：搜索引擎，系统搜索优化
- Redis：缓存服务和状态管理，Spring 服务使用响应式 Redis 客户端
- Redis Pub/Sub：跨实例缓存失效广播与实时聊天消息分发
- RabbitMQ：异步消息队列
- ClickHouse：大数据存储与分析，FastAPI 侧通过 SQLAlchemy ORM 访问数仓分层表
- WebSocket：用户实时聊天
- SSE：实时通知未读消息
- LangChain：大模型调用和 RAG 框架
- LangSmith：LLM 链路可观测性与追踪平台
- OpenTelemetry：跨服务与网关的分布式链路追踪，统一上报 OTLP
- Grafana Tempo：分布式链路（Trace）存储与查询
- Grafana Loki：日志聚合存储
- Promtail：日志采集与 `trace_id` 提取
- Prometheus：抓取四个服务的运行指标
- Grafana：日志、链路与指标的统一查询面板，支持 Loki 与 Tempo 互跳

### 第三方服务

- [阿里云百炼平台](https://bailian.console.aliyun.com/)
- [Close AI](https://platform.closeai-asia.com/dashboard)
- [阿里云 OSS](https://oss.console.aliyun.com/overview)
- [阿里云号码认证服务](https://help.aliyun.com/zh/dypnsapi/)（短信验证码生成与发送）
- [QQ 邮箱 SMTP](https://service.mail.qq.com/)（验证码邮件发送）
- [GitHub OAuth](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)（GitHub 第三方登录/注册）
- [Google OAuth](https://developers.google.com/identity/protocols/oauth2)（Google 第三方登录/注册）
- [微信小程序](https://developers.weixin.qq.com/miniprogram/)（小程序登录、扫码登录与小程序码）
- [微信开放平台](https://open.weixin.qq.com/)（UnionID 与多端账号打通）
- [LangSmith](https://smith.langchain.com/)（LLM 链路可观测性平台）

## 环境准备与部署

### 环境要求

- Java 17+
- Maven 3.6+
- Gradle 9.3+(可选，但推荐用于 Java 项目构建)
- Go 1.24+
- Node.js 20+
- Bun 1.2+(可选)
- Python 3.12+
- uv 0.9+(可选)
- MySQL 8.0+
- PostgreSQL + pgvector 15.4+
- MongoDB 5.0+
- Neo4j 5.x+
- ElasticSearch 7.12.1+
- Redis 6.0+
- RabbitMQ 3.8+
- ClickHouse 21.8+(可选)

### 环境设置

> **提示**: 推荐使用 `setup.sh` 配置脚本自动完成以下所有安装步骤。
>
> 如果需要手动配置，可以按照下面的步骤逐个模块进行。

#### Spring 部分

```bash
cd spring # 进入文件夹
mvn clean install # 下载依赖
```

#### GoZero 部分

```bash
cd gozero/app # 进入文件夹
go mod tidy # 安装依赖
go install github.com/zeromicro/go-zero/tools/goctl@latest # 安装 goctl 代码生成工具
```

#### NestJS 部分

```bash
cd nestjs # 进入文件夹
npm install # 安装npm包
bun install # 或者使用bun安装
```

#### FastAPI 部分

```bash
# 使用 uv 进行项目管理（推荐，默认同步包含 dev 开发依赖组）
cd fastapi
# 配置 uv 虚拟环境
uv venv --python 3.12 # 创建虚拟环境时指定 Python
# 激活虚拟环境
source .venv/bin/activate
# 同步依赖（默认包含 pytest/ruff/pyright 等 dev 组开发依赖，可以使用国内镜像）
uv sync
```

> 依赖清单同步：`requirements.txt` 由 `uv.lock` 导出，仅包含生产依赖的精确锁定版本（不含 pytest 等 dev 依赖），供 Docker 镜像与发布包使用。修改 `pyproject.toml` 依赖后执行 `python script/exportRequirements.py` 一键更新，不要手工修改 `requirements.txt`。

> 项目使用 uv 进行依赖管理，配置文件为 `pyproject.toml`。镜像源配置在 `~/.config/uv/uv.toml`，内容如下

```toml
[[index]]
name = "aliyun"
url = "https://mirrors.aliyun.com/pypi/simple"
default = true
```

### 环境配置脚本

为了简化项目初始化过程，我们提供了自动化配置脚本 `scripts/dev/setup.sh`，可以自动检测环境、安装依赖并配置所有模块。

#### Linux/macOS 使用方式

```bash
# 1. 使用便捷脚本调用（推荐）
./mix setup

# 或直接调用
./scripts/dev/setup.sh
```

#### 交互式配置

运行脚本后会出现以下交互界面：

```bash
# 根据提示选择要配置的模块
# 选项:
# 1) Spring      - 配置 SpringBoot 服务
# 2) GoZero      - 配置 GoZero 服务
# 3) NestJS      - 配置 NestJS 服务
# 4) FastAPI     - 配置 FastAPI 服务
# 5) 全部        - 配置所有模块
```

#### 脚本功能特性

1. **环境检查**
   - 自动检测 Python、Go、Java、Node.js 等必要工具的安装状态和版本
   - 如果缺少必要工具会给出明确提示

2. **系统依赖管理**（仅 FastAPI 模块需要）
   - 自动检测并安装 PostgreSQL 开发库（`libpq-dev`）
   - 自动安装编译工具（`build-essential`、`python3-dev`）
   - 支持多种 Linux 发行版（Ubuntu/Debian、CentOS/RHEL、Fedora、Arch）

3. **模块化安装**
   - 支持选择性安装特定模块或全部安装
   - 每个模块独立配置，互不影响

4. **智能判断**
   - Spring: 自动检测是否有全局 Gradle 和 Maven，优先使用 Gradle（若两者都存在）；同时安装两者的依赖以确保完整性
   - Gateway: 通过 Docker Compose 运行 Apache APISIX，无需 Java 构建工具
   - GoZero: 自动安装 goctl（API/ORM 代码生成工具、API-First 方式代码生成和 Swagger 文档生成工具）
   - FastAPI: 自动安装 uv 并自动创建 uv 虚拟环境并使用阿里镜像源加速安装

5. **目录自动创建**

- 自动创建 logs 目录（spring、gozero、nestjs、fastapi）
- 自动创建 static 目录（pic、excel、word）

#### 脚本执行流程

```bash
./mix setup
```

执行后将按以下流程进行：

1. **检测操作系统** - 识别当前 Linux 发行版
2. **检查环境** - 验证必要工具（Python、Go、Java、Node.js、npm）
3. **创建目录** - 自动创建日志和静态文件目录
4. **选择模块** - 交互式选择要配置的模块
5. **安装依赖** - 根据选择自动安装各模块依赖
6. **完成提示** - 显示后续配置步骤

#### 注意事项

- **首次运行**: 建议首次配置时选择"全部"选项，确保所有依赖都正确安装
- **系统权限**: 安装系统依赖时可能需要 sudo 权限
- **网络要求**:
  - Go 模块需要访问 GitHub 和 Go 代理
  - Python 使用 uv 配置项目环境，使用阿里镜像源，国内访问速度较快
  - npm 使用默认源，建议配置国内镜像（如淘宝镜像）
- **虚拟环境**: FastAPI 会使用 uv 自动创建虚拟环境（venv），无需手动创建

#### 配置完成后

脚本执行完成后，还需要：

1. **配置各服务的环境变量文件**（见下方"环境变量配置文件"章节，先参考 `.env.example` 生成本地 `.env`，Docker 则使用 `.env.docker`）
2. **启动基础服务**（MySQL、PostgreSQL、Redis、MongoDB、ElasticSearch、RabbitMQ、Nacos、ClickHouse、Neo4j），推荐直接执行 `./mix docker-services up`：会自动创建全部容器、读取根目录 `.env` 中的账号密码，并完成 ES IK 分词器的安装与验证
3. **使用运行脚本启动服务**（见"运行脚本配置"章节）

### Docker 基础中间件容器部署

项目提供了基础依赖容器部署脚本，用于快速创建和管理 MySQL、PostgreSQL、Redis、MongoDB、ElasticSearch、Nacos、RabbitMQ 和 Neo4j 等服务，供下方微服务部署使用。

#### 基础容器部署命令

`mix docker-services` 用于创建、启动、查看和清理基础中间件容器；下面的 `Docker 容器部署` 章节才是应用服务编排内容。

```bash
# 创建所有容器
./mix docker-services up

# 查看容器状态
./mix docker-services status

# 查看容器日志
./mix docker-services logs <service>

# 停止所有容器
./mix docker-services stop

# 删除所有容器
./mix docker-services delete

# 显示帮助信息
./mix docker-services help
```

#### 创建的容器服务

脚本会自动创建以下 Docker 容器（账号密码可在项目根目录 `.env` 中自定义，参考根目录 `.env.example`）：

| 服务              | 端口        | 用户名   | 默认密码 | 说明                                 |
| ----------------- | ----------- | -------- | -------- | ------------------------------------ |
| **MySQL**         | 3306        | root     | 123456   | 关系型数据库                         |
| **PostgreSQL**    | 5432        | postgres | 123456   | 向量数据库(含 pgvector)              |
| **Redis**         | 6379        | -        | 123456   | 缓存服务                             |
| **MongoDB**       | 27017       | root     | 123456   | 非关系型数据库                       |
| **ElasticSearch** | 9200, 9300  | elastic  | 123456   | 搜索引擎(7.12.1，自动安装 IK 分词器) |
| **Nacos**         | 8848, 9848  | -        | -        | 服务发现（未开启鉴权）               |
| **ClickHouse**    | 8123, 9002  | hcsy     | 123456   | 大数据分析数据库                     |
| **RabbitMQ**      | 5672, 15672 | hcsy     | 123456   | 消息队列(管理界面 15672)             |
| **Neo4j**         | 7474, 7687  | neo4j    | 12345678 | 知识图谱数据库                       |

#### 自定义账号密码配置

先复制示例文件，再按需修改；脚本会优先读取根目录 `.env` 中的变量，未设置时使用上表默认值：

```bash
cp .env.example .env
```

```bash
# ===== MySQL =====
MYSQL_ROOT_PASSWORD=你的MySQL密码      # 用户名固定为 root

# ===== PostgreSQL =====
POSTGRES_USER=postgres                # 修改后需同步修改 fastapi/.env 中的 DB_POSTGRES_USER
POSTGRES_PASSWORD=你的PostgreSQL密码
POSTGRES_DB=demo                      # 容器启动时创建的初始库名，需与 fastapi/.env 中的 DB_POSTGRES_DATABASE 一致

# ===== Redis =====
REDIS_PASSWORD=你的Redis密码

# ===== ElasticSearch =====
ES_VERSION=7.12.1                     # 同时决定镜像与 IK 分词器插件版本
ES_IK_ENABLED=true                    # 是否在 up 时自动安装 IK 分词器
ES_IK_OFFLINE=false                   # 是否强制使用离线插件包
ES_IK_OFFLINE_ZIP=/opt/packages/elasticsearch-analysis-ik-7.12.1.zip   # 离线包绝对路径
ES_SECURITY_ENABLED=true              # 开启 X-Pack 账号密码认证
ES_PASSWORD=你的ES密码                 # 内置超级用户为 elastic
# ES_HEAP_SIZE=256m                   # 可选，内存不足时调大

# ===== MongoDB =====
MONGO_USER=root
MONGO_PASSWORD=你的MongoDB密码

# ===== ClickHouse =====
CLICKHOUSE_USER=hcsy
CLICKHOUSE_PASSWORD=你的ClickHouse密码

# ===== RabbitMQ =====
RABBITMQ_USER=hcsy
RABBITMQ_PASSWORD=你的RabbitMQ密码

# ===== Neo4j =====
# 容器账号；应用侧连接变量在各服务 .env 中（FastAPI 为 DB_NEO4J_URI / DB_NEO4J_USER / DB_NEO4J_PASSWORD）
NEO4J_USER=neo4j
NEO4J_PASSWORD=你的Neo4j密码

# ===== 兼容变量（可选） =====
# 旧配置中的公共密码，未单独设置 MYSQL_ROOT_PASSWORD / POSTGRES_PASSWORD 时作为其回退值
# DB_PASSWORD=你的数据库密码
```

> 容器已存在时修改 `.env` 不会自动生效，需先执行 `./mix docker-services delete` 再 `up`。
> 修改用户名（`POSTGRES_USER`、`MONGO_USER`、`CLICKHOUSE_USER`、`RABBITMQ_USER`、`NEO4J_USER`）后，
> 还需同步修改各服务 `.env` 中的对应用户名（FastAPI 为 `DB_NEO4J_USER`），否则服务无法连接。

#### ElasticSearch IK 分词器

GoZero 文章搜索的索引映射使用 `ik_smart` 分词器（见 `gozero/app/common/constants/scripts.go`），缺少插件时索引创建会失败，因此 `docker-services up` 会自动完成以下步骤：

1. ES 启动前把 IK 插件装入 `es-plugins` 共享卷（已安装则跳过），首次启动即加载，无需重启
2. 等待 ES 就绪（开启认证时自动携带 `elastic` 账号）
3. 调用 `_analyze` 用 `ik_smart` 验证分词可用，未通过时打印手动安装命令

服务器无外网时，在根目录 `.env` 中指定离线包路径即可离线安装：

```bash
ES_IK_OFFLINE=true
ES_IK_OFFLINE_ZIP=/opt/packages/elasticsearch-analysis-ik-7.12.1.zip
```

`ES_IK_OFFLINE=false`（默认）时也会优先使用已配置的离线包，安装失败再回退在线下载地址；
在线地址依次为 `release.infinilabs.com` 与 `get.infini.cloud`，离线包版本必须与 `ES_VERSION` 一致。

#### 数据持久化目录

| 服务          | 宿主机目录                                                       |
| ------------- | ---------------------------------------------------------------- |
| MySQL         | `~/mysql/data`, `~/mysql/conf`, `~/mysql/init`                   |
| PostgreSQL    | `~/pgdata`                                                       |
| Redis         | `~/redis_data`                                                   |
| MongoDB       | `~/mongo_data`                                                   |
| ClickHouse    | `~/clickhouse/data`, `~/clickhouse/logs`                         |
| ElasticSearch | Docker Volume:`es-data`, `es-plugins`                            |
| RabbitMQ      | Docker Volume:`mq-plugins`                                       |
| Neo4j         | `~/neo4j/data`, `~/neo4j/conf`, `~/neo4j/logs`, `~/neo4j/import` |

#### 注意事项

- **首次创建**: 首次执行 `docker-services up` 时会自动创建 Docker 网络 `hcsy` 和所有数据持久化目录
- **数据持久化**: 所有容器的数据都会持久化到宿主机目录
- **账号密码**: 生产环境请先复制根目录 `.env.example` 为 `.env` 并修改默认值，`up` 时脚本会提示仍在使用默认值的变量
- **ElasticSearch**: IK 分词器在容器启动前自动安装、启动后自动验证；无外网环境用 `ES_IK_OFFLINE_ZIP` 指定离线包
- **ClickHouse**: 端口 9002 映射到容器内 9000（避免与其他服务冲突），需设置 `ulimit nofile=262144`
- **Nacos**: 自动生成 `nacos/custom.env` 配置文件，MySQL 密码与 `MYSQL_ROOT_PASSWORD` 同步；默认未开启鉴权
- **权限问题**: 如果遇到权限错误，可能需要使用 `sudo` 或将用户加入 docker 组
- **Neo4j**: 默认用户为 `neo4j`，默认密码为 `12345678`，Browser 地址为 `http://localhost:7474`，Bolt 地址为 `bolt://localhost:7687`
- **应用侧配置**: 根目录 `.env` 只作用于基础容器，四个服务连接数据库的变量名不同，需在各服务目录的 `.env` / `.env.docker` 中单独配置（见"环境变量配置文件"章节）
- 如果有额外创建的组件，按照个人的配置改动配置文件

### 编译和运行项目

> 每个服务都可以独立运行：

#### Spring 服务

**使用 Maven 运行**：

```bash
# 运行Spring服务
cd spring
mvn clean install # 构建项目
mvn spring-boot:run # 启动项目

```

**使用 Gradle 运行（可选）**：

```bash
# 运行Spring服务
cd spring
gradle bootRun # 启动项目

```

#### APISIX 网关

```bash
cd gateway
docker compose up -d

# 健康检查
curl http://localhost:8080/healthz

# 网关聚合后的 Swagger UI
# http://localhost:8080/swagger-ui/

# 查看网关日志
docker compose logs -f gateway

# 停止网关
docker compose down
```

#### GoZero 服务

```bash
# 运行 GoZero 服务
cd gozero/app
go build -o bin/gozero main.go # 构建项目
go run main.go # 运行项目
```

#### NestJS 服务

**使用 npm 运行**：

```bash
# 运行NestJS服务
cd nestjs
npm run node:start # npm development 模式运行
npm run node:start:dev # npm watch 模式运行
npm run node:start:debug # npm debug 模式运行
npm run node:start:prod # npm production 模式运行
```

**使用 bun 运行**：

```bash
cd nestjs
npm run bun:start # bun 运行
npm run bun:dev # bun watch 模式运行
npm run bun:prod # bun production 模式运行
```

#### FastAPI 服务

**使用 venv 运行**：

```bash
# 运行FastAPI服务
cd fastapi
source venv/bin/activate # 激活虚拟环境
python main.py
```

**使用 uv 运行**：

```bash
# 运行FastAPI服务
cd fastapi
uv run python main.py

# 或指定 Python 版本
uv run --python 3.12 python main.py
```

### 测试说明

本项目按服务拆分测试代码，各服务的测试入口和运行方式如下。

#### 使用 mix 快速运行

根目录提供统一的单元测试命令。默认运行 Spring、GoZero、NestJS 和 FastAPI 的全部测试：

```bash
./mix test
```

也可以只运行指定服务：

```bash
./mix test nestjs
./mix test gozero fastapi
```

需要生成覆盖率报告时使用 `./mix coverage`，默认同样运行四个服务，可指定服务：

```bash
./mix coverage
./mix coverage spring fastapi
```

NestJS 优先使用 Bun 测试运行器；FastAPI 优先使用 uv，未安装时回退到本地 pytest。FastAPI 测试命令会自动设置 `PYTHONPATH`，无需手动配置模块路径。

#### 测试运行方式

1. Spring

```bash
cd spring
mvn test
```

只运行某个测试：

```bash
cd spring
mvn -Dtest=InternalTokenUtilTest test
```

2. GoZero

```bash
cd gozero/app
go test ./...
```

只运行某个测试：

```bash
cd gozero/app
go test ./common/utils -run 'TestGenerateInternalToken|TestValidateInternalToken' -v
```

3. NestJS Jest 测试

```bash
cd nestjs
npm test
```

只运行某个测试：

```bash
cd nestjs
npx jest src/common/utils/internalToken.util.spec.ts
```

4. FastAPI

```bash
cd fastapi
pytest
```

只运行某个测试：

```bash
cd fastapi
pytest tests/core/auth/test_internal_token.py
```

#### 测试代码规范

1. **Spring**：测试文件放在 `spring/src/test/java` 下，命名建议使用 `*Test.java`。
2. **GoZero**：测试文件放在同包目录下，命名使用 `_test.go`，测试函数使用 `TestXxx`。
3. **NestJS**：测试文件放在 `nestjs/src` 下，命名使用 `*.spec.ts`，默认使用 Jest。
4. **FastAPI**：测试文件放在 `fastapi/tests` 下，命名使用 `test_*.py`，默认使用 pytest。
5. **其他说明**：生成测试参数可以写死在代码中，但是敏感信息的参数建议使用环境变量提供。

#### 测试覆盖率（./mix coverage）

`./mix coverage [service...]` 在运行单元测试的同时生成覆盖率报告并校验覆盖率门禁（底层 `scripts/quality/coverage.sh` 与 `scripts/quality/coverage-gate.py`，省略服务名时统计 spring、gozero、nestjs、fastapi），脚本整体退出码：`0` 全部通过、`1` 测试失败或覆盖率未达标、`2` 有服务因工具缺失被跳过（`CI_STRICT=1` 时跳过按失败返回 `1`；与 `./mix test` 本地跳过返回 `0` 不同，`./mix coverage` 本地跳过返回 `2`，避免未验证覆盖率却拿到退出码 0）。门禁默认要求**行/语句覆盖率不低于 80%、分支覆盖率不低于 70%**（GoZero 语句覆盖率来自 Go 原生 `go cover`，分支覆盖率通过第三方工具 `go-bcov` 从 coverage profile 与 AST 计算 `if`/基础 `switch` 分支），阈值可通过 `COVERAGE_MIN_LINE` / `COVERAGE_MIN_BRANCH` 临时调整；未达标时命令以非 0 退出，CI 的 quality job 会直接阻断。**报告清理规则**：每次运行都会重新生成报告，本地四个服务在算完覆盖率后**统一自动删除**覆盖率报告目录（无论门禁通过或未通过；Spring `target/site/jacoco`、GoZero `gozero/app/coverage/`、NestJS `coverage/`、FastAPI `coverage/`），不在磁盘残留。CI 环境（`CI_STRICT=1` 或 `CI=true`）保留报告给 `upload-artifact` 上传；本地排查想看 HTML 缺失行时可设置 `COVERAGE_KEEP_REPORT=1` 保留报告。本地使用 GoZero 分支覆盖率需先安装插件：`go install github.com/alx99/go-bcov@v1.0.4`。

| 服务    | 工具                                            | 覆盖率口径                         | 报告产物                                                                                                                                                               |
| ------- | ----------------------------------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Spring  | JaCoCo Maven Plugin（配置在 `spring/pom.xml`）  | 行 + 分支                          | `spring/target/site/jacoco/index.html`、`jacoco.xml`                                                                                                                   |
| GoZero  | Go 内置 `cover` + `go-bcov`（第三方）           | 语句覆盖 + `if`/基础 `switch` 分支 | `gozero/app/coverage/index.html`、`coverage.out`、`coverage-branch.xml`、`coverage.xml`（Cobertura，供 `diff-cover` 使用），全部统一放在 `gozero/app/coverage/` 目录内 |
| NestJS  | Jest 内置 Istanbul                              | 语句 + 分支 + 函数                 | `nestjs/coverage/index.html`、`coverage-final.json`、`cobertura-coverage.xml`                                                                                          |
| FastAPI | pytest-cov（dev 依赖，配置在 `pyproject.toml`） | 行 + 分支（`--cov-branch`）        | 终端缺失行报告、`fastapi/coverage/index.html`、`fastapi/coverage/coverage.xml`（统一放在 `fastapi/coverage/` 目录内）                                                  |

排除项与统计目标：

- Spring：`spring/pom.xml` 的 JaCoCo `excludes` 排除 `com/hcsy/spring/entity/**`、`com/hcsy/spring/common/constants/**`、`Main.class`
- GoZero：`coverage-gate.py` 统计 `gozero/app/coverage/coverage.out` 时排除 goctl 生成/脚手架文件（`Code generated by goctl` / `Code scaffolded by goctl`，含 `internal/handler/**`、`*_gen.go`、`internal/config/config.go`、`routes.go`、`types.go`）、`main.go`、`common/constants/**` 与 `testkit` 测试辅助包；同一份过滤后的 profile 交给 `go-bcov` 生成 `coverage-branch.xml` 并转成 Cobertura 行覆盖 XML `gozero/app/coverage/coverage.xml`（中间临时过滤文件也放在该目录并算完即删，不在 `gozero/app/` 根目录散落文件）；控制台只打印与门禁一致的过滤后行/语句和分支覆盖率，不再单独打印未过滤的 `go tool cover` 合计值
- NestJS：`nestjs/package.json` 的 `jest.collectCoverageFrom` 排除 `*.spec.ts`、`*.d.ts`、`main.ts`、`app/**`、`script/**`、`**/dto/**`
- FastAPI：`fastapi/pyproject.toml` 的 `[tool.coverage.run]` 排除 `app/internal/models/*`、`app/internal/schemas/*`、`app/**/__init__.py`、`app/main.py`、`app/lifespan.py`
- 报告有效性 fail-closed：JaCoCo / Cobertura / Go profile 解析出的可统计行（或过滤后可统计语句）数为 0 时视为报告为空或格式异常，门禁按失败返回 1，不按 100% 放行（分支数为 0 仍按 100% 计）
- GoZero 分支口径边界：`go-bcov` 只统计 `if` 与基础 `switch`，不区分 `&&`/`||` 短路操作数，也不统计类型 switch（`switch x.(type)`）、`select` 与循环分支，与其他三语言的分支覆盖率口径不完全等价
- 可选增量覆盖率门禁：默认只校验全仓阈值；显式设置环境变量 `COVERAGE_DIFF_BASE`（如 `origin/prod`）时，在全仓门禁通过后额外调用本地 `diff-cover` 校验相对目标分支的新增行覆盖率（阈值取 `COVERAGE_MIN_LINE`，`diff-cover` 只按行统计）：
  ```bash
  # 需先安装 diff-cover（如 uv tool install diff-cover 或 pipx install diff-cover），并确保 origin/prod 引用存在
  COVERAGE_DIFF_BASE=origin/prod ./mix coverage spring
  ```
  显式开启后未安装 `diff-cover` 会报错返回 1，不静默跳过；CI 若要开启需把 `actions/checkout` 配为 `fetch-depth: 0` 并确保目标分支引用可用，默认 CI 不开启以保持全仓硬门禁口径。单独手动跑 `diff-cover` 时四个服务分别消费：Spring `spring/target/site/jacoco/jacoco.xml`、NestJS `nestjs/coverage/cobertura-coverage.xml`、FastAPI `fastapi/coverage/coverage.xml`、GoZero `gozero/app/coverage/coverage.xml`
- FastAPI 启动加速：`coverage.sh` 会在 pytest-cov 启动前预加载 `jieba` 的数据子模块（`jieba`、`jieba.analyse`、`jieba.posseg`、`jieba.finalseg`），否则数万行字典在 coverage tracing 下导入会从约 1 秒膨胀到数分钟；请统一用 `./mix coverage fastapi`（约 30 到 40 秒），直接 `uv run pytest --cov=app` 未预加载仍会明显变慢
- 目标口径见规范：全仓行/语句覆盖率不低于 80%、分支覆盖率不低于 70%（权限/认证/重试/幂等/状态迁移的行与分支不低于 90% 仍作为编写测试的质量目标）
- CI 的 `quality` job 按 `lint.sh → compile.sh → coverage.sh` 顺序执行：`coverage.sh` 内部已完整运行全量单元测试并在测试失败时非零退出，不再重复执行 `test.sh`；`go-bcov` 固定按 `GO_BCOV_VERSION` 安装，拉不到固定版本直接失败且不回退 `@latest`（重跑 CI 即可）；覆盖率未达阈值直接失败，并上传 `coverage-<service>` 工件（始终上传，保留 7 天）

### 运行脚本配置

所有运行脚本已按用途组织到 `scripts/` 的各子目录中，便于项目管理和维护。

#### 快速启动（推荐）

##### Linux/macOS

```bash
# 查看帮助信息
./mix help

# ===== 开发环境 =====
# 使用多窗格 tmux 布局启动所有服务（推荐用于开发调试）
./mix dev multi

# 使用顺序窗口模式启动所有服务
./mix dev seq

# 停止所有 tmux 服务
./mix dev stop

# ===== Seq 模式下使用指定构建工具启动服务 =====
# 使用 Gradle 构建并启动 Java 服务（推荐，更快）
./mix dev seq --java-build gradle

# 使用 Maven 构建并启动 Java 服务
./mix dev seq --java-build maven

# 使用 Bun 启动 NestJS 服务（推荐，比 npm 快）
./mix dev seq --node-runtime bun

# 使用 npm 启动 NestJS 服务
./mix dev seq --node-runtime npm

# 使用 UV 启动 FastAPI 服务（推荐，比 python 快）
./mix dev seq --python-runtime uv

# 使用 Python 启动 FastAPI 服务
./mix dev seq --python-runtime python

# 交互式模式：让用户选择构建工具
./mix dev seq -i

# ===== 文档生成与同步 =====
# 离线生成四个服务的静态 OpenAPI 文档（输出到各服务 docs/，不启动服务）
./mix swag

# 只生成指定服务
./mix swag spring gozero

# 只读校验静态产物与 Apifox 基线是否与当前代码一致（重新生成后比对再恢复，不修改仓库文件）
./mix swag-check

# 只校验指定服务
./mix swag-check spring gozero

# 校验四服务内部 Client 的路由和方法仍存在于下游 OpenAPI
./mix client-contracts

# 将接口文档与 README 一并同步到 Apifox（需先在根目录 .env 配置令牌与项目 ID）
./mix apifox

# 只同步接口文档，跳过 README
./mix apifox --no-readme

# 只校验产物与配置，不发起导入请求
./mix apifox --dry-run

# 将根目录 proto/ 的 gRPC 契约作为原生 gRPC 接口同步到 Apifox（独立于 HTTP OpenAPI 通道）
./mix apifox --grpc

# 只离线解析校验 proto 的 CustomSpec，不访问 Apifox
./mix apifox --grpc --dry-run

# 将 README 同步到 Apifox 指定 Markdown 文档（走 Apifox CLI，需先安装 apifox-cli）
./mix apifox-readme

# 首次没有目标文档时创建，脚本会打印新文档 ID 供回填 .env
./mix apifox-readme --create

# 只生成并校验文档内容，不写入 Apifox
./mix apifox-readme --dry-run

# ===== GoZero 代码生成 =====
# 生成 GoZero API 代码（默认使用 gozero/template 模板）
./mix goctl-api

# 生成 API 代码并同步生成 Swagger/OpenAPI
./mix goctl-api -s

# ORM 默认是 dry-run，只打印将要执行的 goctl 命令
./mix goctl-orm

# 真正生成 ORM 代码
./mix goctl-orm -s

# 只生成指定 SQL 文件
./mix goctl-orm -s -pattern user.sql

# ===== 代码检查与格式化 =====
# 检查全部服务（spring、gozero、nestjs、fastapi）的代码规范
./mix lint

# 只检查指定服务
./mix lint spring nestjs

# 校验四服务内部 Client 的路由和方法与下游 OpenAPI 一致（只读）
./mix client-contracts

# 格式化全部服务
./mix format

# 只格式化指定服务
./mix format gozero fastapi

# 运行全部服务的单元测试
./mix test

# 运行指定服务的单元测试
./mix test spring gozero

# 运行全部服务的单元测试并生成覆盖率报告
./mix coverage

# 统计指定服务的覆盖率
./mix coverage spring fastapi

# 验证全部服务能否编译通过（只编译，不产出打包目录）
./mix compile

# 只验证指定服务的编译
./mix compile spring fastapi

# ===== Agent 技能包同步 =====
# 把 skills/mix-web-demo 同步到本机已存在的用户级 Agent 技能目录
./mix skills

# 只列出目标清单与检测结果，不同步
./mix skills --list

# 预览将要执行的动作，不写文件
./mix skills --dry-run

# ===== Docker 容器环境 =====
# 构建并启动所有微服务容器
./mix docker up

# 构建并启动特定服务容器
./mix docker up spring gozero

# 仅构建业务服务镜像
./mix docker build spring gozero nestjs fastapi

# 推送业务服务镜像到远程仓库
./mix docker push --prefix docker.io/yourname spring gozero nestjs fastapi

# 推送指定服务镜像到远程仓库
./mix docker push --prefix registry.example.com/team --tag v1.0.0 spring gozero

# 查看容器状态
./mix docker status

# 查看容器日志
./mix docker logs spring

# 停止所有容器
./mix docker stop

# 仅用已有镜像启动容器（不重新构建）
./mix docker start

# 删除所有容器
./mix docker delete

# ===== 可观测性组件（Loki / Promtail / Prometheus / Grafana / Tempo / Collector）=====
# 独立启动观测栈并启用 OTel（默认采集根目录 logs/）
./mix observability start

# 切换到采集 dist/logs（配合 ./mix dist start 使用）
./mix observability start --dist

# 查看组件状态、采集配置与 OTel 开关
./mix observability status

# 查看组件日志（loki | promtail | prometheus | grafana | tempo | otel-collector）
./mix observability logs grafana
./mix observability logs tempo

# 停止组件并关闭 OTel（保留数据卷）
./mix observability stop

# 停止并删除容器与数据卷
./mix observability delete

# ===== 生产环境 =====
# 构建所有服务到 dist/ 目录
./mix dist build

# 启动所有已构建的服务（后台运行）
./mix dist start

# 启动指定的服务
./mix dist start spring gateway
./mix dist start fastapi gozero

# 查看已构建服务的运行状态
./mix dist status

# 查看指定服务的运行状态
./mix dist status spring gozero

# 重启所有已构建的服务
./mix dist restart

# 重启指定的服务
./mix dist restart fastapi
./mix dist restart spring gateway nestjs

# 停止所有已构建的服务
./mix dist stop

# 停止指定的服务
./mix dist stop spring fastapi

# 查看服务的最新日志（只支持查看单个服务）
./mix dist logs spring
./mix dist logs fastapi
./mix dist logs gozero
./mix dist logs gateway
```

**构建工具参数说明**：

- `--java-build gradle|maven`：选择 Spring 的 Java 构建工具
  - `maven`：使用 Maven（默认）
  - `gradle`：使用 Gradle（可选，构建更快）
  - 默认值：`maven`

- `--node-runtime bun|npm`：选择 Node.js 运行时（NestJS）
  - `bun`：使用 Bun（推荐，比 npm 快 4-8 倍）
  - `npm`：使用 npm（可选）
  - 默认值：`bun`（如果已安装）

- `--python-runtime uv|python`：选择 Python 运行时（FastAPI）
  - `uv`：使用 UV（推荐，更快且支持虚拟环境）
  - `python`：使用原生 Python（可选）
  - 默认值：`uv`（如果已安装）

- `-i`/`--interactive`：交互式模式，让用户选择每个服务的工具

##### Windows（Git Bash）

在 Git Bash 中执行，命令与 Linux/macOS 完全一致（仓库不再提供 PowerShell 脚本）：

```bash
# 启动所有服务
./mix dev seq

# 使用 Gradle 构建 Java 服务
./mix dev seq --java-build gradle
```

#### 直接调用脚本

如果需要直接调用 `scripts/` 子目录中的脚本：

##### Linux/macOS

```bash
# 启动服务（多窗格布局） - 使用 Gradle 构建
./scripts/dev/run_multi.sh

# 或指定构建工具参数（推荐）
./scripts/dev/run.sh --java-build gradle --node-runtime bun --python-runtime uv

# 启动服务（顺序窗口布局）
./scripts/dev/run.sh

# 交互式选择工具
./scripts/dev/run.sh -i

# 停止所有服务
./scripts/dev/stop.sh

# 构建所有服务
./scripts/build/build.sh

# 管理分布式部署的服务

# 启动所有服务或指定服务
./scripts/build/dist-control.sh start              # 启动所有
./scripts/build/dist-control.sh start spring gozero   # 启动指定

# 文档生成与同步
./scripts/docs/swag-init.sh                          # 生成四个服务的静态 OpenAPI 文档
./scripts/docs/swag-init.sh spring                   # 只生成指定服务
./scripts/docs/apifox-sync.sh                        # 同步全部服务到 Apifox
./scripts/docs/apifox-sync.sh spring --dry-run       # 只校验指定服务，不发起导入

# GoZero 代码生成
./scripts/codegen/goctl-api-init.sh
./scripts/codegen/goctl-orm-init.sh

# 参数会透传给 gozero/script/goctl 下的实际生成脚本
./scripts/codegen/goctl-api-init.sh -s
./scripts/codegen/goctl-orm-init.sh -s -pattern user.sql

# 停止所有服务或指定服务
./scripts/build/dist-control.sh stop               # 停止所有
./scripts/build/dist-control.sh stop fastapi       # 停止指定

# 查看所有服务状态或指定服务状态
./scripts/build/dist-control.sh status             # 查看所有
./scripts/build/dist-control.sh status spring      # 查看指定

# 重启所有服务或指定服务
./scripts/build/dist-control.sh restart            # 重启所有
./scripts/build/dist-control.sh restart nestjs     # 重启指定

# 查看单个服务的最新日志
./scripts/build/dist-control.sh logs spring
./scripts/build/dist-control.sh logs fastapi
```

**run.sh 脚本参数**：

| 参数                   | 选项               | 说明                                 |
| ---------------------- | ------------------ | ------------------------------------ |
| `--java-build`         | `gradle` / `maven` | Spring Java 构建工具，默认 maven     |
| `--node-runtime`       | `bun` / `npm`      | Node.js 运行时（NestJS），默认 bun   |
| `--python-runtime`     | `uv` / `python`    | Python 运行时（FastAPI），默认 uv    |
| `-i` / `--interactive` | 无                 | 交互式模式，提示用户选择各服务的工具 |
| `-h` / `--help`        | 无                 | 显示帮助信息                         |

示例：

```bash
# 使用 Maven 和 npm 启动
./scripts/dev/run.sh --java-build maven --node-runtime npm

# 使用 Python 启动 FastAPI
./scripts/dev/run.sh --python-runtime python

# 交互式选择
./scripts/dev/run.sh --interactive
```

##### Windows（Git Bash）

```bash
# 启动所有服务
./scripts/dev/run.sh
```

#### 脚本说明

Windows 统一使用 Git Bash 执行下列 bash 脚本，仓库不再提供 PowerShell 版本。

| 脚本                        | 位置                   | 功能                                                                                                                                                                                                                                                                                 | 适用系统                           |
| --------------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------- |
| `mix`                       | 项目根目录             | 便捷启动器，用于快速调用 scripts/ 下的脚本，含 `skeleton` 最小目录生成命令                                                                                                                                                                                                           | Linux/macOS                        |
| `skeleton.sh`               | scripts/tools/         | 生成仅含编排配置与四个服务 `.env.docker` 的最小可运行目录，不含源码与 yaml                                                                                                                                                                                                           | Linux/macOS                        |
| `run_multi.sh`              | scripts/dev/           | 使用 tmux 多窗格布局启动所有服务（推荐）                                                                                                                                                                                                                                             | Linux/macOS                        |
| `run.sh`                    | scripts/dev/           | 使用 tmux 顺序窗口模式启动所有服务                                                                                                                                                                                                                                                   | Linux/macOS                        |
| `stop.sh`                   | scripts/dev/           | 停止所有 tmux 服务                                                                                                                                                                                                                                                                   | Linux/macOS                        |
| `setup.sh`                  | scripts/dev/           | 环境初始化和依赖安装                                                                                                                                                                                                                                                                 | Linux/macOS                        |
| `build.sh`                  | scripts/build/         | 编译所有服务到 dist/ 目录                                                                                                                                                                                                                                                            | Linux/macOS                        |
| `dist-control.sh`           | scripts/build/         | 管理打包后的分布式服务（支持服务指定）                                                                                                                                                                                                                                               | Linux/macOS                        |
| `docker-services.sh`        | scripts/docker/        | 创建、启动、停止和清理基础中间件容器（读取根目录 `.env`，自动安装 ES IK 分词器）                                                                                                                                                                                                     | Linux/macOS                        |
| `docker-compose-up.sh`      | scripts/docker/        | 使用 Docker Compose 启动应用服务                                                                                                                                                                                                                                                     | Linux/macOS                        |
| `docker-compose-down.sh`    | scripts/docker/        | 使用 Docker Compose 停止应用服务                                                                                                                                                                                                                                                     | Linux/macOS                        |
| `build_and_run_services.sh` | scripts/docker/        | 构建并运行服务容器                                                                                                                                                                                                                                                                   | Linux/macOS                        |
| `docker-push-images.sh`     | scripts/docker/        | 将已构建的 Docker 镜像推送到远程仓库                                                                                                                                                                                                                                                 | Linux/macOS                        |
| `loki-control.sh`           | scripts/observability/ | 独立管理 Loki/Promtail/Prometheus/Grafana/Tempo/Collector 观测栈，并同步 dev/dist 的 OTel 开关                                                                                                                                                                                       | Linux/macOS                        |
| `otel-env.sh`               | scripts/observability/ | 为 dev/dist 启动的服务注入 OTel 环境变量（Spring 侧自动下载 Java Agent）                                                                                                                                                                                                             | Linux/macOS                        |
| `render-config.sh`          | gateway/apisix/        | 按 `APISIX_OTEL_ENABLED` 渲染网关配置后启动 APISIX                                                                                                                                                                                                                                   | 容器内                             |
| `gateway-cleanup.sh`        | scripts/gateway/       | 清理其他编排栈占用的网关容器，避免启动冲突                                                                                                                                                                                                                                           | Linux/macOS                        |
| `swag-init.sh`              | scripts/docs/          | 离线生成四个服务的静态 OpenAPI 文档（不启动服务、不依赖中间件）                                                                                                                                                                                                                      | Linux/macOS                        |
| `apifox-sync.sh`            | scripts/docs/          | 将各服务 docs/ 下的静态 OpenAPI 文档同步到 Apifox（读取根目录 `.env` 中的令牌）                                                                                                                                                                                                      | Linux/macOS                        |
| `apifox-check.sh`           | scripts/docs/          | 只读检查 Apifox 项目里接口与数据模型的引用完整性（导出项目快照后与现存模型比对）                                                                                                                                                                                                     | Linux/macOS                        |
| `apifox-schema-refs.py`     | scripts/docs/          | `apifox-check.sh` 与 `apifox-sync.sh` 自检共用的比对实现，可单独 `--check <快照> --models <清单>`                                                                                                                                                                                    | 有 Python 的环境                   |
| `apifox-readme-sync.sh`     | scripts/docs/          | 将根目录 README.md 同步到 Apifox 指定 Markdown 文档（走 Apifox CLI 的 doc create/update）                                                                                                                                                                                            | Linux/macOS                        |
| `apifox-grpc-sync.sh`       | scripts/docs/          | `apifox-grpc-sync.mjs` 的 bash 包装，供 `./mix apifox --grpc` 与 CI 统一调用                                                                                                                                                                                                         | Linux/macOS/Windows                |
| `apifox-grpc-sync.mjs`      | scripts/docs/          | 用 protobufjs 把根 `proto/` 构造为 CustomSpec，经 Apifox 原生 `project-data-sources` 导入为原生 gRPC 模块并回读自检（幂等 PUT/POST 与受控清理）                                                                                                                                      | 有 Node >= 20 与 nestjs 依赖的环境 |
| `apifox-graphql-sync.sh`    | scripts/docs/          | `apifox-graphql-sync.mjs` 的 bash 包装，供 `./mix apifox --graphql`、`./mix apifox-check --graphql` 与 CI 调用                                                                                                                                                                      | Linux/macOS/Windows                |
| `apifox-graphql-sync.mjs`   | scripts/docs/          | 读取 GraphQL 描述符与命名查询清单，把命名查询同步到 Apifox 顶层 `GraphQL` 目录，支持 `--dry-run`、`--check` 只读校验与 `--prune` 增量清理                                                                                                                                             | 有 Node >= 20 与 nestjs 依赖的环境 |
| `gen-proto.py`              | scripts/codegen/       | 直接扫描四服务 `docs/openapi.json` 中带 `/internal/` 路径的内部接口自动生成全部 18 个强类型 proto（含搜索域 5 个 RPC，不含仅供 HTTP 调度的 `/task/*`），已发布 RPC 命名与声明顺序从 proto 快照冻结，无需维护路由登记表，支持 `--check` 只读校验                                      | 有 Python 的环境                   |
| `gen-grpc.sh`               | scripts/codegen/       | 先执行 `gen-proto.py` 更新强类型 proto，再按 `grpc_usage.py` 扫描各服务源码实际使用状态自动裁剪生成 Go pb、Python 驼峰 pb/`.pyi`/grpc 桩、Spring 按 provider 拆分的描述符 `grpc/<provider>.protoset` 与 NestJS 按 provider 拆分的描述符模块 `grpcDescriptors.ts` + `grpcDescriptorModules/`（Swagger gRPC 调试描述符保持全量，不复制 `.proto` 镜像，支持 `--service <provider>`），生成代码提交进仓库并由 CI `docs-consistency` 检查 | Linux/macOS/Windows                |
| `gen-graphql.sh`            | scripts/codegen/       | 在 `gozero/app` 执行 gqlgen 生成 GoZero GraphQL 子图代码，生成产物提交进仓库并由 CI 的 GraphQL job 校验                                                                                                                                                                              | Linux/macOS/Windows                |
| `gen-graphql-supergraph.mjs` | scripts/codegen/      | 从四个子图 SDL 组合 Apollo Federation 超图，生成 NestJS 的 `supergraph.generated.ts` 与 Swagger 调试描述符 `gateway/swagger-ui/graphql-descriptors.json`，并校验命名查询清单与公开 schema 一致                                                                                         | 有 Node >= 20 与 nestjs 依赖的环境 |
| `goctl-api-init.sh`         | scripts/codegen/       | 生成 GoZero API 代码，参数透传给`genApi.sh`                                                                                                                                                                                                                                          | Linux/macOS                        |
| `goctl-orm-init.sh`         | scripts/codegen/       | 生成 GoZero ORM 代码，参数透传给`genOrm.sh`                                                                                                                                                                                                                                          | Linux/macOS                        |
| `checkGenerated.sh`         | gozero/script/goctl/   | 校验 goctl 生成产物是否被人工改动（按`gozero/template`重新生成后比对）                                                                                                                                                                                                               | Linux/macOS/Windows                |
| `lint.sh`                   | scripts/quality/       | 检查四个服务的代码规范（Spotless/golangci-lint/goctl api format/ESLint/Prettier/Ruff）                                                                                                                                                                                               | Linux/macOS                        |
| `format.sh`                 | scripts/quality/       | 格式化四个服务的代码（Spotless/golangci-lint/goctl api format/Prettier/Ruff）                                                                                                                                                                                                        | Linux/macOS                        |
| `test.sh`                   | scripts/quality/       | 运行四个服务的单元测试（支持指定服务）                                                                                                                                                                                                                                               | Linux/macOS                        |
| `coverage.sh`               | scripts/quality/       | 运行四个服务的单元测试、生成覆盖率报告并校验 80%/70% 覆盖率门禁（支持指定服务与 `COVERAGE_DIFF_BASE` 可选增量检查）                                                                                                                                                                  | Linux/macOS                        |
| `coverage-gate.py`          | scripts/quality/       | 解析四服务覆盖率报告执行行/分支门禁，并为 GoZero 生成 Cobertura XML（由 `coverage.sh` 调用）                                                                                                                                                                                         | 有 Python 的环境                   |
| `compile.sh`                | scripts/quality/       | 验证四个服务能否编译通过（只编译，不产出打包目录）                                                                                                                                                                                                                                   | Linux/macOS                        |
| `hooks-init.sh`             | scripts/tools/         | 启用/停用/查看仓库的版本化 Git 提交钩子（`.githooks/`）                                                                                                                                                                                                                              | Linux/macOS/Windows                |
| `skills-sync.sh`            | scripts/tools/         | 把 skills/ 下所有 mix-\* 技能镜像同步到本机已存在的 Agent 技能目录（读取 `skills-targets.conf`）                                                                                                                                                                                     | Linux/macOS/Windows                |

#### 服务名称

dist-control.sh 和 mix 支持以下服务名称：

- `spring` - SpringBoot 服务
- `gateway` - Apache APISIX 网关服务
- `fastapi` - FastAPI 服务
- `gozero` - GoZero 服务
- `nestjs` - NestJS 服务

如不指定服务名称，则对所有服务进行操作。

#### 注意事项

1. **tmux 依赖**：Linux/macOS 脚本依赖 `tmux`，请确保已安装
2. **执行权限**：Linux/macOS 脚本需要执行权限，可以通过 `chmod +x scripts/*/*.sh` 来设置
3. **相对路径**：所有脚本都使用相对路径，可以在任何目录下调用项目的脚本
4. **服务依赖**：启动前请确保 MySQL、PostgreSQL（含 pgvector）、Redis、MongoDB、ElasticSearch、RabbitMQ、Nacos、ClickHouse、Neo4j 等基础服务已运行
5. **logs 命令**：仅支持查看单个服务的日志，如需查看多个服务请依次调用

### 生产环境部署

本项目提供了统一的打包和部署脚本，可以一键打包所有微服务并统一管理。

**方法一：使用便捷脚本**

```bash
# 1. 一键打包所有服务
./mix dist build

# 2. 启动所有服务
./mix dist start

# 3. 查看服务状态
./mix dist status

# 4. 重启所有服务（代码更新后）
./mix dist restart

# 5. 停止所有服务
./mix dist stop
```

**方法二：直接调用脚本**

```bash
# 1. 一键打包所有服务
./scripts/build/build.sh

# 2. 启动所有服务
./scripts/build/dist-control.sh start

# 3. 查看服务状态
./scripts/build/dist-control.sh status

# 4. 重启所有服务
./scripts/build/dist-control.sh restart

# 5. 停止所有服务
./scripts/build/dist-control.sh stop
```

打包后的文件统一位于 `dist/` 目录，每个服务都包含配置文件、启动/停止脚本和日志文件。

#### 脚本说明

- **mix**（项目根目录）
  - 便捷启动器，用于快速调用 `scripts/` 下的脚本
  - `observability` 子命令用于启停可观测性组件（Loki/Promtail/Prometheus/Grafana/Tempo/Collector），并同步 dev/dist 的 OTel 开关；`obs` 为别名，旧名 `loki` 仍可用但不推荐
  - 支持开发环境和生产环境命令

- **scripts/build/build.sh**
  - 打包 Spring、FastAPI、GoZero、NestJS，并复制 APISIX 网关配置到 `dist/`
  - 将编译结果打包到 `dist/` 目录
  - 包含编译错误检查和日志输出
  - 打包 Spring 时按 `.otel/enabled` 标记决定是否启用链路追踪，下载 OpenTelemetry Java Agent 并复制到 `dist/spring/`，启动脚本按开关追加 `-javaagent`
  - 网关同样按该标记写入 `APISIX_OTEL_ENABLED`，由 `render-config.sh` 渲染出实际的 APISIX 配置

- **scripts/build/dist-control.sh**
  - 管理打包后的分布式服务
  - 支持的操作：`start`、`stop`、`status`、`restart`、`logs`

### Docker 容器部署

项目提供了完整的 Docker 支持，可以为每个微服务构建镜像并创建容器。

#### 微服务 Docker 快速开始

```bash
# 1. 构建并启动所有微服务容器
./mix docker up

# 2. 查看容器状态
./mix docker status

# 3. 查看特定服务的日志
./mix docker logs spring

# 4. 停止所有微服务容器
./mix docker stop
```

Spring、GoZero、NestJS 和 FastAPI 的 Docker 环境会优先读取各自目录下的 `.env.docker`，不会自动创建该文件。APISIX 网关不需要 `.env` 文件。

Docker 启动时会把所有应用容器接入同一个 `hcsy` 网络，容器间地址请使用服务名：

- `gateway` -> `9080` -> `8080`（容器内端口 9080，宿主机映射 8080）
- `spring` -> `8081`
- `gozero` -> `8082`
- `nestjs` -> `8083`
- `fastapi` -> `8084`

基础组件在同一网络中的服务名为：

- `mysql`
- `redis`
- `mongodb`
- `es`
- `nacos`
- `mq`
- `pgvector-db`
- `clickhouse`

#### 微服务容器说明

| 服务        | 端口 | 镜像名称                      | 容器名称（docker / compose）            | 技术栈           |
| ----------- | ---- | ----------------------------- | --------------------------------------- | ---------------- |
| **Gateway** | 8080 | `apache/apisix:3.11.0-debian` | `mix-gateway`（两套编排一致）           | Apache APISIX    |
| **Spring**  | 8081 | `mix-spring:latest`           | `mix-spring-container` / `mix-spring`   | Java 17 + Alpine |
| **GoZero**  | 8082 | `mix-gozero:latest`           | `mix-gozero-container` / `mix-gozero`   | Go 1.24 + Alpine |
| **NestJS**  | 8083 | `mix-nestjs:latest`           | `mix-nestjs-container` / `mix-nestjs`   | Node 20 + Alpine |
| **FastAPI** | 8084 | `mix-fastapi:latest`          | `mix-fastapi-container` / `mix-fastapi` | Python 3.12      |

#### 高级用法

```bash
# 仅构建特定服务的镜像
./mix docker build spring gozero

# 仅构建镜像，不启动容器
./scripts/docker/build_and_run_services.sh --build-only

# 手动启动容器时指定配置文件
docker run -d --name mix-spring-custom \
  --network hcsy \
  -p 8081:8081 \
  -v $(pwd)/spring/src/main/resources/application.yaml:/app/application.yaml \
  mix-spring:latest

# 查看容器日志
docker logs -f mix-spring-container

# 进入容器交互式终端
docker exec -it mix-spring-container bash

# 重启容器（应用新配置）
docker restart mix-spring-container
```

### Docker Compose 部署

根目录 `docker-compose.yml` 编排 5 个应用服务和可观测性组件：

- gateway（OTel 采样器由 `APISIX_OTEL_ENABLED` 渲染，compose 下固定启用）
- spring
- gozero
- nestjs
- fastapi
- otel-collector（接收 OTLP、脱敏后全量导出）
- tempo（Trace 存储）
- loki
- promtail
- prometheus（抓取四个服务的指标端点）
- grafana

第三方依赖（MySQL/PostgreSQL/Redis/MongoDB/ES/Nacos/RabbitMQ/ClickHouse/Neo4j）请继续使用现有启动脚本（如 `./scripts/docker/docker-services.sh`），并确保它们与同一 Docker 网络 `hcsy` 运行。

Spring、GoZero、NestJS 和 FastAPI 的应用镜像由 `mix` 脚本生成：

```bash
./mix docker build spring gozero nestjs fastapi
```

网关使用官方 `apache/apisix:3.11.0-debian` 镜像，由 `gateway/docker-compose.yml` 挂载 APISIX 配置启动，不需要构建或推送自定义网关镜像。

根 Compose 只使用已有的 `mix-*` 镜像。`./mix compose up` 会检查镜像，仅对缺失镜像调用 `./mix docker build`，然后启动 Compose，不会重复构建已有镜像。

根目录 `docker-compose.yml` 会挂载以下配置与日志目录：

- `gateway/apisix/config.yaml -> /usr/local/apisix/conf/config.yaml`
- `gateway/apisix/apisix.yaml -> /usr/local/apisix/conf/apisix.yaml.template`（启动时由 `render-config.sh` 渲染）
- `gateway/apisix/render-config.sh -> /usr/local/apisix/scripts/render-config.sh`
- `gateway/swagger-ui -> /usr/local/apisix/html/swagger-ui`
- `logs/gateway -> /usr/local/apisix/logs`
- `spring/src/main/resources/application.yaml -> /app/application.yaml`
- `gozero/app/etc -> /app/etc`
- `nestjs/src/config/application.yaml -> /app/dist/config/application.yaml`
- `fastapi/application.yaml -> /app/application.yaml`
- `logs/<service> -> /app/logs/<service>`
- `observability/otel-collector/otel-collector.yaml -> /etc/otel/config.yaml`
- `observability/tempo/tempo.yaml -> /etc/tempo/tempo.yaml`
- `observability/prometheus/prometheus.yml -> /etc/prometheus/prometheus.yml`
- `static/pic`, `static/excel`, `static/upload`, `static/word`

`static/` 下的四个目录是运行时可写数据目录，内容不随仓库发布：`pic` 存 FastAPI 词云输出图，`excel` 存导出表格，`upload` 存 multipart 上传文件，`word` 是 Word 模板的部署期覆盖位。Word 导出的默认模板唯一的来源是镜像内置的 `nestjs/src/assets/word/template.docx`（构建后位于 `dist/assets/word/`）；`static/word` 为空时导出会自动回退到该内置模板，需要替换模板时再通过 `FILES_WORD_PATH` 指向自定义目录。

此外，`observability/` 按组件分目录存放 Loki/Promtail/Grafana、Collector/Tempo 与 Prometheus 配置；日志由 Promtail 读取并写入 Loki，Span 经 Collector 脱敏后写入 Tempo，指标由 Prometheus 抓取。Loki、Tempo、Prometheus 与 Grafana 的数据均保存在 Compose 命名卷中。

`./scripts/docker/docker-compose-up.sh` 会自动创建运行所需的日志与静态目录；网关日志权限由 Compose 初始化容器处理。

通常直接执行 `./mix compose up` 即可；若要预先构建镜像，可使用 `./mix docker build`。

#### 前置要求

- **Docker**：>= 20.10
- **docker-compose**：或使用 `docker compose` (Docker CLI 集成)

#### 启动服务

```bash
# 启动依赖服务（如果尚未启动）
./scripts/docker/docker-services.sh

# 启动应用、网关与可观测性服务
./mix compose up
```

#### 停止服务

```bash
# 停止并删除容器，保留 Loki/Tempo/Prometheus/Grafana 数据卷
./mix compose down

# 连数据卷一起删除（日志、链路、指标历史全部清空）
./mix compose down --volumes
```

#### 状态查看

```bash
./mix compose status
```

#### 查看日志

```bash
./mix compose logs <service>
```

#### 手动命令（可选）

```bash
./mix docker build spring gozero nestjs fastapi
docker compose up -d
docker compose down          # 保留 loki-data / tempo-data / prometheus-data / grafana-data
docker compose down -v       # 需要彻底重置观测历史时才用
```

#### 文件说明

- `docker-compose.yml`：应用、网关和 OTel Collector/Tempo/Loki/Promtail/Prometheus/Grafana 编排；数据库、缓存与消息队列由基础服务脚本管理
- `scripts/docker/docker-compose-up.sh`：快速启动脚本
- `scripts/docker/docker-compose-down.sh`：快速停止脚本
- `scripts/docker/docker-services.sh`：创建和管理基础中间件容器，账号密码读取根目录 `.env`，并在 ES 启动前自动安装 IK 分词器
- `scripts/docker/build_and_run_services.sh`：构建并运行服务容器

#### 访问服务

Compose 部署只把网关与部分观测组件映射到宿主机，业务服务不暴露端口：

- APISIX Gateway: http://localhost:8080
- APISIX 健康检查: http://localhost:8080/healthz
- APISIX Swagger UI: http://localhost:8080/swagger-ui/
- Spring: http://localhost:8081(本地开发模式)
- GoZero: http://localhost:8082(本地开发模式)
- NestJS: http://localhost:8083(本地开发模式)
- FastAPI: http://localhost:8084(本地开发模式)
- Loki: http://localhost:3100
- Grafana: http://localhost:3000（已预置 Loki、Tempo 与 Prometheus 数据源，可在日志与链路间互跳）
- OTLP 接收端（仅容器网络内）: http://otel-collector:4318
- Prometheus: http://localhost:9090（容器内为 http://prometheus:9090）

Spring（8081）、GoZero（8082）、NestJS（8083）、FastAPI（8084）在 Compose 下只在 `hcsy` 容器网络内可达，容器之间通过服务名互访。下游服务无条件信任网关注入的 `X-User-Id`，收敛端口暴露是防止绕过网关伪造身份的前提，因此不要给业务服务补 `ports` 映射。

需要在宿主机直连业务服务时，使用 `./mix dev` 本地开发模式启动（各服务直接监听 8081-8084），或进入容器内调试。

#### 高级用法

```bash
# 查看某个服务实时日志
./mix compose logs spring

# 查看所有服务状态
./mix compose status

# 重启某个服务
docker compose restart spring

# 进入容器调试
sudo docker exec -it mix-spring /bin/bash

# 清理未用镜像与容器
docker system prune -af
```

### 基础服务组件初始化

#### 确保已安装并启动以下数据库服务：

- MySQL
- PostgreSQL
  - 需要安装 `pgvector`插件
- MongoDB
- Redis
- ElasticSearch
- RabbitMQ
- Nacos
- Neo4j

#### SQL 初始化脚本说明

项目的 SQL 初始化脚本已经统一迁移到根目录的 `db/` 目录下，按数据库类型拆分管理。

- `db/mysql/`：MySQL 建表脚本（只含表结构、约束与索引 DDL，不含预置业务数据），按服务拆分为子目录（spring/gozero/nestjs/fastapi），每个服务只管理自己的表，每个表独立一个 SQL 文件：
  - `spring/`：user、articles、category、sub_category、category_reference、comments、likes、collects、focus、notification_outbox、sync_event_outbox
  - `gozero/`：chat_messages、realtime_user_cursors、user_notifications、realtime_connections
  - `nestjs/`：user_table_settings、oss_object、download、oauth2、task、verification_code
  - `fastapi/`：ai_call、ai_history、ai_user_summary、ai_user_config、mcp_server_config
- `db/postgresql/`：PostgreSQL 扩展与向量索引脚本，`extensions.sql` 启用 `pgvector`，`vector_index.sql` 建向量 ANN 索引与 `cmetadata ->> 'article_id'` 表达式索引，不含建库语句
- `db/clickhouse/`：ClickHouse 初始化脚本，按数仓分层拆分为子目录（ods/dwd/dws/dim/ads），每个表独立一个 SQL 文件
- `db/mongodb/`：MongoDB 初始化脚本，主要用于集合和索引创建
- `db/es/`：Elasticsearch 初始化脚本，主要用于索引和映射创建
- `db/neo4j/`：Neo4j 初始化脚本，主要用于创建唯一约束

如果后续新增数据库初始化内容，也请继续放到 `db/` 下对应的数据库目录中，便于统一维护和查找。
`db/` 下只放表、扩展、索引、集合级别的脚本，`CREATE DATABASE` 与 `USE` 一律由使用方按需自行执行，不在脚本中写死库名，库名统一以各服务的数据库配置项为准。

#### MySQL 表创建

系统服务会自动创建，也可以先执行 `db/mysql/` 下的 SQL 脚本创建基础表结构。这些脚本不包含库前缀，`CREATE DATABASE` 由使用方按需自行执行（容器初始化目录 `~/mysql/init` 在仓库之外），库名以各服务的数据库配置项为准（Spring、NestJS、FastAPI 为 `DB_MYSQL_DATABASE`，GoZero 为 `DB_MYSQL_DBNAME`）。

GoZero 启动时会自动创建 `chat_messages`、`realtime_user_cursors`、`user_notifications`、`realtime_connections`，Spring 启动时会自动创建缺失的核心业务与 Outbox 表，FastAPI 启动时通过 `create_all` 补齐缺失表及其声明的索引；AI 用户与模型配置均不在启动时自动预置。存量库的补列、索引新增与数据回填由运维按环境手工执行，GoZero 的 goctl ORM 输入脚本维护在 `gozero/script/sql/`。

从文章专用 Outbox 升级时，先备份 `article_notification_outbox`，按互动通知方案第 3.2 节将文章字段回填为 JSON 并原地升级为 `notification_outbox`，核对数据后再通过 CI/CD 部署。最终建表结构见 [notification_outbox.sql](db/mysql/spring/notification_outbox.sql)。

#### PostgreSQL 表创建

LangChain 会自动创建，但需要先在目标库里执行 `db/postgresql/extensions.sql` 启用 `pgvector` 扩展。库本身由 `scripts/docker/docker-services.sh` 创建 `pgvector-db` 容器时按根目录 `.env` 的 `POSTGRES_DB`（默认 `demo`）初始化，需要与 FastAPI 的 `DB_POSTGRES_DATABASE` 保持一致，否则会因目标库不存在而连接失败；已有 `~/pgdata` 数据卷时初始库不会重建，需手动执行 `CREATE DATABASE`

#### MongoDB 表创建

集合为 `articlelogs`、`apilogs` 和 `logdeletions`，系统会自动创建，库名以 `DB_MONGODB_DATABASE` 配置项为准（默认 `demo`）；如需手动初始化索引，可执行 `db/mongodb/articlelogs.js`、`db/mongodb/apilogs.js` 与 `db/mongodb/logdeletions.js`

`logdeletions` 是日志删除墓碑：`apilogs` / `articlelogs` 的删除动作先写一条 `{logType, eventId, logCreatedAt}` 再真正删除，供数仓按游标拉取后清除 ClickHouse 中已删除的日志；`eventId + logType` 唯一索引保证重复删除幂等，`createdAt` 的 90 天 TTL 索引自动回收已同步的墓碑

#### ElasticSearch 索引创建

索引名为 `articles`，系统同步数据时会自动创建；如需手动初始化，可执行 `db/es/init.es`

索引映射使用 `ik_smart` 分词器，必须先装好 IK 分词器插件，否则索引创建会失败（`docker-services up` 已自动安装并验证，详见"Docker 基础中间件容器部署 - ElasticSearch IK 分词器"）。

#### ClickHouse 创建

需要先在 `db/clickhouse/` 下按数仓分层目录（`ods`、`dwd`、`dws`、`dim`、`ads`）依次执行单表建表脚本，脚本中不包含库前缀，执行前先切换到目标数据库（`CREATE DATABASE` 与 `USE` 由使用方按需自行执行）

数仓事实表（`dwd_*`、`dws_*`、`ads_user_day`）按月分区（`PARTITION BY toYYYYMM(...)`），ODS 贴源表、维度表与其余 ADS 表不分区。

#### Neo4j 初始化

Neo4j 用于知识图谱，默认数据库无需额外指定

FastAPI 的同步任务会自动创建约束并将 MySQL 业务数据同步为图结构。

可在 Neo4j Browser 中手动执行初始化脚本 `init.cypher`，也可以在首次执行同步任务时自动创建约束

### 环境变量配置文件

本项目按环境拆分配置文件：

- `.env.example`：示例文件，保留全部变量名，用于复制生成本地配置
- `.env`：本地开发使用的真实配置文件，不建议提交敏感值
- `.env.docker`：Docker 容器使用的环境变量文件，脚本会在容器启动时读取它
- **根目录 `.env.example` / `.env`**：基础中间件账号密码配置（供 `./mix docker-services` 创建容器时读取，详见"Docker 基础中间件容器部署"章节），以及 Apifox 文档同步参数（供 `./mix apifox` 读取，详见"Apifox 文档同步"章节）

所有配置值通过 `${VAR_NAME:default_value}` 的格式在 YAML 文件中引用。

`DOCKER_IMAGE_TAG` 由 `docker-compose.yml` 从根目录 `.env` 读取（shell 环境变量优先），但 `./mix docker push` 不读 `.env`，只认 `--tag` 参数或 shell 环境变量，未指定时固定推 `latest`。推送非默认 tag 可用 `./mix docker push --tag v1.0.0` 或 `DOCKER_IMAGE_TAG=v1.0.0 ./mix docker push`。

#### 各服务配置说明

各服务的具体环境变量请直接参考对应的 `.env.example`，这里不再重复列出完整配置。

- 基础中间件（容器账号密码）与 Apifox 同步参数：根目录 `.env.example`、根目录 `.env`
- Spring：`spring/.env.example`、`spring/.env.docker`
- GoZero：`gozero/app/.env.example`、`gozero/app/.env.docker`
- NestJS：`nestjs/.env.example`、`nestjs/.env.docker`
- FastAPI：`fastapi/.env.example`、`fastapi/.env.docker`

链路追踪（OpenTelemetry）相关变量在各服务中统一命名：

- `OTEL_ENABLED`：链路追踪开关，默认由 `./mix observability start` / `./mix observability stop` 维护的 `.otel/enabled` 标记决定，需要脱离控制脚本时可显式覆盖
- `OTEL_SERVICE_NAME`：上报的服务名（spring / gozero / nestjs / fastapi），网关固定为 `apisix-gateway`
- `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`：Collector 地址，本地开发默认 `http://127.0.0.1:4318`（HTTP 导出为 `/v1/traces`），容器内为 `otel-collector:4318`
- `OTEL_TRACES_SAMPLER` 与 `OTEL_TRACES_SAMPLER_ARG`（NestJS、FastAPI）、`OTEL_TRACES_SAMPLER_RATIO`（GoZero）、`OTEL_DISABLED`（GoZero）：采样策略与比例
- `APISIX_OTEL_ENABLED`：网关侧开关，由 `render-config.sh` 转换为 APISIX 的采样器配置

Prometheus 指标端口可通过环境变量覆盖：

- `METRICS_PORT`：指标端点端口，Spring 默认 9101、NestJS 默认 9103、FastAPI 默认 9104
- `METRICS_ENABLED`（Spring）：Prometheus 端点独立开关，默认 `false`；生产环境可在 Nacos 的 `spring.env.docker` 中设置为 `true`
- `PROMETHEUS_PORT` / `PROMETHEUS_PATH`（GoZero）：go-zero 内置指标服务的端口（默认 9102）与路径（默认 `/metrics`）

**gRPC 指标与告警**：四个服务在接入内部 gRPC 后，除原有 HTTP 客户端指标外还会上报统一的 gRPC Prometheus 指标，同时每次真实 gRPC 客户端尝试会写入 `mix_client_requests_total` / `mix_client_request_duration_seconds`（`method="gRPC"`、`outcome` 为 `success`/`failure`），保证原有 `MixDownstreamFailures` 下游失败告警对 gRPC 链路同样生效：

| 指标名                                     | 类型      | 标签                                        | 用途                                                                  |
| ------------------------------------------ | --------- | ------------------------------------------- | --------------------------------------------------------------------- |
| `mix_grpc_client_requests_total`           | Counter   | `target_service`, `rpc_method`, `grpc_code` | 客户端 gRPC 尝试按 RPC 全路径与状态码计数                             |
| `mix_grpc_client_request_duration_seconds` | Histogram | `target_service`, `rpc_method`              | 客户端 gRPC 调用耗时分布                                              |
| `mix_grpc_fallback_total`                  | Counter   | `target_service`, `rpc_method`              | gRPC 回退到 HTTP 的次数                                               |
| `mix_grpc_server_requests_total`           | Counter   | `rpc_method`, `grpc_code`                   | 服务端按 RPC 全路径与 gRPC 状态码计数（含鉴权失败 `unauthenticated`） |
| `mix_grpc_server_request_duration_seconds` | Histogram | `rpc_method`                                | 服务端 gRPC 请求耗时分布                                              |

- Prometheus 新增告警：`MixGrpcDownstreamFailures`（gRPC 失败率 >10% 且 5m 调用 ≥10 次）、`MixGrpcFallbackHigh`（gRPC 回退 HTTP 比例 >20%）、`MixGrpcServerInternalErrors`（服务端 `internal`/`unknown`/`data_loss` 错误率 >5% 且调用 ≥20 次，不含鉴权/参数错误）。规则测试位于 `observability/prometheus/rules.test.yml`，修改规则后需用 `promtool test rules` 验证。

> `.env.docker` 不会被脚本自动创建，需要从对应的 `.env.example` 复制后按容器环境填写（容器内主机名与本地不同，如 `mysql`、`redis`、`nacos`、`pgvector-db`）。

##### NestJS 文件目录解析（`FILES_WORD_PATH`）

NestJS 的文章导出（Word / Markdown / PDF）以 `FILES_WORD_PATH` 作为 Word 模板目录，路径解析规则：

- **绝对路径直接使用**；相对路径基于**进程工作目录**展开，不是项目根目录。容器内工作目录是 `/app`，`../static/word` 会解析到 `/app/../static/word`，与挂载点不一致时导出会找不到模板
- **目录或文件都可用**：传目录时自动补 `template.docx`，传 `.docx` 文件路径时按原样使用
- **内置模板兜底**：配置路径不可读时回退到镜像内置模板 `dist/assets/word/template.docx`（源码位置 `nestjs/src/assets/word/template.docx`），这是默认模板的唯一来源；两者都缺失才返回 `WORD_TEMPLATE_NOT_FOUND` 并列出尝试过的路径
- **导出产物不落静态目录**：Word / Markdown / PDF 的中间文件统一写到系统临时目录（`os.tmpdir()/mix-web-demo/export`），上传 OSS 后立即删除，因此静态目录没有写权限也不影响下载
- **Docker 场景**在 `nestjs/.env.docker` 中设置 `FILES_WORD_PATH=/app/static/word` 并挂载宿主 `static/word`；该目录默认留空，导出走内置模板。要替换模板，把 `template.docx` 放进宿主机 `static/word` 或把 `FILES_WORD_PATH` 指向自己的目录，改内置模板则需重新构建镜像

##### 导出文档内容

三种格式通过 `ExportTemplate` 的 `ArticleExportMeta` 统一取值，同一篇文章导出后信息一致：

| 区块   | 内容                                                                    | 数据来源                                                              |
| ------ | ----------------------------------------------------------------------- | --------------------------------------------------------------------- |
| 标题   | 文章标题                                                                | `articles.title`                                                      |
| 元信息 | 作者、分类（父分类 / 子分类）、状态（已发布 / 草稿）、浏览量            | `user.name`、`category_name` + `sub_category_name`、`status`、`views` |
| 标签   | 按中英文逗号与分号拆分后逐项展示，为空显示「无标签」                    | `articles.tags`                                                       |
| 时间   | 创作时间与更新时间，缺失显示 `—`                                        | `create_at`、`update_at`                                              |
| 正文   | Word 转纯文本并保留换行；PDF 经 marked 渲染 HTML；Markdown 保留原始内容 | `articles.content`                                                    |
| 页脚   | 文章编号与平台署名                                                      | `articles.id`                                                         |

格式差异：Word 模板为 `nestjs/src/assets/word/template.docx`，占位符与元信息字段一一对应；PDF 采用 A4 版式并带 `第 N / M 页` 页码；Markdown 带 YAML front matter（`title`、`article_id`、`author`、`category`、`status`、`tags`、`views`、`created_at`、`updated_at`），可直接被静态站点生成器消费。

PDF 导出依赖 Chromium：运行镜像已安装 `chromium` + `font-noto-cjk`（保证中文渲染），并在 `nestjs/Dockerfile` 中把可执行文件统一成 `/usr/bin/puppeteer-chrome`，再用 `ENV PUPPETEER_EXECUTABLE_PATH` 指向它。puppeteer 原生读取该环境变量，因此 `application.yaml` 与 Compose 都不需要额外配置；本地不设置该变量时使用 puppeteer 自带浏览器。

使用方式保持一致：

1. 先复制 `.env.example` 为本地 `.env`
2. 再按实际环境填写真实值
3. Docker 场景单独维护 `.env.docker`

#### 环境变量使用说明

1. **密钥管理**: 所有密钥信息（数据库密码、API KEY、JWT Secret 等）不应该提交到版本控制系统，应该在本地 `.env` 文件中配置
2. **示例文件**: 新克隆项目后，先复制对应服务的 `.env.example` 为 `.env`，再填写真实值（基础中间件账号密码对应根目录的 `.env.example`）
3. **Docker 文件**: Docker 运行时读取 `.env.docker`，如果需要修改容器环境变量，请单独维护该文件，不要复用本地 `.env`
4. **YAML 中的引用格式**: 在各服务的 `application.yaml` 配置文件中，使用以下格式引用环境变量：

   ```yaml
   # YAML 中的使用示例
   server:
     port: ${SERVER_PORT:8080}
   database:
     mysql:
       host: ${DB_MYSQL_HOST:localhost}
       password: ${DB_MYSQL_PASSWORD:default-password}
   ```

5. **默认值**: 格式 `${VAR_NAME:default_value}` 中，冒号后面是默认值，当环境变量未设置时使用默认值
6. **加载顺序**: 本地启动时会自动从 `.env` 文件加载环境变量，Docker 启动时会读取 `.env.docker`，然后再解析 YAML 配置文件
7. **JWT 密钥说明**: 系统环境变量设置的 JWT 密钥至少为 32 位字符串

## 接口文档

### Swagger 说明

四个服务都对外提供 OpenAPI 文档，有两条获取途径：服务运行后经网关聚合访问，或离线生成静态产物。

#### 运行期访问（网关聚合）

> 启动时会显示对应的 swagger 地址

网关把四个服务的 OpenAPI 文档聚合到同一入口，统一通过 APISIX 访问：

| 文档       | 网关地址                                     | 转发目标            |
| ---------- | -------------------------------------------- | ------------------- |
| Swagger UI | `http://localhost:8080/swagger-ui/`          | 网关内置静态页面    |
| Spring     | `http://localhost:8080/swagger/spring.json`  | `/v3/api-docs`      |
| GoZero     | `http://localhost:8080/swagger/gozero.json`  | `/swagger/doc.json` |
| NestJS     | `http://localhost:8080/swagger/nestjs.json`  | `/api-docs-json`    |
| FastAPI    | `http://localhost:8080/swagger/fastapi.json` | `/openapi.json`     |

在 Swagger UI 的地址栏填入上表中的地址即可查看对应服务的接口文档。

#### 网关 Swagger UI 调试面板

`http://localhost:8080/swagger-ui/` 不是默认 Swagger UI，而是仓库自带的定制页面：静态资源在 `gateway/swagger-ui/`，由 APISIX 的 nginx `location /swagger-ui/` 直接提供（不依赖四个业务服务启动），并注入响应头 `X-Gateway-Mode` 告诉页面当前是 `dev`（服务跑在宿主机，`./mix dev seq`）还是 `compose`（服务在容器网络）。

顶部模式切换：

| 模式 | 展示内容与调试链路 |
| ---- | ------------------ |
| 外部接口 | 只列非 `internal` 接口，请求发往网关地址，公共请求头自动带 `Authorization: Bearer {{devToken}}` |
| 内部接口 | 只列 `/<资源>/internal/*` 接口；`dev` 模式直连 `http://localhost:808x`，`compose` 模式经网关 `/internal-proxy/<service>/*`（`forward-auth` + `X-Internal-Token`）转发；两条链路按 `X-Gateway-Mode` 互斥启用 |
| 数据模型 | 跨服务的 schema 模型浏览（`schema-models.js`） |
| gRPC 调试 | 见下方「gRPC 调试面板」 |
| GraphQL 调试 | 见下方「GraphQL 调试面板」 |
| 长连接调试 | 同源调试 WebSocket `/ws`（query token）、SSE `/sse`（`Authorization` 头）与 AI 聊天流 `POST /ai-chat/stream`（必须走 `Authorization` 头，支持 native 与 openai 两种流式帧格式） |

令牌与环境变量：

- 「网关 Token」与「内部令牌」：网关 Token 以 `Authorization: Bearer` 形式发送，登录接口响应会自动写入 `devToken`，也可手动粘贴；内部令牌填 `./mix token` 生成的内部 JWT，供内部接口、子图调试与 gRPC metadata 使用
- 「环境变量」面板（`env-store.js`，保存在浏览器 localStorage）：支持 `{{变量名}}`，可用于参数、请求头、请求体、gRPC 请求 JSON 与长连接消息；登录、验证码、微信二维码、登出响应会自动写入或清理 `devToken` 等变量；登录/注册/改密/重置密码接口的密码字段可直接填明文，发送前自动转为 64 位 SHA256 摘要
- 「令牌校验」面板：内置「网关令牌校验」「内部令牌校验」「网关存活探针」预设，可自定义方法、地址、请求头与请求体；相对路径发往当前网关，完整 URL 直连目标地址（内部令牌没有独立校验接口，用受保护接口的 200/401 判断）
- 「导出 Markdown」按当前加载的 OpenAPI 实时导出文档（`markdown-export.js`），另有主题切换

gRPC 调试面板（`grpc-debug.js`）：

- 服务与方法来自 `gateway/swagger-ui/grpc-descriptors.json`（`gen-grpc.sh` 由 `proto/` 生成的全量 18 个 proto 描述符），页面用 `protobuf.min.js` 按描述符动态编解码，请求 JSON 字段名与 proto `json_name` 一致
- 请求经网关 `/grpc-web/<service>/*`（APISIX `grpc-web` 插件转发到各服务 gRPC 端口）发出：先由 `forward-auth` 校验顶部网关 Token，服务端再校验面板里填写的 `internal-token` metadata（`./mix token` 生成，输入框与环境变量 `internalToken` 双向同步，支持 `{{变量名}}`），两层都要填
- 面板展示本次调用的实际端点与请求字段定义，便于核对消息结构

GraphQL 调试面板（`graphql-debug.js`）：

- 查询范围可选「对外聚合」（`POST /graphql`，经网关 `forward-auth`，用顶部网关 Token）或单个子图：`dev` 模式直连 `http://localhost:808x/_graphql`，`compose` 模式经网关 `/internal-proxy/<service>/_graphql`；子图调试使用环境变量 `graphqlInternalToken`（未配置时回退顶部内部令牌 `internalToken`），并自动补 `X-User-Id`
- 操作下拉来自命名查询清单 `scripts/codegen/graphql-operations.json`，默认选择集与字段树来自 `gateway/swagger-ui/graphql-descriptors.json` 的 `publicSchema`/`subgraphs`，变量可写 `{{变量名}}`；支持请求历史与「复制 cURL」（cURL 中网关 Token 以 `{{devToken}}` 占位，避免令牌落进剪贴板）

> 描述符与前端脚本受 CI 校验：`gen-grpc.sh`、`gen-graphql-supergraph.mjs` 生成后比对零 diff，`graphql-debug.test.mjs`、`json-view.test.mjs` 为调试面板单测。

#### 静态产物生成（./mix swag）

不需要启动任何服务即可生成四个服务的 OpenAPI 文档，产物落在各自服务的 `docs/` 目录并随仓库提交，便于 diff 审阅：

```bash
# 生成全部四个服务
./mix swag

# 只生成指定服务
./mix swag spring gozero

# 直接调用脚本
./scripts/docs/swag-init.sh
```

改了接口却忘了重新生成、或改了模型却没同步 Apifox 基线时，可用只读检测脚本发现（重新生成后比对再恢复，执行完不修改仓库）：

```bash
# 校验四个服务的产物与 Apifox 基线是否与当前代码一致
./mix swag-check

# 只校验指定服务
./mix swag-check spring gozero
```

它做两项校验：一是用 `swag-init.sh` 重新生成产物与仓库产物逐文件比对；二是用新生成文档算 `components.schemas` 的 digest（算法与 `apifox-sync.sh` 一致），与 `.apifox/<service>.schemas.sha256` 比对。返回码 `0` 表示一致，`1` 表示产物或基线未同步（需重跑 `./mix swag` 与 `./mix apifox` 后提交），`2` 表示工具缺失无法完成检测。CI 的 `docs-consistency` job 会调用它拦截未同步的提交，工具缺失在 CI 同样按失败处理；`apifox-sync.yml` 的同步只作为 prod 上的兜底。

| 服务    | 生成方式                                                        | 静态产物                       | 前置工具  |
| ------- | --------------------------------------------------------------- | ------------------------------ | --------- |
| Spring  | `OpenApiDocGenerator` 只装配 Web 层上下文，其余依赖自动 mock    | `spring/docs/openapi.json`     | Maven     |
| GoZero  | `goctl api swagger` 解析 `.api`，再经 `fix.py` 归一化           | `gozero/app/docs/openapi.json` | goctl     |
| NestJS  | `NestFactory.create(..., { preview: true })`，不实例化 provider | `nestjs/docs/openapi.json`     | Bun       |
| FastAPI | 导入 `create_app()` 后直接取 `app.openapi()`，不执行 lifespan   | `fastapi/docs/openapi.json`    | uv/Python |

每个服务同时输出 `openapi.json` 与 `openapi.yaml` 两份等价产物。

几点约定：

1. 全程不启动 HTTP 服务：Spring 走 `webEnvironment = MOCK`（不开端口），NestJS 走 preview 模式，FastAPI 只导入应用工厂，GoZero 纯静态扫描 `.api`
2. 不依赖 Nacos、MySQL、Redis、RabbitMQ 等中间件，也不需要各服务的 `.env`；Spring 的 Nacos 配置拉取由 `spring/src/test/resources/bootstrap.yaml` 覆盖关闭
3. GoZero 产物固定为 `openapi.json`，因为它被 `gozero/app/docs/embed.go` 嵌入二进制，改名会导致编译失败
4. GoZero 产物已剔除 `x-date`、`x-goctl-version` 等易变字段，同一份 `.api` 在不同机器、不同 goctl 版本下生成结果一致
5. 各服务产物都不带 `servers`（Spring 生成器与 GoZero 的 `fix.py` 都会移除），Base URL 统一交由 Apifox 环境面板维护
6. 对应工具未安装时该服务会跳过并提示，其余服务继续生成；`gateway` 为 APISIX 配置，无 OpenAPI 产物，会被忽略
7. 允许为 null 的字段必须写成 OpenAPI 3.1 的类型数组（`type: ["integer","null"]`），`nullable: true` 是 3.0 写法、3.1 下会被忽略。Spring 由 `SwaggerConfig#markNullableProperties` 统一补（未列入 `required` 的属性），非空字段用 `@NotNull` / `@Schema(requiredMode = REQUIRED)` 声明；NestJS 由 `app/swagger.ts#markNullableProperties` 按 `@ApiProperty({ required: false })` 补；GoZero 由 `script/swagger/fix.py#mark_nullable_properties` 按 `.api` 的 `json:",optional"` 与切片字段补。不补的表现是 Apifox「校验响应」报 `$.data.xxx 不允许为 null`

#### Spring 部分

1. 在 config 包下的 `SwaggerConfig.java`中修改对应 Swagger 信息
2. 使用 `@Operation(summary = "spring自己的测试", description = "输出欢迎信息")`设置对应接口
3. 在 `http://[ip和端口]/swagger-ui/index.html`访问 Swagger 接口
4. 离线生成静态产物由 `spring/src/test/java/com/hcsy/spring/openapi/OpenApiDocGenerator.java` 负责，执行 `./mix swag spring` 后输出到 `spring/docs/`；该生成器只装配 Controller 与 springdoc 配置，其余依赖通过 `BeanFactoryPostProcessor` 自动注册为 Mockito 桩，因此不会连接 MySQL、Redis、RabbitMQ，也不读取 Nacos

#### GoZero 部分

本项目已采用 **API-First** 方式管理 Swagger 文档，所有 API 定义统一存放在 `.api` 文件中，使用 goctl 的内置 Swagger 生成工具自动生成文档。

**使用方式：**

1. 在 `gozero/api` 目录下对应的 `.api` 文件中使用 `@doc` 注释定义 API

   ```api
   @doc(
       summary: "获取用户列表"
       description: "获取所有用户信息"
   )
   get /users returns (UserListResp)
   ```

2. 在 `gozero/app/main.go` 启动时会自动提供 Swagger UI
   - Swagger UI: `http://[ip和端口]:8082/swagger/index.html`

3. 每次修改 `.api` 文件后，运行以下命令重新生成 Swagger 文档：

   ```bash
   # 使用快捷方式（只生成 GoZero）
   ./mix swag gozero

   # 或直接调用脚本
   cd gozero && bash script/swagger/genSwagger.sh
   ```

4. 生成的 Swagger 文件位于 `gozero/app/docs/`（`openapi.json` 与 `openapi.yaml`），其中 `openapi.json` 被 `gozero/app/docs/embed.go` 嵌入二进制，不要改名
5. 生成链路为 `goctl api swagger` → `swagger2openapi` → `fix.py` 归一化：`fix.py` 负责补全描述、作者、版本信息和中文分组，并移除 `servers`、per-operation `schemes` 以及 `x-date`、`x-goctl-version` 等易变字段，使同一份 `.api` 的生成结果稳定可复现，如有需要可修改 `fix.py` 脚本中的相关内容

#### NestJS 部分

1. Swagger 信息定义在 `nestjs/src/common/constants/swagger.constants.ts` 的 `SwaggerConfig`，文档构建抽到 `nestjs/src/app/swagger.ts` 的 `buildSwaggerDocument`，由 `createApp` 与离线脚本共用
2. 使用 `@ApiOperation({ summary: '获取用户信息', description: '获取用户信息列表' })`设置对应接口
3. 在 `http://[ip和端口]/api-docs`访问 Swagger 接口
4. 离线生成静态产物由 `nestjs/src/script/generateOpenapi.ts` 负责，执行 `./mix swag nestjs` 后输出到 `nestjs/docs/`；它以上面的 `buildSwaggerDocument` 保证与运行时文档一致。该脚本必须以 Bun 运行（`npm run bun:openapi`），因为项目依赖的 `uuid@14` 为纯 ESM，Node 20 的 CJS 加载器无法加载

#### FastAPI 部分

1. 在 `main.py` 中通过 `FastAPI` 的参数自定义全局 Swagger 信息，例如：

   ```python
   app = FastAPI(
       title="FastAPI部分的Swagger文档集成",
       description="这是demo项目的FastAPI部分的Swagger文档集成",
       version="1.0.0"
   )
   ```

2. 单个接口的描述可以通过路由装饰器的 `description` 参数或函数 docstring 设置，例如：

   ```python
   @router.get(
       "/fastapi",
       summary="这是接口简介",
       description="这是接口描述"
   )
   def hello():
       """
       这是接口的详细说明
       """
       return {"msg": "hello"}
   ```

3. 启动 FastAPI 服务后，访问 `http://[ip和端口]/docs` 查看 Swagger UI，或访问 `http://[ip和端口]/redoc` 查看 ReDoc 文档。
4. 离线生成静态产物由 `fastapi/script/genOpenapi.py` 负责，执行 `./mix swag fastapi` 后输出到 `fastapi/docs/`；脚本直接导入 `create_app()` 并读取 `app.openapi()`，不执行 lifespan，因此不会连接 MySQL、ClickHouse、PostgreSQL、Neo4j、Redis 等组件

### Apifox 文档同步

`./mix apifox` 把各服务 `docs/` 下的静态 OpenAPI 文档通过 [Apifox 开放 API](https://apifox-openapi.apifox.cn/) 导入到指定项目，并在最后把根目录 `README.md` 同步到指定 Markdown 文档（这一步走 Apifox CLI），同样不启动任何服务，也不访问本地中间件。

#### 前置配置

先在根目录 `.env` 中填写两个必填项（从 `.env.example` 复制生成）。README 同步这一步还会用到 Apifox CLI 与目标文档 ID，前置说明见本节末尾「README 同步到指定文档」：

```bash
# ===== Apifox 文档同步（./mix apifox）=====
APIFOX_ACCESS_TOKEN=你的访问令牌
APIFOX_PROJECT_ID=你的项目ID
```

| 变量                                                                                                                                 | 必填           | 默认值                            | 说明                                                                                                                                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------------------ | -------------- | --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `APIFOX_ACCESS_TOKEN`                                                                                                                | 是             | -                                 | 访问令牌，作为 `Authorization: Bearer <token>` 发送                                                                                                                                                   |
| `APIFOX_PROJECT_ID`                                                                                                                  | 是             | -                                 | 项目 ID（数字），拼进 `/v1/projects/{projectId}/import-openapi`                                                                                                                                       |
| `APIFOX_BASE_URL`                                                                                                                    | 否             | `https://api.apifox.com`          | 开放 API 地址，私有化部署时替换域名                                                                                                                                                                   |
| `APIFOX_API_VERSION`                                                                                                                 | 否             | `2024-03-28`                      | 请求头 `X-Apifox-Api-Version` 的取值                                                                                                                                                                  |
| `APIFOX_LOCALE`                                                                                                                      | 否             | `zh-CN`                           | 请求参数 `locale`                                                                                                                                                                                     |
| `APIFOX_FOLDER_SPRING`<br/>`APIFOX_FOLDER_GOZERO`<br/>`APIFOX_FOLDER_NESTJS`<br/>`APIFOX_FOLDER_FASTAPI`                             | 否             | 空                                | 各服务的目标接口目录 ID（数字），留空则导入到项目根目录                                                                                                                                               |
| `APIFOX_SCHEMA_FOLDER_SPRING`<br/>`APIFOX_SCHEMA_FOLDER_GOZERO`<br/>`APIFOX_SCHEMA_FOLDER_NESTJS`<br/>`APIFOX_SCHEMA_FOLDER_FASTAPI` | 全量对齐时必填 | 空                                | 各服务的数据模型目录 ID（数字）。**必须按服务分开**：模型都落到同一个目录时，每个服务的全量对齐都会删掉其它服务刚同步的模型，接口上的模型引用随即断链，Apifox「校验响应」报 `can't resolve reference` |
| `APIFOX_SCHEMA_FOLDER_ID`                                                                                                            | 否             | 空                                | 数据模型目录的兜底值（各服务未单独配置时生效）                                                                                                                                                        |
| `APIFOX_VERIFY_SCHEMA_REFS`                                                                                                          | 否             | `true`                            | 同步后导出项目快照，自检接口与数据模型的引用完整性；发现断链只报告，不做覆盖重导                                                                                                                      |
| `APIFOX_BRANCH_ID` / `APIFOX_MODULE_ID`                                                                                              | 否             | 空                                | 目标分支 ID / 目标模块 ID                                                                                                                                                                             |
| `APIFOX_ENDPOINT_OVERWRITE_BEHAVIOR`                                                                                                 | 否             | `AUTO_MERGE`                      | 接口的覆盖策略，取值见下表                                                                                                                                                                            |
| `APIFOX_SCHEMA_OVERWRITE_BEHAVIOR`                                                                                                   | 否             | `AUTO_MERGE`                      | 数据模型的覆盖策略，取值同上                                                                                                                                                                          |
| `APIFOX_DELETE_UNMATCHED_RESOURCES`                                                                                                  | 否             | `true`                            | 是否以文档为准删除 Apifox 中多出的接口与数据模型（范围限于该服务的接口目录与数据模型目录，WebSocket 接口不受影响；置 `false` 回到只增量、不清理）                                                     |
| `APIFOX_GRPC_PROJECT_ID`                                                                                                             | 否             | 回退 `APIFOX_PROJECT_ID`          | `./mix apifox --grpc` 的目标项目 ID，**强烈建议配置为独立的 gRPC（`GRPC`）类型项目**：HTTP 类型项目的左侧接口目录树只显示 HTTP 接口，不展示 `rpcModule` 节点                                          |
| `APIFOX_GRPC_BRANCH_ID`                                                                                                              | 否             | 目标项目主分支                    | `./mix apifox --grpc` 的目标分支 ID；留空自动取目标项目主分支，若配置的分支不属于目标项目也会自动回退到主分支                                                                                         |
| `APIFOX_GRPC_API_VERSION`                                                                                                            | 否             | `2026-05-28`                      | `./mix apifox --grpc` 调原生 gRPC 导入接口时的 `X-Apifox-Api-Version` 请求头取值                                                                                                                      |
| `APIFOX_GRPC_DELETE_UNMATCHED_RESOURCES`                                                                                             | 否             | `true`                            | `./mix apifox --grpc` 是否清理已删除 proto 对应的数据源与孤儿 `rpc-modules`（只作用于脚本管理的 proto 数据源；手工 gRPC 模块与 HTTP 接口不受影响）                                                    |
| `APIFOX_UPDATE_FOLDER_OF_CHANGED_ENDPOINT`                                                                                           | 否             | `true`                            | 是否用文档中的目录信息更新已有接口的所属目录                                                                                                                                                          |
| `APIFOX_README_DOC_ID`                                                                                                               | 否             | 空                                | `./mix apifox-readme` 的目标 Markdown 文档 ID，配置后为原地更新                                                                                                                                       |
| `APIFOX_README_DOC_NAME`                                                                                                             | 否             | README 一级标题                   | 创建文档时的名称；更新时只有显式配置才会改名                                                                                                                                                          |
| `APIFOX_README_DOC_FOLDER_ID`                                                                                                        | 否             | `0`                               | 文档归属的接口目录 ID，`0` 表示与接口目录同级                                                                                                                                                         |
| `APIFOX_README_DOC_MODULE_ID`                                                                                                        | 否             | 空（默认模块）                    | 文档归属模块 ID，留空即默认模块，与接口同项目同模块                                                                                                                                                   |
| `APIFOX_README_BRANCH` / `APIFOX_README_FILE`                                                                                        | 否             | 空 / `README.md`                  | 目标分支名 / 待同步的 Markdown 文件（相对仓库根目录）                                                                                                                                                 |
| `APIFOX_CLI_REGISTRY`                                                                                                                | 否             | `https://registry.npmmirror.com/` | Apifox CLI 自动安装使用的 npm 源                                                                                                                                                                      |
| `APIFOX_CLI_AUTO_INSTALL`                                                                                                            | 否             | `true`                            | 缺少 apifox 命令时是否自动安装 CLI                                                                                                                                                                    |

> 所有 ID 类变量必须是数字，填成目录名会直接报错；接口目录 ID 可用 `apifox-cli folder list --project <项目ID> --type endpoint` 查询（脚本报错提示中也会给出该命令）。

令牌与项目 ID 的获取位置：

- `APIFOX_ACCESS_TOKEN`：Apifox 右上角头像 → 账号设置 → API 访问令牌 → 新建令牌（令牌只显示一次，需立即复制）
- `APIFOX_PROJECT_ID`：打开项目后浏览器地址形如 `https://app.apifox.com/project/<项目ID>/xxx`

覆盖策略取值：

| 取值                 | 说明                                                                                                     |
| -------------------- | -------------------------------------------------------------------------------------------------------- |
| `AUTO_MERGE`         | 智能合并，保留 Apifox 侧手工维护的中文名、mock 规则、参数说明与返回示例，其余按文档更新（默认）          |
| `OVERWRITE_EXISTING` | **已被脚本禁止**：会用文档整体重写接口，清空前置/后置操作、Mock 与示例且无法恢复，配置后同步直接报错退出 |
| `KEEP_EXISTING`      | 已有接口一律不动，只新增文档里有而 Apifox 里没有的接口                                                   |
| `CREATE_NEW`         | 新旧接口同时保留                                                                                         |

#### 使用方式

```bash
# 先确认静态产物是最新的
./mix swag

# 同步全部四个服务，并在最后同步 README
./mix apifox

# 只同步指定服务（README 仍会同步）
./mix apifox spring nestjs

# 只同步接口，不处理 README
./mix apifox --no-readme

# README 目标文档还没建时，先创建再同步
./mix apifox --create-readme

# dry-run：只校验产物与配置，不发起导入请求
./mix apifox --dry-run

# 只读检查：Apifox 侧接口与数据模型的引用是否完整（断链会报 can't resolve reference）
./mix apifox-check

# 直接调用脚本
./scripts/docs/apifox-sync.sh spring --dry-run
```

执行时按服务逐个串行导入，并打印各服务的「新增 / 更新 / 忽略 / 失败」计数；任一服务产物缺失或导入失败都会以非零状态码退出。

#### GraphQL 查询同步

`./mix apifox --graphql --dry-run` 校验 GraphQL 请求与响应定义，`./mix apifox --graphql` 将命名查询同步到目标项目的顶层 `GraphQL` 目录。追加 `public` 或服务名可限定同步范围。`./mix apifox-check --graphql` 从目标项目只读校验查询定义。默认增量同步，`--prune` 仅清理脚本创建、已从描述符移除的查询。REST 同步识别到独立 GraphQL 目录时使用增量导入。

对外查询及前端联调示例见 `gateway/swagger-ui/graphql-descriptors.json`，Swagger 页面内的调试入口与令牌用法见[网关 Swagger UI 调试面板](#网关-swagger-ui-调试面板)。子图调试使用绑定当前用户的内部令牌，例如 `./mix token nestjs --service-name graphql-gateway --user-id 1 --no-apifox --no-grpc`，配置到 Apifox 的 `graphqlInternalToken` 变量。

#### gRPC proto 契约导入（./mix apifox --grpc）

`.proto` 契约不能直接走开放 API 的 `/v1/projects/<pid>/import-openapi`（该接口与 Apifox CLI 的 `import` 都只接受 OpenAPI/HTTP/Postman 等格式，Apifox 网页端把带 `google.api.http` 注解的 proto 转成 HTTP 接口，也不适合纯内部 gRPC 契约）。仓库改用 **Apifox 客户端自身的原生 gRPC 导入通道**（`POST/PUT /api/v1/projects/<pid>/project-data-sources`），把 `.proto` 作为原生 gRPC 模块导入，生成 `rpc-modules` / `rpc-services` / `rpc-methods` / `rpc-messages`（UNARY 方法、完整包名路径 `/fastapi.search.XxxService/Method`、请求/响应消息 schema 关联齐全）。

实现与使用说明：

- 入口为 `./mix apifox --grpc [service...]`，或直接运行 `./scripts/docs/apifox-grpc-sync.sh`；底层脚本是 `scripts/docs/apifox-grpc-sync.mjs`
- **不复制 `.proto`、不依赖抓包网页代码**：直接用 `nestjs` 依赖中已有的 `protobufjs` 解析根目录 `proto/**/*.proto`，生成每个 proto 一个数据源的 `CustomSpec`（`content` 为 `Type.toJSON()` 含 `json_name` 选项，`jsonSchema` 与 Apifox 官方 `JsonSchemaParser` 结构一致，`x-apifox-orders` 保持字段顺序，嵌套消息通过 `#/definitions/<fullName>` 关联 `rpc-messages.path`）。前置条件仅为已安装 Node >= 20 且执行过 `npm --prefix nestjs ci`
- **目标项目必须是 `GRPC`（gRPC）类型项目才能在左侧目录树看到**：经实测核对前端目录树接口 `api-tree-list`，只有 `GRPC` 类型项目才会把 `rpcModule` 作为目录树根节点返回；`HTTP` 类型项目即使通过接口把数据写进了 `rpc-modules`，左侧「接口」目录树也不会展示它们（只会在「项目设置 → 数据源」里看到数据源记录）。脚本会自动检测目标项目类型，非 `GRPC` 类型会打印明确告警
- **查看位置与当前已导入的项目**：脚本默认已配好指向个人团队下的独立 gRPC 项目 **`mix-web-demo-grpc`（项目 ID `9180326`，类型 `GRPC`）**，本地 `.env` 写入了 `APIFOX_GRPC_PROJECT_ID=9180326`，直接跑 `./mix apifox --grpc` 即同步到这个项目。在 Apifox 左侧目录树展开即可看到按被调服务分组的四层结构：**4 个服务目录（`fastapi`、`gozero`、`nestjs`、`spring`）→ 18 个 Proto 模块（`fastapi.ai`、`spring.user` 等）→ 18 个 Service → 94 个 RPC 方法（不含仅供 HTTP 调度的 `/task/*`）**（服务目录为 `rpcFolder`，由脚本自动创建/复用并按 `folderId` 挂载，重复同步幂等不重复建目录），点击顶层 Proto 节点还能直接查看 `.proto` 原始文件内容与数据源信息；HTTP 类型项目 `mix-web-demo`（`7768936`）中原先导入的隐藏 gRPC 记录已全部清理，HTTP 接口（275）与模型（322）完全未动
- **幂等同步与受控清理**：
  - 按数据源 `location`（如 `spring/user/user.proto`）匹配：已存在则 `PUT` 原地更新（服务端同步收敛服务/方法/消息，不会重复新增），不存在则 `POST` 新增；同一 `location` 的重复副本会被清理
  - 默认开启全量对齐（`APIFOX_GRPC_DELETE_UNMATCHED_RESOURCES=true`）：清理所选服务范围内已删除 proto 对应的 proto 数据源、以及 `dataSourceId` 指向已不存在数据源的孤儿 `rpc-modules`；**`dataSourceId = 0` 的手工 gRPC 模块与全部 HTTP 资源一律不动**
  - 指定了服务列表（如 `./mix apifox --grpc spring`）时只同步并只在该服务前缀范围内清理，不会影响其它服务的 proto 模块
- **同步后自动回读强校验**：核对模块数、服务数、方法数、完整 RPC 路径集合，以及每个方法的 `requestId`/`responseId` 是否关联到 `rpc-messages`、消息 `jsonSchema` 中的全部 `$ref` 是否都能解析到现存 `rpc-messages`；任一不符即以非零退出
- 分支默认取目标项目的主分支（`sprint-branches` 中 `isMain` 的分支），配置了 `APIFOX_GRPC_BRANCH_ID`（或未配独立 gRPC 项目时的 `APIFOX_BRANCH_ID`）时优先用配置值，若该分支不属于目标项目会自动回退到主分支；目标项目为 `GRPC` 类型时，同步后还会额外校验 `api-tree-list` 中 `rpcModule` 根节点数与本次 proto 数一致，确保在界面左侧目录树中确实可见

常用命令：

```bash
# 离线解析全部 18 个 proto 构造 CustomSpec 并校验（不联网、不要求令牌）
./mix apifox --grpc --dry-run

# 同步全部 18 个 proto（18 个服务、94 个 RPC）到 .env 配置的 Apifox 项目
./mix apifox --grpc

# 只同步指定服务的 proto（例如 spring 10 个 proto / 69 个 RPC）
./mix apifox --grpc spring

# 直接调用脚本，临时指定目标项目 ID
./scripts/docs/apifox-grpc-sync.sh --project <项目ID>
```

#### GitHub Actions 自动同步（OpenAPI 产物与 README 变更触发）

`.github/workflows/apifox-sync.yml` 在 `openapi.json` / `openapi.yaml` 提交后自动把接口推送到 Apifox，README.md 变更时单独同步 README 文档，`proto/` 或 gRPC 导入脚本变更时单独同步原生 gRPC 契约；三条通道分别判断、互不牵连，判据与本地 `./mix apifox` 一致。

触发条件：

| 事件                                                                                                                      | 行为                                                                                                                             |
| ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `push` 到 `prod`，改动任一服务的 `docs/openapi.json`、`docs/openapi.yaml`（GoZero 另含 `gozero/app/docs/websocket.json`） | 只同步「文档真正变了的服务」的**接口与数据模型**，用 `dorny/paths-filter` 判定；`main` 是开发分支，不触发                        |
| `push` 到 `prod`，改动 `README.md`                                                                                        | 只同步**README 文档**（走 Apifox CLI 的 `doc update`），不碰接口                                                                 |
| `push` 改动 `scripts/docs/apifox-sync.sh`、`scripts/docs/apifox-schema-refs.py`、本工作流文件                             | 四个服务接口全量重跑一次，避免脚本改动只在本地生效                                                                               |
| `push` 改动 `scripts/docs/apifox-readme-sync.sh`                                                                          | 只重跑 README 同步                                                                                                               |
| `push` 到 `prod`，改动 `proto/**`、`scripts/docs/apifox-grpc-sync.sh` 或 `scripts/docs/apifox-grpc-sync.mjs`              | 只重跑 gRPC proto 契约同步（步骤内先 `npm ci --prefix nestjs --ignore-scripts` 提供 `protobufjs`，再执行 `apifox-grpc-sync.sh`） |
| `workflow_dispatch`                                                                                                       | 可指定服务列表、`dry-run`（只校验不写入）、强制同步 README、强制同步 gRPC proto（`sync_grpc`）                                   |
| PR                                                                                                                        | **不触发**：多个 PR 写同一个 Apifox 项目会互相覆盖，只在合并后由 `push` 触发                                                     |

需要的仓库配置（`Settings → Secrets and variables → Actions`），与本地根目录 `.env` 的 `APIFOX_*` 一一对应：

| 名称                                                                                                                                 | 类型     | 必填     | 对应 `.env` 中的项       | 说明                                                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------------------ | -------- | -------- | ------------------------ | --------------------------------------------------------------------------------------------------------------------- |
| `APIFOX_ACCESS_TOKEN`                                                                                                                | Secret   | 是       | `APIFOX_ACCESS_TOKEN`    | 访问令牌，等同账号密码，只能放 Secret                                                                                 |
| `APIFOX_PROJECT_ID`                                                                                                                  | Variable | 是       | `APIFOX_PROJECT_ID`      | 项目 ID，形如 `https://app.apifox.com/project/<项目ID>/xxx`                                                           |
| `APIFOX_FOLDER_SPRING`<br/>`APIFOX_FOLDER_GOZERO`<br/>`APIFOX_FOLDER_NESTJS`<br/>`APIFOX_FOLDER_FASTAPI`                             | Variable | 否       | 同名                     | 各服务接口目录 ID，留空导入项目根目录                                                                                 |
| `APIFOX_SCHEMA_FOLDER_SPRING`<br/>`APIFOX_SCHEMA_FOLDER_GOZERO`<br/>`APIFOX_SCHEMA_FOLDER_NESTJS`<br/>`APIFOX_SCHEMA_FOLDER_FASTAPI` | Variable | 强烈建议 | 同名                     | 各服务数据模型目录 ID。全量对齐下不配会互删模型导致 `can't resolve reference`；未配置时工作流给出 `::warning::`       |
| `APIFOX_README_DOC_ID`                                                                                                               | Variable | 否       | `APIFOX_README_DOC_ID`   | README 目标 Markdown 文档 ID；不配则 README 那一步跳过并提示                                                          |
| `APIFOX_GRPC_PROJECT_ID`                                                                                                             | Variable | 强烈建议 | `APIFOX_GRPC_PROJECT_ID` | gRPC proto 同步的目标项目 ID，须为 `GRPC` 类型项目；不配会回退到 `APIFOX_PROJECT_ID`（HTTP 项目界面不展示 gRPC 模块） |

配置方式（二选一）：

```bash
# 方式 1：GitHub CLI（在仓库根目录执行，避免手工点选）
gh secret set APIFOX_ACCESS_TOKEN --body "<访问令牌>"
gh variable set APIFOX_PROJECT_ID --body "<项目ID>"
gh variable set APIFOX_FOLDER_SPRING --body "<目录ID>"
gh variable set APIFOX_FOLDER_GOZERO --body "<目录ID>"
gh variable set APIFOX_FOLDER_NESTJS --body "<目录ID>"
gh variable set APIFOX_FOLDER_FASTAPI --body "<目录ID>"
gh variable set APIFOX_SCHEMA_FOLDER_SPRING --body "<目录ID>"
gh variable set APIFOX_SCHEMA_FOLDER_GOZERO --body "<目录ID>"
gh variable set APIFOX_SCHEMA_FOLDER_NESTJS --body "<目录ID>"
gh variable set APIFOX_SCHEMA_FOLDER_FASTAPI --body "<目录ID>"
gh variable set APIFOX_README_DOC_ID --body "<文档ID>"
```

方式 2：仓库页面 → `Settings` → `Secrets and variables` → `Actions`，在 `Secrets` 页签加 `APIFOX_ACCESS_TOKEN`，在 `Variables` 页签加其余项。

其余行为开关不映射、由脚本走内置默认值（与本地 `.env` 不配置它们时一致）：`APIFOX_DELETE_UNMATCHED_RESOURCES`（默认 `true`）、`APIFOX_ENDPOINT_OVERWRITE_BEHAVIOR` / `APIFOX_SCHEMA_OVERWRITE_BEHAVIOR`（默认 `AUTO_MERGE`，指纹变化时自动切覆盖）、`APIFOX_VERIFY_SCHEMA_REFS`（默认 `true`）、`APIFOX_MAINTAINER` / `APIFOX_MAINTAINER_AUTO`（默认取令牌账号用户名）、`APIFOX_README_BRANCH`、`APIFOX_BRANCH_ID` / `APIFOX_MODULE_ID` / `APIFOX_BASE_URL` / `APIFOX_API_VERSION` / `APIFOX_LOCALE`。需要从 CI 侧覆盖某项时，在工作流 `env:` 里加一行 `APIFOX_XXX: ${{ vars.APIFOX_XXX }}` 再到仓库建同名 Variable。

> 编辑器（VS Code 的 GitHub Actions 扩展）会给未创建的 `${{ vars.XXX }}` / `${{ secrets.XXX }}` 报 `Context access might be invalid: XXX`：它拿仓库里**已存在**的清单做比对。把上表配置建出来（或在 VS Code 里登录该仓库对应的 GitHub 账号）后提示即消失，不影响运行——未定义变量会被解析成空串。

行为要点：

1. 只在 CI 里装 Node 20 与 `apifox-cli`（WebSocket 接口同步、模型引用自检、README 文档同步依赖它），**不生成文档**：产物必须由本地 `./mix swag <service>` 生成后与服务代码同一次提交，工作流只做推送
2. 令牌或项目 ID 缺失时工作流**直接失败**并给出 `::error::` 提示，不做静默跳过，避免门禁假绿
3. `concurrency: apifox-sync` 全局串行：Apifox 同一项目不允许并发导入，连续推送时排队执行而不是并发覆盖
4. 接口同步固定带 `--no-readme`：README 由独立步骤（`scripts/docs/apifox-readme-sync.sh --skip-if-unset`）负责，两边都改了就先后各跑一次，只改 README 时不会触发接口导入
5. 同步成功后把 `.apifox/*.schemas.sha256` 数据模型指纹提交回当前分支（提交信息 `chore(apifox): 同步数据模型指纹基线`，用 `GITHUB_TOKEN` 推送不会再次触发工作流）。**这一步很关键**：指纹是「Apifox 项目已同步到哪个模型版本」的共享基线，不回写会让每次 CI 都误判为模型变更
   - `prod` 若开了分支保护（必须走 PR），`GITHUB_TOKEN` 直推会被拒，步骤只打 `::warning::` 不失败：此时下载本次运行的 `apifox-state` 制品，解压覆盖仓库里的 `.apifox/` 再提交即可（该制品用 `include-hidden-files: true` 上传，点开头的隐藏目录也能取到）
   - 不想让 CI 提交就删掉「回写数据模型基线」步骤，改由本地 `./mix apifox` 后提交指纹
6. 只想跑单服务时用 `workflow_dispatch` 的 `services` 输入（空格分隔）；`main` 上的中间态提交不会推送，文档只在合并进 `prod` 后同步一次

手工验证一次（不写入 Apifox）：

```bash
# 只校验接口，不写入
gh workflow run apifox-sync.yml -f services="spring nestjs" -f dry_run=true

# 校验 README 同步内容（不写入）
gh workflow run apifox-sync.yml -f sync_readme=true -f dry_run=true
gh run watch
```

#### 注意事项

1. 只读取仓库内的静态产物，产物缺失时提示先执行 `./mix swag <service>`
2. 导入选项固定 `prependBasePath: false`，各服务产物也已移除 `servers`，BasePath 与 Base URL 统一由 Apifox 环境面板维护，避免导入后带上网关之外的 host
3. 同一项目不允许并发导入，脚本按服务串行执行；对 `403`、`429`、`5xx` 会重试 3 次（间隔 3 秒）
4. 依赖 `curl`、`sed`、`tr`、`grep`、`mktemp`，Git Bash / WSL / Linux 自带，不需要额外安装 Python 或 jq
5. 令牌权限等同账号密码，脚本输出不会回显令牌；根目录 `.env` 已被 `.gitignore` 忽略，请勿提交
6. README 这一步额外依赖 Apifox CLI 与 `APIFOX_README_DOC_ID`：CLI 缺失时脚本会自动 `npm i -g apifox-cli` 安装，文档 ID 未配置时该步骤跳过并提示，两种情况都不影响接口导入；`--no-readme` 可显式关掉，安装与权限的完整说明见本节末尾「README 同步到指定文档」
7. 若报 `403075 Automation caller branch required`：这是 Apifox 对自动化调用者的写保护（接口导入走开放 API 不受影响，只有 README 这一步会撞上）。两种放行方式：
   - 直接编辑：Apifox 客户端 2.8.31+ 打开「项目设置 → 功能设置 → AI 功能设置 → 外部 AI 编辑权限」，开启「主分支直接编辑权限」后重试
   - AI 分支：`apifox branch create --project <项目ID> --type ai --name "ai/年月日-from-main-readme" --from main`（命名需符合 `ai/年月日-from-来源分支-模块名`），再 `apifox branch pick-to --project <项目ID> --type ai --from main --to <AI分支名> --doc-ids <文档ID>` 把已有文档带进去（AI 分支初始为空），然后 `APIFOX_README_BRANCH=<AI分支名> ./mix apifox` 写入，确认无误后再 `apifox branch merge` 合并

#### 引用完整性检查（./mix apifox-check）

接口的请求体/响应体在 Apifox 里以 JSON Schema 存储，模型通过 `$ref: #/definitions/<模型ID>` 引用。模型被删除或重建后引用不会自动回滚，Apifox「校验响应」会报 `can't resolve reference #/definitions/<数字ID> from id http://json-schema.org/draft-04/schema#`——此时仓库里的 `openapi.json` 本身引用链完好，问题只存在于 Apifox 侧，本地任何产物检查都发现不了。

```bash
# 只读检查：导出项目快照，比对接口引用与现存数据模型，不写入任何内容
./mix apifox-check

# 保留快照与模型清单，便于人工排查
./mix apifox-check --keep /tmp/apifox-check

# 调整断链示例条数 / 关闭彩色输出
./mix apifox-check --examples 10 --no-color

# 直接调用脚本
./scripts/docs/apifox-check.sh --keep /tmp/apifox-check
```

- 输出形如 `接口 207 个，数据模型 259 个`；有断链时逐条打印「目录 | 方法 路径 | 字段 -> 悬空引用」，退出码 1
- 返回码：`0` 引用完整、`1` 存在断链、`2` 缺少 `.env` 配置 / Apifox CLI / python
- 需要联网并读 `.env` 的 `APIFOX_ACCESS_TOKEN`、`APIFOX_PROJECT_ID`，因此**不并入离线的 `./mix lint`**
- `./mix apifox` 结束时会自动跑同一项检查（底层为 `scripts/docs/apifox-schema-refs.py`），命中断链只报告、不做覆盖重导；单独执行本命令适合「不改代码、只确认远端状态」或排障前后对比
- 断链的根治手段是按服务隔离数据模型目录（`APIFOX_SCHEMA_FOLDER_*`），否则任一服务的全量对齐都会删掉其它服务刚同步的模型

#### README 同步到指定文档

`./mix apifox` 的接口导入走 Apifox 开放 API，该通道只公开了导入 OpenAPI / Postman 与导出 OpenAPI 三类能力，写不了 Markdown 文档。因此 README 这一步由 `./mix apifox` 在接口同步结束后自动调用 `./mix apifox-readme` 完成，底层是 Apifox CLI 的 `doc create` / `doc update`，写入的是 API 管理树里的项目 Markdown 文档（不是 `shared-doc` 共享发布文档）。也可以用 `--no-readme` 关掉这一步，或单独执行 `./mix apifox-readme`。

前置准备：

**Apifox CLI**：令牌沿用 `.env` 里的 `APIFOX_ACCESS_TOKEN`，CLI 缺失时脚本会自动安装，不需要手工准备。

```bash
# 脚本自动安装时内部执行的命令（Node 不低于 16，默认走 npmmirror 源）
npm i -g apifox-cli@latest --registry=https://registry.npmmirror.com/

# 手工安装、换源或关闭自动安装
npm i -g apifox-cli@latest --registry=https://registry.npmjs.org/
./mix apifox-readme --no-install                  # 本次不自动安装
APIFOX_CLI_AUTO_INSTALL=false                     # 在 .env 里关闭自动安装
APIFOX_CLI_REGISTRY=https://registry.npmjs.org/   # 换安装源，脚本会去掉末尾斜杠
```

**AI 编辑权限**：Apifox 把 CLI 发起的写入一律视为 AI 发起，默认只允许写 AI 分支，因此直接改主分支必须先放行。客户端 2.8.31 及以上版本，进入「项目设置 → 功能设置 → AI 功能设置 → 外部 AI 编辑权限」：

| 开关                     | 是否需要开启               |
| ------------------------ | -------------------------- |
| 主分支直接编辑权限       | 需要（目标文档在主分支时） |
| 标准迭代分支直接编辑权限 | 按需，没有迭代分支可不开   |
| 通用分支直接编辑权限     | 按需，没有通用分支可不开   |
| AI 分支直接编辑权限      | 通常默认开启，不用动       |

不开这个开关就会返回 `403075 Automation caller branch required`，此时也可以改走 AI 分支（命令见上面的注意事项 7）。

常用命令：

```bash
# 首次：还没有目标文档时创建，脚本会打印新文档 ID
./mix apifox-readme --create

# 把打印出的 ID 写进 .env 的 APIFOX_README_DOC_ID 后，后续即为原地更新
./mix apifox-readme

# 只生成并校验文档内容，不写入 Apifox
./mix apifox-readme --dry-run

# 直接调用脚本
./scripts/docs/apifox-readme-sync.sh --dry-run
```

同步行为：

1. 目标文档由 `APIFOX_README_DOC_ID` 指定，未配置时用 `--create` 创建，名称取 `APIFOX_README_DOC_NAME` 或 README 第一个一级标题
2. 正文原样同步 README，不额外插入任何提示行
3. 默认剔除 README 的「## 目录」锚点章节（Apifox 侧跳转不了），可用 `--keep-toc` 保留
4. 写入前用 `apifox cli-schema validate` 校验 payload 结构，写入后回读文档校验正文标记，失败以非零状态码退出
5. 更新已有文档时不会改名（除非显式配置 `APIFOX_README_DOC_NAME`），也不会动 Apifox 侧手工整理的目录结构
6. 文档与接口同属 `APIFOX_PROJECT_ID` 指定的项目：未配置 `APIFOX_README_DOC_MODULE_ID` 时落在默认模块，`APIFOX_README_DOC_FOLDER_ID` 填 `0` 即落在 API 目录树根，与接口目录同级；填接口目录 ID 则直接挂在那个目录里

注意事项：

1. `doc` 系列命令需要 Apifox 账号权限，直接写主分支的放行方式见上面的「AI 编辑权限」，未放行时返回 `403075`
2. README 体积较大时 Apifox 侧渲染与版本对比会偏慢；正文超过 200000 字节脚本会告警，必要时拆成多篇文档分别同步
3. README 里的相对路径（`scripts/<分组>/xxx.sh`、`static/`）与锚点链接在 Apifox 侧无法跳转，需要跳转请改成绝对 URL
4. 脚本依赖 `apifox`（缺失时自动安装）、`sed`、`tr`、`grep`、`awk`、`mktemp`，传给 CLI 的路径先经 `cygpath` 转成 Windows 原生路径
5. README 的「## 目录」章节只在 Apifox 文档内被剔除，仓库里的 `README.md` 不做任何改写
6. Apifox CLI 会在仓库根目录生成 `.apifox/` 本地状态目录（记录分支与守卫错误等），这部分已加入 `.gitignore`，不要提交；`.apifox/*.schemas.sha256` 是共享的指纹基线，需要随仓库提交

### CI/CD 工作流

全部流水线都在 `.github/workflows/` 下，固定用 GitHub 托管 runner 构建、自托管 runner（WSL）部署。

#### 分支与触发

| 事件                     | 触发的工作流                    | 说明                                                                            |
| ------------------------ | ------------------------------- | ------------------------------------------------------------------------------- |
| `pull_request` → `prod`  | `CI`                            | 合并前质量门禁，必须全绿                                                        |
| `push` → `prod`          | `Release Images`、`Apifox Sync` | 镜像构建（仅改观测配置时不构建，只触发配置部署）；文档/README 变更时同步 Apifox |
| `push` → `main`          | 无                              | `main` 是开发分支，不触发任何 CI/CD                                             |
| tag `vX.Y.Z`             | `Release Images`、`Deploy`      | 追加 `X.Y.Z` 版本号镜像，并按 tag 部署                                          |
| 手动 `workflow_dispatch` | 全部                            | 单服务门禁、全量或指定服务重建镜像、手工部署/回滚、Apifox 干跑                  |

`CI` 只在 PR 上跑：`prod` 禁止直推，PR 门禁校验的就是即将合入的代码，合并后重跑同一份 lint/compile/test 没有额外校验价值；合入后的问题由 `Release Images` 构建失败与 `Deploy` 部署失败的邮件兜住。需要补跑时用 `gh workflow run ci.yml -f services="spring gozero"`。

#### 工作流清单

| 文件                | 作用                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ci.yml`            | 按 `dorny/paths-filter` 计算受影响服务，复用本地 `scripts/quality/lint.sh` / `scripts/quality/compile.sh` / `scripts/quality/coverage.sh`（按 `lint.sh → compile.sh → coverage.sh` 顺序执行，`coverage.sh` 内部含全量单测，不重复跑 `test.sh`）；filter 覆盖生产源码与测试代码，测试代码变更照常触发对应服务门禁，`gozero` 的 `.api`/模板/脚本也保留以校验格式与生成一致性；未变更的服务秒级快速通过（保证 4 个 required check 恒定产出）；`CI_STRICT=1` 把「工具缺失就跳过」升级为失败，避免门禁假绿；覆盖率门禁要求行/语句 80%、分支 70%（GoZero 分支由 `go-bcov` 按固定版本 `GO_BCOV_VERSION` 统计，不做 `@latest` 回退），未达标直接失败并上传 `coverage-<service>` 工件；另设 `docs-consistency` job 调 `./mix swag-check` 校验静态 OpenAPI 产物与代码一致，并调 `./mix client-contracts` 校验内部 Client 路由和方法，防止调用端与服务端契约漂移 |
| `release.yml`       | 构建并推送 `mix-<service>` 镜像到 GHCR（短 sha / `latest` / semver），用 registry 缓存跨 run 复用；filter 与 Dockerfile 的 COPY 范围对齐，测试代码与不进镜像的源文件（`gozero` 的 `.api`/模板/脚本等）变更不触发构建，并由 `paths-ignore` 让这类 push 连流水线都不启动；导出 `deploy-plan.txt` 供部署侧按服务精准更新；Trivy 扫描结果上传 Security 页（只报告不阻断）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `deploy.yml`        | 自托管 runner（`[self-hosted, linux, x64, deploy]`）把部署目录切到目标 commit，只重建本次变更的服务，失败按服务回滚到上一版本；`gateway/`、`observability/` 有变更时按文件重启命中的容器（不重建业务服务）；部署范围优先级为「手工 `services` 输入 → 上游构建的 `deploy-plan` 工件 → 配置仓库清单」                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `deploy-config.yml` | 生成最小可运行目录并推送到配置仓库 `mix-web-demo-deploy`，`deploy-manifest.txt` 记录镜像 tag 与重建服务；`push prod` 命中生成范围时跑，另提供 `workflow_call` 供 `release.yml` 手工重建后补写同一源码提交的清单（否则 `Deploy` 反查不到清单会等到超时失败）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `smoke.yml`         | 手动冒烟：验证 runner 连通、docker/compose 可用、部署目录与 `.env` 就绪                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `apifox-sync.yml`   | `openapi.json` / `openapi.yaml` 与 `README.md` 变更后分别同步接口与 README 到 Apifox，详见 [Apifox 文档同步](#apifox-文档同步)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `notify.yml`        | 可重用工作流：把流水线结果渲染成自定义邮件（模板见 `.github/notify/templates/`，渲染与发送见 `.github/notify/send.py`）。`ci.yml` / `release.yml` / `apifox-sync.yml` 失败时发失败邮件，`deploy.yml` 成功与失败各发一封；未配置 `MAIL_HOST` / `MAIL_TO` 时自动跳过，发送失败也不会改写流水线结论                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |

#### 需要的仓库配置

| 名称                               | 类型              | 用途                                                                                         |
| ---------------------------------- | ----------------- | -------------------------------------------------------------------------------------------- |
| `DOCKER_IMAGE_PREFIX`              | Variable          | 镜像前缀，形如 `ghcr.io/<owner>/<repo>/`（**以 `/` 结尾**），构建与部署都依赖它              |
| `DEPLOY_DIR`                       | Variable          | 部署机上的仓库目录（如 `/home/hongch666/mix-web-demo`），必须是 git 仓库且已备好 `.env`      |
| `production`                       | Environment       | `deploy.yml` 的部署环境，可在此配置审批人与保护规则                                          |
| `APIFOX_ACCESS_TOKEN` / `APIFOX_*` | Secret / Variable | 仅 `apifox-sync.yml` 需要，见 Apifox 章节                                                    |
| `GITHUB_TOKEN`                     | 内置              | 推拉 GHCR 镜像、上传 SARIF、回写基线，无需自建                                               |
| `MAIL_HOST` / `MAIL_PORT`          | Variable          | 流水线和运行告警邮件的 SMTP 服务器与端口，变量名与 NestJS 的 `mail.*` 配置一致，端口默认 465 |
| `MAIL_SECURE`                      | Variable          | 是否隐式 SSL，465 填 `true`；留空时按端口自动判断（465 走 SSL，其它端口走 STARTTLS）         |
| `MAIL_FROM` / `MAIL_FROM_NAME`     | Variable          | 发件地址与 CI 邮件发件人显示名；多数邮箱要求发件地址与登录账号一致                           |
| `MAIL_TO`                          | Variable          | 收件地址，多个用逗号分隔；留空即关闭全部邮件通知                                             |
| `MAIL_USERNAME` / `MAIL_PASSWORD`  | Secret            | SMTP 登录账号与授权码（授权码不是登录密码），由 CI 邮件和 Alertmanager 共用                  |

生产部署的 Nacos 参数可以配置在 GitHub **Settings → Environments → production**，也可以由仓库级 Actions Variables 和 Secrets 提供。

| 名称                                              | 类型     | 用途                                         |
| ------------------------------------------------- | -------- | -------------------------------------------- |
| `NACOS_CONFIG_URL`                                | Variable | 部署机可访问的 Nacos 地址                    |
| `NACOS_CONFIG_GROUP`                              | Variable | 配置分组，默认 `DEFAULT_GROUP`               |
| `NACOS_CONFIG_NAMESPACE`                          | Variable | 命名空间 ID，公共命名空间可填 `public`       |
| `NACOS_NAMESPACE`                                 | Variable | 网关服务发现命名空间，默认 `public`，需与四个服务注册的 `NACOS_NAMESPACE` 一致 |
| `NACOS_CONFIG_USERNAME` / `NACOS_CONFIG_PASSWORD` | Secret   | Nacos 认证凭证，通过 GitHub 注入时须成对填写 |

部署脚本按 GitHub 注入的环境变量、部署机 `.env`、`.env.example`、默认值的顺序读取参数。业务配置仍以 Nacos 为来源，部署时导出为临时 `*.env.docker` 文件，结束后清理。

Alertmanager 复用上表中已有的 SMTP 配置，收件人直接使用 `MAIL_TO`。部署时在目标机生成权限受限的运行配置，告警和恢复邮件在运行时由 Alertmanager 发送。缺少 `MAIL_HOST` 或 `MAIL_TO` 时，邮件接收器停用。

#### 常用操作

```bash
# 只跑某个服务的门禁
gh workflow run ci.yml -f services="spring"

# 全量重建镜像（唯一绕开路径变更检测的入口，出问题后按需重建用）
gh workflow run release.yml -f services="all"

# 只重建指定服务（与本次提交改了什么无关）
gh workflow run release.yml -f services="spring fastapi"

# 手工部署 / 回滚到指定版本
gh workflow run deploy.yml -f image_tag="7ea6e37"     # 短 sha
gh workflow run deploy.yml -f image_tag="v0.36.0"     # tag 形式

# 强制按服务范围重新部署（all = 四业务服务 + 网关），用于镜像已在但需要整栈重拉
gh workflow run deploy.yml -f image_tag="7ea6e37" -f services="all"

# 手工补写某次源码提交的配置清单（部署日志报「没有源码提交 xxx 的清单」时用）
gh workflow run deploy-config.yml -f source_commit="<完整 sha>" -f changed_services="all"

# runner 冒烟
gh workflow run smoke.yml
```

#### 注意事项

1. 只改 `**.md`、`docs/**`、`db/**`、`scripts/**`、`skills/**`、`static/**`、`.github/**`、测试代码（`**/*_test.go` / `**/*.spec.ts` / `**/*-spec.ts` / `fastapi/tests/**`）或不进镜像的源文件（`gozero/api/**`、`gozero/template/**`、`gozero/script/**`）时不触发流水线；改 `observability/`（或根 `docker-compose.yml`）会触发一次 `Release Images`，但变更检测为 0、不构建任何镜像，部署侧走 `CONFIG_ONLY` 同步代码与配置，并按目录重启命中的容器（Grafana / Loki / Promtail / Prometheus / otel-collector / tempo / gateway），业务容器不重建
   - 变更检测分两套口径：`ci.yml` 覆盖生产源码与测试代码，测试代码变更照常触发对应服务门禁，`gozero` 的 `.api`/模板/脚本也保留以校验格式与生成代码一致性（4 个 required check 恒定产出）；`release.yml` 与 Dockerfile 的 COPY 范围对齐，只列真正进镜像的文件，测试与非构建文件一律不触发构建，并由 `paths-ignore` 让这类 push 连流水线都不启动
2. 部署机是「一次配置、长期复用」：runner 以 systemd 服务注册，仓库目录里的 `.env`、四个 `.env.docker` 都不随 `checkout` 重置；`docker compose` 需要 runner 用户具备 docker 权限
3. 部署失败会自动按服务回滚到上一版本（状态记录在 `${RUNNER_WORKSPACE}/mix-deploy-state/last-deploy.txt`）；若回滚也失败会打出 `::warning::` 并要求人工介入
4. 部署目录用 `git checkout -f -B prod <commit>` 而不是 detached HEAD，运维仍可直接在该目录 `git pull` 排查
5. 任意服务缺少部署记录且不在本次变更内会直接失败，避免误用 `latest` 掩盖版本漂移（先做一次全量部署即可补齐）
6. 本地等价命令：`./mix lint|compile|test|coverage <service>`、`./mix docker build <service>`、`./scripts/docker/docker-push-images.sh`、`./mix docker up`
7. 手工触发 `Release Images`（`services` 默认 `all`）是唯一绕开路径变更检测的入口：四个服务全量重建，按 `prod` 触发时同时刷新 `:latest` 与短 sha；这类运行由 `deploy.yml` 的 `workflow_run` 自动接上，且部署范围**优先取本次构建上传的 `deploy-plan` 工件**，其次才是配置仓库清单，因此重建了哪些服务就会部署哪些。手工触发不经过 push 触发的 `Deploy Config`，所以 `release.yml` 末尾增加 `sync-config` job 调用可重用的 `deploy-config.yml`，把该源码提交的清单补进配置仓库；它失败会发邮件，也可按上面的命令手工补
8. 邮件通知由 `notify.yml` 统一发送，文案与配色改 `.github/notify/templates/{failure,success}.html`，渲染逻辑改 `.github/notify/send.py`；GitHub 自带的 Actions 失败邮件在**个人** Settings → Notifications → System → Actions 里关掉（默认「Only failed workflows」），它按账号生效、不随仓库配置走

## CI/CD 与工程规范

### 项目规范说明

> 完整规范以 [skills/](https://github.com/hongch666/mix-web-demo/tree/main/skills) 下的 `mix-*` 技能包为准：`mix-web-demo` 是总入口（通用规则与任务路由），按主题拆出的专项技能覆盖四个服务、网关、数据库、容器与交付流程。修改约定时改仓库内对应技能包，再执行 `./mix skills` 同步到本机 Agent 工具（见下文）。以下仅保留便于阅读的概要。

#### 架构与目录概要

- Spring：`web` 负责 HTTP 入口与横切，`application/service` 放业务接口与实现，`infra` 放远程调用和响应式数据访问；构造器注入，基础设施 Bean 在 `config` 装配
- GoZero：`.api` 优先并用 goctl 生成，`handler` / `logic` / `model` 分层，`svc` 作组合根，禁止包级运行态单例；MQ 发布/拓扑声明在 `common/mq`，MQ 监听器在 `internal/mq`，实时补发与连接审计在 `internal/hub`，定时任务在 `internal/task`；`model/<table>` 使用生成 `_gen.go` + `vars.go` 与手写模型，业务 SQL 全部封装在 model 内
- NestJS：`module/business` 放业务模块、`module/system` 放系统运维与审计模块、`module/common` 放公共能力（含全局 `RabbitMQModule`）、`module/integration` 放外部系统对接与外部 SDK 封装、`framework` 放全局横切；外部客户端由 Module Provider 注入
- FastAPI：`internal/` 下分 `api` / `services` / `crud` / `clients` / `cache` / `tasks` / `agents`，依赖在 `app/dependencies/` 集中装配，非请求任务显式传依赖

#### 返回与字段命名

所有接口返回 `{code, msg, data}`：`code` 等于 HTTP 状态码，成功为 200 且 `msg` 为 `success`，失败时 `data` 为 `null`，不再有 `error` / `timestamp` / `trace` 等额外字段。对外 HTTP 字段统一 `snake_case`，后端内部保留各语言习惯的驼峰并在序列化时转换；RabbitMQ 消息体优先内部驼峰，消费者兼容历史下划线字段。各服务常量集中在 `common/constants/` 或 `core/constants/`，消息字符串统一进 `Messages` 类。

#### 定时任务

统一使用 Cron 表达式，复杂逻辑放 `logic`，需要分布式锁时 Key 用 `lock:task:<业务>:<动作>`。同步类任务走「AOP 精确触发 + 定时全量兜底」两条路径，共用同一套下游接口，按入参是否携带变更事件分流。

四个服务的本地定时任务开关均为 `TASK_ENABLED`，默认 `true`。设为 `false` 时不注册本地调度器：Spring 不启用 `@Scheduled`，NestJS 不注册 `@Cron`，GoZero 不启动任务调度器，FastAPI 不加载 APScheduler；各服务保留 `/task/*` 手动接口供外部触发。**所有定时任务必须在 `/task/*` 保留手动触发 HTTP 接口，且统一为外部管理员接口**（Spring `@RequirePermission(roles = { "admin" })`、NestJS `@RequireAdmin()`、FastAPI `@requireAdmin`、GoZero `RequireAdminMiddleware`，不再使用内部令牌；网关在 `block-internal` 中不拦截 `/task/*`，并为四个服务分别配了 `task-admin-spring/gozero/nestjs/fastapi` 路由：挂 `forward-auth` 校验登录态并注入 `X-User-Id`/`X-Username`，共用 `&task_admin_limit` 限流锚点 `rate: 1, burst: 2` 按 token/IP 限流防重复调用，`policy: local`）。触发后异步执行并记录 `TaskRunRecordMessage`（有任务记录体系的服务）。同步类任务接口保留但不再接收增量参数（`ids`、`events`、`change_type`、`resources` 等），只触发全量/默认兜底同步；正常增量事件经 MQ 投递。NestJS 的 OSS 清理另有 `OSS_CLEANUP_DRY_RUN`，默认只扫描不删除，确认后再显式置为 `false`。

#### Agent 技能包（skills/mix-\*）

仓库根目录的 `skills/` 存放本项目的专属 Agent 技能包，供 AI 编码助手在本仓库内工作时加载，随仓库一起版本管理。按主题拆分为多个技能，每个技能目录名与 `SKILL.md` frontmatter 的 `name` 一致：

```
skills/
  mix-web-demo/      总入口：适用范围、技能索引、任务路由与四服务通用规则
  mix-db/            数据库与索引设计
  mix-spring/        Spring WebFlux + R2DBC 服务规范
  mix-gozero/        go-zero API-First、实时链路与搜索规范
  mix-nestjs/        NestJS + Fastify 服务规范
  mix-fastapi/       FastAPI + LangChain 服务规范
  mix-gateway/       APISIX 网关配置规范
  mix-engineering/   仓库工程约束与工具链
  mix-docker/        容器镜像与分发规范
  mix-workflow/      内部接口清理、文档收尾、验证与交付流程
    references/
      unit-testing.md  测试规范（按需加载的参考文件）
```

`mix-web-demo` 是必须首先加载的总入口，正文只保留跨服务通用规则（格式化与 lint 门禁、常量抽取、接口响应具名结构、参数校验、并行化、SQL 参数化、远程调用与连接池释放、日志脱敏、注释与行尾规范）和"任务 → 专项技能"路由表；具体细节按任务加载对应专项技能，避免一次性把全部规范塞进上下文。各专项技能覆盖：

- **服务专项**：Spring 响应式切面与 WebFlux 校验陷阱、GoZero 的 API-First 生成与 `httpc` 远程调用、NestJS 模块边界与 CLS 语义、FastAPI 依赖注入三层与 Agent 工具权限
- **数据库与索引**：手写 DDL 索引内联、框架建表索引登记、各存储设计约束与验证方式，详见 [索引优化执行手册.md](索引优化执行手册.md)
- **接口文档**：新增/修改/删除接口后的静态文档生成与 Apifox 同步收尾，详见 [Apifox 文档同步](#apifox-文档同步)与 [Swagger 说明](#swagger-说明)
- **工程与交付**：行尾约定、goctl 生成流程、`mix` 子命令清单、Dockerfile/镜像约定、验证命令与交付顺序

`references/` 下放置供按需加载的参考文件，`mix-workflow/SKILL.md` 会指明在哪些任务下必须完整读取（例如创建、修改或评审测试时必须读 `references/unit-testing.md`）。

项目根目录的 **`AGENTS.md` 是 Agent 规则与技能路由的唯一真源**（CodeBuddy/Cursor、Claude Code ≥ 2.1.277、GitHub Copilot CLI 等原生读取），不再维护 `CLAUDE.md`、`.github/copilot-instructions.md`、`.codebuddy/rules/代码规范.mdc` 的正文副本；仅旧版 Claude Code 允许保留 1 行 `@AGENTS.md` 的 `CLAUDE.md` shim。`./mix lint` 通过 `scripts/quality/agent-rules.py` 检查防复生，新增 Agent 工具时先确认是否原生读取 `AGENTS.md`，禁止复制正文。

#### 同步到本机 Agent 工具（./mix skills）

`./mix skills` 把仓库 `skills/mix-web-demo/` 镜像同步到本机各 Agent 工具的用户级技能目录，目标清单集中在 `scripts/tools/skills-targets.conf`：

```bash
# 同步到全部已存在的用户级技能目录
./mix skills

# 只列出目标清单与检测结果，不同步
./mix skills --list

# 预览将要执行的动作，不写文件
./mix skills --dry-run
```

同步规则：

1. 清单每行一个用户级技能根目录，`<home>` 表示用户主目录（Linux/macOS 为 `HOME`，Windows 为 `USERPROFILE`），已覆盖 `.codebuddy`、`.workbuddy`、`.claude`、`.codex`、`.agents`、`agents`、`.gemini`、`.qwen`、`.cursor`、`.trae`、`.opencode`、`.github` 等工具的技能目录；需要同步到清单外的工具时，在清单里追加一行即可；仓库内的项目级技能目录不在同步范围内
2. **只同步技能根目录已存在的目标**，不存在的目录不创建也不迁移，未安装或未使用的工具不会被凭空写入
3. 同步为镜像覆盖：先删除目标下的同名技能目录再整体复制，源目录删除或改名过的文件不会在目标里残留；内容完全一致时跳过复制，只打印状态
4. 技能源目录为 `skills/` 下所有 `mix-*` 子目录，每个目录名需与自身 `SKILL.md` frontmatter 的 `name` 字段一致；同步脚本会遍历全部技能并逐个校验、逐个镜像覆盖
5. 脚本为 `scripts/tools/skills-sync.sh`，只使用 bash 内建与 `cp`、`diff`，Linux/macOS 与 Windows（Git Bash）行为一致，可直接调用：`bash scripts/tools/skills-sync.sh --list`

> **本目录是项目专属技能的备份，实际生效的是对应 Agent 工具自己维护的 skills**。各工具的技能目录不同（`.codebuddy`、`.claude`、`.codex`、`.trae` 等已被 `.gitignore` 忽略，不随仓库分发），这里只保留一份可版本管理的副本，便于审阅、比对与迁移；修改约定时改本目录的文件，再执行 `./mix skills` 同步到实际使用的工具技能目录。

### 代码规范与格式化工具

各服务使用统一的代码规范与格式化工具，配置文件随服务源码一起维护，本地开发与构建使用同一套规则。

推荐通过根目录 `mix` 聚合调用，也可以进入各服务目录直接执行底层命令：

```bash
# 检查全部服务（spring、gozero、nestjs、fastapi）的代码规范
./mix lint

# 只检查指定服务
./mix lint spring nestjs

# 格式化全部服务
./mix format

# 只格式化指定服务
./mix format gozero fastapi

# 运行全部服务的单元测试
./mix test

# 运行指定服务的单元测试
./mix test nestjs fastapi

# 运行全部服务的单元测试并生成覆盖率报告
./mix coverage

# 统计指定服务的覆盖率
./mix coverage spring fastapi

# 验证全部服务能否编译通过（只编译，不产出打包目录）
./mix compile

# 只验证指定服务的编译
./mix compile gozero nestjs

# 启用 Git 提交钩子（提交时自动 format + lint + compile + test）
./mix hooks
```

> `gateway` 为 APISIX 配置，不参与代码检查与格式化；对应工具未安装时该服务会自动跳过并提示。

`./mix lint` 对四个服务都会先执行 `scripts/quality/yaml-comments.py` 检查配置文件注释：顶层段标题与段间空行、行内注释 `值 # 说明` 格式、中文注释的半角括号与结尾句号、中文与英文或数字之间的空格，以及 FastAPI / GoZero 注释中的 `${...}` 占位符（加载时会被替换）。规则细节见 `skills/mix-web-demo/SKILL.md` 的通用规则 20。

#### 编译校验（./mix compile）

`./mix compile` 只验证四个服务能否编译通过，**不产出打包目录、不清理 dist**；需要真正的可运行产物时用 `./mix dist build`。两者职责分开，前者适合放在提交门禁里。

```bash
# 验证全部服务（spring、gozero、nestjs、fastapi）
./mix compile

# 只验证指定服务
./mix compile spring fastapi
```

| 服务    | 校验命令                                                | 说明                             |
| ------- | ------------------------------------------------------- | -------------------------------- |
| Spring  | `mvn -q -DskipTests -Dspotless.check.skip=true compile` | 只编译主源码，跳过测试与格式门禁 |
| GoZero  | `go build ./...`                                        | 全量编译，不落盘可执行文件       |
| NestJS  | `tsc --noEmit -p tsconfig.build.json`                   | 只做类型检查，不输出 dist        |
| FastAPI | 逐文件 `compile()` 字节码编译                           | 只报语法错误，不写 `__pycache__` |

FastAPI 侧不使用 Pyright 作为门禁：仓库既有类型检查基线存在大量报错（主要是测试文件），不适合阻断提交；`pyright` 仍保留在 `fastapi/pyproject.toml` 供编辑器使用。

脚本为 `scripts/quality/compile.sh`，返回码约定与 `scripts/quality/lint.sh` / `scripts/quality/test.sh` 一致：`0` 通过、`2` 对应工具未安装（自动跳过并提示）、其它为失败。`gateway` 为 APISIX 配置，不参与编译。

| 服务    | 工具                         | 配置文件                                                                | 说明                                         |
| ------- | ---------------------------- | ----------------------------------------------------------------------- | -------------------------------------------- |
| Spring  | Spotless + Eclipse formatter | `spring/eclipse-formatter.xml`、`spring/pom.xml`、`spring/build.gradle` | Java 格式化与校验                            |
| GoZero  | golangci-lint v2 + goctl     | `gozero/app/.golangci.yml`                                              | Go 静态检查与格式化、`.api` 文件格式化与校验 |
| NestJS  | ESLint + Prettier            | `nestjs/eslint.config.mjs`、`nestjs/.prettierrc`                        | TypeScript 静态检查与格式化                  |
| FastAPI | Ruff + Pyright               | `fastapi/pyproject.toml`                                                | Python 检查与格式化                          |

根目录 `.gitattributes` 统一声明文本文件换行符为 LF，避免不同操作系统下格式化结果不一致。

#### Spring

Spotless 负责 Spring 的格式化与校验，格式化参数由服务根目录的 `spring/eclipse-formatter.xml` 提供，Maven、Gradle 与 VSCode 共用同一份配置（VSCode 侧由 `.vscode/settings.json` 的 `java.format.settings.url` 指向该文件）：

```bash
cd spring

# Maven
mvn spotless:apply   # 格式化
mvn spotless:check   # 校验，已绑定在 validate 阶段，构建时会自动执行

# Gradle
gradle spotlessApply
gradle spotlessCheck
```

规则要点：4 空格缩进、续行缩进 4 空格、行宽 120 列、保留人工换行、中文注释不自动重排；import 按 `java/javax → org → com.hcsy → 其他` 四段分组，同时移除未使用导入、行尾空格，并保证文件以换行结尾。

`./mix lint spring` 除 Spotless 外还会执行 `scripts/quality/controller-vo.py`，检查控制器是否直接返回匿名 `Map<String, Object>`：接口响应统一用具名 VO（字段加 `@Schema`）承载，便于 Swagger 展示字段说明；确实只能使用 Map 的动态结构（如列由运行时决定的查询结果）需在方法或其注解上方写 `// vo-exempt: 原因` 显式豁免，整个控制器可用 `// vo-exempt-class: 原因`。

#### GoZero

GoZero 使用 golangci-lint v2，配置文件为 `gozero/app/.golangci.yml`：

```bash
cd gozero/app

golangci-lint run   # 静态检查
golangci-lint fmt   # 格式化
```

`./mix format gozero` 除 golangci-lint fmt 外，还会对 `gozero/api/` 下的 `.api` 文件执行 `goctl api format`（goctl 未安装时跳过并提示）。

`./mix lint gozero` 除 golangci-lint 外，还会做两项校验：

1. `.api` 文件格式检查：`goctl api format` 没有只读校验模式，脚本把 `gozero/api/` 复制到临时目录执行格式化后与仓库文件 diff，不一致即失败并打印 diff（仓库文件全程只读，goctl 未安装时跳过并提示）
2. 调用 `gozero/script/goctl/checkGenerated.sh` 校验 goctl 生成产物是否被人工改动，规则见「其他说明 → GoZero 代码生成 → 生成产物校验」

#### NestJS

NestJS 使用 ESLint 做静态检查、Prettier 做格式化，命令定义在 `nestjs/package.json`：

```bash
cd nestjs

npm run lint           # 静态检查
npm run lint:fix       # 自动修复
npm run format         # 格式化
npm run format:check   # 格式校验
```

#### FastAPI

FastAPI 使用 Ruff 做检查与格式化，Python 版本与工具配置都在 `fastapi/pyproject.toml` 中声明，开发依赖通过 `[dependency-groups] dev` 安装：

```bash
cd fastapi

ruff check .         # 静态检查
ruff check --fix .   # 自动修复
ruff format .        # 格式化
```

### Git 提交钩子

仓库内置版本化钩子（`.githooks/`），启用后每次提交会自动执行「格式化 → 检查 → 编译校验 → 单元测试」，任一步失败即阻止提交：

```bash
./mix hooks              # 启用钩子（等价 git config core.hooksPath .githooks）
./mix hooks status       # 查看当前钩子配置
./mix hooks uninstall    # 停用钩子，恢复默认 .git/hooks
```

启用后提交时的流程：

1. 从暂存区推断本次涉及的服务（`spring` / `gozero` / `nestjs` / `fastapi`）
2. `./mix format` 自动格式化，并把结果重新加入暂存区
3. `./mix lint` 代码检查
4. `./mix compile` 编译校验（见上方「编译校验」小节）
5. `./mix test` 单元测试

覆盖率统计不纳入提交钩子；需要报告时手动执行 `./mix coverage [service...]`。

未涉及上述四个服务目录的提交（如只改文档、`scripts/`、`gateway/`）会直接放行，不做检查。临时跳过单次提交：

```bash
SKIP_HOOKS=1 git commit -m "..."   # 保留钩子配置，仅本次跳过
git commit --no-verify             # Git 原生跳过方式
```

平台说明：钩子是 bash 脚本，由 Git 自带的 `sh` 执行。Linux/macOS 直接可用；Windows 需通过 **Git for Windows 自带的 Git Bash** 提交（仓库已不提供 PowerShell 版本）。换行符由根目录 `.gitattributes` 的 `* text=auto eol=lf` 统一为 LF，避免 CRLF 导致脚本执行失败。仓库克隆后需执行一次 `./mix hooks` 才会生效。

#### 日志注解/中间件

1. Spring 项目使用 `@ApiLog` 注解 + `ApiLogAspect` 进行请求日志记录，并将日志发送到 RabbitMQ

- 机制: AOP 环绕切面获取请求方法/路径/参数，记录耗时并组装日志消息，最终写入日志并投递队列
- 可选参数: `includeParams`（是否记录参数）、`level`（日志级别）、`excludeFields`（脱敏字段）、`skipMq`（为 `true` 时只保留本地日志、不投递 MQ）

2. GoZero 项目使用 `apiLogMiddleware` 中间件记录请求参数、路径、耗时，并发送 API 日志到 RabbitMQ，在 `handler`中使用 `ApplyApiLog` 函数启用日志记录

- 机制: 中间件读取请求上下文与请求体，计算耗时并发送日志消息到队列
- 可选能力: 描述后的可变参传入需要脱敏的字段名；`ApplyApiLogSkipMq` 包装的接口只本地记录、不投递 MQ

3. NestJS 项目使用 `@ApiLog` 装饰器 + `ApiLogInterceptor` 记录日志并发送到消息队列

- 机制: 通过 Reflector 读取装饰器元数据，拦截请求提取参数与耗时，调用 MQ 服务发送日志
- 可选参数: `includeParams`、`logLevel`、`excludeFields`、`skipMq`

4. FastAPI 项目使用 `@log` 装饰器（支持 `ApiLogConfig`）记录请求日志，耗时统计并发送到 RabbitMQ

- 机制: 装饰器从 `Request` 提取方法/路径/参数，统计耗时，必要时包装流式响应并投递日志
- 可选参数: `@log` 支持 `skip_mq`，`logWithConfig` / `ApiLogConfig` 支持 `include_params`、`log_level`、`exclude_fields`、`skip_mq`

四个服务的共同约定:

- 接口描述（`@ApiLog` / `ApplyApiLog` / `@log` 的参数、`Field(description=...)`）直接写中文字面量，不抽常量
- `/test` 前缀的测试接口与内部令牌保护的接口一律 skipMq / skip_mq / `ApplyApiLogSkipMq`，只本地记录，避免探活与服务间调用淹没接口日志

#### 权限校验注解/中间件

1. Spring 项目使用 `@RequirePermission` 注解 + `PermissionValidationAspect`，支持角色校验、allowSelf、自定义业务类型与参数来源

- 机制: 切面从 `UserContext` 取用户信息，解析路径/请求体参数，按业务类型与参数来源判断权限

2. GoZero 项目暂无通用权限注解，中间件 `InjectUserContext` 仅负责注入用户信息，权限校验主要在业务层处理

- 机制: 中间件只把 `X-User-Id`/`X-Username` 注入到上下文，具体权限由 service/handler 自行校验

3. NestJS 项目使用 `@RequireAdmin` 装饰器 + `RequireAdminGuard` 进行管理员权限校验

- 机制: Guard 读取装饰器元数据与 CLS 用户信息，调用用户服务判断是否管理员

4. FastAPI 项目使用 `@require_admin` 装饰器进行管理员权限校验

- 机制: 装饰器读取当前用户 ID 并查询用户角色，不满足条件抛出业务异常

#### 内部服务令牌注解/中间件

1. Spring 项目使用 `@RequireInternalToken` 注解 + `InternalTokenAspect` 校验 `X-Internal-Token`，并通过 `ServiceWebClient` 自动注入内部令牌

- 机制: `ServiceWebClient` 生成内部 JWT 并写入请求头，切面解析并校验令牌及服务名称

2. GoZero 项目使用 `InternalTokenMiddleware` 校验内部令牌，支持验证指定服务名称

- 机制: 中间件从请求头读取 JWT，校验签名/过期/服务名，失败直接中断请求

3. NestJS 项目使用 `@RequireInternalToken` 装饰器 + `InternalTokenGuard` 校验内部服务令牌

- 机制: Guard 从请求头提取 JWT，验证并检查指定服务名匹配

4. FastAPI 项目使用 `@requireInternalToken` 装饰器校验内部服务令牌，并支持指定服务名称

- 机制: 装饰器读取 `X-Internal-Token`，校验并将 claims 写入 `request.state`

#### 内部服务令牌的获取方式（接口测试用）

四个服务的内部接口只校验令牌的签名与有效期，密钥在各服务 `.env` 的 `INTERNAL_TOKEN_SECRET` 中且取值一致，因此一枚令牌对四个服务通用，不需要启动服务，也不需要跑单测打印令牌。发送时请求头必须带 `Bearer` 前缀（服务端会剥掉前缀再校验）：`X-Internal-Token: Bearer <token>`

1. 命令行 `./mix token`：生成一枚令牌，写入 Apifox 变量后打印到控制台

```bash
./mix token                                             # 不指定服务时随机挑一个，写入 Apifox 全局变量 internalToken
./mix token spring                                      # 指定用 spring 服务的令牌（只影响 claims 里的 serviceName）
./mix token --user-id 10001 --ttl 7d                     # 换成用户身份调用、有效期 7 天
./mix token --header                                    # 只输出一行 X-Internal-Token 请求头，便于粘贴到 curl
./mix token --quiet                                     # 只输出裸令牌
./mix token --json                                      # 输出令牌与 Apifox 写入结果
./mix token --variable-scope environment                # 改写环境变量而不是全局变量
./mix token --no-grpc                                   # 只写 HTTP 项目，不写 gRPC 项目的 Apifox 变量
./mix token --grpc-project 9180326                      # 临时指定 gRPC 项目的 Apifox 项目 ID
./mix token --dry-run                                   # 只预览将要写入 Apifox 的内容
./mix token --no-apifox                                 # 只打印令牌，不写 Apifox
```

- 只签一枚的原因: 四个服务密钥一致、也没有接口校验 `serviceName`，一枚令牌对四个服务通用，所以随机挑服务只是为了 claims 里能区分来源
- 密钥查找顺序: `--secret` 参数、环境变量 `INTERNAL_TOKEN_SECRET`、根目录 `.env` 与各服务 `.env`
- Apifox 侧自动写入变量（根目录 `.env` 配置了 `APIFOX_ACCESS_TOKEN` 与 `APIFOX_PROJECT_ID` 时）
  - 同时写入 HTTP 项目（`APIFOX_PROJECT_ID`）与 gRPC 项目（`APIFOX_GRPC_PROJECT_ID`）的同名变量；未配置 gRPC 项目 ID、与 HTTP 项目相同、或显式 `--no-grpc` 时自动跳过后者
  - 全局变量: 写入「环境管理 → 全局变量 → 项目内共享」的 `internalToken`（`--variable-name` 可改），写完回读校验；HTTP 项目全局参数写 `X-Internal-Token: Bearer {{internalToken}}`，gRPC 项目调试时 metadata 写 `internal-token: Bearer {{internalToken}}`
  - `--variable-scope environment`: 改为写环境变量，先导出目标环境已有变量再增量合并，不会动手工维护的其它变量（`environment get` 不返回 `variables`，只有 `apifox export` 带该字段）
  - `--json` 的 `apifox.http` 与 `apifox.grpc` 分别给出两个项目的写入结果与项目 ID，任一项目失败脚本返回非 0
- 生效范围: 四个服务的内部 HTTP 接口与内部 gRPC 方法（gRPC 服务端从 metadata `internal-token` / `x-internal-token` 读取同一枚令牌），网关的 `block-internal` 仍会拦截外部 HTTP 访问，该令牌只在直连服务端口或 Apifox 调试时使用

#### 服务间调用工具

1. Spring 项目使用 WebClient 客户端 `FastAPIClient`/`GoZeroClient`/`NestjsClient` 调用其他服务，`ServiceWebClient` 自动注入用户信息与内部令牌

- 机制: `ServiceWebClient` 统一注入 `X-User-Id`/`X-Username` 与内部 JWT，并通过 `@LoadBalanced`、Nacos 和 Spring Cloud LoadBalancer 获取服务实例，实现服务间安全调用和负载均衡

2. GoZero 项目使用 `ServiceDiscovery.CallService`（Nacos 服务发现 + 负载均衡），自动注入用户信息与内部令牌

- 机制: 通过 Nacos 获取实例并轮询负载均衡，构建请求头后发起 HTTP 调用

3. NestJS 项目使用 `NacosService.call`（Nacos 服务发现 + axios + axios-retry 重试 + opossum 熔断），自动注入用户信息与内部令牌

- 机制: Nacos 发现实例，自动拼装请求头并用 axios 请求下游服务，失败按重试与熔断策略处理

4. FastAPI 项目使用 `call_remote_service`（Nacos 服务发现 + httpx 共享连接池 + tenacity 重试 + 简易熔断），自动注入用户信息与内部令牌

- 机制: 从 Nacos 获取服务实例，合并默认请求头后用 httpx 发起调用，失败按 tenacity 策略重试

#### 内部调用客户端（Client）规范

内部调用统一放到独立 client 层，client **按目标服务拆分**，不按业务调用方拆分。底层通用 transport 与目标服务 client 分开存放。

**核心规则**:

1. 存在独立的底层 transport 文件（GoZero/FastAPI/NestJS），与目标服务 client 分开存放
2. 按目标服务拆分 client，不把所有调用塞进一个总 client
3. client 返回完整的 `{code, msg, data}` 响应结果，不做数据提取或响应解析
4. transport 层统一校验 HTTP 状态码和业务 `code` 是否为 200，非 200 则记录错误日志并抛出异常
5. 响应数据的类型转换和解析由业务层或 client 包内的公开解析函数处理

各技术栈的 client 落位方式：

**Spring**

```
src/main/java/.../infra/client/ServiceWebClient.java          # 通用 WebClient transport
src/main/java/.../infra/client/ServiceRequestOptions.java     # 可选请求头、请求体、查询参数和路径参数
src/main/java/.../infra/client/FastAPIClient.java              # FastAPI 客户端
src/main/java/.../infra/client/GoZeroClient.java               # GoZero 客户端
src/main/java/.../infra/client/NestjsClient.java               # NestJS 客户端
```

- 目标服务客户端文件使用 `<TargetService>Client.java`
- 通用请求统一调用 `ServiceWebClient.request(...)`
- `ServiceRequestOptions` 中的请求头、请求体、查询参数和路径参数均为可选项
- 服务名通过 Nacos 服务发现解析，不在客户端中硬编码实例 IP 和端口

**GoZero**

```
app/common/client/client.go                                  # 通用 transport（Nacos 发现+轮询负载均衡+熔断）
app/internal/client/fastapiClient/fastapiClient.go + type.go # FastAPI 客户端
app/internal/client/springClient/springClient.go + type.go   # Spring 客户端
app/internal/client/nestjsClient/nestjsClient.go + type.go   # NestJS 客户端
```

- 目录名 `<targetService>Client/`，结构体名 `<TargetService>Client`
- 每个目录内固定 `<targetService>Client.go` + `type.go`

**NestJS**

```
src/module/common/client/client.module.ts                     # 客户端模块（统一注册并导出）
src/module/common/client/springClient.service.ts              # Spring 客户端
```

- service 文件名 `<targetService>Client.service.ts`
- service 类名 `<TargetService>ClientService`
- 当前 NestJS 客户端只保留 Spring 客户端，其他服务调用客户端已移除

**FastAPI**

```
app/core/client/client.py                                    # 通用 transport（Nacos 发现+熔断+重试）
app/internal/clients/springClient.py                         # Spring 客户端
app/internal/clients/gozeroClient.py                         # GoZero 客户端
app/internal/clients/nestjsClient.py                         # NestJS 客户端
```

- 文件使用驼峰命名 `<targetService>Client.py`
- 类名使用 PascalCase `<TargetService>Client`

## 其他说明

### 内部 gRPC 调用说明

对外业务仍走 HTTP（APISIX 网关），四个服务之间的内部调用除原有 HTTP 外，还提供与内部 HTTP 接口一一对应的 gRPC 接口：`/internal/*` 接口在 gRPC 上以同名能力暴露，供服务间调用与调试使用。

#### 契约与代码生成

- 唯一契约源是根目录 `proto/`（`buf.yaml` 统一 lint 规则，关闭 `PACKAGE_VERSION_SUFFIX`），共 18 个 proto（Spring 10、GoZero 1、NestJS 4、FastAPI 3）、18 个 Service、94 个 UNARY 方法；仅供 HTTP 调度的 `/task/*` 不在其中
- `proto/**` 由 `scripts/codegen/gen-proto.py` 扫描四个服务已提交的 `docs/openapi.json` 生成：OpenAPI 中路径含 `/internal/` 的 operation 才纳入，已发布 RPC 命名与声明顺序从 proto 快照冻结，禁止手工编辑
- 生成顺序固定：改内部 DTO 后先 `./mix swag` 更新 OpenAPI，再执行 `bash scripts/codegen/gen-grpc.sh`（内部先跑 `gen-proto.py`，再按 `grpc_usage.py` 扫描到的源码实际使用情况裁剪产物）：Go pb、Python 驼峰 pb/`.pyi`/grpc 桩、Spring 按 provider 拆分的描述符 `grpc/<provider>.protoset`、NestJS 描述符 `grpcDescriptors.ts` + `grpcDescriptorModules/`；Swagger gRPC 调试描述符 `gateway/swagger-ui/grpc-descriptors.json` 保持全量 18 个 proto，支持 `--service <provider>` 局部生成
- 生成产物提交入库，CI `docs-consistency` 会重生成后比对零 diff

#### 服务端

- 四个服务统一配置 `GRPC_SERVER_ENABLED`（默认 `true`）、`GRPC_SERVER_PORT`（HTTP 端口 +10000，即 Spring `18081`、GoZero `18082`、NestJS `18083`、FastAPI `18084`）、`GRPC_SERVER_ACCESS_LOG`
- 启动成功后把 `grpc_port` 写入 Nacos 实例 metadata 作为 gRPC 寻址依据；启动失败只记日志并降级为纯 HTTP（不注册 `grpc_port`），不阻断 HTTP 服务启动
- 服务端鉴权拦截器从 metadata 的 `internal-token`（兼容 `x-internal-token`）读取 `Bearer <token>`，校验内部 JWT（与 HTTP 内部接口同一枚，密钥 `INTERNAL_TOKEN_SECRET`），失败返回 `unauthenticated`；同时透传 `x-user-id`、`x-username`、`x-session-id`、`authorization` 与 OTel trace

#### 客户端

- 四个服务的 client 层按同一语义实现（Spring `GrpcJsonClient`、GoZero `rpcclient`、NestJS `GrpcClientService`、FastAPI `grpcClient`）：`GRPC_CLIENT_ENABLED` 控制是否优先 gRPC，`GRPC_CLIENT_FALLBACK_HTTP` 控制是否回退 HTTP，`GRPC_CLIENT_ACCESS_LOG` 控制成功日志；单次调用超时默认 30000ms，消息收发上限 32 MiB
- 寻址：从 Nacos 取目标服务带合法 `grpc_port` 的健康实例，轮询 + 5 秒本地缓存，连接复用
- 重试与回退：仅只读幂等调用遇到 `UNAVAILABLE`/`DEADLINE_EXCEEDED`/`RESOURCE_EXHAUSTED` 时允许切换下一候选实例重试；候选耗尽或寻址失败才按开关回退到原 HTTP 客户端（寻址失败说明请求确定未发出，非幂等写在开关开启时也允许回退）；非幂等写绝不跨目标重发
- 请求/响应消息与 HTTP DTO 同名同字段，proto 用 `json_name` 保留原 JSON 键名，各语言侧完成 `{code,msg,data}` 互转，业务层调用方式与 HTTP client 保持一致

#### 文档与指标

- Apifox 侧用独立的 `GRPC` 类型项目承载 proto 契约，执行 `./mix apifox --grpc` 同步，详见 [gRPC proto 契约导入（./mix apifox --grpc）](#grpc-proto-契约导入mix-apifox---grpc)
- gRPC 指标（`mix_grpc_client_requests_total` 等）与告警规则见[可观测性组件](#可观测性组件)

### GraphQL 聚合查询说明

系统对外提供一个基于 Apollo Federation 的只读 GraphQL 聚合入口 `POST /graphql`，把四个服务的子图合并成一张公开 schema，由 NestJS 内嵌 Apollo Gateway 执行。

#### 子图与超图生成

- 四个服务各自暴露内部子图 `POST /_graphql`：
  - Spring：`spring-boot-starter-graphql` + `FederationSchemaFactory`，SDL 在 `spring/src/main/resources/graphql/query.graphqls`，端点由 `spring.graphql.path` 固定为 `/_graphql`，graphiql 与 introspection 关闭
  - GoZero：gqlgen 联邦模式（`gozero/app/internal/graphql/`），由 `bash scripts/codegen/gen-graphql.sh` 重新生成
  - NestJS：`@nestjs/graphql` 的 `ApolloFederationDriver`，SDL 来自 `tableSettings.schema.ts`，playground 与 introspection 关闭
  - FastAPI：`strawberry-graphql` 联邦 v2.3（`fastapi/app/internal/graphql/`），关闭 introspection
- 超图由 `node scripts/codegen/gen-graphql-supergraph.mjs` 从四个子图 SDL 组合（`@apollo/composition`），产出 `nestjs/src/module/common/graphqlGateway/supergraph.generated.ts`（含 `operationRoots` 白名单映射）与 `gateway/swagger-ui/graphql-descriptors.json`（调试面板与前端联调用的 `publicSchema`/`subgraphs` 描述）
- 对外只开放命名查询清单 `scripts/codegen/graphql-operations.json` 中的 23 个查询（如 `ArticleDetailQuery`、`SiteStatsOverviewQuery`、`ChatBootstrapQuery`），每个查询绑定唯一根字段；新增对外查询需同时更新该清单并重跑超图生成
- CI 的 GraphQL 专项 job 会重跑子图与超图生成，比对 `gozero/app/internal/graphql`、`supergraph.generated.ts`、`graphql-descriptors.json` 零 diff，并运行调试面板单测

#### 请求链路与安全

1. 网关：`/graphql` 路由（仅 `POST` 与 `OPTIONS`）先经 `forward-auth`（Spring 校验登录并注入 `X-User-Id`、`X-Username`、`X-Session-Id`），再按 `$http_authorization$remote_addr` 做 `limit-req` 限流（15 次/秒、突发 30、本地计数），超限返回 GraphQL 风格 429，`errors[].extensions.code=RATE_LIMITED`
2. NestJS 网关（`GraphqlGatewayService`）：`/graphql` 路由 body 上限 80KB，要求 `X-User-Id` 为正整数（否则 401 `UNAUTHENTICATED`）；内嵌 Apollo Server，关闭 introspection、批量请求、持久化查询与落地页；请求先过 `validateGraphqlRequest` 策略校验——`operationName` 必须在查询清单内且与唯一根字段匹配、只允许单个 `query` 操作、查询文本 ≤64KB 且 token ≤4000、选择深度 ≤8、字段 ≤160、根字段仅 1 个、别名 ≤12、总选择节点 ≤350、禁止未定义或循环片段；`WordCloudQuery`、`SiteStatsOverviewQuery` 两个统计类重查询另按用户 10 秒窗口限 5 次（单窗口最多 10000 个用户），超限返回 429 `RATE_LIMITED`
3. 子图调用（`NacosSubgraphDataSource`）：按超图里的子图服务名从 Nacos 发现健康实例，轮询并在失败时最多尝试两个实例（整体超时 5s，多实例时单实例 2.5s 后切换）；每个请求由 NestJS 内部令牌工具现场签发 30 秒有效、`serviceName=graphql-gateway`、绑定当前用户 ID 的内部 JWT，写入 `internal-token: Bearer <token>`，并透传用户头与 `traceparent`/`tracestate`
4. 子图侧：`/_graphql` 只允许 `POST`，四个子图统一校验内部令牌（服务名 `graphql-gateway`、`userId` 与透传 `X-User-Id` 一致），鉴权失败返回 GraphQL 风格 401；Spring、NestJS、FastAPI 子图关闭 introspection（GoZero 子图未显式关闭，仅靠内部令牌约束访问）；各子图将业务错误统一为带 `extensions`（`code`、`errorId`、`httpStatus`、`msg`、`service`）的 `errors` 项
5. 可观测性与限流：沿用 OTel 链路；NestJS 暴露 `mix_graphql_operations_total{operation_name,outcome=success|partial|error|rejected}` 与 `mix_graphql_operation_duration_seconds{operation_name}`

#### 开关

- 四个服务统一使用 `GRAPHQL_ENABLED`（默认 `true`）：关闭后 Spring 的 `/_graphql` 返回 404，GoZero 不注册子图路由，FastAPI 不注册子图路由，NestJS 既不注册子图也不挂载 `/graphql` 网关

#### Apifox 同步

- `./mix apifox --graphql` 把命名查询同步到顶层 `GraphQL` 目录，`./mix apifox-check --graphql` 只读校验，详见 [GraphQL 查询同步](#graphql-查询同步)

### 最小可运行目录生成

`./mix skeleton [目标目录] [--force]` 用于生成仅含编排配置的最小目录，供服务器脱离源码单独运行 compose 栈。默认目标为 `../mix-web-demo-minimal`；目标非空时需显式追加 `--force` 才会清空，且不允许指向源码仓库根目录、父目录或已有工程目录。

生成目录结构：

```text
docker-compose.yml
mix                    # 精简启动器，仅保留 compose up/down/status/logs
spring.env.docker      # 四个服务的运行环境变量，平铺在根目录
gozero.env.docker
nestjs.env.docker
fastapi.env.docker
gateway/               # APISIX 配置与 swagger-ui 静态资源
observability/         # Loki / Prometheus / Grafana / Tempo / Collector 配置
scripts/               # compose 启动链路所需脚本
static/                # pic / excel / upload / word 挂载目录，保持为空
```

目录中不含四个服务的源码、服务目录、yaml 配置、DDL 备份（`db/`）、开发用 `.env` / `.env.example`、git 配置文件与 `logs/`；yaml 配置随镜像打包，`logs/` 由启动脚本创建，镜像仓库前缀已写入生成的 `docker-compose.yml` 与启动脚本，因此不需要根目录 `.env`。

生成后启动：

```bash
./mix skeleton ../deploy-minimal
cd ../deploy-minimal
./mix compose up
```

四个 `*.env.docker` 优先复制源仓库中已有的同名文件；不存在时从各服务 `.env.example` 派生，并把数据库、Redis、RabbitMQ、Nacos、ElasticSearch 与 OTel 地址替换为容器服务名，RabbitMQ vhost 统一改为 `/`。JWT、OSS、OAuth、API Key 等占位值仍需按实际填写；基础中间件需提前启动，生成目录内的 `mix` 只提供 `./mix compose up|down|status|logs` 与帮助命令。

### GoZero 代码生成

GoZero 代码生成统一通过根目录 `mix` 脚本调用，`mix` 会把参数透传到 `scripts/codegen/goctl-api-init.sh` 或 `scripts/codegen/goctl-orm-init.sh`，再由这两个脚本调用 `gozero/script/goctl` 下的实际生成脚本。

调用链如下：

```bash
./mix goctl-api [args...]
# -> scripts/codegen/goctl-api-init.sh [args...]
# -> gozero/script/goctl/genApi.sh [args...]

./mix goctl-orm [args...]
# -> scripts/codegen/goctl-orm-init.sh [args...]
# -> gozero/script/goctl/genOrm.sh [args...]
```

项目内置 goctl 模板目录为 `gozero/template`，API 和 ORM 生成脚本默认都会使用该模板目录，不依赖开发机全局 goctl 模板。模板与已生成文件都不包含 goctl 版本注释（`// goctl {{.version}}`、`//  goctl version: x.y.z` 已移除），同一份 `.api` 在不同 goctl 版本下生成结果一致，不产生无意义的版本 diff。

常用命令：

```bash
# 生成 API 代码
./mix goctl-api

# 生成 API 代码，并同步生成 Swagger/OpenAPI
./mix goctl-api -s

# ORM dry-run，只打印将要执行的 goctl 命令
./mix goctl-orm

# 真正生成 ORM 代码
./mix goctl-orm -s

# 只生成某一个 SQL
./mix goctl-orm -s -pattern user.sql

# 指定 SQL 目录、输出目录或模板目录
./mix goctl-orm -s -srcDir gozero/script/sql -outDir ./gozero/app/model
./mix goctl-api --template gozero/template
./mix goctl-orm -s --template gozero/template
```

参数说明：

| 命令        | 参数                | 说明                                          |
| ----------- | ------------------- | --------------------------------------------- |
| `goctl-api` | `-s`                | 生成 API 代码后，同时生成 Swagger/OpenAPI     |
| `goctl-api` | `--template <path>` | 指定 goctl 模板目录，默认`gozero/template`    |
| `goctl-orm` | `-s`                | 执行生成；不加时只 dry-run 打印命令           |
| `goctl-orm` | `-srcDir <path>`    | 指定 SQL 文件目录，默认`gozero/script/sql`    |
| `goctl-orm` | `-outDir <path>`    | 指定 model 输出目录，默认`./gozero/app/model` |
| `goctl-orm` | `-pattern <glob>`   | 指定 SQL 匹配规则，默认`*.sql`                |
| `goctl-orm` | `--template <path>` | 指定 goctl 模板目录，默认`gozero/template`    |

ORM 生成会按表名落到项目现有目录结构，例如 `sub_category.sql` 会生成到 `gozero/app/model/subCategory`。生成的 `*_gen.go` 提供结构体和基础 sqlx CRUD 实现；业务自定义查询应在对应的 model 文件中使用 sqlx 编写。

### 生成产物校验

`./mix lint gozero` 会调用 `gozero/script/goctl/checkGenerated.sh` 校验 goctl 生成产物是否被人工改动，全部校验都在临时目录内进行，不修改仓库文件：

1. 带 `// Code generated by goctl. DO NOT EDIT.` 标记的文件不允许修改：脚本用 `gozero/template` + `gozero/api/main.api` + `gozero/script/sql` 在临时 go module 里重新生成后逐个比对内容（先 `gofmt` 归一化，只忽略格式化差异），人工改动或删除都会报错并打印 diff
2. 带 `// Code scaffolded by goctl. Safe to edit.` 标记的文件允许编写业务代码，只校验首行标记注释未被改写或删除，文件内容不做限制；与生成骨架同名但从未带过标记的手写实现（如 `app/internal/middleware/recoveryMiddleware.go`）会跳过校验

其他约定：

1. 校验失败时不要手工修改生成文件，改用 `./mix goctl-api` / `./mix goctl-orm` 重新生成
2. goctl 或 go 未安装时该步骤跳过并提示，不影响其余检查结果
3. goctl 生成路由分组的顺序存在小概率不确定性，脚本在比对不一致时会自动重新生成最多 3 次再判定，避免把工具抖动误判成人工改动

> 在仓库根目录直接执行 goctl 会污染仓库：goctl 在 Windows 下判定模块有缺陷（`go env GOMOD` 返回 `NUL` 而非 `/dev/null`），会以调用者的当前目录为基准回退执行 `go mod init`、`go work use`，从而在仓库根目录生成多余的 `go.mod` 并把 `go.work` 改成 `use (. / ./gozero/app)`。手工执行 goctl 前先 `cd` 到模块内（如 `gozero/app`）；`checkGenerated.sh` 的生成阶段已切到临时目录，不受影响。

### FastAPI MCP 工具扩展说明

管理员在「后台管理 → AI 管理 → MCP 配置」维护 `mcp_server_config` 中的连接档案，也可通过 `/mcp-servers` 管理接口操作。新建档案默认停用，可先测试工具发现。所有启用的 AI 共用全部已启用的 MCP 档案，每条档案可以独立启停。没有启用档案时，MCP 工具集为空，聊天和评论生成继续运行。

在档案中直接填写连接参数。远程 `sse` 或 `streamable_http` 使用 HTTP(S) URL，可配置请求头。本地 `stdio` 使用 FastAPI 运行环境中可执行的命令，可配置参数和环境变量。档案凭据仍在管理接口响应和日志中脱敏。

档案变更后清理本地和 Redis 缓存，后续请求按新配置装配。工具发现失败时跳过 MCP 工具组，其他工具仍可使用。工具名称采用 `mcp_{服务名}_{工具名}`，发现与调用各自使用短连接。

相关实现见 [MCP 管理路由](fastapi/app/internal/api/mcpAdmin/mcpAdminRouter.py)、[MCP 工具](fastapi/app/internal/agents/tools/mcpTools.py)和[建表脚本](db/mysql/fastapi/mcp_server_config.sql)。

### FastAPI Agent 工具说明

FastAPI 部分提供了基于 LangChain 的 AI Agent 工具，AI 模型可以通过这些工具进行数据查询和分析。

#### 1.SQL 数据库工具

SQL 工具按服务做了完全隔离：FastAPI Agent 会为每个服务加载独立的 SQL 工具，每个工具只允许查询该服务自己归属的表（表名白名单控制）。AI 模型可根据问题自动选择合适的服务工具：

| 工具名称                    | 所属服务 | 功能          | 可访问表                                                                                     |
| --------------------------- | -------- | ------------- | -------------------------------------------------------------------------------------------- |
| `get_fastapi_table_schema`  | FastAPI  | 获取表结构    | `ai_history`、`ai_user_summary`、`ai_call`、`ai_user_config`、`mcp_server_config`（返回时过滤 `env_json`、`headers_json`、`args_json`） |
| `execute_fastapi_sql_query` | FastAPI  | 执行 SQL 查询 | 同上（`mcp_server_config` 禁止查询 `env_json`、`headers_json`、`args_json`）                                       |
| `get_spring_table_schema`   | Spring   | 获取表结构    | articles、user、comments、likes、collects、focus、category、sub_category、category_reference、authorization、notification_outbox、sync_event_outbox |
| `execute_spring_sql_query`  | Spring   | 执行 SQL 查询 | 同上                                                                                                  |
| `get_gozero_table_schema`   | GoZero   | 获取表结构    | `chat_messages`、`user_notifications`、`realtime_connections`、`realtime_user_cursors`               |
| `execute_gozero_sql_query`  | GoZero   | 执行 SQL 查询 | 同上                                                                                                  |
| `get_nestjs_table_schema`   | NestJS   | 获取表结构    | `user_table_settings`、`oss_object`、`download`、`oauth2`、`task`、`verification_code`               |
| `execute_nestjs_sql_query`  | NestJS   | 执行 SQL 查询 | 同上                                                                                                  |

安全约束（所有服务统一生效）：

- 仅支持只读语句（`SELECT`/`WITH`/`SHOW`/`DESC`/`DESCRIBE`/`EXPLAIN`）
- 表名必须在该服务对应的白名单内，否则拒绝执行
- 强制 `LIMIT` 子句，且上限为 100 行
- 支持参数化占位符（`:paramName`），先移除字符串字面量再做校验，避免误判
- 查询敏感表 `mcp_server_config` 时禁止引用 `env_json`、`headers_json`、`args_json` 私密字段，禁止使用 `*` 或 `别名.*` 通配符（`COUNT(*)` 除外），必须显式列出非敏感字段；`GetTables` 返回该表结构时也会过滤掉这三个字段；管理接口返回时同样对 `env_json`、`headers_json`、`args_json` 做掩码处理

其中：

- FastAPI 工具本地直连自己的 `ai_history`、`ai_user_summary`、`ai_call`、`ai_user_config`、`mcp_server_config` 表
- Spring、GoZero、NestJS 以及 FastAPI 本地 SQL 工具均通过各自服务的白名单与 MySQL `information_schema` 动态读取表结构，新增表后只需维护对应服务白名单

#### 2.RAG 向量搜索工具

基于 PostgreSQL + Qwen 嵌入模型的文章向量搜索：

| 工具名称          | 功能         | 参数         | 说明                                                          |
| ----------------- | ------------ | ------------ | ------------------------------------------------------------- |
| `search_articles` | 向量语义搜索 | 问题或关键词 | 基于语义相似度搜索相关文章，返回相似度最高的 N 篇文章内容片段 |

#### 3.MongoDB 日志查询工具

查询系统日志和 API 调用记录：

| 工具名称                   | 功能     | 参数              | 说明                                          |
| -------------------------- | -------- | ----------------- | --------------------------------------------- |
| `list_mongodb_collections` | 列出集合 | 无                | 获取 MongoDB 中允许查询的 collection 及其基本信息 |
| `query_mongodb`            | 通用查询 | JSON 格式查询参数 | 查询白名单内 collection，支持条件过滤和结果限制   |
| `aggregate_mongodb`        | 聚合查询 | JSON 格式聚合参数 | 在白名单内 collection 上执行受限只读聚合管道       |

当前离线白名单集合为 `apilogs`（接口调用日志）、`articlelogs`（文章行为日志）、`logdeletions`（日志删除墓碑，仅含删除事件元数据，不含日志正文）。

**MongoDB 查询参数格式示例：**

```json
{
  "collection_name": "apilogs",
  "filter_dict": { "userId": 122, "responseTime": { "$gt": 200 } },
  "limit": 20
}
```

#### 4.Neo4j 知识图谱工具

基于 Neo4j 查询文章、用户、分类、标签之间的实体关系：

| 工具名称                        | 功能               | 参数                   | 说明                                                                                         |
| ------------------------------- | ------------------ | ---------------------- | -------------------------------------------------------------------------------------------- |
| `execute_knowledge_graph_query` | 预定义图谱查询     | `query_name`、`params` | 查询文章详情、分类文章、作者文章、同分类相似文章、关注链推荐、热门文章、标签排行、个性化推荐 |
| `execute_custom_cypher_query`   | 自定义 Cypher 查询 | 只读 Cypher 语句       | 仅允许只读查询，用于复杂实体关系分析                                                         |

预定义查询名称：

| 查询名称                         | 说明                               | 访问方式    |
| -------------------------------- | ---------------------------------- | ----------- |
| `article_detail`                 | 查询文章详情，包括作者、分类、标签 | OGM         |
| `category_articles`              | 查询某个子分类下的热门文章         | OGM         |
| `user_articles`                  | 查询某个作者发布的文章             | OGM         |
| `similar_articles_same_category` | 查询同分类下的相似热门文章         | OGM         |
| `top_viewed_articles`            | 查询浏览量最高的文章               | OGM         |
| `user_interest_chain`            | 查询用户关注链上的兴趣文章         | 原始 Cypher |
| `tag_graph`                      | 查询标签关联文章数量排行           | 原始 Cypher |
| `user_recommendation`            | 基于用户点赞/收藏标签做个性化推荐  | 原始 Cypher |

适合触发知识图谱工具的问题示例：

```text
知识图谱里标签关联文章最多的是哪些
查询文章 ID 为 1 的图谱详情，包括作者、分类和标签
和文章 ID 为 1 同分类的热门文章有哪些
根据知识图谱，推荐用户 ID 为 1 可能喜欢的文章
用户 ID 为 1 关注的人点赞过哪些文章
```

对应数据同步任务：

- 定时任务文件：`fastapi/app/internal/tasks/logic/neo4jSyncTask.py`
- 手动触发接口：`POST /task/sync-neo4j`（无增量事件参数，按 `force_full` 执行增量兜底或全量重建；正常增量事件由 MQ 消费处理）
- Neo4j 客户端：`fastapi/app/core/db/neo4j.py`
- OGM 图谱模型：`fastapi/app/internal/models/graph/`

批量同步仍使用 `UNWIND` 批量写入等原始 Cypher（逐对象 OGM 写入会导致数量级性能退化），约束创建同样保留原始 Cypher。

#### 5.其他工具

- **意图路由工具 (intentRouter.py)**: 用于自动识别用户意图并路由到不同的处理模块
- **用户权限管理 (userPermissionManager.py)**: 管理和校验用户权限，实现细粒度访问控制

### FastAPI Agent 上下文压缩说明

FastAPI 的 AI 聊天不把全部历史原文塞进提示词，而是采用「预算裁剪 + 用户级记忆摘要（compact）」两级压缩：水位线之后的近期轮次按预算注入原文，更早轮次由模型折叠进摘要并落库，下一轮只带摘要与窗口内原文。历史记录表 `ai_history` 保持完整，压缩只影响注入给模型的内容，不删除业务数据。

#### 1.记忆摘要表

摘要按用户维度唯一保存，表结构见 `db/mysql/fastapi/ai_user_summary.sql`：

| 字段                         | 说明                                              |
| ---------------------------- | ------------------------------------------------- |
| `summary`                    | 已折叠历史的摘要正文，为空表示尚未压缩过          |
| `last_summarized_history_id` | 压缩水位线，已折叠进摘要的 `ai_history.id` 最大值 |
| `summarized_count`           | 累计折叠轮数，仅用于观测                          |

`user_id` 唯一索引保证同一用户只有一行摘要；用户清空历史时，摘要与 `ai_history` 在同一个事务内删除，避免出现「历史已清空、记忆仍存在」的不一致。

#### 2.历史预算推导

历史可用预算不单独配置，由模型窗口扣除提示词与各项预留后推导：

```text
历史预算 = context_window_tokens
         - 系统提示词与用户提示词的估算 token
         - context_output_reserve_tokens
         - context_tool_reserve_tokens（仅 Agent 路径，直连闲聊路径不扣）
```

预算被占满（结果 ≤ 0）时，本轮既不注入历史也不触发压缩，优先保证请求可用，并记录一条告警日志。

token 估算不使用各家分词器，按字符类别保守折算（`app/core/constants/defaults.py`）：CJK 字符 1 字符 1 token、其余字符 4 字符 1 token，每条消息另加 4 token 固定开销；比较时再乘 `context_safety_ratio` 安全系数，只用于预算判断，不作为计费依据。

#### 3.裁剪与触发规则

1. 单次最多读取水位线之后的 `context_candidate_rounds` 轮候选历史
2. 单条提问/回复先按 `context_single_message_chars` 截断（追加 `...` 标记）
3. 先保留最近 `context_keep_rounds` 轮，再在预算内向前扩展更早轮次
4. 保留窗口自身超预算时从最旧一轮开始丢弃；仅剩一轮仍超预算时按剩余额度截断，保证最新一轮始终在窗口内
5. 未进入注入窗口的轮次即为待折叠对象；即使未溢出，只要摘要 + 历史的保守估算超过 `历史预算 × context_compact_trigger_ratio`，也会提前折叠保留窗口之外的轮次

命中候选轮数上限时，水位线与本轮最早记录之间被查询跳过的更早记录会一并补进本次折叠，避免随着水位线推进被永久排除在记忆之外。

#### 4.压缩调用与失败降级

1. 压缩是一次独立的模型调用，`run_name` 为 `chat.memory.compact`，`metadata.memory_compact_rounds` 记录本次折叠轮数，因此能在 LangSmith 中与业务问答区分开
2. 待折叠内容按单条 `context_single_message_chars`、整批 `context_compact_input_chars` 收敛后与既有摘要一起送进模型；未纳入本批的记录仍在水位线之后，下一轮继续折叠
3. 摘要超过 `context_summary_max_chars` 时不截断也不落库，保留旧摘要且不推进水位线，下一轮重新合并
4. 压缩调用失败或返回空内容时只告警：本轮退回「旧摘要 + 窗口内原文」作答，水位线不动，历史不会丢失
5. 压缩成功后按新摘要长度重新收敛一次注入窗口，保证替换摘要后仍不超预算
6. 触发压缩时通过 SSE 下发 `thinking` 帧（如「历史记忆整理: 已将较早的 N 轮对话折叠进长期记忆摘要」），前端与历史记录的思考字段可直接展示，非流式接口通过 `notes` 参数回传给调用方落库

另外：只有真实用户的 `user_id > 0` 才读写记忆，系统调用身份（`SYSTEM_USER_ID`）不加载历史，避免所有未登录请求共用同一个记忆桶；直连闲聊路径把摘要并入系统消息，Agent 路径则把「历史对话摘要 + 历史对话」拼进用户输入。

#### 5.配置项

配置位于 `fastapi/application.yaml` 的 `agent.closeai` 段，均可通过环境变量覆盖，缺省值即部署兜底：

| 配置项                          | 环境变量                             | 默认值  | 说明                                 |
| ------------------------------- | ------------------------------------ | ------- | ------------------------------------ |
| `context_window_tokens`         | `CHAT_CONTEXT_WINDOW_TOKENS`         | `32768` | 模型上下文窗口，历史预算由它推导     |
| `context_output_reserve_tokens` | `CHAT_CONTEXT_OUTPUT_RESERVE_TOKENS` | `2048`  | 为模型输出预留的 token               |
| `context_tool_reserve_tokens`   | `CHAT_CONTEXT_TOOL_RESERVE_TOKENS`   | `4000`  | 工具定义与 Agent 中间步骤预留        |
| `context_compact_trigger_ratio` | `CHAT_CONTEXT_COMPACT_TRIGGER_RATIO` | `0.8`   | 历史占用达到预算的比例即触发压缩     |
| `context_keep_rounds`           | `CHAT_CONTEXT_KEEP_ROUNDS`           | `4`     | 始终保留原文的最近轮数，压缩时不折叠 |
| `context_candidate_rounds`      | `CHAT_CONTEXT_CANDIDATE_ROUNDS`      | `40`    | 单次读取的未压缩候选历史轮数上限     |
| `context_safety_ratio`          | `CHAT_CONTEXT_SAFETY_RATIO`          | `1.2`   | token 估算安全系数，用于保守裁剪     |
| `context_single_message_chars`  | `CHAT_CONTEXT_SINGLE_MESSAGE_CHARS`  | `2000`  | 单条历史消息进入上下文的最大字符数   |
| `context_summary_max_chars`     | `CHAT_CONTEXT_SUMMARY_MAX_CHARS`     | `1200`  | 用户级摘要的最大字符数               |
| `context_compact_input_chars`   | `CHAT_CONTEXT_COMPACT_INPUT_CHARS`   | `12000` | 单次压缩折叠进提示词的最大字符数     |

`context_candidate_rounds` 小于 `context_keep_rounds` 时会自动抬升到保留轮数，否则保留窗口取不到足够历史。

#### 6.相关代码

- 预算配置、token 估算与裁剪：`fastapi/app/internal/services/llm/contextBudget.py`
- 记忆加载、压缩与提示词组装：`fastapi/app/internal/services/llm/baseAIService.py`
- 摘要读写：`fastapi/app/internal/crud/aiUserSummary.py`、模型 `fastapi/app/internal/models/mysql/aiUserSummary.py`
- 压缩提示词与思考文案：`fastapi/app/core/constants/prompts.py`、`fastapi/app/core/constants/messages.py`

### 登录相关

#### 密码摘要处理

用户密码采用「前端 SHA256 摘要 + 服务端 BCrypt 加盐」的方案，明文不会以原文形式经过接口，服务端也拿不到原文。前端提交前先把密码计算成 SHA256，取 64 位十六进制摘要，放进 `password` 或 `new_password` 字段：

```js
async function sha256Hex(password) {
  const buf = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(password),
  );
  return [...new Uint8Array(buf)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
```

明文仍需前端自行校验：8 到 20 位且包含字母和数字。服务端只见摘要，只校验 64 位十六进制格式，不符返回 400「密码必须为64位SHA256摘要」，无法校验明文强度。摘要大小写都接受。

需要传摘要的接口：

| 方法 | 路径                          | 字段           | 是否必填                           |
| ---- | ----------------------------- | -------------- | ---------------------------------- |
| POST | `/users/login`                | `password`     | 必填                               |
| POST | `/users/register`             | `password`     | 必填                               |
| POST | `/users/email/reset-password` | `new_password` | 必填                               |
| POST | `/users`                      | `password`     | 可选，不传用配置中的默认密码       |
| PUT  | `/users`                      | `password`     | 仅管理员可选填写，不传则保留原密码 |

管理员重置接口 `POST /users/admin/reset-password/{user_id}` 与 `POST /users/admin/reset-all-passwords` 的请求体支持可选 `password` 摘要：传了就重置为该摘要对应的密码，不传或空请求体则用 `USER_DEFAULT_PASSWORD` 配置的默认密码。

服务端自身产生的密码（创建用户未传密码、GitHub 首次注册建号、管理员重置未指定密码）同样先做 SHA256 再 BCrypt，与前端链路的存储格式一致。因此用默认密码登录时，前端也要传该默认密码的 SHA256 摘要。

历史账号此前按 `BCrypt(明文)` 存储，改造后不能再用摘要登录，需要先通过管理员重置接口重置密码。

#### OAuth2 登录流程

GitHub 使用现有回跳格式，Google 回跳携带 `provider=google`。账号安全页通过带认证的 `GET /{provider}/authorize?intent=bind` 发起绑定。绑定完成后回到配置的账号安全页，通过 `GET /users/me/authorizations` 查询结果。解绑使用 `POST /users/{provider}/unbind`。每次回调处理结果由 `OAuth2Service` 写入 MySQL `oauth2` 表（第三方平台、login/bind 意图、用户 ID、成功标志与原因码），不保存授权码、state 与令牌。

#### 前置条件

1. 在 GitHub 注册 OAuth App，登记网关的 `/github/callback` 地址。
2. 在 Google Auth Platform 创建 Web 应用客户端，登记网关的 `/google/callback` 地址，并按项目的受众配置测试账号。
3. 将两个平台的 Client ID、Client Secret 和回跳地址注入 NestJS。环境变量名见 [NestJS 配置模板](nestjs/.env.example)。本地开发使用 `nestjs/.env`，仓库内 Compose 部署使用 `nestjs/.env.docker`。
4. 存量环境在维护窗口按 [OAuth2 存量迁移说明](docs/oauth2-migration.md) 回填 GitHub 绑定，并重建用户 ODS。

#### 令牌与会话管理

所有登录方式最终都由 Spring 签发 JWT 访问令牌与刷新令牌，并把会话写入 Redis。访问令牌默认 1 小时（`JWT_ACCESS_EXPIRATION=3600000` 毫秒），刷新令牌默认 7 天（`JWT_REFRESH_EXPIRATION=604800000` 毫秒）。`POST /users/token/refresh` 用刷新令牌轮换出新的访问令牌与刷新令牌，旧刷新令牌随即失效；轮换过程用 Redis 锁 `lock:token:refresh:{refreshToken}` 防止并发重复刷新。

会话按 `user:session:{userId}:{sessionId}` 存储，刷新令牌索引为 `user:refresh:{refreshToken}`，用户的会话集合为 `user:sessions:{userId}`。`POST /users/logout` 只清除当前访问令牌对应的会话，`POST /users/kick-other-devices` 保留当前设备并踢出其余设备，管理员可用 `POST /users/force-logout/{user_id}` 强制下线指定用户的全部会话。定时任务每分钟扫描过期令牌，通过 Redis 分布式锁保证多实例只执行一次清理。

`GET /users/me/authorizations` 返回当前账号的第三方绑定列表。跨服务调用使用另一套短时效内部令牌 `X-Internal-Token`（默认 60 秒），由各服务客户端自行签发并透传，与用户登录 JWT 互不相同；网关 `forward-auth` 校验的是用户 JWT，业务服务上的 `@RequireInternalToken` 校验的是内部令牌。

#### 图形验证码

`GET /users/captcha` 返回验证码 ID 与 base64 图片，验证码为 4 位、图片 130×40，答案存 Redis 并在 5 分钟后过期。校验使用 `captchaId` 与 `captchaText`，成功后立即删除，错误或过期返回 401；同一个验证码不能重复使用。

图形验证码是所有登录入口的第一层校验：密码登录单独校验它，邮箱验证码登录与手机号验证码登录则通过 `Mono.zip` 并行校验图形验证码和邮箱/短信验证码，任一失败即拒绝登录，全部通过后才删除图形验证码并建立会话。前者用于拦截自动化脚本，后者用于验证用户持有邮箱或手机号，二者不能互相替代。

#### 微信登录流程

登录链路分布在 NestJS（小程序码、扫码状态、换取 openid、签发票据）与 Spring（查找或创建用户、签发站内 JWT）两侧，相关实现位于 `nestjs/src/module/integration/wechat/`、`spring/src/main/java/com/hcsy/spring/web/controller/UserController.java`。

`intent=bind` 走同一套扫码流程，但出码接口要求已登录：确认阶段改为调用 `POST /users/internal/wechat-miniprogram/bind` 绑定当前账号，轮询终态为 `bound` 或 `failed`（`conflict` / `oauth_failed`）；解绑使用 `POST /users/wechat-miniprogram/unbind`。`action=cancel` 终止本次扫码，终态为 `cancelled`。

| 接口                                    | 网关鉴权                       | 作用                                                   |
| --------------------------------------- | ------------------------------ | ------------------------------------------------------ |
| `GET /wechat/qrcode`                    | 公开，`intent=bind` 时要求登录 | 生成扫码会话与小程序码                                 |
| `GET /wechat/qrcode/status`             | 公开                           | 轮询扫码状态，确认态返回一次性票据                     |
| `POST /wechat/miniprogram/login`        | 公开                           | 用 `code` 与 `scene` 换 `confirmToken`，此时不创建账号 |
| `POST /wechat/miniprogram/confirm`      | 公开，凭 `confirmToken`        | 确认或取消登录、绑定                                   |
| `POST /users/wechat-miniprogram/token`  | 公开，凭票据                   | 换取站内 JWT，落 Redis 多设备会话                      |
| `POST /users/wechat-miniprogram/unbind` | 要求登录                       | 解绑当前账号的微信身份                                 |

#### 邮箱验证码登录流程

实现位于 `spring/src/main/java/com/hcsy/spring/application/service/impl/EmailVerificationServiceImpl.java` 与 `nestjs/src/module/integration/mail/`。验证码由 Spring 生成，NestJS 只负责通过 SMTP 发送邮件。

`POST /users/email/send` 生成 6 位验证码后写入 Redis key `email:verify:{type}:{email}`（10 分钟），再经内部接口 `POST /email/internal/send-code` 交给 NestJS 异步发信，邮件主题与模板按 `type` 区分。`POST /users/email-login` 并行校验图形验证码与邮箱验证码，通过后再按邮箱查找用户并创建会话；邮箱不存在时直接返回 404，**不会自动注册**。

| 接口                               | 用途                                                           |
| ---------------------------------- | -------------------------------------------------------------- |
| `POST /users/email/send`           | 发送验证码，支持 `register`、`login`、`reset`、`bind` 四种场景 |
| `POST /users/email-login`          | 邮箱加图形验证码加邮箱验证码登录，要求邮箱已注册               |
| `POST /users/email/bind`           | 已登录用户绑定或更换邮箱                                       |
| `POST /users/email/reset-password` | 已绑定邮箱的用户重置密码                                       |

注册场景使用 `register` 类型验证码并同时标记邮箱已验证，标记保留 24 小时；绑定与重置密码分别使用 `bind` 与 `reset` 类型验证码， Redis key 按 `type` 隔离。

#### 手机号验证码登录流程

实现位于 `nestjs/src/module/integration/sms/` 与 `spring/src/main/java/com/hcsy/spring/application/service/impl/SmsVerificationServiceImpl.java`。验证码由阿里云号码认证服务生成，Spring 保存并校验。

`POST /users/sms/send` 校验手机号与 `type`（`login`、`reset`、`bind`）后异步受理，经内部接口 `POST /sms/internal/send-code` 调用 NestJS，NestJS 调阿里云 `SendSmsVerifyCode` 并在响应中取回 `verifyCode`，回传 Spring 写入 Redis key `sms:verify:{type}:{phone}`。`POST /users/sms-login` 同样并行校验图形验证码与短信验证码，通过后按手机号查找或创建用户，再创建会话返回 JWT。

| 接口                             | 用途                                                     |
| -------------------------------- | -------------------------------------------------------- |
| `POST /users/sms/send`           | 发送验证码，支持 `login`、`reset`、`bind` 三种场景       |
| `POST /users/sms-login`          | 手机号加图形验证码加短信验证码登录，未注册时自动创建账号 |
| `POST /users/sms/bind`           | 已登录用户绑定或更换手机号                               |
| `POST /users/sms/reset-password` | 已绑定手机号的用户重置密码                               |

### 邮箱说明

NestJS 部分的邮箱登录使用 QQ 邮箱配置发送，需单独配置 QQ 邮箱授权码，以下为发送与校验环节的注意事项。

1. 验证码由 Spring 使用 `SecureRandom` 生成并存 Redis，NestJS 不保存验证码明文；邮件发送是异步的，发信失败只记录日志，接口返回成功不代表邮件已送达；NestJS 在邮件实际发送成功或失败后向 `verification_code` 写入发送记录（只保存目标摘要与脱敏邮箱）。
2. `Defaults.EMAIL_CODE_TTL_MINUTES`（默认 10）会传给邮件模板用于展示有效期，必须与 `EMAIL_CODE_TTL_SECONDS`（默认 600 秒）保持一致。
3. `POST /users/email-login` 同时校验图形验证码与邮箱验证码，任一失败即返回 401；图形验证码校验通过后立即删除，防止复用。
4. 邮箱验证码登录**不会自动创建账号**，未注册的邮箱返回 404；手机号验证码登录则会在未注册时自动建号，两者行为不同。
5. 校验成功后立即从 Redis 删除验证码，防止重放；`type` 不匹配时校验不通过，不能用注册验证码完成登录。
6. SMTP 配置位于 `nestjs/src/config/application.yaml` 的 `mail` 段，默认使用 QQ 邮箱 `smtp.qq.com:465` 加 SSL；`MAIL_USERNAME`、`MAIL_PASSWORD`、`MAIL_FROM` 留空时不创建传输器，调用发信接口会返回服务端错误。
7. 邮件服务日志中的邮箱按前三后两位规则脱敏，验证码不打印明文；业务接口的 `@ApiLog` 对验证码字段做了排除。

### 微信注意事项

1. **认证与出码**：`mode=preview` 时只返回 `scene` 不请求微信出码；`mode=release` 才调用 `getUnlimitedQRCode`。微信侧要求小程序具备对应的接口权限，权限不足时返回 `85412`，对应提示为「小程序主体未通过微信认证，暂时无法生成小程序码」。正式版出码还会校验 `pages/login/confirm` 是否已发布，未发布返回 `41030 page not exist`；联调可先把 `WECHAT_MINIPROGRAM_ENV_VERSION` 设为 `trial` 或 `develop`。
2. **配置位置**：`nestjs/src/config/application.yaml` 的 `wechat.miniprogram` 段，环境变量为 `WECHAT_MINIPROGRAM_APP_ID`、`WECHAT_MINIPROGRAM_APP_SECRET`、`WECHAT_MINIPROGRAM_MODE`、`WECHAT_MINIPROGRAM_ENV_VERSION`，另有票据与确认令牌有效期配置。本地开发用 `nestjs/.env`，容器部署用 `nestjs/.env.docker`，改 `MODE=release` 时两处模板要同步。
3. **凭证复用**：`access_token` 使用微信稳定版接口获取，缓存在 Redis 并由分布式锁保证多实例只有一个实例刷新；凭证被微信拒绝时强制刷新后重试一次。不要在每个请求里直接向微信申请凭证。
4. **时效与原子性**：`wx.login` 的 `code` 一次性有效（`40029` / `40163` 表示已失效）；扫码票据默认 300 秒，确认令牌默认 120 秒。状态流转全部走 Redis Lua 原子脚本，票据只对第一次轮询可见，读取后立刻转为 `consumed`，防止重复兑换。
5. **身份数据边界**：当前只使用 `openid` 作为第三方唯一标识，`unionid` 固定写为 `null`，昵称是 `微信用户xxxxxx` 形式的占位值。要打通公众号、APP 等多个端，需要先绑定微信开放平台账号并扩展 `authorization` 表与身份构造逻辑。
6. **日志脱敏**：`code`、`scene`、`confirmToken`、`ticket` 在 `@ApiLog` 的 `excludeFields` 中排除，不会随接口日志进入 `api-log-queue`；排查时只能从服务端日志与 Redis 状态定位。
7. **权限申请位置**：小程序后台「开发 → 开发管理 → 接口设置」列出需要单独申请的接口（位置、手机号、直播、音视频等）。认证只解决「高级接口可用」，不替代主体类型要求，也不替代小程序备案。
8. **主体限制**：已认证的个人主体可用小程序码、`code2Session`、订阅消息、内容安全、客服消息；微信支付普通商户号、手机号快速验证组件、后台持续定位、直播与 NFC 交通卡仍要求企业或特定行业资质。个人主体的虚拟支付需服务类目含「工具」且完成认证与备案，月支付限额 10 万元。
9. **位置类能力**：若后续开通 `chooseLocation`、`getLocation`、`getFuzzyLocation` 等，需要在小程序 `app.json` 的 `requiredPrivateInfos` 中声明，并在后台用户隐私保护指引中补充用途；用户拒绝授权时要降级到模糊定位或手动选择城市。

### 手机号验证码注意事项

1. 签名与模板使用阿里云号码认证服务赠送的**固定配套值**，在控制台「快速测试」页查看，不能自行替换为普通短信服务的自定义签名或模板。模板变量为 `code`，模板带有效期变量时再用 `SMS_TEMPLATE_MIN_VAR` 指定变量名。
2. 请求固定使用 `returnVerifyCode=true`，让阿里云在响应中回传验证码；模板参数必须与实际模板完全一致，多传或漏传都会被判为模板变量非法。有效期分钟数由 `valid_time_seconds` 换算后填入模板变量。
3. `SMS_VALID_TIME_SECONDS` 必须与 Spring 的 `Defaults.SMS_CODE_TTL_SECONDS` 保持一致（默认 300 秒）；发送间隔默认 60 秒，验证码位数默认 6 位。
4. 阿里云凭证（`SMS_ACCESS_KEY_ID` / `SMS_ACCESS_KEY_SECRET`）留空时不会创建短信客户端，调用发送接口返回服务端错误，日志会提示配置不完整。
5. `POST /users/sms/send` 是异步受理，返回成功不代表短信已送达；NestJS 在实际调用阿里云得到成功或失败结果后向 `verification_code` 写入发送记录（只保存目标摘要与脱敏手机号），验证码校验成功后立即从 Redis 删除，防止重放。
6. `POST /users/sms-login` 同时校验图形验证码与短信验证码，任一失败即返回 401；未注册手机号会自动建号，与邮箱登录行为不同。
7. 手机号与验证码在 `@ApiLog` 的 `excludeFields` 中排除，日志中的手机号固定脱敏为前三后四位；发送失败返回 `502`，需按日志中的阿里云错误码排查。

### 词云图说明

1. 词云图的字体应进行配置对应字体的路径

### 下载说明

1. Word 模板默认取自 `nestjs/src/assets/word/template.docx`（构建后位于 `dist/assets/word/`），可通过 `FILES_WORD_PATH` 指向自定义目录或 `.docx` 文件；配置路径不可读时自动回退到内置模板，`static/word` 只是部署期覆盖位，Docker 下默认留空
2. 模板占位符写作 `${字段名}`，与 `ArticleExportMeta` 字段一一对应：`${id}`、`${title}`、`${author}`、`${category}`、`${status}`、`${tags}`、`${views}`、`${createTime}`、`${updateTime}`、`${content}`
3. 正文统一经 marked 渲染：Word 再把 HTML 转为纯文本并保留换行，PDF 套用 `ExportTemplate` 的 A4 版式并带 `第 N / M 页` 页码，Markdown 保留原文并带 YAML front matter
4. 导出中间文件写在系统临时目录，上传 OSS 后立即删除，不依赖静态目录写权限
5. PDF 导出依赖 Chromium：镜像已内置 `chromium` 与中文字体，并通过 `PUPPETEER_EXECUTABLE_PATH` 指定；本地未设置该变量时使用 puppeteer 自带浏览器，必要时执行：

   ```bash
   npx puppeteer browsers install chrome
   ```

6. 每次 Word/Markdown/PDF 导出都会由 `DownloadService` 向 MySQL `download` 表写入下载记录（文章、用户、格式、成功失败状态与失败摘要），不保存 OSS 链接和对象 key；记录写入失败只记日志，不影响导出返回。

### AI 说明

1. 聊天和评论生成通过统一的 `AiService` 调用 [Close AI](https://platform.closeai-asia.com/dashboard)。FastAPI 的 `agent.closeai` 从运行环境读取 `CLOSEAI_BASE_URL` 和 `CLOSEAI_API_KEY`。模型 ID 从 MySQL 的 `ai_user_config.closeai_model_id` 读取。
2. 管理员可在「后台管理 → AI 管理 → AI 用户」新增、编辑、启停、改绑或移除模型配置。变更提交后清理本地和 Redis 缓存，已开始的对话自然完成。Web 与小程序通过 `GET /ai-chat/models` 获取启用模型，列表为空时禁用发送。聊天接口的 `service` 省略或传 `null` 时自动使用展示顺序最靠前的启用模型，显式传入未配置的 `service` 返回 400，没有启用模型时也返回 400。
3. 嵌入模型使用[阿里云百炼平台](https://bailian.console.aliyun.com/)的嵌入模型。服务密钥通过部署环境注入。
4. 配置 `LANGSMITH_API_KEY` 并启用追踪后可查看链路，见 [LangSmith 可观测性说明](#langsmith-可观测性说明)。
5. `AiCallRecorder` 将场景、模型、状态、耗时、输入输出字符数和失败摘要写入 MySQL 的 `ai_call` 表。提问与回复正文不进入该表。

### LangSmith 可观测性说明

1. FastAPI 部分集成 [LangSmith](https://smith.langchain.com/) 作为 LLM 链路可观测性平台，对 AI 聊天（普通 + SSE 流式）、RAG 检索、向量搜索、意图路由和向量同步任务进行全链路 Trace 记录，追踪功能默认关闭，不影响既有业务

### AI 用户说明

Spring 管理 AI 用户身份（`role = 'ai'`），FastAPI 通过 `ai_user_config.user_id` 关联模型与评论作者。两个服务启动只创建缺失的表结构与索引，不再自动预置 AI 用户或默认模型配置；首次部署后由管理员通过「后台管理 → AI 管理」或 `/ai-users` 接口新增 AI 用户与模型配置，也可给已有 AI 用户补建配置。建表镜像脚本见 [Spring 用户表](db/mysql/spring/user.sql) · [FastAPI 模型配置表](db/mysql/fastapi/ai_user_config.sql)。

- 移除模型配置只删除 FastAPI 关联配置，保留 Spring 用户和评论数据，该用户的评论从 AI 评论查询及分页总数中隐藏；服务重启不会补回已移除的配置或已删除的用户。重新给同一 `user_id` 配置后恢复展示。
- 停用后停止新对话和评论生成，历史评论仍可查。
- 普通生成和带参考资料的生成都只替换本次成功生成的作者评论。未配置、已停用或生成失败的作者保留原评论。

### 分库分表说明

项目采用分库分表策略——按服务拆分为独立的数据库和表，每个服务只操作自己归属的库和表，互不交叉。

设计原则：

1. **表级隔离**：每个服务拥有独立的数据库和表集合，服务之间不共享。例如 Spring 管理 `articles`/`user`/`comments` 等核心业务表与 `notification_outbox`，GoZero 管理 `chat_messages`、`realtime_user_cursors`、`user_notifications`、`realtime_connections`，NestJS 管理 `user_table_settings` 配置表、`oss_object` 对象账本表以及 `download`/`oauth2`/`task`/`verification_code` 审计表，FastAPI 管理 `ai_call` AI 调用记录、`ai_history` AI 聊天记录、`ai_user_summary` 记忆摘要、`ai_user_config` 模型配置与 `mcp_server_config` MCP 配置。
2. **SQL 工具白名单**：每个服务内置的 SQL Tools 均通过表名白名单限制访问范围，仅允许查询本服务归属的表，实现查询层面的隔离。
3. **DDL 脚本组织**：建表脚本按服务拆分到 `db/mysql/<service>/` 子目录下，每个表一个独立 `.sql` 文件，文件名即表名，便于按服务独立初始化和维护；GoZero 模型生成输入另同步在 `gozero/script/sql/`。
4. **跨服务数据访问**：服务间不直接访问对方的表，数据交互通过 REST API 或消息队列完成，保持服务边界清晰。

当前分表策略：

| 服务    | 归属表（共 25 张）                                                                                                                               | 说明                                         |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------- |
| Spring  | user、articles、category、sub_category、category_reference、comments、likes、collects、focus、notification_outbox、sync_event_outbox（共 11 张） | 核心业务数据、通用通知 Outbox                |
| GoZero  | chat_messages、realtime_user_cursors、user_notifications、realtime_connections（共 4 张）                                                        | 聊天消息、实时游标、用户通知与连接审计       |
| NestJS  | user_table_settings、oss_object、download、oauth2、task、verification_code（共 6 张）                                                            | 用户表格列设置、OSS 账本与审计记录           |
| FastAPI | ai_call、ai_history、ai_user_summary、ai_user_config、mcp_server_config（共 5 张）                                                               | AI 对话、调用记录、记忆摘要、模型与 MCP 配置 |

> 各服务通过独立的数据库连接配置指向各自的库，DDL 脚本已按服务划分到 `db/mysql/<service>/` 子目录，拆分后只需修改各服务的数据库连接配置即可。

GoZero 的 `realtime_user_cursors` 使用自增 `id` 主键与 `uk_user_stream (user_id, stream_type)` 唯一索引维护 `chat` / `notification` 流的用户级连续序号；`chat_messages` 通过 `client_msg_id` + `(sender_id, client_msg_id)` 幂等、`receiver_seq` + `idx_receiver_seq` 支持补发；`realtime_connections` 用 `idx_instance_status` 支持启动收口与超时清理；行级关联全部使用逻辑外键，禁止物理外键。

### 审计记录说明

审计表只保存调用或操作元数据，不保存验证码明文、对话正文、OAuth 授权码、state、令牌与文件链接；所有审计写入失败只记录日志，不影响主业务响应或任务执行结果。

| 表名                | 归属服务           | 写入位置                                                                                                                                                                             | 主要字段与说明                                                                                                                                                         |
| ------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `verification_code` | NestJS             | `MailService` / `SmsService` 在邮件或短信**实际发送成功或失败后**调用 `VerificationCodeService.write`                                                                                | `channel`、`target_hash`（SHA-256）、`target_masked`、`type`、`status`、`fail_reason`；Spring 只负责生成验证码与存 Redis，不再维护验证码审计表                         |
| `ai_call`           | FastAPI            | `AiCallRecorder` 经 `provide_ai_call_recorder` 依赖注入到统一的 `AiService`，服务 在 `basic_chat`、`with_reference_chat`、`summarize_content`、`chat_send`、`chat_stream` 结束时写入 | `user_id`、`scene`、`provider`、`model`、`streaming`、`status`、`duration_ms`、`input_chars`、`output_chars`、`error_message`；不保存提问与回复正文                    |
| `oauth2`            | NestJS             | `OAuth2Service` 在 GitHub/Google 回调各结果分支写入，实体为 `oauth2.entity.ts` 的 `OAuth2`                                                                                           | `provider`、`intent`（login/bind）、`user_id`、`success`、`reason`；不保存授权码、state 与令牌                                                                         |
| `download`          | NestJS             | `DownloadService` 对 Word/Markdown/PDF 导出统一写入，实体为 `download.entity.ts` 的 `Download`                                                                                       | `article_id`、`user_id`、`format`、`status`、`error_message`；不保存 OSS 链接与对象 key                                                                                |
| `task`              | NestJS（消费维护） | Spring `TokenCleanupTask`、GoZero 定时/手动 ES 同步、FastAPI 定时任务与手动 `/task/*`、NestJS 日志与 OSS 清理统一投递 `task-record-queue`，由 `TaskConsumerService` 消费落库         | `service`、`task_name`、`trigger_type`（scheduled/manual）、`status`、`operator_id`、`started_at`、`finished_at`、`duration_ms`、`error_message`、`detail`、`trace_id` |

自动建表：NestJS 四个审计实体通过各自模块的 `TypeOrmModule.forFeature` 注册，`SystemModule` 加载后由 `DatabaseService` 启动时补建缺失表与索引；FastAPI 的 `AiCallRecord` 已加入 `app/lifespan.py` 的 `SQLALCHEMY_MODELS`，随 `create_all` 自动创建 `ai_call` 表与索引。SQL 镜像脚本分别位于 `db/mysql/nestjs/{download,oauth2,task,verification_code}.sql` 与 `db/mysql/fastapi/ai_call.sql`。

### 接口日志管道说明

四个服务用各自封装的日志标注记录接口调用，并异步投递到 RabbitMQ：Spring 用 `@ApiLog` 加 `ApiLogAspect`，GoZero 用 `ApplyApiLog` / `ApplyApiLogSkipMq` 中间件，NestJS 用 `@ApiLog` 加全局 `ApiLogInterceptor`，FastAPI 用 `log` / `logWithConfig` 装饰器。API 日志进入 `api-log-queue`，文章操作日志进入 `article-log-queue`，队列投递失败只记录本地错误，不影响业务响应；任务执行记录进入 `task-record-queue`，消息契约与发布函数在 GoZero 侧统一收敛到 `common/mq/message.go`。

NestJS 的 `ApiLogConsumerService` 消费队列后经 `BatchBuffer` 攒批写入 MongoDB：每批 100 条或每 1 秒刷新一次，缓冲上限 5000 条，失败最多重试 3 次，关闭时刷新余量。日志落在 `apilogs` 与 `articlelogs` 集合，删除操作先写 `logdeletions` 墓碑再删正文。FastAPI 的 `warehouse-sync` 任务每 10 分钟以 MongoDB ObjectId 为游标从 NestJS 内部接口拉取日志，写入 ClickHouse `ods_api_log`，水位保存在 `sync_watermark`。

MongoDB 与 ClickHouse 存的是可查询的业务日志，Loki 存的是运行日志，两者用途不同。测试接口与内部令牌接口使用 `skip_mq` 开关跳过投递，避免探活与服务间调用淹没日志；外部管理员手动触发的 `/task/*` 接口正常投递审计日志，且受网关严格限流不会高频刷入；密码、验证码、令牌等字段必须通过 `excludeFields` 排除，各服务在投递前还会递归脱敏。

### 数据同步与最终一致

MySQL 是业务数据的唯一写入源，Elasticsearch、pgvector、Neo4j 与 ClickHouse 都是派生读模型。Spring 沿用 `ArticleSyncAspect` / `DataSyncAspect` 在业务成功后采集事件，经 `AsyncSyncServiceImpl` 在独立事务中批量写入 `sync_event_outbox`。业务提交到入队完成之间的失败窗口通过现有定时兜底同步收敛。`SyncOutboxTask` 每 5 秒持 Redis 锁扫描到期事件，按同步目标批量发布并逐条检查确认与退回结果。`SyncOutboxService` 将统一 `SyncEventMessage`（`event_id`、`schema_version`、`target`、`resource`、`change_type`、`ids` 等）发布到 `es-sync-queue`、`vector-sync-queue`、`neo4j-sync-queue`、`warehouse-sync-queue`，由 GoZero / FastAPI 消费执行原有精确同步；任务接口 `/task/syncer`、`/task/vector`、`/task/sync-neo4j`、`/task/sync-warehouse` 保留为无增量参数的兜底/手动触发入口。

定时任务提供全量兜底：GoZero 每小时执行 MySQL 到 ES 的同步，FastAPI 每 24 小时增量同步向量与 Neo4j、每 7 天做一次 Neo4j 全量清理、每 10 分钟同步数仓。向量同步用 Redis 中文章标题、内容与标签的 MD5 判断是否需要重建；增量数据用时间戳水位，日志表用 Mongo ObjectId 游标，水位统一落 ClickHouse `sync_watermark`。

删除传播走墓碑机制：NestJS 删除日志前先写 `logdeletions`（`eventId + logType` 唯一，90 天 TTL），FastAPI 按游标拉取墓碑，清理 ClickHouse ODS 中的已删记录并重建受影响的 DWS/ADS 分区。业务数据的删除通过同步事件下发，因此读模型在同步完成前可能短暂滞后，属于最终一致而非事务一致。

同步事件的每个目标独立确认和重试，失败采用最多 300 秒的指数退避，累计 10 次后标记 failed。sent 保留 7 天，failed 保留 30 天，每轮各清理最多 1000 条。浏览事件按文章和目标合并，窗口由 `sync.outbox.view-window-seconds` 配置，默认 60 秒。管理员接口 `POST /task/sync-outbox` 可后台触发投递与清理，文章操作日志继续由 `@ArticleSync` 投递。建表脚本见 [sync_event_outbox.sql](db/mysql/spring/sync_event_outbox.sql)。

定时任务与手动同步任务的每次执行结果统一通过 RabbitMQ `task-record-queue` 上报，由 NestJS `TaskConsumerService` 写入 MySQL `task` 表；GoZero 的消息契约与发布函数集中在 `common/mq/message.go`，各服务队列名使用各自常量类维护。

### RabbitMQ 队列自动声明

所有消息队列的发送方与接收方都必须各自幂等声明队列，不能依赖对方先启动；队列名与 `durable` 在各服务常量中保持一致。当前不启用死信交换机/死信队列，处理失败按各消费方的重试/丢弃策略记录日志：

| 队列                       | 发送方自动声明                                                                                                                                    | 接收方自动声明                                                                        |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `api-log-queue`            | GoZero `NewPublisher` 启动声明；Spring `RabbitMQConfig` 的 `apiLogQueue` Bean；FastAPI `RabbitMQClient.send_message_async` 发送前 `declare_queue` | NestJS `RabbitMQModule`                                                               |
| `article-log-queue`        | GoZero `NewPublisher` 启动声明；Spring `RabbitMQConfig` 的 `logQueue` Bean                                                                        | NestJS `RabbitMQModule`                                                               |
| `task-record-queue`        | GoZero `NewPublisher` 启动声明；Spring `RabbitMQConfig` 的 `taskRunRecordQueue` Bean；FastAPI 发送前声明                                          | NestJS `RabbitMQModule`                                                               |
| `notification-event-queue` | Spring `RabbitMQConfig` 声明持久主队列                                                                                                            | GoZero `NewConsumer` 统一声明持久主队列                                               |
| `es-sync-queue`            | Spring `RabbitMQConfig` 声明持久主队列                                                                                                            | GoZero `esSyncConsumer` 启动/重试时通过 `common/mq.NewConsumer` 声明持久主队列        |
| `vector-sync-queue`        | Spring `RabbitMQConfig` 声明持久主队列                                                                                                            | FastAPI `SyncEventConsumerManager` 启动/重连时 `declare_sync_topology` 声明持久主队列 |
| `neo4j-sync-queue`         | Spring `RabbitMQConfig` 声明持久主队列                                                                                                            | FastAPI `SyncEventConsumerManager` 启动/重连时 `declare_sync_topology` 声明持久主队列 |
| `warehouse-sync-queue`     | Spring `RabbitMQConfig` 声明持久主队列                                                                                                            | FastAPI `SyncEventConsumerManager` 启动/重连时 `declare_sync_topology` 声明持久主队列 |

GoZero 的声明统一收敛在 `common/mq/declarations.go` 的 `topologySpec` 和 `declareTopology`。发送方 `NewPublisher` 声明 `api-log-queue`、`article-log-queue`、`task-record-queue`，消费方 `NewConsumer` 声明通用通知与 ES 同步主队列，并通过 `WithConsumerOptionsQueueNoDeclare` 关闭消费库重复声明。Spring 使用 `QueueBuilder.durable(...).build()` 由 RabbitAdmin 声明队列，NestJS 在 `RabbitMQModule` 声明消费队列，FastAPI 在发送前及监听同步队列时分别声明所需队列。

RabbitMQ 队列的 `x-dead-letter-*` 参数不可原地修改；本次代码移除死信拓扑后，已有队列仍带旧参数时会在声明阶段触发 `PRECONDITION_FAILED`。部署时需在停服窗口确认队列空闲后删除并重建同名主队列，再由各服务启动时按新声明创建；旧 DLX/DLQ 可在确认无消息后单独清理。

通用通知部署完成后，在 RabbitMQ 管理界面删除旧队列 `article-notify-queue`。若曾创建 `notification-event-dead-queue`，一并删除。删除队列会清除其中的积压消息。

### 实时通信与通知

- Spring 在业务事务内将文章发布、关注与取消关注、点赞与取消点赞、收藏与取消收藏以及普通用户新评论写入 `notification_outbox`。`NotificationOutboxService` 将驼峰 JSON 事件投递到 `notification-event-queue`，手动投递入口为 `/task/notification-outbox`。
- GoZero 按事件类型将通知幂等写入 `user_notifications`，通过 `/sse` 和 `/ws` 推送，并提供 `/notifications`、`/notifications/read`、`/notifications/read-all` 和 `/notifications/unread-count`。无效消息记录日志后丢弃，临时消费失败重投一次，再次失败时记录日志并丢弃。
- 连接级异步操作使用 `context.WithCancel(context.WithoutCancel(ctx))` 生成独立的生命周期 context，HTTP handler 返回后仍可执行发送、已读回执与补发；SSE 补发循环分页至 `has_more=false` 且保留 `id:` 行，`CloseAll` 等待连接处理器退出后再 flush 连接审计。
- 连接审计写入 `realtime_connections`，客户端地址统一经 `X-Forwarded-For` 第一段 → `X-Real-IP` → `RemoteAddr` 解析；实例标识由 `realtime.instanceId`（支持 `SERVER_INSTANCE_ID`）配置，超时未断开连接由定时任务 `/task/realtime-audit-cleanup` 标记为 `assumed_dead`。

### 两级缓存说明

四个服务普遍采用 L1 本地缓存加 L2 Redis 缓存，未命中时回源，部分服务配合 singleFlight 或分布式锁收敛击穿：

| 服务    | L1 本地缓存          | L2 Redis                  | 跨实例失效                                                                  |
| ------- | -------------------- | ------------------------- | --------------------------------------------------------------------------- |
| Spring  | Caffeine             | Redis                     | `CacheUtil` 广播 `cache:invalidation:category` 与 `cache:invalidation:user` |
| NestJS  | 300 秒，最多 1000 条 | 86400 秒                  | `cache:invalidate:nestjs`                                                   |
| FastAPI | 300 秒               | 86400 秒，AI 用户 3600 秒 | `cache:invalidate:fastapi`                                                  |
| GoZero  | 默认 1 分钟          | 默认 5 分钟               | 以 TTL 为主，实时聊天另走 `realtime:chat`                                   |

本地缓存只在当前进程内生效，跨实例失效依赖 Redis Pub/Sub 广播。缓存 key 与 TTL 集中在各服务常量类中，新增缓存沿用现有封装，不要另建直连 Redis 的旁路客户端。

### Fresh 热启动工具说明

1. GoZero 服务若使用 `fresh`修改热启动工具，可以在配置对应配置文件用于修改编译结果产生位置，示例如下

   ```bash
   # Fresh 热启动工具配置文件
   # 将编译文件输出到系统临时目录，不污染项目目录

   root=.
   # 输出到系统临时目录 (/tmp) 而不是项目目录
   tmp_path=/tmp/fresh-runner
   build_name=runner-build
   build_path=/tmp/fresh-runner
   build_delay=1000
   ignore_folder=assets,tmp,vendor,frontend/node_modules,logs,docs
   ignore_file=.DS_Store,.gitignore
   watch_path=.
   watch_ext=.go
   verbose=false
   ```

### 搜索算法公式说明

搜索入口由 GoZero 统一提供，默认搜索模式为 `hybrid`。当前搜索链路分为两层：

1. ElasticSearch 负责关键词召回、过滤、高亮和基础业务排序。
2. GoZero 在 ES 候选结果上按需调用 FastAPI 向量增强和 Neo4j 图谱增强，再进行最终融合重排。

#### 1. ES 候选综合评分

GoZero 调用 ES 搜索时，ES 内部 `script_score` 会综合关键词相关性、内容质量、热度、作者影响力和新鲜度。

ES 候选综合评分公式如下：

$$
\text{ESRawScore} = w_1 \cdot S_{es} + w_2 \cdot S_{ai} + w_3 \cdot S_{user} + w_4 \cdot S_{views} + w_5 \cdot S_{likes} + w_6 \cdot S_{collects} + w_7 \cdot S_{follow} + w_8 \cdot S_{recency}
$$

其中：

- $S_{es} = \frac{1}{1 + e^{-x}}$（Sigmoid 归一化的 ElasticSearch 关键词相关性分数，0-1 范围）
- $S_{ai} = \frac{\text{AI评分}}{10.0}$（0-1 范围，AI 评分范围为 0-10）
- $S_{user} = \frac{\text{用户评分}}{10.0}$（0-1 范围，用户评分范围为 0-10）
- $S_{views} = \min\left(\frac{\text{阅读量}}{\text{maxViewsNormalized}}, 1.0\right)$（阅读量归一化，0-1 范围）
- $S_{likes} = \min\left(\frac{\text{点赞量}}{\text{maxLikesNormalized}}, 1.0\right)$（点赞量归一化，0-1 范围）
- $S_{collects} = \min\left(\frac{\text{收藏量}}{\text{maxCollectsNormalized}}, 1.0\right)$（收藏量归一化，0-1 范围）
- $S_{follow} = \min\left(\frac{\text{作者关注数}}{\text{maxFollowsNormalized}}, 1.0\right)$（作者粉丝数归一化，0-1 范围）
- $S_{recency}$：文章新鲜度分数（基于创建时间）

文章新鲜度采用高斯衰减函数，使时间离当前越近的文章得分越高：

$$
S_{\text{recency}} = e^{-\frac{(\Delta t)^2}{2\sigma^2}}
$$

其中：

- $\Delta t$：文章创建时间与当前时间的差值（单位：天）
- $\sigma$：时间衰减周期，默认由 `SEARCH_RECENCY_DECAY_DAYS=30` 配置

高斯衰减函数具有以下特性：

- 当 $\Delta t = 0$（刚发布）时，$S_{\text{recency}} = 1.0$（新鲜度最高）
- 当 $\Delta t = 30$ 天时，$S_{\text{recency}} \approx 0.606$（衰减至约 60.6%）
- 当 $\Delta t = 60$ 天时，$S_{\text{recency}} \approx 0.135$（衰减至约 13.5%）

ES 内部权重配置说明：

| 因素        | 默认权重 | 配置项                        | 说明                                          |
| ----------- | -------- | ----------------------------- | --------------------------------------------- |
| ES 基础分数 | 0.25     | `SEARCH_ES_SCORE_WEIGHT`      | 关键词匹配的基础相关性（通过 Sigmoid 归一化） |
| AI 评分     | 0.15     | `SEARCH_AI_RATING_WEIGHT`     | 系统 AI 模型的内容质量评估（0-10 范围）       |
| 用户评分    | 0.10     | `SEARCH_USER_RATING_WEIGHT`   | 用户对文章的综合评价（0-10 范围）             |
| 阅读量      | 0.08     | `SEARCH_VIEWS_WEIGHT`         | 文章的浏览热度                                |
| 点赞量      | 0.08     | `SEARCH_LIKES_WEIGHT`         | 用户的认可度                                  |
| 收藏量      | 0.08     | `SEARCH_COLLECTS_WEIGHT`      | 用户的收藏价值指数                            |
| 作者关注数  | 0.04     | `SEARCH_AUTHOR_FOLLOW_WEIGHT` | 作者的影响力                                  |
| 文章新鲜度  | 0.22     | `SEARCH_RECENCY_WEIGHT`       | 近期发布的内容获得更高排名                    |

ES 内部权重总和为 1.0，确保评分结果的可比性和公平性。

#### 2. 向量与图谱增强后的最终融合评分

ES 按召回窗口返回候选集后，GoZero 对**整个召回候选集**进行二阶段增强：

- 向量增强：调用 FastAPI `/vector-search/enhance`，基于 PostgreSQL + pgvector + LangChain 计算候选文章与搜索词的语义相似度，返回 `vectorScore`、`semanticReason`、`matchedChunks`。
- 图谱增强：调用 FastAPI `/graph-search/enhance`，基于 Neo4j 的用户兴趣、关注作者、同分类、候选标签相似、关键词标签命中等信号返回 `graphScore`、`reason`、`relations`。
- 融合重排：GoZero 对整个召回候选集重排，再按 `page` / `size` 切出目标页；`total` 始终取 ES 命中总数，不受重排影响。

**召回窗口**由 `resolveRecallWindow` 计算：请求页码与页大小先折算成 `page × size`，再按 `SEARCH_RECALL_STEP_SIZE`（默认 100）向上取整作为 ES 实际召回条数，上限为 `SEARCH_RECALL_MAX_SIZE`（默认 200）。因此默认请求 `page=1&size=10` 实际召回 100 条而非 10 条，二阶段增强与融合重排都作用在这 100 条上，最后才切出前 10 条返回。

档位取整的目的是让**同一档位内的各页共享同一候选集**，归一化分母保持一致，跨页的 `FinalScore` 因此可比。当 `page × size` 超过上限 200 时，退化为按目标页直接查询、在窗口内重排，避免深分页拖垮 ES 与增强服务。

| 请求（`size=10`） | `page × size` | ES 实际召回   | 是否切页       |
| ----------------- | ------------- | ------------- | -------------- |
| `page=1`          | 10            | 100 条        | 是             |
| `page=10`         | 100           | 100 条        | 是             |
| `page=11`         | 110           | 200 条        | 是             |
| `page=20`         | 200           | 200 条        | 是             |
| `page=21`         | 210           | 10 条（该页） | 否，窗口内重排 |

融合前先对 ES 原始分做本次召回候选集归一化（分母为同一召回窗口内的最大 ES 原始分）：

$$
S_{esNorm} = \frac{\text{ESRawScore}}{\max(\text{ESRawScore in recall window})}
$$

最终融合公式：

$$
\text{FinalScore} = W_{es} \cdot S_{esNorm} + W_{vector} \cdot S_{vector} + W_{graph} \cdot S_{graph}
$$

其中：

- $S_{vector}$：向量语义相似度分，范围 0-1；未命中时为 0。
- $S_{graph}$：图谱增强分，范围 0-1；未命中时为 0。
- $W_{es} + W_{vector} + W_{graph} = 1$。
- $W_{es}$ 不低于 `SEARCH_HYBRID_MIN_ES_WEIGHT`，默认 0.55，保证 ES 关键词和业务排序仍是主排序来源。

默认权重：

| 融合信号    | 默认权重 | 配置项                        | 说明                                         |
| ----------- | -------- | ----------------------------- | -------------------------------------------- |
| ES 归一化分 | 0.55     | `SEARCH_HYBRID_MIN_ES_WEIGHT` | 关键词相关性、业务热度、新鲜度等综合排序基础 |
| 向量语义分  | 0.25     | `SEARCH_VECTOR_SCORE_WEIGHT`  | 同义词、长句、自然语言问题的语义匹配         |
| 图谱增强分  | 0.20     | `SEARCH_GRAPH_SCORE_WEIGHT`   | 用户兴趣、关注关系、标签和分类关系           |

动态调整规则：

- `mode=keyword`：只使用 ES，`W_{es}=1.0`，不调用向量和图谱增强。
- 未登录用户：关闭图谱权重；有关键词时向量权重可提升到 0.30，ES 保持主导。
- 已登录且有关键词：默认使用 `ES 0.55 + Vector 0.25 + Graph 0.20`。
- 已登录且空关键词：不启用向量增强，主要由 ES 业务排序和图谱增强承担推荐。
- `enableVector=false`：强制关闭向量增强。
- `enableGraph=false`：强制关闭图谱增强。
- `explain=false`：保留分数字段，但清空 `semanticReason`、`matchedChunks`、`reason`、`relations` 等解释字段。

降级规则：

- ES 查询失败：搜索请求失败，不使用向量或图谱单独兜底，避免改变主搜索语义。
- 向量增强失败：记录 warning，保留 ES + Graph 或纯 ES 结果。
- 图谱增强失败：记录 warning，保留 ES + Vector 或纯 ES 结果。
- 向量和图谱都无结果或都失败：返回 ES 当前页原始排序，并补齐 `esScore` 和 `finalScore`

## 许可证

本项目采用 [MIT 许可证](./LICENSE) 进行开源。

MIT 许可证允许：

- 自由使用、修改和分发
- 商业和个人用途
- 专利使用

详见 [LICENSE](./LICENSE) 文件
