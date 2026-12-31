package graphql

import (
	"testing"

	"app/internal/types"
)

// TestToNotificationResolvesAuthorAndSenderEntities 校验通知中的作者与发送者用户实体映射
func TestToNotificationResolvesAuthorAndSenderEntities(t *testing.T) {
	tests := []struct {
		name       string
		row        types.NotificationListItem
		wantAuthor string
		wantSender string
	}{
		{
			name: "文章发布通知映射作者实体并回退发送者",
			row: types.NotificationListItem{
				Id: 1, Seq: 2, Type: "article_published",
				ArticleId: 11, AuthorId: 5, AuthorName: "作者",
				Title: "新文章", PublishedAt: "2026-12-19T10:00:00",
			},
			wantAuthor: "5",
			wantSender: "5",
		},
		{
			name: "互动通知同时保留作者与发送者实体",
			row: types.NotificationListItem{
				Id: 2, Seq: 3, Type: "article_liked",
				ArticleId: 11, AuthorId: 5, AuthorName: "作者",
				Title: "新文章", PublishedAt: "2026-12-19T10:00:00",
				SenderId: 7, SenderName: "点赞者", MessageId: 9, Content: "赞",
			},
			wantAuthor: "5",
			wantSender: "7",
		},
		{
			name: "无作者信息的通知不生成作者实体",
			row: types.NotificationListItem{
				Id: 3, Seq: 4, Type: "chat_message",
				Title: "聊天消息", SenderId: 7, SenderName: "发送者",
				MessageId: 10, Content: "你好",
			},
			wantAuthor: "",
			wantSender: "7",
		},
	}
	for _, test := range tests {
		item := toNotification(test.row)
		gotAuthor := ""
		if item.Author != nil {
			gotAuthor = item.Author.ID
		}
		if gotAuthor != test.wantAuthor {
			t.Fatalf("%s: 作者实体 ID = %q, 期望 %q", test.name, gotAuthor, test.wantAuthor)
		}
		gotSender := ""
		if item.Sender != nil {
			gotSender = item.Sender.ID
		}
		if gotSender != test.wantSender {
			t.Fatalf("%s: 发送者实体 ID = %q, 期望 %q", test.name, gotSender, test.wantSender)
		}
	}
}

// TestToNotificationKeepsArticleAuthorAsSenderFallback 校验缺少发送者时仍以作者作为发送者实体
func TestToNotificationKeepsArticleAuthorAsSenderFallback(t *testing.T) {
	item := toNotification(types.NotificationListItem{
		Id: 4, Seq: 5, Type: "article_published",
		ArticleId: 12, AuthorId: 8, AuthorName: "作者", Title: "标题",
		PublishedAt: "2026-12-19T11:00:00",
	})
	if item.Author == nil || item.Author.ID != "8" {
		t.Fatalf("作者实体映射错误: %+v", item.Author)
	}
	if item.Sender == nil || item.Sender.ID != "8" {
		t.Fatalf("发送者实体回退错误: %+v", item.Sender)
	}
	if item.AuthorID == nil || *item.AuthorID != "8" {
		t.Fatalf("作者 ID 字段错误: %+v", item.AuthorID)
	}
}
