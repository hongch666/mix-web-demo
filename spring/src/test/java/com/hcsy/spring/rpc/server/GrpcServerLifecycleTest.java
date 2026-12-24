package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.properties.GrpcProperties;

import com.alibaba.cloud.nacos.NacosDiscoveryProperties;
import com.alibaba.cloud.nacos.registry.NacosRegistration;
import io.grpc.Server;

class GrpcServerLifecycleTest {

    private final GrpcProperties properties = new GrpcProperties(true, 18081, true,
        new GrpcProperties.GrpcClient(true, true, 3000L, true));

    @Test
    void startSuccessWritesNacosGrpcPortMetadataAndStopShutsDownGracefully() throws Exception {
        SpringGrpcServerFactory factory = mock(SpringGrpcServerFactory.class);
        Server server = mock(Server.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        NacosDiscoveryProperties nacosProperties = new NacosDiscoveryProperties();
        Map<String, String> discoveryMetadata = new HashMap<>();
        nacosProperties.setMetadata(discoveryMetadata);
        NacosRegistration registration = mock(NacosRegistration.class);
        Map<String, String> registrationMetadata = new HashMap<>();
        when(registration.getMetadata()).thenReturn(registrationMetadata);

        when(factory.buildServer(18081)).thenReturn(server);
        when(server.start()).thenReturn(server);
        when(server.awaitTermination(5, TimeUnit.SECONDS)).thenReturn(true);

        GrpcServerLifecycle lifecycle = new GrpcServerLifecycle(properties, factory, logger, nacosProperties,
            registration);
        lifecycle.start();

        assertThat(lifecycle.isRunning()).isTrue();
        assertThat(discoveryMetadata).containsEntry("grpc_port", "18081");
        assertThat(registrationMetadata).containsEntry("grpc_port", "18081");
        verify(logger).info("[gRPC] server started service=spring listen=0.0.0.0:18081");

        lifecycle.onApplicationReady();
        assertThat(discoveryMetadata).containsEntry("grpc_port", "18081");

        lifecycle.stop();
        assertThat(lifecycle.isRunning()).isFalse();
        verify(server).shutdown();
        verify(server, never()).shutdownNow();
    }

    @Test
    void bindFailureLogsL2AndDegradesWithoutMetadataOrThrowing() throws Exception {
        SpringGrpcServerFactory factory = mock(SpringGrpcServerFactory.class);
        Server server = mock(Server.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        NacosDiscoveryProperties nacosProperties = new NacosDiscoveryProperties();
        Map<String, String> discoveryMetadata = new HashMap<>();
        nacosProperties.setMetadata(discoveryMetadata);
        NacosRegistration registration = mock(NacosRegistration.class);
        Map<String, String> registrationMetadata = new HashMap<>();
        when(registration.getMetadata()).thenReturn(registrationMetadata);

        when(factory.buildServer(18081)).thenReturn(server);
        when(server.start()).thenThrow(new IOException("Address already in use"));

        GrpcServerLifecycle lifecycle = new GrpcServerLifecycle(properties, factory, logger, nacosProperties,
            registration);
        lifecycle.start();

        assertThat(lifecycle.isRunning()).isFalse();
        assertThat(discoveryMetadata).doesNotContainKey("grpc_port");
        assertThat(registrationMetadata).doesNotContainKey("grpc_port");
        verify(logger).error(anyString());
        verify(logger).error(argThat((String message) -> message.contains("18081") && message.contains("IOException")
            && message.contains("已降级为仅 HTTP，未注册 grpc_port")));
        lifecycle.onApplicationReady();
        assertThat(discoveryMetadata).doesNotContainKey("grpc_port");
        lifecycle.stop();
    }

    @Test
    void stopTimeoutFallsBackToShutdownNowAndDisabledServerNeverBinds() throws Exception {
        SpringGrpcServerFactory factory = mock(SpringGrpcServerFactory.class);
        Server server = mock(Server.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        when(factory.buildServer(18081)).thenReturn(server);
        when(server.start()).thenReturn(server);
        when(server.awaitTermination(anyLong(), any(TimeUnit.class)))
            .thenReturn(false);

        GrpcServerLifecycle lifecycle = new GrpcServerLifecycle(properties, factory, logger, null, null);
        lifecycle.start();
        lifecycle.stop();
        verify(server).shutdownNow();

        GrpcProperties disabled = new GrpcProperties(false, 18081, true,
            new GrpcProperties.GrpcClient(true, true, 3000L, true));
        SpringGrpcServerFactory neverFactory = mock(SpringGrpcServerFactory.class);
        GrpcServerLifecycle disabledLifecycle = new GrpcServerLifecycle(disabled, neverFactory, logger, null, null);
        disabledLifecycle.start();
        assertThat(disabledLifecycle.isRunning()).isFalse();
        verify(neverFactory, never()).buildServer(anyInt());
    }
}
