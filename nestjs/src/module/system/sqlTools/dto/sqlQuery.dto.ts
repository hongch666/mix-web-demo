import { ApiProperty, ApiPropertyOptional } from "@nestjs/swagger";
import { IsNotEmpty, IsObject, IsOptional, IsString } from "class-validator";
import { Messages } from "src/common/constants";

/**
 * 参数化只读 SQL 查询请求DTO，包含 SQL 语句与命名参数键值对
 */
export class SqlQueryDto {
  @ApiProperty({
    description:
      "参数化SQL（使用 :paramName 占位符），只读 SELECT 语句且必须包含 LIMIT（上限 100）",
    example:
      "SELECT * FROM user_table_settings WHERE user_id = :userId LIMIT :limit",
  })
  @IsString({ message: Messages.SQL_PROXY_QUERY_MUST_BE_STRING })
  @IsNotEmpty({ message: Messages.SQL_PROXY_QUERY_NOT_EMPTY })
  query!: string;

  @ApiPropertyOptional({
    description: "参数键值对，值可为字符串、数字、布尔或 null",
    example: { userId: 1, limit: 10 },
  })
  @IsOptional()
  @IsObject({ message: Messages.SQL_PROXY_PARAMS_MUST_BE_OBJECT })
  params?: Record<string, unknown>;
}
