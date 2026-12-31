package graphql

import (
	"strconv"

	"app/internal/types"
)

func toNotification(row types.NotificationListItem) *Notification {
	item := &Notification{
		ID: strconv.FormatUint(row.Id, 10), Seq: strconv.FormatUint(row.Seq, 10),
		Type: row.Type, Title: row.Title, AuthorName: row.AuthorName,
		PublishedAt: row.PublishedAt, SenderName: row.SenderName,
		MessageID: optionalID(row.MessageId), Content: row.Content,
		IsRead: row.IsRead, CreatedAt: row.CreatedAt,
	}
	if row.ArticleId > 0 {
		item.ArticleID = optionalID(uint64(row.ArticleId))
	}
	if row.AuthorId > 0 {
		item.AuthorID = optionalID(uint64(row.AuthorId))
		item.Author = &User{ID: *item.AuthorID}
	}
	if row.SenderId > 0 {
		item.SenderID = optionalID(uint64(row.SenderId))
		item.Sender = &User{ID: *item.SenderID}
	} else if item.AuthorID != nil {
		item.Sender = &User{ID: *item.AuthorID}
	}
	return item
}

func optionalID(id uint64) *string {
	if id == 0 {
		return nil
	}
	value := strconv.FormatUint(id, 10)
	return &value
}
