import { ApiProperty } from "@nestjs/swagger";
import {
  Column,
  CreateDateColumn,
  Entity,
  Index,
  PrimaryGeneratedColumn,
} from "typeorm";

/**
 * 定时任务与手动同步记录实体，由各服务通过 MQ 上报后由 NestJS 落库
 */
@Entity("task", { comment: "定时任务与手动同步记录表" })
@Index("idx_task_run_service_task_created", [
  "service",
  "task_name",
  "create_at",
])
@Index("idx_task_run_trigger_created", ["trigger_type", "create_at"])
@Index("idx_task_run_status_created", ["status", "create_at"])
@Index("idx_task_run_created_at", ["create_at"])
export class Task {
  @ApiProperty({ description: "记录ID", example: "1" })
  @PrimaryGeneratedColumn({ type: "bigint", comment: "记录ID" })
  id!: string;

  @ApiProperty({ description: "上报服务", example: "fastapi" })
  @Column({
    name: "service",
    type: "varchar",
    length: 32,
    comment: "上报服务：spring/gozero/nestjs/fastapi",
  })
  service!: string;

  @ApiProperty({ description: "任务名", example: "vector-sync" })
  @Column({
    name: "task_name",
    type: "varchar",
    length: 64,
    comment: "任务名",
  })
  task_name!: string;

  @ApiProperty({ description: "触发方式", example: "scheduled" })
  @Column({
    name: "trigger_type",
    type: "varchar",
    length: 16,
    comment: "触发方式：scheduled/manual",
  })
  trigger_type!: string;

  @ApiProperty({ description: "执行结果", example: "success" })
  @Column({
    name: "status",
    type: "varchar",
    length: 16,
    comment: "执行结果：success/failure",
  })
  status!: string;

  @ApiProperty({
    description: "手动触发时的操作人ID，定时任务为空",
    required: false,
    example: "7",
  })
  @Column({
    name: "operator_id",
    type: "bigint",
    nullable: true,
    comment: "手动触发时的操作人ID，定时任务为空",
  })
  operator_id!: string | null;

  @ApiProperty({ description: "任务开始时间", required: false })
  @Column({
    name: "started_at",
    type: "datetime",
    precision: 6,
    nullable: true,
    comment: "任务开始时间",
  })
  started_at!: Date | null;

  @ApiProperty({ description: "任务结束时间", required: false })
  @Column({
    name: "finished_at",
    type: "datetime",
    precision: 6,
    nullable: true,
    comment: "任务结束时间",
  })
  finished_at!: Date | null;

  @ApiProperty({ description: "执行耗时（毫秒）", required: false })
  @Column({
    name: "duration_ms",
    type: "int",
    nullable: true,
    comment: "执行耗时（毫秒）",
  })
  duration_ms!: number | null;

  @ApiProperty({ description: "失败原因摘要", required: false })
  @Column({
    name: "error_message",
    type: "varchar",
    length: 512,
    nullable: true,
    comment: "失败原因摘要，成功时为空",
  })
  error_message!: string | null;

  @ApiProperty({ description: "任务补充信息", required: false })
  @Column({
    name: "detail",
    type: "json",
    nullable: true,
    comment: "任务补充信息",
  })
  detail!: object | null;

  @ApiProperty({ description: "链路追踪 trace_id", required: false })
  @Column({
    name: "trace_id",
    type: "varchar",
    length: 64,
    nullable: true,
    comment: "链路追踪 trace_id",
  })
  trace_id!: string | null;

  @ApiProperty({ description: "记录创建时间" })
  @CreateDateColumn({
    name: "create_at",
    type: "datetime",
    precision: 6,
    comment: "记录创建时间",
  })
  create_at!: Date;
}
