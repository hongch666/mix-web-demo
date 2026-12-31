import { Args, Context, Query, Resolver } from "@nestjs/graphql";
import { validate } from "class-validator";
import { GraphQLError } from "graphql";
import { ErrorIds, HttpCode, Messages } from "src/common/constants";
import { TableKeyParamDto } from "./dto/tableSettings.dto";
import { TableSettingsService } from "./tableSettings.service";

interface TableSettingsGraphql {
  id: string;
  userId: string;
  tableKey: string;
  columns: object;
  createAt: string;
  updateAt: string;
}

/** 读取已认证用户自己的表格列设置 */
@Resolver()
export class TableSettingsResolver {
  constructor(private readonly service: TableSettingsService) {}

  @Query("tableSettings")
  async tableSettings(
    @Args("tableKey") tableKey: string,
    @Context("userId") userId: number,
  ): Promise<TableSettingsGraphql | null> {
    const input = Object.assign(new TableKeyParamDto(), {
      table_key: tableKey,
    });
    const [failure] = await validate(input, { stopAtFirstError: true });
    if (failure?.constraints) {
      throw new GraphQLError(
        Object.values(failure.constraints)[0] ?? Messages.ERROR_DEFAULT_MSG,
        {
          extensions: {
            code: "BAD_USER_INPUT",
            errorId: ErrorIds.PARAM_PARSE_FAILED,
            httpStatus: HttpCode.BAD_REQUEST,
          },
        },
      );
    }
    const settings = await this.service.getSettings(userId, input.table_key);
    if (!settings) {
      return null;
    }
    return {
      id: settings.id,
      userId: settings.user_id,
      tableKey: settings.table_key,
      columns: settings.columns,
      createAt: new Date(settings.create_at).toISOString(),
      updateAt: new Date(settings.update_at).toISOString(),
    };
  }
}
