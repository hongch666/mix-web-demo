import { ApiProperty } from "@nestjs/swagger";
import {
  Column,
  CreateDateColumn,
  Entity,
  Index,
  PrimaryGeneratedColumn,
} from "typeorm";

/**
 * OAuth2 回调记录实体，记录 GitHub、Google 回调处理结果，不保存授权码与令牌
 */
@Entity("oauth2", { comment: "OAuth2回调记录表" })
@Index("idx_oauth_callback_provider_created", ["provider", "create_at"])
@Index("idx_oauth_callback_user_created", ["user_id", "create_at"])
@Index("idx_oauth_callback_created_at", ["create_at"])
export class OAuth2 {
  @ApiProperty({ description: "记录ID", example: "1" })
  @PrimaryGeneratedColumn({ type: "bigint", comment: "记录ID" })
  id!: string;

  @ApiProperty({ description: "第三方平台", example: "github" })
  @Column({
    name: "provider",
    type: "varchar",
    length: 32,
    comment: "第三方平台：github/google",
  })
  provider!: string;

  @ApiProperty({ description: "操作意图", example: "login" })
  @Column({
    name: "intent",
    type: "varchar",
    length: 16,
    comment: "操作意图：login/bind",
  })
  intent!: string;

  @ApiProperty({
    description: "关联的站内用户ID，回调完成前失败时为空",
    required: false,
    example: "7",
  })
  @Column({
    name: "user_id",
    type: "bigint",
    nullable: true,
    comment: "关联的站内用户ID，回调完成前失败时为空",
  })
  user_id!: string | null;

  @ApiProperty({ description: "是否成功：1 是，0 否", example: 1 })
  @Column({
    name: "success",
    type: "tinyint",
    comment: "是否成功：1 是，0 否",
  })
  success!: number;

  @ApiProperty({ description: "结果原因码", example: "success" })
  @Column({
    name: "reason",
    type: "varchar",
    length: 64,
    default: "success",
    comment: "结果原因码",
  })
  reason!: string;

  @ApiProperty({ description: "回调处理时间" })
  @CreateDateColumn({
    name: "create_at",
    type: "datetime",
    precision: 6,
    comment: "回调处理时间",
  })
  create_at!: Date;
}
