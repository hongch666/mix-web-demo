package com.hcsy.spring.application.service.impl;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import org.springframework.stereotype.Service;
import org.springframework.util.ReflectionUtils;

import com.hcsy.spring.application.service.WarehouseSyncService;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.constants.WarehouseResources;
import com.hcsy.spring.common.constants.WarehouseResources.ResourceSpec;
import com.hcsy.spring.infra.repository.ArticleCollectRepository;
import com.hcsy.spring.infra.repository.ArticleLikeRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.CategoryRepository;
import com.hcsy.spring.infra.repository.CommentsRepository;
import com.hcsy.spring.infra.repository.FocusRepository;
import com.hcsy.spring.infra.repository.SubCategoryRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * WarehouseSyncService 的实现，按资源规格解析水位线并对业务表增量数据分页查询，自动修正分页参数后封装为同步分页结果
 */
@Service
@RequiredArgsConstructor
public class WarehouseSyncServiceImpl implements WarehouseSyncService {

    private final ArticleRepository articleRepository;
    private final UserRepository userRepository;
    private final CategoryRepository categoryRepository;
    private final SubCategoryRepository subCategoryRepository;
    private final ArticleLikeRepository articleLikeRepository;
    private final ArticleCollectRepository articleCollectRepository;
    private final CommentsRepository commentsRepository;
    private final FocusRepository focusRepository;

    /**
     * 启动期校验资源规格：水位线属性写错时直接启动失败，而不是等到第一次同步才抛 SQL 错误
     */
    @PostConstruct
    void validateResourceSpecs() {
        WarehouseResources.ALL.forEach((resource, spec) -> {
            if (spec.watermarkProperty() == null || spec.watermarkProperty().isBlank()
                || spec.watermarkGetter() == null || spec.rowMapper() == null) {
                throw new IllegalStateException(String.format(Messages.WAREHOUSE_SPEC_INCOMPLETE, resource));
            }
            if (ReflectionUtils.findField(spec.entityType(), spec.watermarkProperty()) == null) {
                throw new IllegalStateException(String.format(Messages.WAREHOUSE_SPEC_INVALID_PROPERTY, resource,
                    spec.watermarkProperty(), spec.entityType().getSimpleName()));
            }
        });
    }

    /**
     * 按资源规格解析数据水位线并分页查询增量数据，自动修正分页参数后封装为同步分页结果返回
     */
    @Override
    public Mono<SyncPage> sync(String resource, LocalDateTime updatedAfter, int page, int size) {
        ResourceSpec spec = WarehouseResources.ALL.get(resource);
        if (spec == null) {
            return Mono.error(new IllegalArgumentException(
                String.format(Messages.WAREHOUSE_UNSUPPORTED_RESOURCE, resource)));
        }

        int safePage = Math.max(page, 1);
        int safeSize = Math.min(Math.max(size, 1), 5000);
        return switch (resource) {
            case SyncResource.ARTICLES -> syncTable(spec, articleRepository.findFirstByOrderByUpdateAtDescIdDesc(),
                articleRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.USER -> syncTable(spec, userRepository.findFirstByOrderByUpdateAtDescIdDesc(),
                userRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.CATEGORY -> syncTable(spec, categoryRepository.findFirstByOrderByUpdateTimeDescIdDesc(),
                categoryRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.SUB_CATEGORY ->
                syncTable(spec, subCategoryRepository.findFirstByOrderByUpdateTimeDescIdDesc(),
                    subCategoryRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.LIKES -> syncTable(spec, articleLikeRepository.findFirstByOrderByCreatedTimeDescIdDesc(),
                articleLikeRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.COLLECTS ->
                syncTable(spec, articleCollectRepository.findFirstByOrderByCreatedTimeDescIdDesc(),
                    articleCollectRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.COMMENTS -> syncTable(spec, commentsRepository.findFirstByOrderByUpdateTimeDescIdDesc(),
                commentsRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            case SyncResource.FOCUS -> syncTable(spec, focusRepository.findFirstByOrderByCreatedTimeDescIdDesc(),
                focusRepository::findWarehousePage, updatedAfter, safePage, safeSize);
            default -> Mono.error(new IllegalArgumentException(
                String.format(Messages.WAREHOUSE_UNSUPPORTED_RESOURCE, resource)));
        };
    }

    /** 按原水位线和页边界查询指定表的同步数据 */
    private Mono<SyncPage> syncTable(ResourceSpec spec, Mono<?> latest, WarehousePageQuery query,
        LocalDateTime updatedAfter, int page, int size) {
        int offset = (page - 1) * size;
        return latest.flatMap(row -> Mono.justOrEmpty(spec.watermarkGetter().apply(row)))
            .flatMap(upperBound -> query.fetch(updatedAfter, upperBound, offset, size + 1)
                .map(spec.rowMapper())
                .collectList()
                .map(rows -> toPage(rows, page, size, upperBound)))
            .defaultIfEmpty(new SyncPage(List.of(), page, size, false, updatedAfter));
    }

    /**
     * 将查询结果裁剪至页大小并计算是否还有更多数据，组装为同步分页对象
     */
    private SyncPage toPage(
        List<Map<String, Object>> rows,
        int page,
        int size,
        LocalDateTime upperWatermark) {
        boolean hasMore = rows.size() > size;
        List<Map<String, Object>> result = hasMore ? rows.subList(0, size) : rows;
        return new SyncPage(result, page, size, hasMore, upperWatermark);
    }

    /** 表 Repository 提供的数仓分页方法 */
    @FunctionalInterface
    private interface WarehousePageQuery {
        /** 按上下界读取一页记录 */
        Flux<?> fetch(LocalDateTime updatedAfter, LocalDateTime upperBound, int offset, int limit);
    }
}
