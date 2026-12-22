package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;

import org.springframework.data.domain.Pageable;
import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.User;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 负责用户实体（User）的响应式数据访问，含多种登录方式查找、角色筛选与密码重置
 */
public interface UserRepository extends ReactiveCrudRepository<User, Long> {
    /**
     * 按用户名精确查找用户，用于登录与用户名唯一性校验
     */
    Mono<User> findByName(String name);

    /**
     * 按邮箱查找用户，用于邮箱登录与注册校验
     */
    Mono<User> findByEmail(String email);

    /**
     * 按手机号查找用户，用于手机号登录与自动注册
     */
    Mono<User> findByPhone(String phone);

    /** 只更新邮箱，避免覆盖用户的其他资料 */
    @Modifying
    @Query("UPDATE user SET email = :email WHERE id = :id")
    Mono<Integer> updateEmail(@Param("id") Long id, @Param("email") String email);

    /** 只更新手机号，避免覆盖用户的其他资料 */
    @Modifying
    @Query("UPDATE user SET phone = :phone WHERE id = :id")
    Mono<Integer> updatePhone(@Param("id") Long id, @Param("phone") String phone);

    /** 更新资料，未传入的联系方式、角色与密码保留原值，显式传入 null 时置空联系方式 */
    @Modifying
    @Query("""
        UPDATE user SET name = :name, age = :age, role = COALESCE(:role, role), img = :img,
            email = CASE WHEN :emailProvided THEN :email ELSE email END,
            phone = CASE WHEN :phoneProvided THEN :phone ELSE phone END,
            signature = :signature, password = COALESCE(NULLIF(:password, ''), password),
            update_at = CURRENT_TIMESTAMP WHERE id = :id
        """)
    Mono<Integer> updateProfile(@Param("id") Long id, @Param("name") String name, @Param("age") Integer age,
        @Param("role") String role, @Param("img") String img, @Param("signature") String signature,
        @Param("password") String password, @Param("email") String email, @Param("phone") String phone,
        @Param("emailProvided") boolean emailProvided, @Param("phoneProvided") boolean phoneProvided);

    /** 锁定用户记录，串行处理第三方绑定变更 */
    @Query("SELECT * FROM user WHERE id = :id FOR UPDATE")
    Mono<User> findByIdForUpdate(Long id);

    /**
     * 按用户名模糊查询用户列表
     */
    Flux<User> findByNameContaining(String name);

    /**
     * 按 ID 升序查询指定角色之外的全部用户列表
     */
    Flux<User> findByRoleNotOrderByIdAsc(String role);

    /**
     * 按 ID 升序查询指定角色之外且用户名模糊匹配的全部用户列表
     */
    Flux<User> findByRoleNotAndNameContainingOrderByIdAsc(String role, String name);

    /**
     * 按 ID 升序分页查询指定角色之外的用户列表，用于普通用户分页
     */
    Flux<User> findByRoleNotOrderByIdAsc(String role, Pageable pageable);

    /**
     * 按 ID 升序分页查询指定角色之外且用户名模糊匹配的用户列表
     */
    Flux<User> findByRoleNotAndNameContainingOrderByIdAsc(String role, String name, Pageable pageable);

    /**
     * 按 ID 升序查询指定角色的全部用户列表，如 AI 用户
     */
    Flux<User> findByRoleOrderByIdAsc(String role);

    /**
     * 查询指定角色之外的用户 ID 列表，用于批量同步普通用户
     */
    @Query("SELECT id FROM user WHERE role <> :role ORDER BY id")
    Flux<Long> findIdsByRoleNot(@Param("role") String role);

    /**
     * 查询指定角色的用户 ID 列表，用于批量同步 AI 用户
     */
    @Query("SELECT id FROM user WHERE role = :role ORDER BY id")
    Flux<Long> findIdsByRole(@Param("role") String role);

    /**
     * 将全部用户的密码重置为指定值，用于一键重置密码
     */
    @Modifying
    @Query("UPDATE user SET password = :password")
    Mono<Integer> updateAllPasswords(@Param("password") String password);

    /**
     * 查询 update_at > :after 的用户，用于Neo4j增量同步（user表列名为update_at）
     */
    @Query("SELECT * FROM user WHERE update_at > :after")
    Flux<User> findByUpdateAtAfter(@Param("after") LocalDateTime after);

    /**
     * 只查询全部用户的ID与名称，供名称快照缓存装载
     */
    @Query("SELECT id, name FROM user ORDER BY id")
    Flux<User> findAllIdAndName();

    /**
     * 查询全部非空用户头像链接，供 OSS 清理任务判断在用引用
     */
    @Query("SELECT img FROM user WHERE img IS NOT NULL")
    Flux<String> findAllImgs();

    /** 获取数仓同步的最新水位线记录 */
    Mono<User> findFirstByOrderByUpdateAtDescIdDesc();

    /** 查询数仓水位线范围内的记录，包含空水位线 */
    @Query("""
        SELECT * FROM `user`
        WHERE update_at IS NULL OR (update_at <= :upperBound AND (:updatedAfter IS NULL OR update_at > :updatedAfter))
        ORDER BY update_at, id
        LIMIT :limit OFFSET :offset
        """)
    Flux<User> findWarehousePage(LocalDateTime updatedAfter, LocalDateTime upperBound, int offset, int limit);
}
