package com.hcsy.spring.entity.vo;

import java.time.LocalDateTime;

import com.hcsy.spring.entity.po.Article;

import com.fasterxml.jackson.annotation.JsonFormat;
import io.swagger.v3.oas.annotations.media.Schema;

/** 小程序首页展示的公开文章信息 */
@Schema(description = "公开文章摘要")
public record ArticlePublicVO(
    @Schema(description = "文章ID") Long id,
    @Schema(description = "标题") String title,
    @Schema(description = "作者", types = {
        "string",
        "null" }) String username,
    @Schema(description = "分类名称", types = { "string", "null" }) String categoryName,
    @Schema(description = "摘要", types = { "string", "null" }) String summary,
    @Schema(description = "创建时间") @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss") LocalDateTime createAt){

    /** 从已发布文章提取列表字段 */
    public static ArticlePublicVO from(Article article) {
        return new ArticlePublicVO(article.getId(), article.getTitle(), null, null, null, article.getCreateAt());
    }
}
