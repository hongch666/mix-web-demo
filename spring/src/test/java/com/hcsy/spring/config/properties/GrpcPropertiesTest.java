package com.hcsy.spring.config.properties;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

class GrpcPropertiesTest {

    @Test
    void bindsServerAndClientNestedGroupsWithDefaults() {
        GrpcProperties properties = new Binder(
            new MapConfigurationPropertySource(Map.of("grpc.server.port", "28081", "grpc.client.timeout", "30000")))
            .bind("grpc", GrpcProperties.class)
            .get();

        assertThat(properties.server().enabled()).isTrue();
        assertThat(properties.server().port()).isEqualTo(28081);
        assertThat(properties.server().accessLog()).isTrue();
        assertThat(properties.server().maxInboundMessageSize()).isEqualTo(33554432);
        assertThat(properties.client()).isNotNull();
        assertThat(properties.client().enabled()).isTrue();
        assertThat(properties.client().fallbackHttp()).isTrue();
        assertThat(properties.client().timeout()).isEqualTo(30000L);
        assertThat(properties.client().accessLog()).isTrue();
        assertThat(properties.client().maxInboundMessageSize()).isEqualTo(33554432);
    }

    @Test
    void bindsCustomKebabCaseValuesUnderServerAndClient() {
        Map<String, Object> values = Map.of(
            "grpc.server.enabled", "false",
            "grpc.server.port", "28081",
            "grpc.server.access-log", "false",
            "grpc.server.max-inbound-message-size", "16777216",
            "grpc.client.enabled", "false",
            "grpc.client.fallback-http", "false",
            "grpc.client.timeout", "1500",
            "grpc.client.access-log", "false",
            "grpc.client.max-inbound-message-size", "8388608");
        GrpcProperties properties = new Binder(new MapConfigurationPropertySource(values))
            .bind("grpc", GrpcProperties.class)
            .get();

        assertThat(properties.server().enabled()).isFalse();
        assertThat(properties.server().port()).isEqualTo(28081);
        assertThat(properties.server().accessLog()).isFalse();
        assertThat(properties.server().maxInboundMessageSize()).isEqualTo(16777216);
        assertThat(properties.client().enabled()).isFalse();
        assertThat(properties.client().fallbackHttp()).isFalse();
        assertThat(properties.client().timeout()).isEqualTo(1500L);
        assertThat(properties.client().accessLog()).isFalse();
        assertThat(properties.client().maxInboundMessageSize()).isEqualTo(8388608);
    }

    @Test
    void defaultsNullGroups() {
        GrpcProperties nullGroups = new GrpcProperties(null, null);
        assertThat(nullGroups.server()).isNotNull();
        assertThat(nullGroups.client()).isNotNull();
        assertThat(nullGroups.server().port()).isEqualTo(18081);
        assertThat(nullGroups.client().timeout()).isEqualTo(30000L);
    }
}
