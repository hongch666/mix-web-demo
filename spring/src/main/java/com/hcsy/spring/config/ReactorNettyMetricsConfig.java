package com.hcsy.spring.config;

import org.springframework.boot.web.embedded.netty.NettyReactiveWebServerFactory;
import org.springframework.boot.web.server.WebServerFactoryCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * 启用 Reactor Netty 指标采集，暴露事件循环待处理任务等运行时指标
 */
@Configuration
public class ReactorNettyMetricsConfig {

    /**
     * 启用 Reactor Netty 服务端指标，并将请求 URI 标签收敛为固定值避免高基数
     */
    @Bean
    WebServerFactoryCustomizer<NettyReactiveWebServerFactory> reactorNettyMetricsCustomizer() {
        return factory -> factory.addServerCustomizers(
            server -> server.metrics(true, uri -> "all"));
    }
}
