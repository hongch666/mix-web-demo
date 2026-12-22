package com.hcsy.spring.entity.vo;

import java.time.LocalDate;
import java.util.List;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import io.swagger.v3.oas.annotations.media.Schema;

/** 用户当前关注关系的总数与四周统计 */
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record AuthorFollowStatisticsVO(
    @Schema(description = "当前关注作者总数") long totalAuthors,
    @Schema(description = "近 28 天新增且目前仍在关注的作者数") long newActiveFollows,
    @Schema(description = "按日期升序排列的四个七天区间") List<Week> weeklyNewActiveFollows) {

    /** 单个七天区间的关注作者统计 */
    @JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
    public record Week(
        @Schema(description = "区间起始日期，包含当天") LocalDate startDate,
        @Schema(description = "区间结束日期，包含当天") LocalDate endDate,
        @Schema(description = "区间内新增且目前仍在关注的作者数") long count) {
    }
}
