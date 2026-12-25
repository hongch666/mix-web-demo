package com.hcsy.spring.rpc.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import org.junit.jupiter.api.Test;

import io.grpc.ManagedChannel;

class GrpcChannelFactoryTest {

    @Test
    void cachesChannelsPerTargetAndShutsAllOnClose() throws Exception {
        List<ManagedChannel> created = new ArrayList<>();
        GrpcChannelFactory factory = new GrpcChannelFactory(new GrpcOtelClientInterceptor()) {
            @Override
            protected ManagedChannel createChannel(String target) {
                ManagedChannel channel = mock(ManagedChannel.class);
                try {
                    when(channel.awaitTermination(anyLong(), any(TimeUnit.class))).thenReturn(true);
                } catch (InterruptedException error) {
                    throw new IllegalStateException(error);
                }
                created.add(channel);
                return channel;
            }
        };

        assertThat(factory.getChannel("127.0.0.1:18084"))
            .isSameAs(factory.getChannel("127.0.0.1:18084"));
        assertThat(created).hasSize(1);

        factory.getChannel("127.0.0.1:18085");
        assertThat(created).hasSize(2);
        factory.close();

        for (ManagedChannel channel : created) {
            verify(channel, times(1)).shutdown();
        }
        assertThat(factory.getChannel("127.0.0.1:18084")).isNotNull();
        assertThat(created).hasSize(3);
        factory.close();
    }

    @Test
    void evictsOnlyIdleChannelsAndKeepsRecentlyUsedOnesWithFakeClock() {
        AtomicLong now = new AtomicLong(1_000_000L);
        List<ManagedChannel> created = new ArrayList<>();
        GrpcChannelFactory factory = new GrpcChannelFactory(new GrpcOtelClientInterceptor(),
            64 * 1024 * 1024, Duration.ofMinutes(10), now::get) {
            @Override
            protected ManagedChannel createChannel(String target) {
                ManagedChannel channel = mock(ManagedChannel.class);
                created.add(channel);
                return channel;
            }
        };

        Object activeFirst = factory.getChannel("10.0.0.1:18084");
        Object idleChannel = factory.getChannel("10.0.0.2:18084");
        assertThat(activeFirst).isNotNull();
        assertThat(idleChannel).isNotNull();

        // 8 分钟后访问 active 刷新其最近使用时间，再过 5 分钟时仅 idle 超过 10 分钟
        now.addAndGet(Duration.ofMinutes(8).toMillis());
        assertThat(factory.getChannel("10.0.0.1:18084")).isSameAs(activeFirst);
        now.addAndGet(Duration.ofMinutes(5).toMillis());
        assertThat(factory.getChannel("10.0.0.1:18084")).isSameAs(activeFirst);
        verify(created.get(1), times(1)).shutdown();
        verify(created.get(0), never()).shutdown();
        assertThat(created).hasSize(2);
        assertThat(factory.getChannel("10.0.0.2:18084")).isNotSameAs(idleChannel);
        assertThat(created).hasSize(3);
        factory.close();
    }

    @Test
    void closeHandlesTimeoutAndInterruptedAndCreateChannelParsesTargets() throws Exception {
        List<ManagedChannel> channels = new ArrayList<>();
        GrpcChannelFactory factory = new GrpcChannelFactory(new GrpcOtelClientInterceptor(), 4096,
            Duration.ofMinutes(10), System::currentTimeMillis) {
            @Override
            protected ManagedChannel createChannel(String target) {
                ManagedChannel channel = mock(ManagedChannel.class);
                try {
                    when(channel.awaitTermination(anyLong(), any(TimeUnit.class))).thenReturn(false);
                } catch (InterruptedException error) {
                    throw new IllegalStateException(error);
                }
                channels.add(channel);
                return channel;
            }
        };
        factory.getChannel("127.0.0.1:1");
        factory.close();
        verify(channels.get(0)).shutdownNow();

        ManagedChannel interruptedChannel = mock(ManagedChannel.class);
        when(interruptedChannel.awaitTermination(anyLong(), any(TimeUnit.class)))
            .thenThrow(new InterruptedException("interrupt-test"));
        GrpcChannelFactory interruptedFactory = new GrpcChannelFactory(new GrpcOtelClientInterceptor()) {
            @Override
            protected ManagedChannel createChannel(String target) {
                return interruptedChannel;
            }
        };
        interruptedFactory.getChannel("127.0.0.1:18081");
        try {
            interruptedFactory.close();
            verify(interruptedChannel).shutdownNow();
        } finally {
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
            Thread.interrupted();
        }

        GrpcChannelFactory realBuilder = new GrpcChannelFactory(new GrpcOtelClientInterceptor());
        assertThatThrownBy(() -> realBuilder.createChannel("bad-target"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> realBuilder.createChannel(":18080"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> realBuilder.createChannel("host:"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> realBuilder.createChannel("host:abc"))
            .isInstanceOf(NumberFormatException.class);

        ManagedChannel ipv4 = realBuilder.createChannel("127.0.0.1:18081");
        ManagedChannel ipv6 = realBuilder.createChannel("[::1]:18081");
        try {
            assertThat(ipv4).isNotNull();
            assertThat(ipv6).isNotNull();
        } finally {
            ipv4.shutdownNow();
            ipv6.shutdownNow();
        }
        realBuilder.close();
    }
}
