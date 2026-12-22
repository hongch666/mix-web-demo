package com.hcsy.spring.infra.repository;

import java.util.List;

import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.Authorization;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 按第三方身份或本站用户访问绑定记录 */
public interface AuthorizationRepository extends ReactiveCrudRepository<Authorization, Long> {
    /** 根据 provider 和原始身份 ID 查询归属 */
    @Query("SELECT * FROM `authorization` WHERE provider = :provider AND active_provider_user_id = :providerUserId")
    Mono<Authorization> findByProviderAndProviderUserId(String provider, String providerUserId);

    /** 查询用户的所有第三方绑定 */
    @Query("SELECT * FROM `authorization` WHERE active_user_id = :userId ORDER BY provider")
    Flux<Authorization> findByUserIdOrderByProvider(Long userId);

    /** 锁定并读取绑定的最新已提交版本 */
    @Query("SELECT * FROM `authorization` WHERE id = :id AND deleted = 0 FOR UPDATE")
    Mono<Authorization> findActiveByIdForUpdate(Long id);

    /** 将已删除账号的授权标记为解绑 */
    @Modifying
    @Query("UPDATE `authorization` SET deleted = 1, update_at = CURRENT_TIMESTAMP(6) WHERE active_user_id IN (:userIds)")
    Mono<Integer> markDeletedByUserIds(List<Long> userIds);
}
