package com.hcsy.spring.entity.po;

import java.time.LocalDateTime;

import org.springframework.data.annotation.Id;
import org.springframework.data.relational.core.mapping.Table;

import lombok.Data;

/** 用户与第三方身份之间的授权记录 */
@Data
@Table("authorization")
public class Authorization {
    @Id
    private Long id;
    private Long userId;
    private String provider;
    private String providerUserId;
    private String providerLogin;
    private String providerName;
    private String providerUrl;
    private String avatarUrl;
    private String email;
    private String providerData;
    private LocalDateTime createAt;
    private LocalDateTime boundAt;
    private LocalDateTime updateAt;
    private boolean deleted;
}
