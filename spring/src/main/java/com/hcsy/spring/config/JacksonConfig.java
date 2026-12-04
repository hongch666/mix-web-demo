package com.hcsy.spring.config;

import org.openapitools.jackson.nullable.JsonNullableModule;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.fasterxml.jackson.databind.Module;

/** 注册区分字段未传与显式 null 的 Jackson 模块 */
@Configuration
public class JacksonConfig {
    /** 提供 JsonNullable 反序列化模块，使请求 DTO 能区分字段缺失与显式 null */
    @Bean
    public Module jsonNullableModule() {
        return new JsonNullableModule();
    }
}
