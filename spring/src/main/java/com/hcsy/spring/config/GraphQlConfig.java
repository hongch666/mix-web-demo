package com.hcsy.spring.config;

import org.springframework.boot.autoconfigure.graphql.GraphQlSourceBuilderCustomizer;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.graphql.data.federation.FederationSchemaFactory;
import org.springframework.graphql.execution.RuntimeWiringConfigurer;
import org.springframework.graphql.server.WebGraphQlInterceptor;

import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.config.properties.GraphqlProperties;
import com.hcsy.spring.web.filter.GraphQlInternalTokenWebFilter;

import graphql.introspection.Introspection;
import graphql.scalars.ExtendedScalars;

/** 装配 Apollo 联邦 schema 与 GraphQL 独立配置 */
@Configuration
@EnableConfigurationProperties(GraphqlProperties.class)
public class GraphQlConfig {
    @Bean
    GraphQlInternalTokenWebFilter graphQlInternalTokenWebFilter(InternalTokenUtil tokens,
        GraphqlProperties properties) {
        return new GraphQlInternalTokenWebFilter(tokens, properties);
    }

    @Bean
    FederationSchemaFactory federationSchemaFactory() {
        return new FederationSchemaFactory();
    }

    @Bean
    GraphQlSourceBuilderCustomizer graphqlFederation(FederationSchemaFactory factory) {
        return builder -> builder.schemaFactory(factory::createGraphQLSchema);
    }

    @Bean
    RuntimeWiringConfigurer graphqlScalars() {
        return wiring -> wiring.scalar(ExtendedScalars.GraphQLLong);
    }

    @Bean
    WebGraphQlInterceptor disableGraphqlIntrospection() {
        return (request, chain) -> {
            request.configureExecutionInput((input, builder) -> builder
                .graphQLContext(context -> context.of(Introspection.INTROSPECTION_DISABLED, true)).build());
            return chain.next(request);
        };
    }
}
