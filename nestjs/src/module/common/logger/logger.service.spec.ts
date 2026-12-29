import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { Defaults } from "src/common/constants";
import { LoggerService } from "./logger.service";

/**
 * 构造使用临时目录的日志服务并注册目录清理
 */
async function createService(): Promise<{
  service: LoggerService;
  logDir: string;
  cleanup: () => Promise<void>;
}> {
  const logDir = await fs.promises.mkdtemp(
    path.join(os.tmpdir(), "nestjs-logger-spec-"),
  );
  const config = {
    get: jest.fn((key: string) => (key === "LOG_PATH" ? logDir : undefined)),
  };
  const service = new LoggerService(config as never);
  service.onModuleInit();
  return {
    service,
    logDir,
    cleanup: async (): Promise<void> => {
      await fs.promises.rm(logDir, { recursive: true, force: true });
    },
  };
}

/**
 * 生成当天的日志文件名
 */
function logFileName(): string {
  const now = new Date();
  const day = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return `app_${day}.log`;
}

describe("LoggerService", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 验证日志服务优先读取环境变量中的日志目录
  it("验证环境变量优先配置日志目录", () => {
    const config = {
      get: jest.fn((key: string) =>
        key === "LOG_PATH" ? "test-logs" : undefined,
      ),
    };
    const service = new LoggerService(config as never);
    service.onModuleInit();
    expect(config.get).toHaveBeenCalledWith("LOG_PATH");
  });

  // 并发写入按调用顺序串行落盘，不调用同步文件 API，并在销毁时 flush 在途写入
  it("异步顺序写队列保留日志格式与顺序且销毁时 flush", async () => {
    const { service, logDir, cleanup } = await createService();
    const asyncAppend = jest.spyOn(fs.promises, "appendFile");
    try {
      for (let index = 0; index < 6; index += 1) {
        service.info(`line-${index}`);
      }
      await service.onModuleDestroy();

      const content = await fs.promises.readFile(
        path.join(logDir, logFileName()),
        "utf8",
      );
      const lines = content.trimEnd().split("\n");
      expect(lines).toHaveLength(6);
      lines.forEach((line, index) => {
        expect(line).toMatch(
          new RegExp(` - INFO - trace_id=[0-9a-f-]+ - line-${index}$`),
        );
      });
      expect(asyncAppend).toHaveBeenCalledTimes(6);
    } finally {
      await cleanup();
    }
  });

  // 单次写入失败只记录错误不中断队列，后续日志仍能落盘
  it("单次写失败时后续日志仍按序落盘", async () => {
    const { service, logDir, cleanup } = await createService();
    const append = jest.spyOn(fs.promises, "appendFile");
    append.mockRejectedValueOnce(new Error("disk full"));
    try {
      service.warning("first");
      service.error("second");
      await service.onModuleDestroy();

      const content = await fs.promises.readFile(
        path.join(logDir, logFileName()),
        "utf8",
      );
      expect(content).not.toContain("first");
      expect(content).toMatch(/ - ERROR - trace_id=[0-9a-f-]+ - second\n/);
      expect(append).toHaveBeenCalledTimes(2);
    } finally {
      await cleanup();
    }
  });

  // 关闭时间戳开关后仍保留级别、trace_id 与消息格式
  it("关闭时间戳后按精简格式写日志", async () => {
    const logDir = await fs.promises.mkdtemp(
      path.join(os.tmpdir(), "nestjs-logger-spec-"),
    );
    const config = {
      get: jest.fn((key: string) => {
        if (key === "LOG_PATH") {
          return logDir;
        }
        if (key === "logs.include_timestamp") {
          return "false";
        }
        return undefined;
      }),
    };
    const service = new LoggerService(config as never);
    try {
      service.debug("debug-line");
      await service.onModuleDestroy();

      const content = await fs.promises.readFile(
        path.join(logDir, logFileName()),
        "utf8",
      );
      expect(content).toMatch(/^DEBUG - trace_id=[0-9a-f-]+ - debug-line\n$/);
    } finally {
      await fs.promises.rm(logDir, { recursive: true, force: true });
    }
  });

  // onApplicationShutdown 能排空在 onModuleDestroy 之后消费者收尾产生的日志
  it("onApplicationShutdown 排空收尾阶段新产生的日志", async () => {
    const { service, logDir, cleanup } = await createService();
    try {
      const append = jest.spyOn(fs.promises, "appendFile");
      service.info("module-destroy-line");
      await service.onModuleDestroy();

      service.info("shutdown-flush-line");
      await service.onApplicationShutdown();

      const content = await fs.promises.readFile(
        path.join(logDir, logFileName()),
        "utf8",
      );
      expect(content).toContain("module-destroy-line");
      expect(content).toContain("shutdown-flush-line");
      expect(append).toHaveBeenCalledTimes(2);
    } finally {
      await cleanup();
    }
  });

  // drainWriteQueue 在队列引用等待期间变化时继续等待直至稳定
  it("排空期间队列继续追加时持续等待到稳定", async () => {
    const { service, cleanup } = await createService();
    let releaseFirst!: () => void;
    const firstGate = new Promise<void>((resolve): void => {
      releaseFirst = resolve;
    });
    let wroteTail = false;
    const appendSpy = jest
      .spyOn(fs.promises, "appendFile")
      .mockImplementation(async (): Promise<void> => {
        await firstGate;
      });
    try {
      service.info("first");
      // 第一次 appendFile 尚未完成时由微任务追加第二条日志，使 writeQueue 引用在 await 后发生变化
      void firstGate.then(() => {
        if (!wroteTail) {
          wroteTail = true;
          service.info("tail");
        }
      });
      const draining = service.onApplicationShutdown();
      await Promise.resolve();
      releaseFirst();
      await draining;
      expect(appendSpy).toHaveBeenCalledTimes(2);
    } finally {
      releaseFirst();
      await cleanup();
    }
  });

  // 排队任务数超过上限后跳过文件队列写入并告警降级，内存保持有界
  it("超过排队上限后跳过文件写入并在排空后恢复", async () => {
    const { service, cleanup } = await createService();
    let releaseGate!: () => void;
    const gate = new Promise<void>((resolve): void => {
      releaseGate = resolve;
    });
    let appendCount = 0;
    const appendSpy = jest
      .spyOn(fs.promises, "appendFile")
      .mockImplementation(async (): Promise<void> => {
        appendCount += 1;
        if (appendCount === 1) {
          await gate;
        }
      });
    const nestLogger = (
      service as unknown as {
        nestLogger: {
          warn: (msg: string) => void;
          log: (msg: string) => void;
        };
      }
    ).nestLogger;
    jest.spyOn(nestLogger, "log").mockImplementation(() => {});
    const warnSpy = jest.spyOn(nestLogger, "warn").mockImplementation(() => {});
    try {
      // 第一条立即开始执行并占住 gate，再入队到上限后多写一条触发降级
      for (let index = 0; index < Defaults.LOG_PENDING_LIMIT; index += 1) {
        service.info(`queued-${index}`);
      }
      // 先让第一条任务进入 pending 执行态，再补一条达到上限后写溢出日志
      await Promise.resolve();
      service.info("overflow-line");
      expect(warnSpy).toHaveBeenCalled();

      releaseGate();
      await service.onModuleDestroy();
      await service.onApplicationShutdown();
      expect(appendSpy.mock.calls.length).toBeLessThanOrEqual(
        Defaults.LOG_PENDING_LIMIT,
      );

      // 排空后队列计数归零，后续日志可继续落盘
      appendSpy.mockClear();
      service.info("after-drain");
      await service.onModuleDestroy();
      expect(appendSpy).toHaveBeenCalledTimes(1);
    } finally {
      releaseGate();
      await cleanup();
    }
  });
});
