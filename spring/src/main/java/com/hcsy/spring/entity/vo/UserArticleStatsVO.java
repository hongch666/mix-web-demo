package com.hcsy.spring.entity.vo;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 用户文章统计视图，包含已发布文章数与总阅读量
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "用户文章统计")
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public class UserArticleStatsVO {

    @Schema(description = "该用户已发布的文章数量")
    private Long total;

    @Schema(description = "该用户已发布文章的总阅读量")
    private Long totalViews;
}
