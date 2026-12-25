package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.atLeastOnce;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.Test;
import org.springframework.context.event.ContextClosedEvent;

import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.properties.GrpcProperties;

import com.alibaba.cloud.nacos.NacosDiscoveryProperties;
import com.alibaba.cloud.nacos.registry.NacosRegistration;
import io.grpc.Server;

class GrpcServerLifecycleTest {

    private final GrpcProperties properties = new GrpcProperties(
        new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
        new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432));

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

        GrpcProperties disabled = new GrpcProperties(
            new GrpcProperties.GrpcServer(false, 18081, true, 33554432),
            new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432));
        SpringGrpcServerFactory neverFactory = mock(SpringGrpcServerFactory.class);
        GrpcServerLifecycle disabledLifecycle = new GrpcServerLifecycle(disabled, neverFactory, logger, null, null);
        disabledLifecycle.start();
        assertThat(disabledLifecycle.isRunning()).isFalse();
        verify(neverFactory, never()).buildServer(anyInt());
    }

    @Test
    void phaseIsEarlyAndRepeatedStartIsIdempotent() throws Exception {
        SpringGrpcServerFactory factory = mock(SpringGrpcServerFactory.class);
        Server server = mock(Server.class);
        when(factory.buildServer(18081)).thenReturn(server);
        when(server.start()).thenReturn(server);
        when(server.awaitTermination(anyLong(), any())).thenReturn(true);
        NacosDiscoveryProperties nacos = mock(NacosDiscoveryProperties.class);
        when(nacos.getMetadata()).thenReturn(null);

        GrpcServerLifecycle lifecycle = new GrpcServerLifecycle(properties, factory,
            mock(SimpleLogger.class), nacos, null);
        assertThat(lifecycle.getPhase()).isEqualTo(-100);
        lifecycle.start();
        lifecycle.start();
        verify(factory, times(1)).buildServer(18081);
        verify(nacos).setMetadata(argThat(map -> "18081".equals(map.get("grpc_port"))));
        lifecycle.onApplicationEvent(mock(ContextClosedEvent.class));
        assertThat(lifecycle.isRunning()).isFalse();
    }

    @Test
    void stopHandlesInterruptAndRuntimeExceptionAndMetadataWriteFailure() throws Exception {
        SpringGrpcServerFactory factory = mock(SpringGrpcServerFactory.class);
        Server interruptServer = mock(Server.class);
        when(factory.buildServer(18081)).thenReturn(interruptServer);
        when(interruptServer.start()).thenReturn(interruptServer);
        when(interruptServer.awaitTermination(anyLong(), any())).thenThrow(new InterruptedException("stop"));

        SimpleLogger logger = mock(SimpleLogger.class);
        GrpcServerLifecycle interruptLifecycle = new GrpcServerLifecycle(properties, factory, logger, null, null);
        interruptLifecycle.start();
        try {
            interruptLifecycle.stop();
        } finally {
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
            Thread.interrupted();
        }
        verify(interruptServer).shutdownNow();

        Server failingStopServer = mock(Server.class);
        when(failingStopServer.start()).thenReturn(failingStopServer);
        when(failingStopServer.awaitTermination(anyLong(), any())).thenThrow(new IllegalStateException("boom"));
        SpringGrpcServerFactory failFactory = mock(SpringGrpcServerFactory.class);
        when(failFactory.buildServer(18081)).thenReturn(failingStopServer);
        GrpcServerLifecycle failLifecycle = new GrpcServerLifecycle(properties, failFactory, logger, null, null);
        failLifecycle.start();
        failLifecycle.stop();
        verify(logger).warning(argThat((String message) -> message.contains("stop warning")));

        NacosRegistration registration = mock(NacosRegistration.class);
        when(registration.getMetadata()).thenThrow(new IllegalStateException("nacos metadata error"));
        NacosDiscoveryProperties nacos = mock(NacosDiscoveryProperties.class);
        when(nacos.getMetadata()).thenReturn(new HashMap<>());
        GrpcServerLifecycle metaFailLifecycle = new GrpcServerLifecycle(properties, failFactory, logger, nacos,
            registration);
        metaFailLifecycle.start();
        metaFailLifecycle.onApplicationReady();
        verify(logger, atLeastOnce()).warning(
            argThat((String message) -> message.contains("write Nacos grpc_port metadata failed")));
        metaFailLifecycle.stop();

        Server shutdownFailServer = mock(Server.class);
        SpringGrpcServerFactory cleanupFailFactory = mock(SpringGrpcServerFactory.class);
        when(cleanupFailFactory.buildServer(18081)).thenReturn(shutdownFailServer);
        when(shutdownFailServer.start()).thenThrow(new IOException("bind fail"));
        doThrow(new IllegalStateException("cleanup fail")).when(shutdownFailServer).shutdownNow();
        GrpcServerLifecycle cleanupLifecycle = new GrpcServerLifecycle(properties, cleanupFailFactory, logger,
            null, null);
        cleanupLifecycle.start();
        assertThat(cleanupLifecycle.isRunning()).isFalse();
    }
}
