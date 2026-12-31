package com.hcsy.spring.config.properties;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/** 内部 GraphQL 入口配置 */
@ConfigurationProperties("graphql")
public record GraphqlProperties(@DefaultValue("true") boolean enabled) {
}
