import { ApiProperty } from "@nestjs/swagger";
import {
  Column,
  CreateDateColumn,
  Entity,
  Index,
  PrimaryGeneratedColumn,
} from "typeorm";

/**
 * 文章下载记录实体，只记录下载元数据与结果，不保存任何文件链接
 */
@Entity("download", { comment: "文章下载记录表" })
@Index("idx_download_user_created", ["user_id", "create_at"])
@Index("idx_download_article_created", ["article_id", "create_at"])
@Index("idx_download_created_at", ["create_at"])
export class Download {
  @ApiProperty({ description: "记录ID", example: "1" })
  @PrimaryGeneratedColumn({ type: "bigint", comment: "记录ID" })
  id!: string;

  @ApiProperty({ description: "文章ID", example: "1" })
  @Column({
    name: "article_id",
    type: "bigint",
    comment: "文章ID",
  })
  article_id!: string;

  @ApiProperty({
    description: "下载用户ID，未登录可下载公开文章时为空",
    required: false,
    example: "7",
  })
  @Column({
    name: "user_id",
    type: "bigint",
    nullable: true,
    comment: "下载用户ID，未登录可下载公开文章时为空",
  })
  user_id!: string | null;

  @ApiProperty({ description: "导出格式", example: "word" })
  @Column({
    name: "format",
    type: "varchar",
    length: 16,
    comment: "导出格式：word/markdown/pdf",
  })
  format!: string;

  @ApiProperty({ description: "导出结果", example: "success" })
  @Column({
    name: "status",
    type: "varchar",
    length: 16,
    comment: "导出结果：success/failed",
  })
  status!: string;

  @ApiProperty({ description: "失败原因摘要", required: false })
  @Column({
    name: "error_message",
    type: "varchar",
    length: 255,
    nullable: true,
    comment: "失败原因摘要，成功时为空",
  })
  error_message!: string | null;

  @ApiProperty({ description: "下载时间" })
  @CreateDateColumn({
    name: "create_at",
    type: "datetime",
    precision: 6,
    comment: "下载时间",
  })
  create_at!: Date;
}
