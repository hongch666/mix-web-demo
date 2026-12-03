package com.hcsy.spring.bootstrap;

import java.time.Duration;

import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.SimpleLogger;

import io.r2dbc.spi.Connection;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 在应用就绪前迁移仍含 GitHub 旧列的用户表 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
@RequiredArgsConstructor
public class LegacyOAuthMigration implements ApplicationRunner {
    private final DatabaseClient databaseClient;
    private final SimpleLogger logger;

    /** 等待迁移结果，避免失败时把当前实例标为就绪 */
    @Override
    public void run(ApplicationArguments args) throws Exception {
        migrate().timeout(Duration.ofMinutes(5)).toFuture().get();
    }

    /** 在同一个数据库连接中获取和释放 MySQL 会话锁 */
    Mono<Void> migrate() {
        return databaseClient.inConnection(connection -> Mono.usingWhen(
            scalar(connection, Scripts.LOCK_LEGACY_OAUTH_MIGRATION)
                .filter(acquired -> acquired == 1)
                .switchIfEmpty(Mono.error(new IllegalStateException(Messages.OAUTH_MIGRATION_LOCK_FAILED))),
            locked -> migrateLocked(connection),
            locked -> scalar(connection, Scripts.UNLOCK_LEGACY_OAUTH_MIGRATION).then()));
    }

    /** 先回填并核对有效绑定，再原子移除旧列 */
    private Mono<Void> migrateLocked(Connection connection) {
        return scalar(connection, Scripts.COUNT_LEGACY_GITHUB_COLUMNS).flatMap(columns -> {
            if (columns == 0) {
                return Mono.empty();
            }
            if (columns != 3) {
                return Mono.error(new IllegalStateException(Messages.OAUTH_MIGRATION_PARTIAL_SCHEMA));
            }
            return execute(connection, Scripts.CREATE_AUTHORIZATION_TABLE)
                .then(execute(connection, Scripts.BACKFILL_LEGACY_GITHUB_AUTHORIZATIONS))
                .then(scalar(connection, Scripts.COUNT_UNMAPPED_GITHUB_AUTHORIZATIONS))
                .flatMap(unmapped -> unmapped == 0
                    ? execute(connection, Scripts.DROP_LEGACY_GITHUB_COLUMNS)
                    : Mono.error(new IllegalStateException(Messages.OAUTH_MIGRATION_MAPPING_CONFLICT)))
                .doOnSuccess(ignored -> logger.info(Messages.OAUTH_MIGRATION_COMPLETE));
        });
    }

    /** 读取单行数值结果，允许数据库返回 NULL 表示锁获取失败 */
    private Mono<Long> scalar(Connection connection, String sql) {
        return Flux.from(connection.createStatement(sql).execute())
            .concatMap(result -> result.map((row, metadata) -> {
                Long value = row.get(0, Long.class);
                return value == null ? 0L : value;
            }))
            .single();
    }

    /** 执行并消费当前连接上的更新结果 */
    private Mono<Void> execute(Connection connection, String sql) {
        return Flux.defer(() -> Flux.from(connection.createStatement(sql).execute()))
            .concatMap(result -> result.getRowsUpdated())
            .then();
    }
}
