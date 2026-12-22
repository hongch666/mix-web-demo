package com.hcsy.spring.entity.projection;

/** 当前关注关系的总数及四个连续区间的计数投影 */
public record AuthorFollowCounts(long totalAuthors, long firstWeek, long secondWeek, long thirdWeek, long fourthWeek) {
}
