package com.hcsy.spring.rpc.server;

import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationListener;
import org.springframework.context.SmartLifecycle;
import org.springframework.context.event.ContextClosedEvent;
import org.springframework.context.event.EventListener;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.properties.GrpcProperties;

import com.alibaba.cloud.nacos.NacosDiscoveryProperties;
import com.alibaba.cloud.nacos.registry.NacosRegistration;
import io.grpc.Server;

/**
 * gRPC 服务端生命周期：在 Nacos 自动注册前启动并写入 grpc_port 元数据，绑定失败降级纯 HTTP 且不阻断启动
 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.REACTIVE)
public class GrpcServerLifecycle implements SmartLifecycle, ApplicationListener<ContextClosedEvent> {

    private static final String GRPC_PORT_METADATA_KEY = "grpc_port";

    private final GrpcProperties properties;
    private final SpringGrpcServerFactory serverFactory;
    private final SimpleLogger logger;
    private final NacosDiscoveryProperties nacosDiscoveryProperties;
    private final NacosRegistration nacosRegistration;

    private volatile boolean running;
    private volatile Server server;

    /** 构造 gRPC 服务端生命周期组件，Nacos 组件允许为空以支持关闭注册发现的运行模式 */
    public GrpcServerLifecycle(GrpcProperties properties, SpringGrpcServerFactory serverFactory,
        SimpleLogger logger, @Nullable NacosDiscoveryProperties nacosDiscoveryProperties,
        @Nullable NacosRegistration nacosRegistration) {
        this.properties = properties;
        this.serverFactory = serverFactory;
        this.logger = logger;
        this.nacosDiscoveryProperties = nacosDiscoveryProperties;
        this.nacosRegistration = nacosRegistration;
    }

    /** 早于 AbstractAutoServiceRegistration（phase=0）启动，确保 Nacos 注册时 metadata 已包含 grpc_port */
    @Override
    public int getPhase() {
        return -100;
    }

    /** 启动 gRPC 监听，成功后写 grpc_port 元数据，失败只记 L2 日志并降级纯 HTTP */
    @Override
    public synchronized void start() {
        if (running) {
            return;
        }
        if (!properties.server().enabled()) {
            logger.info("[gRPC] server disabled by configuration");
            return;
        }
        Server candidate = null;
        try {
            candidate = serverFactory.buildServer(properties.server().port());
            candidate.start();
            server = candidate;
            running = true;
            logger.info("[gRPC] server started service=spring listen=" + "0.0.0.0" + ":"
                + properties.server().port());
            writeGrpcPortMetadata();
        } catch (Exception error) {
            running = false;
            server = null;
            if (candidate != null) {
                try {
                    candidate.shutdownNow();
                } catch (RuntimeException ignored) {
                    // 清理未绑定成功的临时实例失败无需抛出
                }
            }
            logger.error("[gRPC] server start failed port=" + properties.server().port()
                + " exception=" + error.getClass().getSimpleName() + " reason=" + error.getMessage()
                + " 已降级为仅 HTTP，未注册 grpc_port");
        }
    }

    /** 优雅停止 gRPC 服务，最多等待 5 秒后强制关闭 */
    @Override
    public synchronized void stop() {
        Server current = server;
        running = false;
        server = null;
        if (current == null) {
            return;
        }
        try {
            current.shutdown();
            if (!current.awaitTermination(5, TimeUnit.SECONDS)) {
                current.shutdownNow();
            }
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            current.shutdownNow();
        } catch (RuntimeException error) {
            logger.warning("[gRPC] server stop warning port=" + properties.server().port()
                + " reason=" + error.getMessage());
        }
    }

    /** 返回 gRPC 服务当前是否处于监听运行状态 */
    @Override
    public boolean isRunning() {
        return running;
    }

    /** 在 Spring 容器关闭事件时先于 HTTP 与连接池生命周期回调停止 gRPC */
    @Override
    public void onApplicationEvent(ContextClosedEvent event) {
        stop();
    }

    /** 应用就绪后兜底幂等写入 grpc_port 元数据 */
    @EventListener(ApplicationReadyEvent.class)
    public void onApplicationReady() {
        if (running) {
            writeGrpcPortMetadata();
        }
    }

    /** 将 gRPC 端口以字符串形式写入 NacosDiscoveryProperties 与 NacosRegistration 共享元数据 */
    private void writeGrpcPortMetadata() {
        String portValue = String.valueOf(properties.server().port());
        try {
            if (nacosDiscoveryProperties != null) {
                Map<String, String> metadata = nacosDiscoveryProperties.getMetadata();
                if (metadata == null) {
                    metadata = new HashMap<>();
                    nacosDiscoveryProperties.setMetadata(metadata);
                }
                metadata.put(GRPC_PORT_METADATA_KEY, portValue);
            }
            if (nacosRegistration != null && nacosRegistration.getMetadata() != null) {
                nacosRegistration.getMetadata().put(GRPC_PORT_METADATA_KEY, portValue);
            }
        } catch (RuntimeException error) {
            logger.warning("[gRPC] write Nacos grpc_port metadata failed: " + error.getMessage());
        }
    }
}
