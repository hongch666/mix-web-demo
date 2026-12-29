import type { OnApplicationBootstrap } from "@nestjs/common";
import { Injectable } from "@nestjs/common";
import { InjectConnection } from "@nestjs/mongoose";
import { InjectDataSource } from "@nestjs/typeorm";
import type { Connection } from "mongoose";
import { Defaults, Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import type { EntityMetadata } from "typeorm";
import { DataSource, Table } from "typeorm";

/**
 * 数据库服务，启动时只为缺失的表与集合创建结构，已存在的对象不做任何变更
 *
 * TypeORM 的全量同步会顺带修改列、索引与删除多余列，Mongoose 默认 autoIndex 每次启动都补索引；
 * 两者均已关闭，这里只复用框架由元数据生成 DDL 的能力，索引仅在对象首次创建时一并创建
 */
@Injectable()
export class DatabaseService implements OnApplicationBootstrap {
  /** 注入 TypeORM 数据源、Mongoose 连接与日志服务 */
  constructor(
    @InjectDataSource() private readonly dataSource: DataSource,
    @InjectConnection() private readonly connection: Connection,
    private readonly loggerService: LoggerService,
  ) {}

  /** 并行补齐缺失的 MySQL 表与 MongoDB 集合，各自内部仍串行建表与索引 */
  async onApplicationBootstrap(): Promise<void> {
    await Promise.all([
      this.ensureMysqlTables(),
      this.ensureMongoCollections(),
    ]);
  }

  /** 按实体元数据补建缺失的 MySQL 表，索引与外键在全部建表完成后统一创建 */
  private async ensureMysqlTables(): Promise<void> {
    const missingMetadatas: EntityMetadata[] = [];
    const queryRunner = this.dataSource.createQueryRunner();

    await queryRunner.connect();

    try {
      for (const metadata of this.dataSource.entityMetadatas) {
        // 视图与非同步实体不参与建表，避免对不存在写权限的对象生成 DDL
        if (
          metadata.tableType !== "regular" ||
          metadata.synchronize === false
        ) {
          continue;
        }
        if (await queryRunner.hasTable(metadata.tablePath)) {
          continue;
        }
        missingMetadatas.push(metadata);
      }

      if (missingMetadatas.length === 0) {
        return;
      }

      const createdTables: Table[] = [];

      for (const metadata of missingMetadatas) {
        const table: Table = Table.create(metadata, this.dataSource.driver);

        // ifNotExist 让建表语句带 IF NOT EXISTS，多实例并发启动时只有第一个真正建表
        await queryRunner.createTable(table, true, false);
        createdTables.push(table);
        this.loggerService.info(
          Messages.DATABASE_TABLE_CREATED(metadata.tablePath),
        );
      }

      // 外键依赖被引用表，索引与外键都必须等全部表建好后再补；多实例并发建同一张表时跳过重复索引/外键冲突
      for (const table of createdTables) {
        try {
          await queryRunner.createIndices(table, table.indices);
        } catch (error) {
          if (!this.isMysqlDuplicateDdlError(error)) {
            throw error;
          }
          this.loggerService.info(
            Messages.DATABASE_DUPLICATE_DDL_IGNORED(table.name),
          );
        }
        try {
          await queryRunner.createForeignKeys(table, table.foreignKeys);
        } catch (error) {
          if (!this.isMysqlDuplicateDdlError(error)) {
            throw error;
          }
          this.loggerService.info(
            Messages.DATABASE_DUPLICATE_DDL_IGNORED(table.name),
          );
        }
      }
    } catch (error) {
      this.loggerService.error(
        Messages.DATABASE_TABLE_BOOTSTRAP_FAILED(
          error instanceof Error ? error.message : String(error),
        ),
      );
      throw error;
    } finally {
      await queryRunner.release();
    }
  }

  /** 为尚不存在的 MongoDB 集合创建集合与 schema 声明的索引，已有集合的索引不做任何变更 */
  private async ensureMongoCollections(): Promise<void> {
    const db = this.connection.db;

    if (!db) {
      return;
    }

    try {
      for (const model of Object.values(this.connection.models)) {
        const collectionName: string = model.collection.collectionName;
        const exists: boolean = await db
          .listCollections({ name: collectionName }, { nameOnly: true })
          .hasNext();

        if (exists) {
          continue;
        }

        try {
          await model.createCollection();
        } catch (error) {
          if (!this.isMongoDuplicateDdlError(error)) {
            throw error;
          }
          this.loggerService.info(
            Messages.DATABASE_DUPLICATE_DDL_IGNORED(collectionName),
          );
        }
        try {
          await model.createIndexes();
        } catch (error) {
          if (!this.isMongoDuplicateDdlError(error)) {
            throw error;
          }
          this.loggerService.info(
            Messages.DATABASE_DUPLICATE_DDL_IGNORED(collectionName),
          );
        }
        this.loggerService.info(
          Messages.MONGO_COLLECTION_CREATED(collectionName),
        );
      }
    } catch (error) {
      this.loggerService.error(
        Messages.MONGO_COLLECTION_BOOTSTRAP_FAILED(
          error instanceof Error ? error.message : String(error),
        ),
      );
      throw error;
    }
  }

  /** 按驱动 errno 或 code 标识判断 MySQL 重复索引/外键错误，不按错误文案匹配 */
  private isMysqlDuplicateDdlError(error: unknown): boolean {
    if (!error || typeof error !== "object") {
      return false;
    }
    const source: Record<string, unknown> = error as Record<string, unknown>;
    const nested: unknown = source.driverError;
    const targets: Record<string, unknown>[] =
      nested && typeof nested === "object"
        ? [source, nested as Record<string, unknown>]
        : [source];
    return targets.some(
      (item): boolean =>
        (typeof item.errno === "number" &&
          Defaults.MYSQL_DUPLICATE_DDL_ERRNOS.includes(item.errno)) ||
        (typeof item.code === "string" &&
          Defaults.MYSQL_DUPLICATE_DDL_CODES.includes(item.code)),
    );
  }

  /** 按 MongoDB 数值错误码判断集合或索引已存在冲突（如 48 NamespaceExists），不按错误文案匹配 */
  private isMongoDuplicateDdlError(error: unknown): boolean {
    if (!error || typeof error !== "object") {
      return false;
    }
    const code: unknown = (error as Record<string, unknown>).code;
    return (
      typeof code === "number" &&
      Defaults.MONGO_DUPLICATE_DDL_CODES.includes(code)
    );
  }
}
