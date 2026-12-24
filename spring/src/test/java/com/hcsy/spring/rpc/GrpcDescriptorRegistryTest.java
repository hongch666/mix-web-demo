package com.hcsy.spring.rpc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.HashSet;
import java.util.Set;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;

class GrpcDescriptorRegistryTest {

    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();

    @Test
    void loadsElevenSpringServicesAndSeventyTwoMethods() {
        assertThat(registry.springServiceNames()).hasSize(11);
        int total = registry.springServiceNames().stream()
            .mapToInt(service -> registry.serviceMethods(service).size())
            .sum();
        assertThat(total).isEqualTo(72);
    }

    @Test
    void topologicalBuildLoadsAllDescriptorsIncludingStructValueAndListValue() {
        Set<String> methodNames = new HashSet<>();
        for (String rpcPath : registry.allRpcPaths()) {
            Descriptors.MethodDescriptor method = registry.methodDescriptor(rpcPath);
            assertThat(method.getInputType()).isNotNull();
            assertThat(method.getOutputType()).isNotNull();
            methodNames.add(method.getFullName());
        }
        assertThat(methodNames).isNotEmpty();

        Descriptors.Descriptor articleVo = registry.methodDescriptor(
            "/spring.article.ArticleInternalService/GetCategoryArticleCount").getOutputType();
        assertThat(articleVo.getFields()).isNotEmpty();

        Descriptors.Descriptor statsRequest = registry.methodDescriptor(
            "/spring.sqltools.SqlToolsInternalService/ExecuteQuery").getInputType();
        Descriptors.Descriptor sqlDto = statsRequest.findFieldByName("body").getMessageType();
        Descriptors.FieldDescriptor paramsField = sqlDto.findFieldByName("params");
        assertThat(paramsField.isMapField()).isTrue();
        assertThat(paramsField.getMessageType().getFullName())
            .isEqualTo("spring.sqltools.SqlQueryDTO.ParamsEntry");

        Descriptors.Descriptor sqlResult = registry.methodDescriptor(
            "/spring.sqltools.SqlToolsInternalService/ExecuteQuery").getOutputType()
            .findFieldByName("data").getMessageType();
        Descriptors.FieldDescriptor rowsField = sqlResult.findFieldByName("rows");
        assertThat(rowsField.getMessageType().getFullName()).isEqualTo("google.protobuf.ListValue");
        Descriptors.FieldDescriptor valuesField = rowsField.getMessageType().findFieldByName("values");
        Descriptors.Descriptor valueDesc = valuesField.getMessageType();
        assertThat(valueDesc.getFullName()).isEqualTo("google.protobuf.Value");

        DynamicMessage valueMsg = DynamicMessage.newBuilder(valueDesc)
            .setField(valueDesc.findFieldByName("string_value"), "v1")
            .build();
        Descriptors.FieldDescriptor nullField = valueDesc.findFieldByName("null_value");
        DynamicMessage nullValue = DynamicMessage.newBuilder(valueDesc)
            .setField(nullField, nullField.getEnumType().findValueByNumber(0))
            .build();
        assertThat(valueMsg.hasField(valueDesc.findFieldByName("string_value"))).isTrue();
        assertThat(nullValue.hasField(nullField)).isTrue();
    }

    @Test
    void computesCanonicalFullMethodsIncludingDownstreamServices() {
        assertThat(registry.fullMethod("spring.user.UserInternalService", "GetUserById"))
            .isEqualTo("/spring.user.UserInternalService/GetUserById");
        assertThat(registry.fullMethod("fastapi.ai.AiInternalService", "GetConfiguredUserIds"))
            .isEqualTo("/fastapi.ai.AiInternalService/GetConfiguredUserIds");
        assertThat(registry.fullMethod("nestjs.message.MessageInternalService", "SendSmsCode"))
            .isEqualTo("/nestjs.message.MessageInternalService/SendSmsCode");
    }

    @Test
    void buildsTypedDynamicMessagesAndWireMethodNameWithoutLeadingSlash() {
        String rpcPath = registry.fullMethod("spring.user.UserInternalService", "GetUserById");
        Descriptors.Descriptor inputType = registry.methodDescriptor(rpcPath).getInputType();
        DynamicMessage request = GrpcMessageConverter.toDynamicMessage(inputType,
            new ObjectMapper().createObjectNode().put("id", 9));

        assertThat(request.getField(inputType.findFieldByName("id"))).isEqualTo(9L);
        assertThat(registry.grpcMethod(rpcPath).getFullMethodName())
            .isEqualTo("spring.user.UserInternalService/GetUserById");
        assertThat(registry.grpcMethod(rpcPath).getType().name()).isEqualTo("UNARY");
    }

    @Test
    void rejectsUnknownRpcPath() {
        assertThatThrownBy(() -> registry.methodDescriptor("/spring.user.UserInternalService/Missing"))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> registry.fullMethod("spring.user.UserInternalService", "Missing"))
            .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void grpcPathsHelperConvertsBetweenPathAndWireFormats() {
        assertThat(GrpcPaths.path("spring.task.TaskInternalService", "TriggerTokenCleanup"))
            .isEqualTo("/spring.task.TaskInternalService/TriggerTokenCleanup");
        assertThat(GrpcPaths.normalize("spring.task.TaskInternalService/TriggerTokenCleanup"))
            .isEqualTo("/spring.task.TaskInternalService/TriggerTokenCleanup");
        assertThat(GrpcPaths.serviceFullName("/spring.task.TaskInternalService/TriggerTokenCleanup"))
            .isEqualTo("spring.task.TaskInternalService");
        assertThat(GrpcPaths.methodName("/spring.task.TaskInternalService/TriggerTokenCleanup"))
            .isEqualTo("TriggerTokenCleanup");
    }
}
