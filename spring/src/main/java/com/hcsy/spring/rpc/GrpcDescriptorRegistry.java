package com.hcsy.spring.rpc;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;

import com.google.protobuf.DescriptorProtos;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;
import io.grpc.MethodDescriptor;

/**
 * 从 classpath 多个按 provider 拆分的描述符集按依赖拓扑加载 proto 契约并提供 DynamicMessage gRPC 方法描述符
 */
@Component
public class GrpcDescriptorRegistry {

    private static final String PROTOSET_PATTERN = "classpath*:grpc/*.protoset";
    private static final String SPRING_PACKAGE_PREFIX = "spring.";

    private final Map<String, Descriptors.MethodDescriptor> methodsByPath = new LinkedHashMap<>();
    private final Map<String, List<Descriptors.MethodDescriptor>> methodsByService = new LinkedHashMap<>();
    private final Map<String, MethodDescriptor<DynamicMessage, DynamicMessage>> grpcMethods = new ConcurrentHashMap<>();

    /** 加载 classpath 下全部 grpc/*.protoset 并按依赖拓扑构建全部 FileDescriptor 后建立 RPC 路径索引 */
    public GrpcDescriptorRegistry() {
        try {
            Resource[] resources = new PathMatchingResourcePatternResolver().getResources(PROTOSET_PATTERN);
            if (resources.length == 0) {
                throw new IllegalStateException(Messages.GRPC_DESCRIPTOR_MISSING_PREFIX + PROTOSET_PATTERN);
            }
            Arrays.sort(resources, Comparator.comparing(resource -> {
                String filename = resource.getFilename();
                return filename == null ? "" : filename;
            }));
            Map<String, DescriptorProtos.FileDescriptorProto> fileProtos = new LinkedHashMap<>();
            for (Resource resource : resources) {
                try (InputStream input = resource.getInputStream()) {
                    DescriptorProtos.FileDescriptorSet set = DescriptorProtos.FileDescriptorSet.parseFrom(input);
                    for (DescriptorProtos.FileDescriptorProto fileProto : set.getFileList()) {
                        fileProtos.putIfAbsent(fileProto.getName(), fileProto);
                    }
                }
            }
            Map<String, Descriptors.FileDescriptor> builtFiles = buildAllFiles(new ArrayList<>(fileProtos.values()));
            for (DescriptorProtos.FileDescriptorProto fileProto : fileProtos.values()) {
                Descriptors.FileDescriptor file = builtFiles.get(fileProto.getName());
                for (Descriptors.ServiceDescriptor service : file.getServices()) {
                    List<Descriptors.MethodDescriptor> serviceMethods = new ArrayList<>();
                    for (Descriptors.MethodDescriptor method : service.getMethods()) {
                        methodsByPath.put(GrpcPaths.path(service.getFullName(), method.getName()), method);
                        serviceMethods.add(method);
                    }
                    methodsByService.put(service.getFullName(), List.copyOf(serviceMethods));
                }
            }
        } catch (IOException error) {
            throw new UncheckedIOException(Messages.GRPC_DESCRIPTOR_READ_FAILED, error);
        } catch (Descriptors.DescriptorValidationException error) {
            throw new IllegalStateException(Messages.GRPC_DESCRIPTOR_LOAD_FAILED_PREFIX + error.getMessage(), error);
        }
    }

    /**
     * 按服务完整名与方法名生成标准带前导斜杠的 RPC 全路径
     */
    public String fullMethod(String serviceFullName, String methodName) {
        String path = GrpcPaths.path(serviceFullName, methodName);
        if (!methodsByPath.containsKey(path)) {
            throw new IllegalArgumentException(Messages.GRPC_RPC_PATH_NOT_FOUND_PREFIX + path);
        }
        return path;
    }

    /**
     * 返回指定 RPC 的 protobuf 方法描述符
     */
    public Descriptors.MethodDescriptor methodDescriptor(String rpcPath) {
        String normalized = GrpcPaths.normalize(rpcPath);
        Descriptors.MethodDescriptor descriptor = methodsByPath.get(normalized);
        if (descriptor == null) {
            throw new IllegalArgumentException(Messages.GRPC_RPC_PATH_NOT_FOUND_PREFIX + normalized);
        }
        return descriptor;
    }

    /**
     * 返回全部 RPC 全路径（包含下游服务的 RPC）
     */
    public Collection<String> allRpcPaths() {
        return Collections.unmodifiableCollection(methodsByPath.keySet());
    }

    /**
     * 返回本服务 spring 包下全部服务完整名
     */
    public List<String> springServiceNames() {
        return methodsByService.keySet().stream()
            .filter(name -> name.startsWith(SPRING_PACKAGE_PREFIX))
            .toList();
    }

    /**
     * 返回指定服务下全部 protobuf 方法描述符
     */
    public List<Descriptors.MethodDescriptor> serviceMethods(String serviceFullName) {
        return methodsByService.getOrDefault(serviceFullName, List.of());
    }

    /**
     * 构造用于 gRPC 传输的 DynamicMessage 一元方法描述符（fullMethodName 不带前导斜杠）
     */
    public MethodDescriptor<DynamicMessage, DynamicMessage> grpcMethod(String rpcPath) {
        Descriptors.MethodDescriptor descriptor = methodDescriptor(rpcPath);
        String path = GrpcPaths.normalize(rpcPath);
        return grpcMethods.computeIfAbsent(path, key -> MethodDescriptor.<DynamicMessage, DynamicMessage>newBuilder()
            .setType(MethodDescriptor.MethodType.UNARY)
            .setFullMethodName(GrpcPaths.wireName(path))
            .setRequestMarshaller(new DynamicMarshaller(descriptor.getInputType()))
            .setResponseMarshaller(new DynamicMarshaller(descriptor.getOutputType()))
            .build());
    }

    private Map<String, Descriptors.FileDescriptor> buildAllFiles(
        List<DescriptorProtos.FileDescriptorProto> fileProtos)
        throws Descriptors.DescriptorValidationException {
        Map<String, Descriptors.FileDescriptor> builtFiles = new HashMap<>();
        List<DescriptorProtos.FileDescriptorProto> pending = new ArrayList<>(fileProtos);
        while (!pending.isEmpty()) {
            boolean progressed = false;
            List<DescriptorProtos.FileDescriptorProto> remaining = new ArrayList<>();
            for (DescriptorProtos.FileDescriptorProto proto : pending) {
                if (!builtFiles.keySet().containsAll(proto.getDependencyList())) {
                    remaining.add(proto);
                    continue;
                }
                List<Descriptors.FileDescriptor> dependencies = new ArrayList<>();
                for (String dependency : proto.getDependencyList()) {
                    dependencies.add(builtFiles.get(dependency));
                }
                Descriptors.FileDescriptor built = Descriptors.FileDescriptor.buildFrom(proto,
                    dependencies.toArray(new Descriptors.FileDescriptor[0]));
                builtFiles.put(proto.getName(), built);
                progressed = true;
            }
            if (!progressed) {
                List<String> stuck = remaining.stream().map(DescriptorProtos.FileDescriptorProto::getName).toList();
                throw new IllegalStateException(Messages.GRPC_DESCRIPTOR_DEPENDENCY_FAILED_PREFIX + stuck);
            }
            pending = remaining;
        }
        return builtFiles;
    }

    private static final class DynamicMarshaller implements MethodDescriptor.Marshaller<DynamicMessage> {
        private final Descriptors.Descriptor type;

        /** 创建指定消息类型的 DynamicMessage 编解码器 */
        private DynamicMarshaller(Descriptors.Descriptor type) {
            this.type = type;
        }

        @Override
        /** 将 DynamicMessage 序列化为字节输入流 */
        public InputStream stream(DynamicMessage value) {
            return new ByteArrayInputStream(value.toByteArray());
        }

        @Override
        /** 从输入流按目标消息类型反序列化为 DynamicMessage */
        public DynamicMessage parse(InputStream stream) {
            try {
                return DynamicMessage.parseFrom(type, stream);
            } catch (IOException error) {
                throw new UncheckedIOException(Messages.GRPC_DYNAMIC_MESSAGE_INVALID, error);
            }
        }
    }
}
