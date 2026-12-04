import { Module } from "@nestjs/common";
import { DownloadModule } from "src/module/business/download";
import { TableSettingsModule } from "src/module/business/tableSettings";

/**
 * 业务模块，集中注册文章导出与用户表格列配置等用户态业务模块
 */
@Module({
  imports: [DownloadModule, TableSettingsModule],
})
export class BusinessModule {}
