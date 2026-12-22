package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.infra.repository.ArticleRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class WarehouseSyncServiceImplTest {

    private static final LocalDateTime UPPER_WATERMARK = LocalDateTime.parse("2026-05-01T00:00:00");
    private static final LocalDateTime UPDATED_AFTER = LocalDateTime.parse("2026-04-01T00:00:00");

    @Mock
    private ArticleRepository articleRepository;

    private WarehouseSyncServiceImpl warehouseSyncService;

    @BeforeEach
    void setUp() {
        warehouseSyncService = new WarehouseSyncServiceImpl(articleRepository, null, null, null, null, null, null,
            null);
    }

    @Test
    @DisplayName("不支持的数据仓资源直接返回非法参数错误且不查询数据库")
    void rejectsUnsupportedResource() {
        StepVerifier.create(warehouseSyncService.sync("unknown", null, 1, 10))
            .expectErrorMatches(error -> error instanceof IllegalArgumentException
                && error.getMessage().contains("unknown"))
            .verify();

        verify(articleRepository, never()).findFirstByOrderByUpdateAtDescIdDesc();
    }

    @Test
    @DisplayName("资源不存在时返回空页并跳过区间查询")
    void returnsEmptyPageWhenNoData() {
        when(articleRepository.findFirstByOrderByUpdateAtDescIdDesc()).thenReturn(Mono.empty());

        StepVerifier.create(warehouseSyncService.sync("articles", null, 1, 10))
            .assertNext(page -> {
                assertThat(page.list()).isEmpty();
                assertThat(page.hasMore()).isFalse();
                assertThat(page.upperWatermark()).isNull();
            })
            .verifyComplete();

        verify(articleRepository, times(1)).findFirstByOrderByUpdateAtDescIdDesc();
    }

    @Test
    @DisplayName("非法页码与超限每页大小被归一化后查询")
    void normalizesPageAndSizeBeforeQuery() {
        stubPage(null, 5001, Flux.empty());

        StepVerifier.create(warehouseSyncService.sync("articles", null, 0, 6000))
            .assertNext(page -> {
                assertThat(page.page()).isEqualTo(1);
                assertThat(page.size()).isEqualTo(5000);
                assertThat(page.hasMore()).isFalse();
            })
            .verifyComplete();

        verify(articleRepository).findWarehousePage(null, UPPER_WATERMARK, 0, 5001);
    }

    @Test
    @DisplayName("存在下一条数据时标记 hasMore 并将结果裁剪到请求条数")
    void trimsResultAndFlagsHasMore() {
        stubPage(UPDATED_AFTER, 3,
            Flux.just(article(UPPER_WATERMARK), article(UPPER_WATERMARK), article(UPPER_WATERMARK)));

        StepVerifier.create(warehouseSyncService.sync("articles", UPDATED_AFTER, 1, 2))
            .assertNext(page -> {
                assertThat(page.hasMore()).isTrue();
                assertThat(page.list()).hasSize(2);
                assertThat(page.upperWatermark()).isEqualTo(UPPER_WATERMARK);
            })
            .verifyComplete();
    }

    private void stubPage(LocalDateTime lower, int limit, Flux<Article> rows) {
        when(articleRepository.findFirstByOrderByUpdateAtDescIdDesc())
            .thenReturn(Mono.just(article(UPPER_WATERMARK)));
        when(articleRepository.findWarehousePage(lower, UPPER_WATERMARK, 0, limit)).thenReturn(rows);
    }

    private Article article(LocalDateTime updateAt) {
        Article article = new Article();
        article.setId(1L);
        article.setTitle("标题");
        article.setStatus(1);
        article.setViews(3);
        article.setUpdateAt(updateAt);
        return article;
    }
}
