package com.hcsy.spring.entity.vo;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 表示关注关系游标查询结果中的关注记录 ID 与粉丝用户 ID
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class FocusFollowerCursorVO {
    private Long id;
    private Long userId;
}
