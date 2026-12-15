import { ApiProperty } from "@nestjs/swagger";
import {
  Column,
  CreateDateColumn,
  Entity,
  Index,
  PrimaryGeneratedColumn,
} from "typeorm";

/**
 * 验证码发送记录实体，只保存目标摘要与脱敏结果，不保存验证码明文
 */
@Entity("verification_code", { comment: "验证码发送记录表" })
@Index("idx_verification_target_created", ["target_hash", "create_at"])
@Index("idx_verification_channel_created", ["channel", "create_at"])
@Index("idx_verification_created_at", ["create_at"])
export class VerificationCode {
  @ApiProperty({ description: "记录ID", example: "1" })
  @PrimaryGeneratedColumn({ type: "bigint", comment: "记录ID" })
  id!: string;

  @ApiProperty({ description: "发送渠道", example: "email" })
  @Column({
    name: "channel",
    type: "varchar",
    length: 16,
    comment: "发送渠道：email/sms",
  })
  channel!: string;

  @ApiProperty({ description: "收件目标的 SHA-256 值" })
  @Column({
    name: "target_hash",
    type: "varchar",
    length: 64,
    comment: "收件目标的 SHA-256 值，邮箱小写归一化后计算",
  })
  target_hash!: string;

  @ApiProperty({
    description: "脱敏后的收件目标",
    example: "use***@example.com",
  })
  @Column({
    name: "target_masked",
    type: "varchar",
    length: 64,
    comment: "脱敏后的收件目标，用于展示",
  })
  target_masked!: string;

  @ApiProperty({ description: "验证码用途", example: "login" })
  @Column({
    name: "type",
    type: "varchar",
    length: 32,
    comment: "验证码用途：register/login/reset/bind",
  })
  type!: string;

  @ApiProperty({ description: "发送结果", example: "success" })
  @Column({
    name: "status",
    type: "varchar",
    length: 16,
    comment: "发送结果：success/failed",
  })
  status!: string;

  @ApiProperty({ description: "失败原因摘要", required: false })
  @Column({
    name: "fail_reason",
    type: "varchar",
    length: 255,
    nullable: true,
    comment: "失败原因摘要，成功时为空",
  })
  fail_reason!: string | null;

  @ApiProperty({ description: "发送时间" })
  @CreateDateColumn({
    name: "create_at",
    type: "datetime",
    precision: 6,
    comment: "发送时间",
  })
  create_at!: Date;
}
