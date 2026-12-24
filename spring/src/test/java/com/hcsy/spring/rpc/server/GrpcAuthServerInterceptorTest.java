package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;

import com.google.protobuf.DynamicMessage;
import io.grpc.Attributes;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.Status;
import io.opentelemetry.api.GlobalOpenTelemetry;

class GrpcAuthServerInterceptorTest {

    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
    private final InternalTokenUtil tokenUtil = mock(InternalTokenUtil.class);
    private final SimpleLogger logger = mock(SimpleLogger.class);
    private final GrpcAuthServerInterceptor interceptor = new GrpcAuthServerInterceptor(tokenUtil, logger);

    @Test
    void missingTokenClosesUnauthenticatedAndLogsL12WithoutTokenValue() {
        ServerCall<DynamicMessage, DynamicMessage> call = mockCall();
        Metadata headers = new Metadata();

        ServerCall.Listener<DynamicMessage> listener = interceptor.interceptCall(call, headers,
            downstreamHandler(identity -> {
            }));

        assertThat(listener).isNotNull();
        ArgumentCaptor<Status> statusCaptor = ArgumentCaptor.forClass(Status.class);
        verify(call).close(statusCaptor.capture(), any(Metadata.class));
        assertThat(statusCaptor.getValue().getCode()).isEqualTo(Status.Code.UNAUTHENTICATED);
        assertThat(statusCaptor.getValue().getDescription()).isEqualTo("内部令牌缺失或无效");
        verify(logger)
            .warning(argThat((String message) -> message.contains("/spring.user.UserInternalService/GetUserById")
                && message.contains("missing")));
    }

    @Test
    @SuppressWarnings("unchecked")
    void invalidAndExpiredTokensLogCategoryWithoutPlaintextToken() {
        String fakeInvalidToken = "fake-invalid-secret-token";
        when(tokenUtil.validateInternalToken(fakeInvalidToken))
            .thenThrow(new BusinessException(401, Messages.INTERNAL_TOKEN_INVALID));
        ServerCall<DynamicMessage, DynamicMessage> invalidCall = mockCall();
        Metadata invalidHeaders = bearerHeaders("internal-token", fakeInvalidToken);
        interceptor.interceptCall(invalidCall, invalidHeaders, downstreamHandler(identity -> {
        }));

        verify(invalidCall).close(any(Status.class), any(Metadata.class));
        ArgumentCaptor<String> warningCaptor = ArgumentCaptor.forClass(String.class);
        verify(logger).warning(warningCaptor.capture());
        assertThat(warningCaptor.getValue()).contains("category=invalid", "rpcPath=/spring.user");
        assertThat(warningCaptor.getValue()).doesNotContain(fakeInvalidToken);

        Mockito.reset(logger);
        String fakeExpiredToken = "fake-expired-secret-token";
        when(tokenUtil.validateInternalToken(fakeExpiredToken))
            .thenThrow(new BusinessException(401, Messages.INTERNAL_TOKEN_EXPIRED));
        ServerCall<DynamicMessage, DynamicMessage> expiredCall = mockCall();
        interceptor.interceptCall(expiredCall, bearerHeaders("x-internal-token", fakeExpiredToken),
            downstreamHandler(identity -> {
            }));
        verify(expiredCall).close(any(Status.class), any(Metadata.class));
        verify(logger).warning(
            argThat((String message) -> message.contains("category=expired") && !message.contains(fakeExpiredToken)));
    }

    @Test
    void validTokenPropagatesIdentityOnListenerCallbacksAndNormalizesNonPositiveUser() {
        String jwt = "valid-jwt-token";
        when(tokenUtil.validateInternalToken(jwt)).thenReturn(true);
        when(tokenUtil.extractUserId(jwt)).thenReturn(-1L);

        AtomicReference<GrpcIdentity> captured = new AtomicReference<>();
        ServerCall<DynamicMessage, DynamicMessage> call = mockCall();
        Metadata headers = bearerHeaders("X-Internal-Token", jwt);
        headers.put(Metadata.Key.of("x-user-id", Metadata.ASCII_STRING_MARSHALLER), "88");
        headers.put(Metadata.Key.of("x-username", Metadata.ASCII_STRING_MARSHALLER), "bob");
        headers.put(Metadata.Key.of("x-session-id", Metadata.ASCII_STRING_MARSHALLER), "sess-1");
        headers.put(Metadata.Key.of("authorization", Metadata.ASCII_STRING_MARSHALLER), "Bearer access-1");

        ServerCall.Listener<DynamicMessage> listener = interceptor.interceptCall(call, headers,
            new ServerCallHandler<>() {
                @Override
                public ServerCall.Listener<DynamicMessage> startCall(
                    ServerCall<DynamicMessage, DynamicMessage> serverCall, Metadata metadata) {
                    return new ServerCall.Listener<>() {
                        @Override
                        public void onHalfClose() {
                            captured.set(GrpcCallContexts.identity());
                        }
                    };
                }
            });

        listener.onHalfClose();
        assertThat(captured.get()).isNotNull();
        assertThat(captured.get().internalToken()).isEqualTo(jwt);
        assertThat(captured.get().userId()).isEqualTo(88L);
        assertThat(captured.get().username()).isEqualTo("bob");
        assertThat(captured.get().sessionId()).isEqualTo("sess-1");
        assertThat(captured.get().token()).isEqualTo("access-1");
        verify(call, never()).close(any(), any());

        // 系统调用 userId 为 -1 且无 x-user-id 时视为非具体用户
        when(tokenUtil.extractUserId(jwt)).thenReturn(-1L);
        AtomicReference<GrpcIdentity> systemIdentity = new AtomicReference<>();
        ServerCall<DynamicMessage, DynamicMessage> systemCall = mockCall();
        ServerCall.Listener<DynamicMessage> systemListener = interceptor.interceptCall(systemCall,
            bearerHeaders("internal-token", jwt), downstreamHandler(systemIdentity::set));
        systemListener.onHalfClose();
        assertThat(systemIdentity.get().userId()).isNull();
        assertThat(GlobalOpenTelemetry.get()).isNotNull();
    }

    private Metadata bearerHeaders(String headerName, String token) {
        Metadata headers = new Metadata();
        headers.put(Metadata.Key.of(headerName.toLowerCase(Locale.ROOT),
            Metadata.ASCII_STRING_MARSHALLER), "Bearer " + token);
        return headers;
    }

    @SuppressWarnings("unchecked")
    private ServerCall<DynamicMessage, DynamicMessage> mockCall() {
        ServerCall<DynamicMessage, DynamicMessage> call = mock(ServerCall.class);
        MethodDescriptor<DynamicMessage, DynamicMessage> method = registry
            .grpcMethod("/spring.user.UserInternalService/GetUserById");
        when(call.getMethodDescriptor()).thenReturn(method);
        when(call.getAttributes()).thenReturn(Attributes.EMPTY);
        when(call.getAuthority()).thenReturn("127.0.0.1:50001");
        return call;
    }

    private ServerCallHandler<DynamicMessage, DynamicMessage> downstreamHandler(
        Consumer<GrpcIdentity> onHalfClose) {
        return new ServerCallHandler<>() {
            @Override
            public ServerCall.Listener<DynamicMessage> startCall(
                ServerCall<DynamicMessage, DynamicMessage> serverCall, Metadata metadata) {
                return new ServerCall.Listener<>() {
                    @Override
                    public void onHalfClose() {
                        onHalfClose.accept(GrpcCallContexts.identity());
                    }
                };
            }
        };
    }
}
