package testkit

import (
	"bufio"
	"errors"
	"fmt"
	"io"
	"net"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	goredis "github.com/redis/go-redis/v9"
)

// RESPServer 本地极简 Redis 协议服务，按命令回调返回预置响应，用于验证 Redis 客户端交互分支
type RESPServer struct {
	listener net.Listener
	Addr     string

	mu       sync.Mutex
	commands [][]string
	closed   chan struct{}
}

// NewRESPServer 启动本地 RESP 服务，测试结束时自动关闭监听
func NewRESPServer(t *testing.T, handler func(args []string) []byte) *RESPServer {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("启动本地 Redis 协议服务失败: %v", err)
	}
	server := &RESPServer{
		listener: listener,
		Addr:     listener.Addr().String(),
		closed:   make(chan struct{}),
	}
	go func() {
		defer close(server.closed)
		for {
			conn, err := listener.Accept()
			if err != nil {
				return
			}
			go server.serve(conn, handler)
		}
	}()
	t.Cleanup(func() {
		_ = listener.Close()
	})
	return server
}

// serve 循环读取单连接命令并写回响应
func (s *RESPServer) serve(conn net.Conn, handler func(args []string) []byte) {
	defer conn.Close()
	reader := bufio.NewReader(conn)
	for {
		args, err := readRESPCommand(reader)
		if err != nil {
			return
		}
		if len(args) == 0 {
			continue
		}
		s.mu.Lock()
		s.commands = append(s.commands, append([]string(nil), args...))
		s.mu.Unlock()
		response := handler(args)
		if len(response) > 0 {
			if _, err := conn.Write(response); err != nil {
				return
			}
		}
	}
}

// Commands 返回服务收到的全部命令副本
func (s *RESPServer) Commands() [][]string {
	s.mu.Lock()
	defer s.mu.Unlock()
	result := make([][]string, 0, len(s.commands))
	for _, command := range s.commands {
		result = append(result, append([]string(nil), command...))
	}
	return result
}

// readRESPCommand 解析 RESP 数组命令或内联命令
func readRESPCommand(reader *bufio.Reader) ([]string, error) {
	line, err := reader.ReadString('\n')
	if err != nil {
		return nil, err
	}
	line = strings.TrimRight(line, "\r\n")
	if line == "" {
		return nil, nil
	}
	if line[0] != '*' {
		return strings.Fields(line), nil
	}
	count, err := strconv.Atoi(line[1:])
	if err != nil {
		return nil, err
	}
	args := make([]string, 0, count)
	for index := 0; index < count; index++ {
		header, err := reader.ReadString('\n')
		if err != nil {
			return nil, err
		}
		header = strings.TrimRight(header, "\r\n")
		if !strings.HasPrefix(header, "$") {
			return nil, errors.New("非法的 RESP 参数头")
		}
		length, err := strconv.Atoi(header[1:])
		if err != nil {
			return nil, err
		}
		buf := make([]byte, length+2)
		if _, err := io.ReadFull(reader, buf); err != nil {
			return nil, err
		}
		args = append(args, string(buf[:length]))
	}
	return args, nil
}

// RESPOK 返回简单字符串成功响应
func RESPOK() []byte {
	return []byte("+OK\r\n")
}

// RESPInt 返回整数响应
func RESPInt(value int64) []byte {
	return []byte(fmt.Sprintf(":%d\r\n", value))
}

// RESPError 返回错误响应
func RESPError(message string) []byte {
	return []byte("-" + message + "\r\n")
}

// RESPBulk 返回批量字符串响应
func RESPBulk(value string) []byte {
	return []byte(fmt.Sprintf("$%d\r\n%s\r\n", len(value), value))
}

// RESPArray 返回由批量字符串组成的数组响应
func RESPArray(values ...string) []byte {
	var builder strings.Builder
	_, _ = fmt.Fprintf(&builder, "*%d\r\n", len(values))
	for _, value := range values {
		_, _ = fmt.Fprintf(&builder, "$%d\r\n%s\r\n", len(value), value)
	}
	return []byte(builder.String())
}

// NewRESPClient 创建使用 RESP2 协议的测试 Redis 客户端，禁止重试并设置短超时
func NewRESPClient(t *testing.T, addr string) *goredis.Client {
	t.Helper()
	client := goredis.NewClient(&goredis.Options{
		Addr:         addr,
		Protocol:     2,
		MaxRetries:   -1,
		DialTimeout:  time.Second,
		ReadTimeout:  time.Second,
		WriteTimeout: time.Second,
	})
	t.Cleanup(func() {
		_ = client.Close()
	})
	return client
}
