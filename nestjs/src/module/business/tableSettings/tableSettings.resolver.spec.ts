import { GraphQLError } from "graphql";
import { ErrorIds, HttpCode } from "src/common/constants";
import { TableSettingsResolver } from "./tableSettings.resolver";
import type { TableSettingsService } from "./tableSettings.service";

describe("TableSettingsResolver", () => {
  let service: { getSettings: jest.Mock };
  let resolver: TableSettingsResolver;

  beforeEach(() => {
    service = { getSettings: jest.fn() };
    resolver = new TableSettingsResolver(
      service as unknown as TableSettingsService,
    );
  });

  it("returns mapped table settings for the authenticated viewer", async () => {
    service.getSettings.mockResolvedValue({
      id: "settings-1",
      user_id: "42",
      table_key: "articles",
      columns: [{ key: "title", visible: true, order: 0 }],
      create_at: "2026-01-01T00:00:00.000Z",
      update_at: "2026-01-02T08:30:00.000Z",
    });

    await expect(resolver.tableSettings("articles", 42)).resolves.toEqual({
      id: "settings-1",
      userId: "42",
      tableKey: "articles",
      columns: [{ key: "title", visible: true, order: 0 }],
      createAt: "2026-01-01T00:00:00.000Z",
      updateAt: "2026-01-02T08:30:00.000Z",
    });
    expect(service.getSettings).toHaveBeenCalledWith(42, "articles");
  });

  it("returns null when viewer has no saved settings", async () => {
    service.getSettings.mockResolvedValue(null);
    await expect(resolver.tableSettings("apiLogs", 42)).resolves.toBeNull();
    expect(service.getSettings).toHaveBeenCalledWith(42, "apiLogs");
  });

  it("rejects invalid table key before calling the service", async () => {
    await expect(resolver.tableSettings("bad key!", 42)).rejects.toMatchObject({
      extensions: {
        code: "BAD_USER_INPUT",
        errorId: ErrorIds.PARAM_PARSE_FAILED,
        httpStatus: HttpCode.BAD_REQUEST,
      },
    });
    expect(service.getSettings).not.toHaveBeenCalled();
  });

  it("rejects empty table key with GraphQLError", async () => {
    await expect(resolver.tableSettings("", 42)).rejects.toBeInstanceOf(
      GraphQLError,
    );
    expect(service.getSettings).not.toHaveBeenCalled();
  });
});
