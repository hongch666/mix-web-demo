// module/common/grpc 目录的公开出口，跨目录引用统一从此处导入
export { GrpcModule } from "./grpc.module";
export { GrpcHandlerRegistry } from "./grpc.registry";
export { GrpcServerService } from "./grpc.server.service";
export { GrpcClientService } from "./grpc.client.service";
export { GrpcNoAvailableTargetError } from "./grpc.errors";
export { createGrpcValidationPipe } from "./grpc.validation";
export { toBooleanFlag, toQueryString } from "./grpc.util";
export {
  fromProtoMessage,
  getGrpcPackageDefinition,
  normalizeBsonValue,
  resolveGrpcMessageNames,
  toProtoMessage,
  unwrapGrpcListValue,
  unwrapGrpcValue,
  wrapGrpcListValue,
  wrapGrpcValue,
} from "./grpcCodec";
export type {
  GrpcBusinessHandler,
  GrpcClientRequestOptions,
  GrpcHandlerRegistration,
  GrpcWireMessage,
  ResolvedTarget,
} from "./grpc.interface";
