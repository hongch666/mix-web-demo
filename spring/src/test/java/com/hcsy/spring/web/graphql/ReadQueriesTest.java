package com.hcsy.spring.web.graphql;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Map;
import java.util.Set;

import org.junit.jupiter.api.Test;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.core.io.ClassPathResource;
import org.springframework.graphql.data.federation.FederationSchemaFactory;
import org.springframework.graphql.data.method.annotation.support.AnnotatedControllerConfigurer;
import org.springframework.graphql.execution.DefaultBatchLoaderRegistry;
import org.springframework.graphql.execution.DefaultExecutionGraphQlService;
import org.springframework.graphql.execution.GraphQlSource;
import org.springframework.graphql.support.DefaultExecutionGraphQlRequest;

import com.hcsy.spring.application.service.ArticleCollectService;
import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.po.User;

import graphql.scalars.ExtendedScalars;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

class ReadQueriesTest {
    @Test
    void resolvesFederatedUserRepresentationsInOneBatchAndPreservesOrder() {
        var ada = new User();
        ada.setId(11L);
        ada.setName("Ada");
        var grace = new User();
        grace.setId(22L);
        grace.setName("Grace");
        var users = mock(UserService.class);
        when(users.listByIds(anyCollection())).thenReturn(Flux.just(ada, grace));
        var focus = mock(FocusService.class);
        when(focus.getFollowerCountsByUserIds(List.of(22L, 11L))).thenReturn(Mono.just(Map.of(22L, 3L)));
        when(focus.listFocusedUserIds(42L, List.of(22L, 11L))).thenReturn(Mono.just(Set.of(11L)));

        try (var context = new AnnotationConfigApplicationContext()) {
            context.registerBean(AnnotatedControllerConfigurer.class);
            context.registerBean(FederationSchemaFactory.class);
            context.registerBean(DefaultBatchLoaderRegistry.class);
            context.registerBean(ReadQueries.class, () -> new ReadQueries(
                mock(ArticleService.class), mock(ArticleLikeService.class), mock(ArticleCollectService.class),
                mock(CommentsService.class), users, focus,
                mock(CategoryService.class), mock(PermissionChecker.class)));
            context.refresh();

            var source = GraphQlSource.schemaResourceBuilder()
                .schemaResources(new ClassPathResource("graphql/query.graphqls"))
                .schemaFactory(context.getBean(FederationSchemaFactory.class)::createGraphQLSchema)
                .configureRuntimeWiring(context.getBean(AnnotatedControllerConfigurer.class))
                .configureRuntimeWiring(wiring -> wiring.scalar(ExtendedScalars.GraphQLLong))
                .build();
            var service = new DefaultExecutionGraphQlService(source);
            service.addDataLoaderRegistrar(context.getBean(DefaultBatchLoaderRegistry.class));
            var request = new DefaultExecutionGraphQlRequest("""
                {
                  _entities(representations: [
                    {__typename: "User", id: "22"}, {__typename: "User", id: "11"}
                  ]) {
                    ... on User { id name followerCount viewerFocused }
                  }
                }
                """, null, Map.of(), Map.of(), "test-user-entities", null);
            var response = service.execute(request).contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 42L))
                .block();

            assertThat(response).isNotNull();
            assertThat(response.getErrors()).isEmpty();
            Map<String, Object> data = response.getData();
            assertThat(data).containsEntry("_entities", List.of(
                Map.of("id", "22", "name", "Grace", "followerCount", 3L, "viewerFocused", false),
                Map.of("id", "11", "name", "Ada", "followerCount", 0L, "viewerFocused", true)));
            verify(users).listByIds(List.of(22L, 11L));
            verify(focus).getFollowerCountsByUserIds(List.of(22L, 11L));
            verify(focus).listFocusedUserIds(42L, List.of(22L, 11L));
        }
    }
}
