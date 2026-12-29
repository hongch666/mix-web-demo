package utils

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"go.opentelemetry.io/otel/trace"
)

// 验证该测试场景的预期行为

func TestZeroLoggerFileContainsTraceID(t *testing.T) {
	traceID := trace.TraceID{1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16}
	spanID := trace.SpanID{1, 2, 3, 4, 5, 6, 7, 8}
	spanContext := trace.NewSpanContext(trace.SpanContextConfig{
		TraceID:    traceID,
		SpanID:     spanID,
		TraceFlags: trace.FlagsSampled,
	})
	ctx := trace.ContextWithSpanContext(context.Background(), spanContext)
	logger, err := NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	requestLogger := logger.WithContext(ctx)
	t.Cleanup(func() {
		if closeErr := requestLogger.Close(); closeErr != nil {
			t.Errorf("关闭日志文件失败: %v", closeErr)
		}
	})

	requestLogger.Info("链路日志")
	logFile := filepath.Join(requestLogger.logPath, "app_"+time.Now().Format("2006-01-02")+".log")
	content, err := os.ReadFile(logFile)
	if err != nil {
		t.Fatalf("读取日志文件失败: %v", err)
	}

	if !strings.Contains(string(content), "trace_id="+traceID.String()) {
		t.Fatalf("日志未包含 trace_id: %s", content)
	}
}

// TestZeroLoggerLifecycleAndFallbackBranches 覆盖创建失败、相对路径、时间戳开关、派生日志与文件异常分支
func TestZeroLoggerLifecycleAndFallbackBranches(t *testing.T) {
	if _, err := NewZeroLogger("   "); err == nil {
		t.Fatal("空白路径应返回错误")
	}

	originalWd, err := os.Getwd()
	if err != nil {
		t.Fatalf("获取当前目录失败: %v", err)
	}
	workingDir := t.TempDir()
	if chdirErr := os.Chdir(workingDir); chdirErr != nil {
		t.Fatalf("切换工作目录失败: %v", chdirErr)
	}
	t.Cleanup(func() { _ = os.Chdir(originalWd) })

	relativeLogger, err := NewZeroLogger("relative-logs", false)
	if err != nil {
		t.Fatalf("相对路径应转换为绝对路径并创建成功: %v", err)
	}
	var nilContext context.Context
	if relativeLogger.WithContext(nilContext) != relativeLogger {
		t.Fatal("context 为空时应返回自身")
	}
	relativeLogger.Info("info")
	relativeLogger.Infof("infof %d", 1)
	relativeLogger.Error("error")
	relativeLogger.Errorf("errorf %d", 2)
	relativeLogger.Warning("warn")
	relativeLogger.Warningf("warnf %d", 3)
	relativeLogger.Debug("debug")
	relativeLogger.Debugf("debugf %d", 4)
	relativeLogger.Close()
	relativeLogger.Close()

	derived := (&ZeroLogger{logPath: filepath.Join(workingDir, "derived"), ctx: context.Background()}).WithContext(context.Background())
	if derived.holder == nil {
		t.Fatal("缺少共享句柄时应初始化")
	}
	derived.Info("derived")
	derived.Close()

	if closeErr := (&ZeroLogger{}).Close(); closeErr != nil {
		t.Fatalf("无句柄关闭应返回 nil: %v", closeErr)
	}

	blocker := filepath.Join(workingDir, "blocker")
	if writeErr := os.WriteFile(blocker, []byte("x"), 0o600); writeErr != nil {
		t.Fatalf("准备阻塞文件失败: %v", writeErr)
	}
	broken := &ZeroLogger{logPath: blocker, ctx: context.Background(), holder: &logFileHolder{}}
	broken.Info("open failed")

	rotating, err := NewZeroLogger(filepath.Join(workingDir, "rotate"))
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	rotating.Info("first")
	rotating.holder.mu.Lock()
	rotating.holder.currentDate = "old-date"
	rotating.holder.mu.Unlock()
	rotating.Info("second")
	rotating.Close()
}

// TestZeroLoggerClosePreventsReopenAndNilSafe 校验 Close 后迟到的日志不重新打开文件句柄且 nil 接收者 Error 安全
func TestZeroLoggerClosePreventsReopenAndNilSafe(t *testing.T) {
	dir := t.TempDir()
	logger, err := NewZeroLogger(dir)
	if err != nil {
		t.Fatalf("创建日志器失败: %v", err)
	}
	logger.Info("before close")
	err = logger.Close()
	if err != nil {
		t.Fatalf("关闭日志器失败: %v", err)
	}
	logger.Info("after close")
	logger.Error("after close error")
	logger.Warning("after close warning")
	logger.Debug("after close debug")
	logger.Infof("after close %s", "infof")
	logger.Errorf("after close %s", "errorf")
	err = logger.Close()
	if err != nil {
		t.Fatalf("重复关闭失败: %v", err)
	}

	logger.holder.mu.Lock()
	openFile := logger.holder.file
	logger.holder.mu.Unlock()
	if openFile != nil {
		t.Fatal("Close 后不应重新打开日志文件句柄")
	}
	// t.TempDir 自动清理在 Windows 上依赖目录内文件句柄均已释放，句柄泄漏会由 RemoveAll 直接报错
	var nilLogger *ZeroLogger
	nilLogger.Error("ignored")
}
