import {
  collectDefaultMetrics,
  Counter,
  Gauge,
  Histogram,
  Registry,
} from "prom-client";
import { MetricNames } from "src/common/constants";

export const metricsRegistry: Registry = new Registry();

collectDefaultMetrics({ register: metricsRegistry });

export const httpRequests: Counter<string> = new Counter({
  name: MetricNames.HTTP_REQUESTS,
  help: "HTTP 请求次数",
  labelNames: ["method", "route", "status"],
  registers: [metricsRegistry],
});

export const httpDuration: Histogram<string> = new Histogram({
  name: MetricNames.HTTP_DURATION,
  help: "HTTP 请求耗时",
  labelNames: ["method", "route"],
  registers: [metricsRegistry],
});

export const clientRequests: Counter<string> = new Counter({
  name: MetricNames.CLIENT_REQUESTS,
  help: "下游服务调用次数",
  labelNames: ["target_service", "method", "outcome"],
  registers: [metricsRegistry],
});

export const clientDuration: Histogram<string> = new Histogram({
  name: MetricNames.CLIENT_DURATION,
  help: "下游服务调用耗时",
  labelNames: ["target_service", "method"],
  registers: [metricsRegistry],
});

export const taskRuns: Counter<string> = new Counter({
  name: MetricNames.TASK_RUNS,
  help: "定时任务执行次数",
  labelNames: ["task", "result"],
  registers: [metricsRegistry],
});

export const taskDuration: Histogram<string> = new Histogram({
  name: MetricNames.TASK_DURATION,
  help: "定时任务执行耗时",
  labelNames: ["task"],
  registers: [metricsRegistry],
});

export const taskLastSuccess = new Gauge({
  name: MetricNames.TASK_LAST_SUCCESS,
  help: "定时任务最后成功时间",
  labelNames: ["task"],
  registers: [metricsRegistry],
});

export const wechatEvents = new Counter({
  name: MetricNames.WECHAT_EVENTS,
  help: "微信扫码各阶段计数",
  labelNames: ["stage", "result"],
  registers: [metricsRegistry],
});

export const grpcClientRequests: Counter<string> = new Counter({
  name: MetricNames.GRPC_CLIENT_REQUESTS,
  help: "gRPC 客户端请求次数",
  labelNames: ["target_service", "rpc_method", "grpc_code"],
  registers: [metricsRegistry],
});

export const grpcClientDuration: Histogram<string> = new Histogram({
  name: MetricNames.GRPC_CLIENT_DURATION,
  help: "gRPC 客户端请求耗时",
  labelNames: ["target_service", "rpc_method"],
  registers: [metricsRegistry],
});

export const grpcFallbacks: Counter<string> = new Counter({
  name: MetricNames.GRPC_FALLBACK,
  help: "gRPC 回退 HTTP 次数",
  labelNames: ["target_service", "rpc_method"],
  registers: [metricsRegistry],
});

export const grpcServerRequests: Counter<string> = new Counter({
  name: MetricNames.GRPC_SERVER_REQUESTS,
  help: "gRPC 服务端处理次数",
  labelNames: ["rpc_method", "grpc_code"],
  registers: [metricsRegistry],
});

export const grpcServerDuration: Histogram<string> = new Histogram({
  name: MetricNames.GRPC_SERVER_DURATION,
  help: "gRPC 服务端处理耗时",
  labelNames: ["rpc_method"],
  registers: [metricsRegistry],
});
