package com.hcsy.spring.config.properties;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

class GrpcPropertiesTest {

    @Test
    void bindsDefaultsWhenNoPropertiesProvided() {
        GrpcProperties properties = new Binder(
            new MapConfigurationPropertySource(Map.of("grpc.client.timeout", "3000")))
            .bind("grpc", GrpcProperties.class)
            .get();

        assertThat(properties.enabled()).isTrue();
        assertThat(properties.port()).isEqualTo(18081);
        assertThat(properties.accessLog()).isTrue();
        assertThat(properties.client()).isNotNull();
        assertThat(properties.client().enabled()).isTrue();
        assertThat(properties.client().fallbackHttp()).isTrue();
        assertThat(properties.client().timeout()).isEqualTo(3000L);
        assertThat(properties.client().accessLog()).isTrue();
    }

    @Test
    void bindsCustomKebabCaseValues() {
        Map<String, Object> values = Map.of(
            "grpc.enabled", "false",
            "grpc.port", "28081",
            "grpc.access-log", "false",
            "grpc.client.enabled", "false",
            "grpc.client.fallback-http", "false",
            "grpc.client.timeout", "1500",
            "grpc.client.access-log", "false");
        GrpcProperties properties = new Binder(new MapConfigurationPropertySource(values))
            .bind("grpc", GrpcProperties.class)
            .get();

        assertThat(properties.enabled()).isFalse();
        assertThat(properties.port()).isEqualTo(28081);
        assertThat(properties.accessLog()).isFalse();
        assertThat(properties.client().enabled()).isFalse();
        assertThat(properties.client().fallbackHttp()).isFalse();
        assertThat(properties.client().timeout()).isEqualTo(1500L);
        assertThat(properties.client().accessLog()).isFalse();
    }
}
