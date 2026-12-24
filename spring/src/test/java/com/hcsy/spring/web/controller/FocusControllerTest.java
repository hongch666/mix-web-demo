package com.hcsy.spring.web.controller;

import static org.hamcrest.Matchers.equalTo;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO;
import com.hcsy.spring.entity.vo.FocusFollowerIdsVO;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.entity.vo.FocusUserVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = FocusController.class)
@Import(JacksonConfig.class)
class FocusControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private FocusService focusService;

    @Test
    @DisplayName("内部获取作者粉丝 ID 使用默认游标与分页参数返回列表")
    void getFollowerIdsReturnsCursorPage() {
        FocusFollowerIdsVO vo = new FocusFollowerIdsVO(List.of(1L, 2L), 2L, true);
        when(focusService.getFollowerIds(9L, 0L, 500)).thenReturn(Mono.just(vo));

        client.get().uri("/focus/internal/follower-ids/9")
            .exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.ids.length()").value(equalTo(2));
    }

    @Test
    @DisplayName("新增关注成功与重复关注返回 200 与 HTTP 409，缺字段返回 HTTP 400")
    void addFocusMapsOutcomesAndValidation() {
        when(focusService.addFocus(1L, 2L)).thenReturn(Mono.just(true));
        when(focusService.addFocus(1L, 3L)).thenReturn(Mono.just(false));

        client.post().uri("/focus").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"user_id\":1,\"focus_id\":2}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.post().uri("/focus").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"user_id\":1,\"focus_id\":3}").exchange()
            .expectStatus().isEqualTo(409);
        client.post().uri("/focus").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"user_id\":1}").exchange()
            .expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("取消关注成功与失败返回 200 和 HTTP 409")
    void removeFocusMapsOutcomes() {
        when(focusService.removeFocus(1L, 2L)).thenReturn(Mono.just(true));
        when(focusService.removeFocus(1L, 3L)).thenReturn(Mono.just(false));

        client.delete().uri("/focus?user_id=1&focus_id=2")
            .exchange().expectStatus().isOk();
        client.delete().uri("/focus?user_id=1&focus_id=3")
            .exchange().expectStatus().isEqualTo(409);
    }

    @Test
    @DisplayName("查询关注状态与关注粉丝数返回对应计数与布尔字段")
    void checkAndCountsReturnFields() {
        when(focusService.isFocused(1L, 2L)).thenReturn(Mono.just(true));
        when(focusService.getFocusCountByUserId(1L)).thenReturn(Mono.just(4L));
        when(focusService.getFollowerCountByUserId(1L)).thenReturn(Mono.just(5L));

        client.get().uri("/focus/check?user_id=1&focus_id=2")
            .exchange().expectBody().jsonPath("$.data.focused").value(equalTo(true));
        client.get().uri("/focus/count/focus/1")
            .exchange().expectBody().jsonPath("$.data.count").value(equalTo(4));
        client.get().uri("/focus/count/follower/1")
            .exchange().expectBody().jsonPath("$.data.count").value(equalTo(5));
    }

    @Test
    @DisplayName("分页查询用户关注与粉丝列表返回分页结构")
    void listFocusesAndFollowersReturnPages() {
        PageDTO<FocusUserVO> page = new PageDTO<>();
        page.setTotal(3L);
        page.setRecords(List.of(new FocusUserVO()));
        when(focusService.listUserFocuses(1L, 1, 10)).thenReturn(Mono.just(page));
        when(focusService.listUserFollowers(1L, 1, 10)).thenReturn(Mono.just(page));

        client.get().uri("/focus/authors/1").exchange().expectBody().jsonPath("$.data.total").value(equalTo(3));
        client.get().uri("/focus/followers/1").exchange().expectBody().jsonPath("$.data.total").value(equalTo(3));
    }

    @Test
    @DisplayName("内部统计与时间范围参数绑定返回数据")
    void internalStatisticsBindDatesAndReturnData() {
        LocalDateTime start = LocalDateTime.of(2026, 1, 1, 0, 0);
        LocalDateTime end = LocalDateTime.of(2026, 1, 2, 0, 0);
        LocalDate asOf = LocalDate.of(2026, 1, 3);
        when(focusService.getFollowerCountByUserId(1L)).thenReturn(Mono.just(5L));
        when(focusService.getFollowersInPeriod(1L, start, end)).thenReturn(Mono.just(2L));
        when(focusService.getAuthorFollowStatistics(1L, asOf))
            .thenReturn(Mono.just(new AuthorFollowStatisticsVO(3L, 1L, List.of())));
        when(focusService.getNeo4jSyncFocus("2026-01-01")).thenReturn(Mono.just(List.of(new FocusSyncVO())));

        client.get().uri("/focus/internal/statistics/follower/1")
            .exchange().expectBody().jsonPath("$.data").value(equalTo(5));
        client.get().uri(
            "/focus/internal/statistics/followers-in-period/1?startDate=2026-01-01T00:00:00&endDate=2026-01-02T00:00:00")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(2));
        client.get().uri("/focus/internal/statistics/author-follows/1?as_of=2026-01-03")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data").isMap();
        client.get().uri("/focus/internal/neo4j-sync?updatedAfter=2026-01-01")
            .exchange().expectBody().jsonPath("$.data.length()").value(equalTo(1));

        verify(focusService).getFollowersInPeriod(1L, start, end);
    }
}
