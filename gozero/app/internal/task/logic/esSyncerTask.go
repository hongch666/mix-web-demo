package logic

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"

	"app/common/client"
	"app/common/constants"
	commonredis "app/common/redis"
	"app/common/utils"
	"app/internal/client/springClient"
	"app/internal/svc"
	"app/model/search"

	"github.com/olivere/elastic/v7"
	"github.com/zeromicro/go-zero/core/mr"
)

const (
	// esArticlesIndexName ES 文章索引名，与索引创建及检索链路共用同一常量
	esArticlesIndexName = constants.ES_ARTICLES_INDEX_NAME
	// esSyncBatchSize ES 批量写入的单批条数
	esSyncBatchSize = 500
	// esChangeTypeDelete 表示删除变更，其余类型统一按写入处理
	esChangeTypeDelete = constants.SYNC_CHANGE_TYPE_DELETE
	// articleDeletedTombstoneTTL 本地 Redis 删除墓碑有效期，覆盖异步同步乱序窗口
	articleDeletedTombstoneTTL = time.Hour
)

// 统计一次 ES 同步过程中新增、更新、删除的文章数量
type esSyncStats struct {
	Added   int
	Updated int
	Deleted int
}

// normalizeESDate 将日期统一格式化为 ES mapping 要求的 yyyy-MM-dd HH:mm:ss
// Spring 默认以 ISO 格式返回 LocalDateTime（2025-07-16T23:00:50），与 ES 字段格式不符，此处兜底转换，兼容 ISO（带 T）与目标（空格）两种输入，避免 date_time_parse_exception
func normalizeESDate(raw string) string {
	if raw == "" {
		return raw
	}
	for _, layout := range []string{
		"2006-01-02T15:04:05",
		time.RFC3339,
		constants.DateTimeFormat,
	} {
		if t, err := time.Parse(layout, raw); err == nil {
			return t.Format(constants.DateTimeFormat)
		}
	}
	return raw
}

// toESDatePtr 将日期字符串归一化为 ES 所需的 *string 指针，空串返回 nil，让 olivere 不写入该字段，避免 ES date 类型收到空串报 cannot parse empty date
func toESDatePtr(raw string) *string {
	formatted := normalizeESDate(raw)
	if formatted == "" {
		return nil
	}
	return &formatted
}

// runESManualSync 使用 Redis 分布式锁串行执行手动触发 ES 同步，锁被占用时等待前一个同步完成
func runESManualSync(ctx context.Context, svcCtx *svc.ServiceContext, task func() error) error {
	if svcCtx.RedisClient == nil {
		return task()
	}
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	lock := commonredis.NewDistributedLock(svcCtx.RedisClient)
	lockKey := constants.LOCK_TASK_ES_SYNC
	lockValue, err := lock.Lock(ctx, lockKey, constants.LOCK_TASK_ES_SYNC_EXPIRE)
	if err != nil {
		return err
	}
	defer func() {
		released, unlockErr := lock.Unlock(context.WithoutCancel(ctx), lockKey, lockValue)
		if logger == nil {
			return
		}
		if unlockErr != nil {
			logger.Error(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_ERROR, unlockErr))
			return
		}
		if released {
			logger.Info(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_SUCCESS, lockKey))
		} else {
			logger.Info(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_FAIL, lockKey))
		}
	}()
	return task()
}

// SyncArticlesToES 增量同步文章到 ElasticSearch，定时任务调用方已通过外层分布式锁保证互斥
func SyncArticlesToES(ctx context.Context, svcCtx *svc.ServiceContext) error {
	return syncArticlesToES(ctx, svcCtx)
}

// syncArticlesToES 执行文章到 ElasticSearch 的增量同步主体
func syncArticlesToES(ctx context.Context, svcCtx *svc.ServiceContext) error {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	if svcCtx.ESClient == nil {
		if svcCtx.Logger != nil {
			logger.Error(constants.ES_CLIENT_NOT_INITIALIZED_MESSAGE)
		}
		return fmt.Errorf("%s", constants.ES_CLIENT_NOT_INITIALIZED_MESSAGE)
	}

	if err := ensureArticlesIndex(ctx, svcCtx); err != nil {
		return err
	}

	// 第一步：先把 ES 中当前已有的文章全部扫出来，构造成 id -> hash 的映射
	existingDocs, err := loadExistingESArticles(ctx, svcCtx)
	if err != nil {
		return err
	}

	// 这些 map 是本次同步过程中的简单本地缓存：categoryMap 只按子分类ID存一级分类名，分类ID到分类名另用 categoryNameByID
	userMap := make(map[int64]string)
	categoryMap := make(map[int64]string)
	categoryNameByID := make(map[int64]string)
	subCategoryMap := make(map[int64]string)
	stats := esSyncStats{}
	batchIdx := 0

	// 第二步：通过 Spring 远程调用分页遍历数据库中当前"已发布"的文章
	springCli := svcCtx.SpringClient
	page := 1
	for {
		result, err := springCli.GetPublishedArticles(ctx, page, esSyncBatchSize)
		if err != nil {
			return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
		}
		articles, total, err := springClient.ParseArticlePage(result)
		if err != nil {
			return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
		}
		if len(articles) == 0 {
			break
		}

		batchIdx++
		docs, err := buildArticleESBatchFromRemote(ctx, svcCtx, articles, userMap, categoryMap, categoryNameByID, subCategoryMap)
		if err != nil {
			return err
		}

		bulkRequest := svcCtx.ESClient.Bulk()
		batchAdded := 0
		batchUpdated := 0
		for _, doc := range docs {
			docHash, err := hashArticleES(doc)
			if err != nil {
				return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
			}

			existingHash, ok := existingDocs[doc.ID]
			if !ok {
				bulkRequest = bulkRequest.Add(
					elastic.NewBulkIndexRequest().
						Index(esArticlesIndexName).
						Id(fmt.Sprintf("%d", doc.ID)).
						Doc(doc),
				)
				batchAdded++
			} else if existingHash != docHash {
				bulkRequest = bulkRequest.Add(
					elastic.NewBulkIndexRequest().
						Index(esArticlesIndexName).
						Id(fmt.Sprintf("%d", doc.ID)).
						Doc(doc),
				)
				batchUpdated++
			}

			delete(existingDocs, doc.ID)
		}

		if bulkRequest.NumberOfActions() > 0 {
			if err := executeESBulk(ctx, svcCtx, bulkRequest); err != nil {
				return err
			}
		}

		stats.Added += batchAdded
		stats.Updated += batchUpdated

		if svcCtx.Logger != nil {
			logger.Info(fmt.Sprintf(constants.ES_SYNC_BATCH_COMPLETED_MESSAGE, batchIdx, batchAdded, batchUpdated))
		}

		if int64(page*esSyncBatchSize) >= total {
			break
		}
		page++
		time.Sleep(constants.ESSyncBatchDelay)
	}

	// 第三步：删除 ES 中多余的文档
	if len(existingDocs) > 0 {
		deleted, err := deleteStaleESArticles(ctx, svcCtx, existingDocs)
		if err != nil {
			return err
		}
		stats.Deleted = deleted
	}

	if svcCtx.Logger != nil {
		logger.Info(fmt.Sprintf(constants.ES_INCREMENTAL_SYNC_COMPLETED_MESSAGE, stats.Added, stats.Updated, stats.Deleted))
	}

	if stats.Added == 0 && stats.Updated == 0 && stats.Deleted == 0 && svcCtx.Logger != nil {
		logger.Info(constants.NO_PUBLISHED_ARTICLES_TO_SYNC_MESSAGE)
	}

	return nil
}

// buildArticleESBatchFromRemote 通过 Spring 远程调用补齐文章 ES 文档所需的关联数据
func buildArticleESBatchFromRemote(
	ctx context.Context,
	svcCtx *svc.ServiceContext,
	articleBatch []springClient.ArticleVO,
	userMap map[int64]string,
	categoryMap map[int64]string,
	categoryNameByID map[int64]string,
	subCategoryMap map[int64]string,
) ([]search.ArticleES, error) {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	springCli := svcCtx.SpringClient

	// 收集本批次涉及的主键集合
	userIDs := make([]int64, 0, len(articleBatch))
	subCategoryIDSet := make(map[int64]bool)
	articleIDs := make([]int64, 0, len(articleBatch))

	for _, article := range articleBatch {
		userIDs = append(userIDs, article.UserID)
		if article.SubCategoryID > 0 {
			subCategoryIDSet[int64(article.SubCategoryID)] = true
		}
		articleIDs = append(articleIDs, article.ID)
	}

	// 批量补齐缺失的用户名和子分类名（两个独立远程调用并行执行）
	missingUserIDs := make([]int64, 0)
	for _, uid := range userIDs {
		if _, ok := userMap[uid]; !ok {
			missingUserIDs = append(missingUserIDs, uid)
		}
	}
	missingSubCategoryIDs := make([]int64, 0)
	for sid := range subCategoryIDSet {
		if _, ok := subCategoryMap[sid]; !ok {
			missingSubCategoryIDs = append(missingSubCategoryIDs, sid)
		}
	}

	var userResult, subCategoryResult client.Result
	var userErr, subCategoryErr error
	var getUserCalled, getSubCategoryCalled bool

	_ = mr.Finish(
		func() error {
			if len(missingUserIDs) > 0 {
				getUserCalled = true
				userResult, userErr = springCli.GetUsersByIDs(ctx, missingUserIDs)
			}
			return nil
		},
		func() error {
			if len(missingSubCategoryIDs) > 0 {
				getSubCategoryCalled = true
				subCategoryResult, subCategoryErr = springCli.GetSubCategoriesByIDs(ctx, missingSubCategoryIDs)
			}
			return nil
		},
	)

	if getUserCalled && userErr != nil {
		if svcCtx.Logger != nil {
			logger.Error(fmt.Sprintf(constants.BATCH_QUERY_USER_FAIL, userErr))
		}
	} else if getUserCalled {
		users, err := springClient.ParseUserVOs(userResult)
		if err == nil {
			for _, u := range users {
				userMap[u.ID] = u.Name
			}
		}
	}

	if getSubCategoryCalled && subCategoryErr != nil {
		if svcCtx.Logger != nil {
			logger.Error(fmt.Sprintf(constants.BATCH_QUERY_SUBCATEGORY_FAIL, subCategoryErr))
		}
	} else if getSubCategoryCalled {
		subCategories, err := springClient.ParseSubCategoryVOs(subCategoryResult)
		if err == nil {
			for _, sc := range subCategories {
				subCategoryMap[sc.ID] = sc.Name
			}
			// 收集需要查询的分类ID（依赖子分类结果，必须串行）
			// 判定必须看 categoryNameByID：分类ID与子分类ID取值范围重叠，用 categoryMap 判断会把子分类键当成已缓存的分类
			categoryIDs := make([]int64, 0, len(subCategories))
			for _, sc := range subCategories {
				if _, ok := categoryNameByID[sc.CategoryID]; !ok {
					categoryIDs = append(categoryIDs, sc.CategoryID)
				}
			}
			if len(categoryIDs) > 0 {
				catResult, catErr := springCli.GetCategoriesByIDs(ctx, categoryIDs)
				if catErr != nil {
					if svcCtx.Logger != nil {
						logger.Error(fmt.Sprintf(constants.BATCH_QUERY_CATEGORY_FAIL, catErr))
					}
				} else {
					categories, parseErr := springClient.ParseCategoryVOs(catResult)
					if parseErr != nil {
						if svcCtx.Logger != nil {
							logger.Error(fmt.Sprintf(constants.PARSE_CATEGORY_FAIL, parseErr))
						}
					} else {
						for _, c := range categories {
							categoryNameByID[c.ID] = c.Name
						}
					}
				}
			}
			// categoryMap 只按子分类ID写入一级分类名，与 categoryNameByID 的键空间严格分开
			for _, sc := range subCategories {
				if catName, ok := categoryNameByID[sc.CategoryID]; ok {
					categoryMap[sc.ID] = catName
				}
			}
		}
	}

	// 一次查询评论评分、点赞数、收藏数与粉丝数，解析失败必须报错退出：静默降级会把 0 写进 ES，让搜索列表的统计与评分长期为 0
	stats, statsErr := springCli.FetchArticleStats(ctx, articleIDs, userIDs)
	if statsErr != nil {
		return nil, logAndWrapError(logger, constants.ARTICLE_STATS_QUERY_ERROR, statsErr)
	}

	// 组装 ES 文档
	docs := make([]search.ArticleES, 0, len(articleBatch))
	for _, article := range articleBatch {
		scores := stats.CommentScores[article.ID]

		aiScore := 0.0
		aiCount := 0
		if aiScoreData, ok := scores["ai"]; ok {
			aiScore = aiScoreData.AverageScore
			aiCount = int(aiScoreData.Count)
		}

		userScore := 0.0
		userCount := 0
		if userScoreData, ok := scores["user"]; ok {
			userScore = userScoreData.AverageScore
			userCount = int(userScoreData.Count)
		}

		docs = append(docs, search.ArticleES{
			ID:                article.ID,
			Title:             article.Title,
			Content:           article.Content,
			UserID:            article.UserID,
			Username:          userMap[article.UserID],
			Tags:              article.Tags,
			Status:            article.Status,
			Views:             article.Views,
			LikeCount:         int(stats.Likes[article.ID]),
			CollectCount:      int(stats.Collects[article.ID]),
			AuthorFollowCount: int(stats.Follows[article.UserID]),
			CategoryName:      categoryMap[int64(article.SubCategoryID)],
			SubCategoryName:   subCategoryMap[int64(article.SubCategoryID)],
			CreateAt:          toESDatePtr(article.CreateAt),
			UpdateAt:          toESDatePtr(article.UpdateAt),
			AIScore:           aiScore,
			UserScore:         userScore,
			AICommentCount:    aiCount,
			UserCommentCount:  userCount,
		})
	}

	return docs, nil
}

// loadExistingESArticles 滚动扫描 articles 索引，构造文档 ID 到内容哈希的映射供增量比对
func loadExistingESArticles(ctx context.Context, svcCtx *svc.ServiceContext) (map[int64]string, error) {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	existingDocs := make(map[int64]string)

	exists, err := svcCtx.ESClient.IndexExists(esArticlesIndexName).Do(ctx)
	if err != nil {
		return nil, logAndWrapError(logger, constants.INDEX_CHECK_ERROR_MESSAGE, err)
	}
	if !exists {
		return existingDocs, nil
	}

	scroll := svcCtx.ESClient.Scroll(esArticlesIndexName).Size(esSyncBatchSize)
	for {
		result, err := scroll.Do(ctx)
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
		}

		for _, hit := range result.Hits.Hits {
			var doc search.ArticleES
			if err := json.Unmarshal(hit.Source, &doc); err != nil {
				return nil, logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
			}
			hashValue, err := hashArticleES(doc)
			if err != nil {
				return nil, logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
			}
			existingDocs[doc.ID] = hashValue
		}
	}

	return existingDocs, nil
}

// deleteStaleESArticles 分批删除 ES 中数据库已不存在的过期文章文档
func deleteStaleESArticles(ctx context.Context, svcCtx *svc.ServiceContext, staleDocs map[int64]string) (int, error) {
	if len(staleDocs) == 0 {
		return 0, nil
	}

	ids := make([]int64, 0, len(staleDocs))
	for id := range staleDocs {
		ids = append(ids, id)
	}

	deleted := 0
	for start := 0; start < len(ids); start += esSyncBatchSize {
		end := start + esSyncBatchSize
		if end > len(ids) {
			end = len(ids)
		}

		bulkRequest := svcCtx.ESClient.Bulk()
		for _, id := range ids[start:end] {
			bulkRequest = bulkRequest.Add(
				elastic.NewBulkDeleteRequest().
					Index(esArticlesIndexName).
					Id(fmt.Sprintf("%d", id)),
			)
		}

		if err := executeESBulk(ctx, svcCtx, bulkRequest); err != nil {
			return deleted, err
		}
		deleted += end - start
	}

	return deleted, nil
}

// executeESBulk 执行 ES 批量请求，存在失败项时记录详情并返回错误
func executeESBulk(ctx context.Context, svcCtx *svc.ServiceContext, bulkRequest *elastic.BulkService) error {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	if bulkRequest.NumberOfActions() == 0 {
		return nil
	}

	resp, err := bulkRequest.Do(ctx)
	if err != nil {
		return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
	}

	if !resp.Errors {
		return nil
	}

	failedItems := nonIdempotentESBulkFailures(resp)
	if len(failedItems) == 0 {
		return nil
	}
	for _, item := range failedItems {
		if svcCtx.Logger != nil {
			logger.Error(fmt.Sprintf(constants.ES_SYNC_FAILURE_DETAILS_MESSAGE, item.Error))
		}
	}
	if svcCtx.Logger != nil {
		logger.Error(constants.ES_SYNC_HAS_FAILURES_MESSAGE)
	}
	return fmt.Errorf("%s", constants.ES_SYNC_HAS_FAILURES_MESSAGE)
}

// nonIdempotentESBulkFailures 过滤可安全忽略的重复删除结果，保留其余 ES Bulk 失败项
func nonIdempotentESBulkFailures(response *elastic.BulkResponse) []*elastic.BulkResponseItem {
	failedItems := response.Failed()
	remaining := make([]*elastic.BulkResponseItem, 0, len(failedItems))
	for _, item := range failedItems {
		if item.Status == http.StatusNotFound && item.Result == "not_found" && item.Error == nil {
			continue
		}
		remaining = append(remaining, item)
	}
	return remaining
}

// SyncArticleESChanges 按主键精确同步文章到 ElasticSearch，delete 直接删除文档，insert、update 拉取快照后按内容 hash 决定是否写入
func SyncArticleESChanges(ctx context.Context, svcCtx *svc.ServiceContext, changeType string, ids []int64) error {
	return runESManualSync(ctx, svcCtx, func() error {
		return syncArticleESChanges(ctx, svcCtx, changeType, ids)
	})
}

// syncArticleESChanges 执行 ES 精确同步主体，主键为空时退化为增量全量同步
func syncArticleESChanges(ctx context.Context, svcCtx *svc.ServiceContext, changeType string, ids []int64) error {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	if svcCtx.ESClient == nil {
		if svcCtx.Logger != nil {
			logger.Error(constants.ES_CLIENT_NOT_INITIALIZED_MESSAGE)
		}
		return fmt.Errorf("%s", constants.ES_CLIENT_NOT_INITIALIZED_MESSAGE)
	}
	if len(ids) == 0 {
		return syncArticlesToES(ctx, svcCtx)
	}
	if err := ensureArticlesIndex(ctx, svcCtx); err != nil {
		return err
	}
	if svcCtx.Logger != nil {
		logger.Info(fmt.Sprintf(constants.ES_EXACT_SYNC_STARTED_MESSAGE, changeType, ids))
	}
	if changeType == esChangeTypeDelete {
		markDeletedArticleIDs(ctx, svcCtx, ids)
		if err := deleteESArticlesByIDs(ctx, svcCtx, ids); err != nil {
			return err
		}
	} else {
		if err := upsertESArticlesByIDs(ctx, svcCtx, ids); err != nil {
			return err
		}
	}
	if svcCtx.Logger != nil {
		logger.Info(fmt.Sprintf(constants.ES_EXACT_SYNC_COMPLETED_MESSAGE, changeType, len(ids)))
	}
	return nil
}

// markDeletedArticleIDs 在当前服务的 Redis DB 中写入文章删除墓碑
func markDeletedArticleIDs(ctx context.Context, svcCtx *svc.ServiceContext, ids []int64) {
	if svcCtx.RedisClient == nil || len(ids) == 0 {
		return
	}
	for _, id := range ids {
		if err := svcCtx.RedisClient.Set(ctx, constants.ArticleDeletedKey(id), "1", articleDeletedTombstoneTTL).Err(); err != nil {
			if svcCtx.Logger != nil {
				svcCtx.Logger.Warningf("写入文章删除墓碑失败，articleId=%d: %v", id, err)
			}
		}
	}
}

// filterDeletedArticleIDs 过滤已写入 Redis 删除墓碑的文章，避免乱序的发布同步把已删文章写回 ES
func filterDeletedArticleIDs(ctx context.Context, svcCtx *svc.ServiceContext, ids []int64) []int64 {
	if svcCtx.RedisClient == nil || len(ids) == 0 {
		return ids
	}
	keys := make([]string, 0, len(ids))
	for _, id := range ids {
		keys = append(keys, constants.ArticleDeletedKey(id))
	}
	values, err := svcCtx.RedisClient.MGet(ctx, keys...).Result()
	if err != nil {
		if svcCtx.Logger != nil {
			svcCtx.Logger.Warningf("读取文章删除墓碑失败，按原ID继续同步: %v", err)
		}
		return ids
	}
	active := make([]int64, 0, len(ids))
	for index, value := range values {
		if value == nil {
			active = append(active, ids[index])
		}
	}
	return active
}

// upsertESArticlesByIDs 按主键拉取文章快照并写入 ES
func upsertESArticlesByIDs(ctx context.Context, svcCtx *svc.ServiceContext, ids []int64) error {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	ids = filterDeletedArticleIDs(ctx, svcCtx, ids)
	if len(ids) == 0 {
		return nil
	}
	result, err := svcCtx.SpringClient.GetArticlesByIDs(ctx, ids)
	if err != nil {
		return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
	}
	articles, err := springClient.ParseArticleVOs(result)
	if err != nil {
		return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
	}
	if len(articles) == 0 {
		return nil
	}

	userMap := make(map[int64]string)
	categoryMap := make(map[int64]string)
	categoryNameByID := make(map[int64]string)
	subCategoryMap := make(map[int64]string)
	docs, err := buildArticleESBatchFromRemote(ctx, svcCtx, articles, userMap, categoryMap, categoryNameByID, subCategoryMap)
	if err != nil {
		return err
	}

	// 只写入内容真正变化的文档，避免浏览量等字段更新导致无意义写放大
	existingDocs, err := loadESArticlesByIDs(ctx, svcCtx, ids)
	if err != nil {
		return err
	}
	bulkRequest := svcCtx.ESClient.Bulk()
	for _, doc := range docs {
		docHash, err := hashArticleES(doc)
		if err != nil {
			return logAndWrapError(logger, constants.ES_BULK_SYNC_ERROR_MESSAGE, err)
		}
		if existingHash, ok := existingDocs[doc.ID]; ok && existingHash == docHash {
			continue
		}
		bulkRequest = bulkRequest.Add(
			elastic.NewBulkIndexRequest().
				Index(esArticlesIndexName).
				Id(fmt.Sprintf("%d", doc.ID)).
				Doc(doc),
		)
	}
	return executeESBulk(ctx, svcCtx, bulkRequest)
}

// loadESArticlesByIDs 读取指定文章在 ES 中的文档 hash，索引或文档缺失时退化为全部写入
func loadESArticlesByIDs(ctx context.Context, svcCtx *svc.ServiceContext, ids []int64) (map[int64]string, error) {
	hashes := make(map[int64]string)
	if len(ids) == 0 {
		return hashes, nil
	}
	indexIDs := make([]string, 0, len(ids))
	for _, id := range ids {
		indexIDs = append(indexIDs, fmt.Sprintf("%d", id))
	}
	response, err := svcCtx.ESClient.Search().
		Index(esArticlesIndexName).
		Query(elastic.NewIdsQuery().Ids(indexIDs...)).
		Size(len(indexIDs)).
		Do(ctx)
	if err != nil {
		return hashes, nil
	}
	for _, hit := range response.Hits.Hits {
		var article search.ArticleES
		if err := json.Unmarshal(hit.Source, &article); err != nil {
			continue
		}
		hashValue, err := hashArticleES(article)
		if err != nil {
			continue
		}
		hashes[article.ID] = hashValue
	}
	return hashes, nil
}

// deleteESArticlesByIDs 按主键批量删除 ES 文档
func deleteESArticlesByIDs(ctx context.Context, svcCtx *svc.ServiceContext, ids []int64) error {
	bulkRequest := svcCtx.ESClient.Bulk()
	for _, id := range ids {
		bulkRequest = bulkRequest.Add(
			elastic.NewBulkDeleteRequest().
				Index(esArticlesIndexName).
				Id(fmt.Sprintf("%d", id)),
		)
	}
	return executeESBulk(ctx, svcCtx, bulkRequest)
}

// ensureArticlesIndex 确保文章索引存在
func ensureArticlesIndex(ctx context.Context, svcCtx *svc.ServiceContext) error {
	// 从执行上下文派生 logger，保证日志带上当前请求或任务的 trace_id，Logger 未注入时保持 nil，由各日志点自行判空跳过
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	exists, err := svcCtx.ESClient.IndexExists(esArticlesIndexName).Do(ctx)
	if err != nil {
		return logAndWrapError(logger, constants.INDEX_CHECK_ERROR_MESSAGE, err)
	}
	if !exists {
		mapping := constants.ES_INDEX_MAPPING
		if _, createErr := svcCtx.ESClient.CreateIndex(esArticlesIndexName).BodyString(mapping).Do(ctx); createErr != nil {
			return logAndWrapError(logger, constants.INDEX_CREATION_ERROR_MESSAGE, createErr)
		}
	}
	return nil
}

// hashArticleES 将文章文档序列化后计算 SHA256 哈希，用于判断内容是否变化
func hashArticleES(doc search.ArticleES) (string, error) {
	payload, err := json.Marshal(doc)
	if err != nil {
		return "", err
	}

	sum := sha256.Sum256(payload)
	return hex.EncodeToString(sum[:]), nil
}

// logAndWrapError 记录错误日志并返回附加了上下文信息的包装错误 logger 由调用方从执行上下文派生，保证错误日志带上当前请求或任务的 trace_id
func logAndWrapError(logger *utils.ZeroLogger, message string, err error) error {
	if logger != nil {
		logger.Error(fmt.Sprintf("%s: %v", message, err))
	}
	return fmt.Errorf("%s: %w", message, err)
}
