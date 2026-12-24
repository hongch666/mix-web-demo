# Spring Boot 应用 Dockerfile
# 多阶段构建：构建阶段 + 运行阶段

# 阶段1：构建阶段
FROM maven:3.9-eclipse-temurin-17 AS builder

WORKDIR /app

# 先只复制构建描述与格式化配置，让依赖下载独立成层：
# pom.xml 不变时，go-offline 层可直接命中 registry 缓存（cache-from），
# 后续改 src 代码只需重新打包，无需每次重新下载整个依赖树
# eclipse-formatter.xml 为 pom.xml 中 Spotless 校验所需的格式化配置，validate 阶段会读取
COPY pom.xml .
COPY eclipse-formatter.xml .
COPY settings-docker.xml .
ARG MAVEN_PROXY_HOST=
ARG MAVEN_PROXY_PORT=
# 依赖层：sed 生成 settings 后只做 dependency:go-offline
# 注意：这里故意不用 --mount=type=cache 挂载 /root/.m2 —— cache mount 只在同一次构建内有效，
# 不跨 run（registry 层缓存恢复层结果，但不恢复 cache mount 内容）；
# 若挂载，即使本层命中缓存，下一层 mvn package 仍会因 .m2 为空而重新下载全部依赖。
# 依赖直接写入镜像层 /root/.m2，本层命中缓存时打包层可直接复用本地仓库，零网络下载
RUN if [ -n "${MAVEN_PROXY_HOST}" ] && [ -n "${MAVEN_PROXY_PORT}" ]; then \
      proxy_active=true; \
    else \
      proxy_active=false; \
    fi; \
    sed -i "s/__MAVEN_PROXY_ACTIVE__/${proxy_active}/; s/__MAVEN_PROXY_HOST__/${MAVEN_PROXY_HOST:-127.0.0.1}/; s/__MAVEN_PROXY_PORT__/${MAVEN_PROXY_PORT:-1}/" settings-docker.xml && \
    mvn -s settings-docker.xml dependency:go-offline -q
# 源码层：代码变更只影响这一层及之后，直接复用依赖层写入镜像的 /root/.m2
COPY src ./src
RUN mvn -s settings-docker.xml clean package -DskipTests -Dspotless.check.skip=true -q

# 阶段2：运行阶段
FROM eclipse-temurin:17.0.21_9-jre-alpine-3.24

ARG OTEL_JAVA_AGENT_VERSION=2.31.1

WORKDIR /app

# 安装基础工具与时区数据：alpine 默认不带 tzdata，缺少时 TZ 环境变量会被忽略并回退 UTC
RUN apk add --no-cache curl ca-certificates tzdata

# 进程时区固定为东八区，保证日志行时间、定时任务 cron 与业务日期口径一致
ENV TZ=Asia/Shanghai

RUN curl -fsSL \
    "https://maven.aliyun.com/repository/public/io/opentelemetry/javaagent/opentelemetry-javaagent/${OTEL_JAVA_AGENT_VERSION}/opentelemetry-javaagent-${OTEL_JAVA_AGENT_VERSION}.jar" \
    -o /app/opentelemetry-javaagent.jar

# 从构建阶段复制JAR文件
# 兼容不同版本名，避免固定版本号导致构建失败
COPY --from=builder /app/target/spring-1.0.0.jar app.jar

# 创建日志目录
RUN mkdir -p /app/logs/spring && \
    mkdir -p /app/static/pic && \
    mkdir -p /app/static/excel && \
    mkdir -p /app/static/upload

# 暴露端口（默认8081）
EXPOSE 8081

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -fsS http://localhost:8081/test/spring >/dev/null || exit 1

# 设置环境变量
ENV JAVA_OPTS="-Xms512m -Xmx1024m -XX:+UseG1GC"
# 禁用 Java Agent 默认 gRPC 自动插桩，避免与服务内手写 OTel 拦截器产生重复 Span
ENV OTEL_INSTRUMENTATION_GRPC_ENABLED=false

# 启动命令
CMD ["sh", "-c", "if [ \"$OTEL_ENABLED\" = \"true\" ]; then OTEL_AGENT_OPTS=-javaagent:/app/opentelemetry-javaagent.jar; fi; exec java $OTEL_AGENT_OPTS $JAVA_OPTS -jar app.jar"]
