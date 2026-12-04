import { ApiProperty } from "@nestjs/swagger";
import {
  Column,
  CreateDateColumn,
  Entity,
  PrimaryGeneratedColumn,
  Unique,
  UpdateDateColumn,
} from "typeorm";

/**
 * 用户表格列设置实体，按用户ID与页面标识唯一存储列配置 JSON
 */
@Entity("user_table_settings", { comment: "用户列设置表" })
@Unique("uk_user_table", ["user_id", "table_key"])
export class TableSettings {
  @ApiProperty({ description: "设置ID", example: "1" })
  @PrimaryGeneratedColumn({ type: "bigint", comment: "设置ID" })
  id!: string;

  @ApiProperty({ description: "用户ID", example: "1" })
  @Column({ name: "user_id", type: "bigint", comment: "用户ID" })
  user_id!: string;

  @ApiProperty({ description: "页面标识", example: "articles" })
  @Column({
    name: "table_key",
    type: "varchar",
    length: 64,
    comment: "页面标识",
  })
  table_key!: string;

  @ApiProperty({ description: "列配置JSON" })
  @Column({ type: "json", comment: "列配置JSON" })
  columns!: object;

  @ApiProperty({ description: "创建时间" })
  @CreateDateColumn({
    name: "create_at",
    type: "datetime",
    comment: "创建时间",
  })
  create_at!: Date;

  @ApiProperty({ description: "更新时间" })
  @UpdateDateColumn({
    name: "update_at",
    type: "datetime",
    comment: "更新时间",
  })
  update_at!: Date;
}
