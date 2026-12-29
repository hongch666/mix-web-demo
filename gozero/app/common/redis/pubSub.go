package redis

import (
	"context"
	"fmt"
	"sync"
	"time"

	"app/common/constants"
	"app/common/utils"

	goredis "github.com/redis/go-redis/v9"
)

// MessageHandler 处理跨实例实时消息
type MessageHandler func(payload []byte)

// PubSub 基于 Redis Pub/Sub 的跨实例消息总线，每个实例只订阅并发布构造时绑定的那个频道
type PubSub struct {
	client  *goredis.Client
	logger  *utils.ZeroLogger
	channel string

	mu      sync.Mutex
	pubsub  *goredis.PubSub
	closed  bool
	running bool
}

// NewPubSub 创建绑定到指定频道的 Redis 消息总线
func NewPubSub(client *goredis.Client, logger *utils.ZeroLogger, channel string) *PubSub {
	return &PubSub{client: client, logger: logger, channel: channel}
}

// Publish 向本实例绑定的频道发布一条消息
func (p *PubSub) Publish(ctx context.Context, payload []byte) error {
	if p == nil || p.client == nil || p.channel == "" {
		return fmt.Errorf(constants.REDIS_REALTIME_BUS_NOT_INITIALIZED_ERROR)
	}
	return p.client.Publish(ctx, p.channel, payload).Err()
}

// Start 启动本实例绑定频道的订阅协程，同一实例已有活跃订阅循环时忽略重复调用，避免覆盖订阅引用造成泄漏
func (p *PubSub) Start(ctx context.Context, handler MessageHandler) {
	if p == nil || p.client == nil || p.channel == "" || handler == nil {
		return
	}
	p.mu.Lock()
	if p.closed || p.running {
		p.mu.Unlock()
		return
	}
	p.running = true
	p.mu.Unlock()

	utils.SafeGo(p.logger, "redis-pubsub-run", func() {
		defer func() {
			p.mu.Lock()
			p.running = false
			p.mu.Unlock()
		}()
		p.run(ctx, handler)
	})
}

// run 订阅循环：建立频道订阅并持续分发消息，断线后记录日志、等待 1 秒后自动重连
func (p *PubSub) run(ctx context.Context, handler MessageHandler) {
	for {
		if ctx.Err() != nil || p.isClosed() {
			return
		}
		if !p.consumeOnce(ctx, handler) {
			return
		}
		if !waitForRetry(ctx) {
			return
		}
	}
}

// consumeOnce 完成一次订阅建立与消息消费循环，退出前关闭本次订阅；返回 false 表示应终止外层循环
func (p *PubSub) consumeOnce(ctx context.Context, handler MessageHandler) bool {
	pubsub := p.client.Subscribe(ctx, p.channel)
	p.setPubSub(pubsub)
	defer p.closeCurrentPubSub(pubsub)

	if _, err := pubsub.Receive(ctx); err != nil {
		if ctx.Err() != nil || p.isClosed() {
			return false
		}
		p.logError(fmt.Errorf(constants.REDIS_REALTIME_SUBSCRIBE_ERROR, err))
		return true
	}

	for {
		message, err := pubsub.ReceiveMessage(ctx)
		if err != nil {
			if ctx.Err() != nil || p.isClosed() {
				return false
			}
			p.logError(fmt.Errorf(constants.REDIS_REALTIME_SUBSCRIBE_ERROR, err))
			return true
		}
		p.dispatchSafely(handler, []byte(message.Payload))
	}
}

// dispatchSafely 单条消息分发保护，handler panic 时只记录错误不中断订阅循环
func (p *PubSub) dispatchSafely(handler MessageHandler, payload []byte) {
	defer func() {
		if recovered := recover(); recovered != nil {
			p.logError(fmt.Errorf(constants.REDIS_REALTIME_MESSAGE_ERROR, fmt.Sprint(recovered)))
		}
	}()
	handler(payload)
}

// Close 停止订阅并关闭当前 Redis Pub/Sub 连接
func (p *PubSub) Close() {
	if p == nil {
		return
	}

	p.mu.Lock()
	p.closed = true
	pubsub := p.pubsub
	p.pubsub = nil
	p.mu.Unlock()

	if pubsub != nil {
		_ = pubsub.Close()
	}
}

// isClosed 返回消息总线是否已关闭
func (p *PubSub) isClosed() bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.closed
}

// setPubSub 保存当前订阅对象，若总线已关闭则直接关闭新订阅，若替换旧订阅则释放旧订阅连接
func (p *PubSub) setPubSub(pubsub *goredis.PubSub) {
	p.mu.Lock()
	old := p.pubsub
	if p.closed {
		p.mu.Unlock()
		_ = pubsub.Close()
		return
	}
	p.pubsub = pubsub
	p.mu.Unlock()
	if old != nil && old != pubsub {
		_ = old.Close()
	}
}

// closeCurrentPubSub 关闭指定订阅，仅当其仍是当前订阅时才清空引用
func (p *PubSub) closeCurrentPubSub(pubsub *goredis.PubSub) {
	p.mu.Lock()
	if p.pubsub == pubsub {
		p.pubsub = nil
	}
	p.mu.Unlock()
	_ = pubsub.Close()
}

// logError 通过注入的日志实例记录错误，未装配日志时静默忽略
func (p *PubSub) logError(err error) {
	if p.logger != nil {
		p.logger.Error(err.Error())
	}
}

// waitForRetry 等待 1 秒后允许重试，上下文取消时返回 false 以终止订阅循环
func waitForRetry(ctx context.Context) bool {
	timer := time.NewTimer(time.Second)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}
