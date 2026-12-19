package com.hcsy.spring.entity.vo;

import java.util.List;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 返回作者粉丝 ID 的游标分页结果，供 GoZero 通知消费者分批处理
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
@Schema(description = "作者粉丝ID游标分页结果")
public class FocusFollowerIdsVO {
    @Schema(description = "粉丝用户ID列表")
    private List<Long> ids;

    @Schema(description = "下一页关注记录游标")
    private long nextCursor;

    @Schema(description = "是否还有后续粉丝")
    private boolean hasMore;
}
