package task

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/mq"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/task/logic"
	"app/internal/types"

	goredis "github.com/redis/go-redis/v9"
)

// syncESFuncFake 后台 ES 对账同步函数的替身，记录调用并通知测试完成
type syncESFuncFake struct {
	capturedContext context.Context
	capturedSvcCtx  *svc.ServiceContext
	ctxErrAtCall    error
	returnErr       error
	called          chan struct{}
}

func newSyncESFuncFake(returnErr error) *syncESFuncFake {
	return &syncESFuncFake{returnErr: returnErr, called: make(chan struct{}, 1)}
}

func (f *syncESFuncFake) sync(ctx context.Context, ctxSvc *svc.ServiceContext) error {
	f.capturedContext = ctx
	f.capturedSvcCtx = ctxSvc
	f.ctxErrAtCall = ctx.Err()
	f.called <- struct{}{}
	return f.returnErr
}

// newSyncESTestContext 构造仅包含同步任务所需依赖的服务上下文
func newSyncESTestContext(t *testing.T) *svc.ServiceContext {
	t.Helper()
	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	t.Cleanup(func() { _ = logger.Close() })
	return &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{
			Context:            context.Background(),
			ManualTaskExecutor: utils.NewManualTaskExecutor(logger, constants.MANUAL_TASK_MAX_CONCURRENT),
		},
		LoggerContext: &svc.LoggerContext{Logger: logger},
	}
}

// attachAllowTaskRedis 给测试服务上下文注入允许加锁与解锁的 Redis 替身
func attachAllowTaskRedis(t *testing.T, svcCtx *svc.ServiceContext) {
	t.Helper()
	client, _ := newManualTaskRedisClient(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
}

// attachTaskRunRecordPublisher 注入非 nil 发布器占位，使测试替身能够捕获任务执行记录
func attachTaskRunRecordPublisher(svcCtx *svc.ServiceContext) {
	if svcCtx.InfrastructureContext == nil {
		svcCtx.InfrastructureContext = &svc.InfrastructureContext{}
	}
	svcCtx.RabbitMQPublisher = &mq.Publisher{}
}

// stubSyncFunc 用替身替换后台对账同步函数并在测试结束后还原
func stubSyncFunc(t *testing.T, fake *syncESFuncFake) {
	t.Helper()
	original := syncArticlesToESFunc
	syncArticlesToESFunc = fake.sync
	t.Cleanup(func() { syncArticlesToESFunc = original })
}

// stubSyncDispatchInline 将后台执行替换为同步执行，保证测试确定性
func stubSyncDispatchInline(t *testing.T) {
	t.Helper()
	original := runSyncInBackground
	runSyncInBackground = func(_ *SyncESLogic, task func()) error {
		task()
		return nil
	}
	t.Cleanup(func() { runSyncInBackground = original })
}

// TestSyncESRunsBackgroundReconcile 校验无增量参数的触发请求在后台执行 ES 对账并立即返回成功
func TestSyncESRunsBackgroundReconcile(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	attachAllowTaskRedis(t, svcCtx)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("触发同步应立即返回成功: %+v, %v", resp, err)
	}

	<-fake.called
	if _, hasDeadline := fake.capturedContext.Deadline(); !hasDeadline || fake.ctxErrAtCall != nil {
		t.Fatalf("后台同步应使用带执行超时且执行时未取消的上下文: %v err=%v", fake.capturedContext, fake.ctxErrAtCall)
	}
	if fake.capturedSvcCtx != svcCtx {
		t.Fatalf("后台同步应使用当前服务上下文")
	}
}

// TestSyncESToleratesBackgroundSyncFailure 校验后台对账同步失败不影响触发接口成功返回
func TestSyncESToleratesBackgroundSyncFailure(t *testing.T) {
	fake := newSyncESFuncFake(errors.New("sync failed"))
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	attachAllowTaskRedis(t, svcCtx)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("后台失败不应影响触发返回: %+v, %v", resp, err)
	}
	<-fake.called
}

// TestSyncESReturnsBeforeBackgroundSyncCompletes 校验触发接口在后台同步完成前就已返回
func TestSyncESReturnsBeforeBackgroundSyncCompletes(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	svcCtx := newSyncESTestContext(t)
	attachAllowTaskRedis(t, svcCtx)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	release := make(chan struct{})
	backgroundDone := make(chan struct{})
	originalDispatch := runSyncInBackground
	gatedSync := syncArticlesToESFunc
	syncArticlesToESFunc = func(ctx context.Context, ctxSvc *svc.ServiceContext) error {
		<-release
		return gatedSync(ctx, ctxSvc)
	}
	runSyncInBackground = func(l *SyncESLogic, task func()) error {
		return l.svcCtx.ManualTaskExecutor.Submit(constants.SAFE_GO_SYNC_ES_DATA, func() {
			task()
			close(backgroundDone)
		})
	}
	t.Cleanup(func() {
		syncArticlesToESFunc = fake.sync
		runSyncInBackground = originalDispatch
	})

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("触发同步应立即返回: %+v, %v", resp, err)
	}

	close(release)
	<-backgroundDone
}

// stubManualTaskLockWait 缩短手动任务等待分布式锁的上限并在测试结束后还原
func stubManualTaskLockWait(t *testing.T, wait time.Duration) {
	t.Helper()
	original := logic.ManualTaskLockWaitTimeout
	logic.ManualTaskLockWaitTimeout = wait
	t.Cleanup(func() { logic.ManualTaskLockWaitTimeout = original })
}

// stubTaskRunRecordCapture 捕获手动任务的执行记录并在测试结束后还原投递函数
func stubTaskRunRecordCapture(t *testing.T) *[]mq.TaskRunRecordMessage {
	t.Helper()
	records := make([]mq.TaskRunRecordMessage, 0, 1)
	original := publishTaskRunRecordFunc
	publishTaskRunRecordFunc = func(_ *mq.Publisher, record mq.TaskRunRecordMessage) error {
		records = append(records, record)
		return nil
	}
	t.Cleanup(func() { publishTaskRunRecordFunc = original })
	return &records
}

// newManualTaskRedisClient 创建连接到本地 RESP 服务的 Redis 客户端
func newManualTaskRedisClient(t *testing.T, handler func([]string) []byte) (*goredis.Client, *commontestkit.RESPServer) {
	t.Helper()
	server := commontestkit.NewRESPServer(t, handler)
	return commontestkit.NewRESPClient(t, server.Addr), server
}

// TestSyncESAcquiresDistributedLockBeforeRun 校验手动同步先获取 ES 同步锁再执行并记录成功
func TestSyncESAcquiresDistributedLockBeforeRun(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	records := stubTaskRunRecordCapture(t)

	client, server := newManualTaskRedisClient(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	attachTaskRunRecordPublisher(svcCtx)
	logicUnderTest := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logicUnderTest.ZeroLogger.Close() })

	if _, err := logicUnderTest.SyncES(&types.SyncESReq{}); err != nil {
		t.Fatalf("触发同步失败: %v", err)
	}
	if len(fake.called) != 1 {
		t.Fatalf("持锁成功时应执行一次同步: calls=%d", len(fake.called))
	}
	var setArgs []string
	for _, cmd := range server.Commands() {
		if strings.EqualFold(cmd[0], "set") {
			setArgs = cmd
		}
	}
	if len(setArgs) < 5 || setArgs[1] != constants.LOCK_TASK_ES_SYNC || setArgs[4] != "3600" {
		t.Fatalf("手动同步未使用 ES 同步锁与过期时间: %v", setArgs)
	}
	if len(*records) != 1 || (*records)[0].Status != constants.RESULT_SUCCESS || (*records)[0].TaskName != constants.TASK_ES_SYNC_NAME {
		t.Fatalf("成功任务记录不正确: %+v", *records)
	}
}

// TestSyncESSkipsOnLockConflictAndRecordsFailure 校验锁被占用时跳过同步并记录失败原因
func TestSyncESSkipsOnLockConflictAndRecordsFailure(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	stubManualTaskLockWait(t, 150*time.Millisecond)
	records := stubTaskRunRecordCapture(t)

	client, server := newManualTaskRedisClient(t, func(args []string) []byte {
		if strings.EqualFold(args[0], "set") {
			return commontestkit.RESPInt(0)
		}
		return commontestkit.RESPError("ERR unknown command")
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	attachTaskRunRecordPublisher(svcCtx)
	logicUnderTest := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logicUnderTest.ZeroLogger.Close() })

	if _, err := logicUnderTest.SyncES(&types.SyncESReq{}); err != nil {
		t.Fatalf("锁冲突不应影响触发接口返回: %v", err)
	}
	if len(fake.called) != 0 {
		t.Fatal("锁被占用时不应执行全量同步")
	}
	for _, cmd := range server.Commands() {
		if strings.EqualFold(cmd[0], "eval") {
			t.Fatal("未持有锁时不应执行解锁命令")
		}
	}
	if len(*records) != 1 || (*records)[0].Status != constants.RESULT_FAILURE ||
		!strings.Contains((*records)[0].ErrorMessage, constants.LOCK_TASK_ES_SYNC) {
		t.Fatalf("锁冲突应记录失败原因: %+v", *records)
	}
}

// TestSyncESWithoutRedisRecordsLockFailure 校验缺少 Redis 时拒绝执行并记录失败
func TestSyncESWithoutRedisRecordsLockFailure(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	records := stubTaskRunRecordCapture(t)
	svcCtx := newSyncESTestContext(t)
	attachTaskRunRecordPublisher(svcCtx)
	logicUnderTest := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logicUnderTest.ZeroLogger.Close() })

	if _, err := logicUnderTest.SyncES(&types.SyncESReq{}); err != nil {
		t.Fatalf("触发同步失败: %v", err)
	}
	if len(fake.called) != 0 {
		t.Fatal("缺少 Redis 无法保证互斥时不应执行同步")
	}
	if len(*records) != 1 || (*records)[0].Status != constants.RESULT_FAILURE {
		t.Fatalf("缺少 Redis 应记录失败: %+v", *records)
	}
}

// TestSyncESRejectsWhenExecutorFull 校验真实执行器槽位占满或未装配时手动触发返回 429 业务错误
func TestSyncESRejectsWhenExecutorFull(t *testing.T) {
	svcCtx := newSyncESTestContext(t)
	executor := utils.NewManualTaskExecutor(svcCtx.Logger, 1)
	svcCtx.ManualTaskExecutor = executor

	started := make(chan struct{})
	release := make(chan struct{})
	if err := executor.Submit("occupy", func() {
		close(started)
		<-release
	}); err != nil {
		t.Fatalf("占用执行器槽位失败: %v", err)
	}
	<-started

	l := NewSyncESLogic(context.Background(), svcCtx)
	resp, err := l.SyncES(&types.SyncESReq{})
	close(release)
	executor.Drain(time.Second)
	if resp != nil || err == nil {
		t.Fatalf("槽位占满时应返回空响应与繁忙错误: resp=%v err=%v", resp, err)
	}
	if be, ok := exceptions.IsBusinessError(err); !ok || be.BusinessCode() != constants.HttpTooManyRequests {
		t.Fatalf("繁忙错误应映射为 429 业务异常: %v", err)
	}

	svcCtx.ManualTaskExecutor = nil
	l2 := NewSyncESLogic(context.Background(), svcCtx)
	if _, err := l2.SyncES(&types.SyncESReq{}); err == nil {
		t.Fatal("执行器未装配时应返回错误")
	}
}
