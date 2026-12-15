// module/system/verificationCode 目录的公开出口，跨目录引用统一从此处导入
export { VerificationCode } from "./entities/verificationCode.entity";
export type { VerificationCodeInput } from "./verificationCode.interface";
export { VerificationCodeModule } from "./verificationCode.module";
export { VerificationCodeService } from "./verificationCode.service";
