package com.hcsy.spring.rpc;

/**
 * gRPC RPC 全路径与 io.grpc.MethodDescriptor 方法名之间的转换工具
 */
public final class GrpcPaths {

    /** 路径分隔符 */
    public static final String SEPARATOR = "/";

    /** 禁止实例化工具类 */
    private GrpcPaths() {
    }

    /**
     * 拼接带前导斜杠的 RPC 全路径
     */
    public static String path(String serviceFullName, String methodName) {
        return SEPARATOR + serviceFullName + SEPARATOR + methodName;
    }

    /**
     * 将方法描述符全名规范化为带前导斜杠的 RPC 路径
     */
    public static String normalize(String methodFullName) {
        return methodFullName.startsWith(SEPARATOR) ? methodFullName : SEPARATOR + methodFullName;
    }

    /**
     * 去掉前导斜杠，返回 gRPC 线路上 MethodDescriptor 使用的方法全名
     */
    public static String wireName(String rpcPath) {
        return rpcPath.startsWith(SEPARATOR) ? rpcPath.substring(1) : rpcPath;
    }

    /**
     * 从 RPC 全路径提取服务完整名
     */
    public static String serviceFullName(String rpcPath) {
        String normalized = wireName(rpcPath);
        int index = normalized.lastIndexOf(SEPARATOR);
        return index >= 0 ? normalized.substring(0, index) : normalized;
    }

    /**
     * 从 RPC 全路径提取 RPC 方法名
     */
    public static String methodName(String rpcPath) {
        String normalized = wireName(rpcPath);
        int index = normalized.lastIndexOf(SEPARATOR);
        return index >= 0 ? normalized.substring(index + 1) : normalized;
    }
}
