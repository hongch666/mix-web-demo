package com.hcsy.spring.config;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.web.embedded.netty.NettyReactiveWebServerFactory;

import reactor.netty.http.server.HttpServer;

class ReactorNettyMetricsConfigTest {

    @Test
    void shouldEnableReactorNettyMetricsWithBoundedUriTag() {
        NettyReactiveWebServerFactory factory = new NettyReactiveWebServerFactory();
        new ReactorNettyMetricsConfig()
            .reactorNettyMetricsCustomizer()
            .customize(factory);

        HttpServer customizedServer = factory.getServerCustomizers().iterator().next()
            .apply(HttpServer.create());

        assertThat(customizedServer.configuration().metricsRecorder()).isNotNull();
        assertThat(customizedServer.configuration().uriTagValue().apply("/users/123"))
            .isEqualTo("all");
    }
}
