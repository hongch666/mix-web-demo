package com.hcsy.spring.rpc.server;

import static com.hcsy.spring.rpc.GrpcPaths.path;

import java.util.Map;
import java.util.function.Function;

import org.springframework.stereotype.Component;

import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.web.controller.CategoryController;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * CategoryInternalService 的 7 个 gRPC 方法适配器，复用 CategoryController 代理保留 VO 映射
 */
@Component
public class CategoryRpcEndpointProvider implements GrpcEndpointProvider {

    private static final String SERVICE = "spring.category.CategoryInternalService";

    private final CategoryController categoryController;

    /** 注入 CategoryController 容器代理 */
    public CategoryRpcEndpointProvider(CategoryController categoryController) {
        this.categoryController = categoryController;
    }

    /** 返回分类域全部 7 个内部 RPC 的适配函数 */
    @Override
    public Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints() {
        return Map.ofEntries(
            Map.entry(path(SERVICE, "GetCategoriesByIds"), ctx -> ctx.data(
                categoryController.getCategoryByIds(ctx.validatedBody(BatchIdsDTO.class)))),
            Map.entry(path(SERVICE, "GetSubCategoriesByIds"), ctx -> ctx.data(
                categoryController.getSubCategoryByIds(ctx.validatedBody(BatchIdsDTO.class)))),
            Map.entry(path(SERVICE, "GetAllCategories"), ctx -> ctx.data(categoryController.getAllCategories())),
            Map.entry(path(SERVICE, "GetSubCategoriesWithParent"), ctx -> ctx.data(
                categoryController.getSubcategoriesWithParent())),
            Map.entry(path(SERVICE, "GetNeo4jSyncCategories"), ctx -> ctx.data(
                categoryController.getNeo4jSyncCategories(ctx.paramString(null, "updated_after")))),
            Map.entry(path(SERVICE, "GetNeo4jSyncSubCategories"), ctx -> ctx.data(
                categoryController.getNeo4jSyncSubCategories(ctx.paramString(null, "updated_after")))),
            Map.entry(path(SERVICE, "GetCategoryReferenceBySubCategoryId"), ctx -> ctx.data(
                categoryController.getCategoryReferenceInternal(ctx.requireLong("sub_category_id")))));
    }
}
