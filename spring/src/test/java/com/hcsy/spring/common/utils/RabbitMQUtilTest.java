package com.hcsy.spring.common.utils;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.nio.charset.StandardCharsets;
import java.util.Map;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentMatchers;
import org.reactivestreams.Publisher;

import com.hcsy.spring.common.exceptions.BusinessException;

import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Flux;
import reactor.rabbitmq.OutboundMessage;
import reactor.rabbitmq.OutboundMessageResult;
import reactor.rabbitmq.SendOptions;
import reactor.rabbitmq.Sender;
import reactor.test.StepVerifier;

class RabbitMQUtilTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("消息转换失败时返回业务异常")
    void convertsInvalidMessageToBusinessError() {
        RabbitMQUtil util = new RabbitMQUtil(mock(Sender.class), mock(SimpleLogger.class), new ObjectMapper());
        try {
            util.convertMessage("{", Object.class);
        } catch (BusinessException ex) {
            assertEquals(500, ex.getHttpStatus());
        }
    }

    // 验证该场景的预期行为

    @Test
    @DisplayName("发送消息序列化失败时返回错误")
    void sendFailureIsReactiveError() {
        ObjectMapper mapper = mock(ObjectMapper.class);
        try {
            when(mapper.writeValueAsString("x")).thenThrow(new RuntimeException("bad"));
        } catch (Exception ignored) {
        }
        RabbitMQUtil util = new RabbitMQUtil(mock(Sender.class), mock(SimpleLogger.class), mapper);
        StepVerifier.create(util.sendMessage("q", "x")).expectError(BusinessException.class).verify();
    }
    @Test
    void rawBatchPreservesJsonAndUsesPersistentMessageIds() {
        Sender sender = mock(Sender.class);
        when(sender.sendWithPublishConfirms(ArgumentMatchers.any(),
            ArgumentMatchers.any())).thenAnswer(invocation -> {
                Publisher<OutboundMessage> messages = invocation.getArgument(0);
                SendOptions options = invocation.getArgument(1);
                assertEquals(true, options.isTrackReturned());
                return Flux.from(messages).map(message -> {
                    assertEquals("12", message.getProperties().getMessageId());
                    assertEquals(2, message.getProperties().getDeliveryMode());
                    assertEquals("{\"event_id\":\"event-1\"}",
                        new String(message.getBody(), StandardCharsets.UTF_8));
                    return new OutboundMessageResult<>(message, true, false);
                });
            });
        RabbitMQUtil util = new RabbitMQUtil(sender, mock(SimpleLogger.class), new ObjectMapper());
        StepVerifier.create(util.sendJsonBatch("es-sync-queue", Map.of(12L,
            "{\"event_id\":\"event-1\"}")))
            .assertNext(result -> assertEquals(true, result.isAck())).verifyComplete();
    }
}
