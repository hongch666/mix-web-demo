package com.hcsy.spring.entity.projection;

import java.time.LocalDateTime;

/**
 * 文章 Excel 导出的构造器投影，包含关联名称和互动统计
 */
public record ArticleExcelRow(
    Long id,
    String title,
    String content,
    Long userId,
    String username,
    String tags,
    Integer status,
    LocalDateTime createAt,
    LocalDateTime updateAt,
    Integer views,
    Integer subCategoryId,
    String subCategoryName,
    Long categoryId,
    String categoryName,
    Long likeCount,
    Long collectCount,
    Long authorFollowCount) {
}
