package com.hcsy.spring.rpc.server;

import static com.hcsy.spring.rpc.GrpcPaths.path;

import java.util.Map;
import java.util.function.Function;

import org.springframework.stereotype.Component;

import com.hcsy.spring.entity.dto.AiUserProfileDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.GithubTokenExchangeDTO;
import com.hcsy.spring.entity.dto.GithubTokenTicketCreateDTO;
import com.hcsy.spring.entity.dto.GithubUserInternalDTO;
import com.hcsy.spring.entity.dto.OAuthBindDTO;
import com.hcsy.spring.entity.dto.OAuthIdentityDTO;
import com.hcsy.spring.web.controller.UserController;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * UserInternalService 的 18 个 gRPC 方法适配器，复用 UserController 代理保留原 AOP 与 VO 映射
 */
@Component
public class UserRpcEndpointProvider implements GrpcEndpointProvider {

    private static final String SERVICE = "spring.user.UserInternalService";

    private final UserController userController;

    /** 注入 UserController 容器代理 */
    public UserRpcEndpointProvider(UserController userController) {
        this.userController = userController;
    }

    /** 返回用户域全部 18 个内部 RPC 的适配函数 */
    @Override
    public Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints() {
        return Map.ofEntries(
            Map.entry(path(SERVICE, "GetAllAiUsers"), ctx -> ctx.data(userController.getAllAiUsersInternal())),
            Map.entry(path(SERVICE, "CreateAiUser"), ctx -> ctx.data(userController.createAiUser(
                ctx.validatedBody(AiUserProfileDTO.class)))),
            Map.entry(path(SERVICE, "UpdateAiUser"), ctx -> ctx.data(userController.updateAiUser(
                ctx.requireLong("id", "user_id"), ctx.validatedBody(AiUserProfileDTO.class)))),
            Map.entry(path(SERVICE, "GetUserById"), ctx -> ctx.data(userController.getInternalUserById(
                ctx.requireLong("id", "user_id")))),
            Map.entry(path(SERVICE, "CreateGithubTokenTicket"), ctx -> ctx.data(
                userController.createGithubTokenTicket(ctx.validatedBody(GithubTokenTicketCreateDTO.class)))),
            Map.entry(path(SERVICE, "GetUsersByIds"), ctx -> ctx.data(
                userController.getUserByIds(ctx.validatedBody(BatchIdsDTO.class)))),
            Map.entry(path(SERVICE, "GetUsersByName"), ctx -> ctx.data(
                userController.getUsersByName(ctx.requiredString("name")))),
            Map.entry(path(SERVICE, "FindOrCreateGithubUser"), ctx -> ctx.data(
                userController.findOrCreateGithubUser(ctx.validatedBody(GithubUserInternalDTO.class)))),
            Map.entry(path(SERVICE, "BindGithubAccount"), ctx -> ctx.data(
                userController.bindGithubAccount(ctx.validatedBody(OAuthBindDTO.class)))),
            Map.entry(path(SERVICE, "BindGoogleAccount"), ctx -> ctx.data(
                userController.bindGoogleAccount(ctx.validatedBody(OAuthBindDTO.class)))),
            Map.entry(path(SERVICE, "FindOrCreateGoogleUser"), ctx -> ctx.data(
                userController.findOrCreateGoogleUser(ctx.validatedBody(OAuthIdentityDTO.class)))),
            Map.entry(path(SERVICE, "CreateGoogleTokenTicket"), ctx -> ctx.data(
                userController.createGoogleTokenTicket(ctx.validatedBody(GithubTokenTicketCreateDTO.class)))),
            Map.entry(path(SERVICE, "FindOrCreateWechatUser"), ctx -> ctx.data(
                userController.findOrCreateWechatUser(ctx.validatedBody(OAuthIdentityDTO.class)))),
            Map.entry(path(SERVICE, "CreateWechatTokenTicket"), ctx -> ctx.data(
                userController.createWechatTokenTicket(ctx.validatedBody(GithubTokenTicketCreateDTO.class)))),
            Map.entry(path(SERVICE, "ExchangeWechatToken"), ctx -> ctx.data(
                userController.exchangeInternalWechatToken(ctx.validatedBody(GithubTokenExchangeDTO.class)))),
            Map.entry(path(SERVICE, "BindWechatAccount"), ctx -> ctx.data(
                userController.bindWechatAccount(ctx.validatedBody(OAuthBindDTO.class)))),
            Map.entry(path(SERVICE, "IsAdminUser"), ctx -> ctx.data(
                userController.isAdminUser(ctx.requireLong("id", "user_id")))),
            Map.entry(path(SERVICE, "GetNeo4jSyncUsers"), ctx -> ctx.data(
                userController.getNeo4jSyncUsers(ctx.paramString(null, "updated_after")))));
    }
}
