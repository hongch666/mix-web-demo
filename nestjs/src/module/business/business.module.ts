import { Module } from "@nestjs/common";
import { ApiLogModule } from "src/module/business/apiLog";
import { ArticleLogModule } from "src/module/business/articleLog";
import { DownloadModule } from "src/module/business/download";
import { TableSettingsModule } from "src/module/business/tableSettings";
import { UploadModule } from "src/module/business/upload";

/**
 * 业务模块，集中注册日志查询、文件上传、文章导出与用户表格列配置等用户态业务模块
 */
@Module({
  imports: [
    ApiLogModule,
    ArticleLogModule,
    DownloadModule,
    TableSettingsModule,
    UploadModule,
  ],
})
export class BusinessModule {}
