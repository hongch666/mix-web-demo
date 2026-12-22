package com.hcsy.spring.entity.dto;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonAlias;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

/** 一次重生成中成功的作者与评论 */
public record AiCommentsReplaceDTO(
    @Schema(description = "本次成功生成的评论") @NotEmpty List<@Valid Item> comments) {

    /** 单条待替换的 AI 评论内容 */
    public record Item(
        @Schema(description = "AI 作者 ID") @JsonAlias("user_id") @NotNull @Positive Long userId,
        @Schema(description = "评论正文") @NotBlank String content,
        @Schema(description = "评分") @NotNull @DecimalMin("1") @DecimalMax("10") Double star) {
    }
}
