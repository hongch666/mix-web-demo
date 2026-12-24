package com.hcsy.spring.rpc.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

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
}
