import { Injectable } from "@nestjs/common";
import { Defaults, HeaderNames } from "src/common/constants";
import { NacosService } from "src/module/common/nacos";

/**
 * Spring 服务远程调用客户端
 * 通过 Nacos 服务发现 + 内部令牌认证调用 Spring 内部接口
 */
@Injectable()
export class SpringClientService {
  constructor(private readonly nacosService: NacosService) {}

  /**
   * 从 Spring 统一响应中提取 data 字段
   */
  static extractData<T>(response: Record<string, unknown>): T {
    return response.data as T;
  }

  // ==================== 用户相关 ====================

  /**
   * 根据ID查询用户
   */
  async getUserById(id: number): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: `/users/internal/${id}`,
    });
  }

  /**
   * 批量查询用户
   */
  async getUserByIds(ids: number[]): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/batch",
      body: { ids },
    });
  }

  /**
   * 根据用户名模糊搜索用户
   */
  async getUsersByName(name: string): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: "/users/internal/by-name",
      queryParams: { name },
    });
  }

  /**
   * 创建或更新GitHub用户
   */
  async findOrCreateGithubUser(
    dto: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/github-user",
      acceptedBusinessStatuses: [409],
      body: dto,
    });
  }

  /** 创建或更新 Google 用户 */
  async findOrCreateGoogleUser(
    identity: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/google-user",
      body: identity,
      acceptedBusinessStatuses: [409],
    });
  }

  /** 将 OAuth 回调确认的第三方身份绑定到当前用户 */
  async bindOAuthAccount(
    provider: "github" | "google",
    userId: number,
    identity: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path:
        provider === "github"
          ? "/users/internal/github/bind"
          : "/users/internal/google/bind",
      body: { user_id: userId, identity },
      acceptedBusinessStatuses: [409],
    });
  }

  /** 把已确认的微信小程序身份绑定到发起扫码的账号 */
  async bindWechatAccount(
    userId: number,
    identity: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/wechat-miniprogram/bind",
      body: { user_id: userId, identity },
      acceptedBusinessStatuses: [409],
    });
  }

  /** 创建或查找微信小程序绑定用户 */
  async findOrCreateWechatUser(
    identity: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/wechat-miniprogram-user",
      body: identity,
    });
  }

  /** 申请一次性微信登录票据 */
  async createWechatTokenTicket(
    userId: number,
    username: string,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/wechat-miniprogram/token-ticket",
      body: { user_id: userId, username },
    });
  }

  /** 兑换一次性微信登录票据 */
  async exchangeWechatToken(ticket: string): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/wechat-miniprogram/token",
      body: { ticket },
    });
  }

  /** 申请 Google 登录票据 */
  async createGoogleTokenTicket(
    userId: number,
    username: string,
  ): Promise<Record<string, unknown>> {
    return this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/google/token-ticket",
      body: { user_id: userId, username },
    });
  }

  /**
   * 判断用户是否为管理员
   */
  async isAdminUser(userId: number): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: `/users/internal/is-admin/${userId}`,
    });
  }

  /**
   * 查询 Spring 库中在用的 OSS 原始链接，供 OSS 清理任务排除；key 解析由调用方完成
   */
  async listOssReferenceUrls(): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: "/oss/internal/references",
    });
  }

  /**
   * 生成GitHub登录票据（已有接口）
   */
  async createTokenTicket(
    userId: number,
    username: string,
  ): Promise<Record<string, unknown>> {
    const safeUsername: string = username.replace(/[^\x20-\x7E]/g, "").trim();
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/users/internal/github/token-ticket",
      body: {
        user_id: userId,
        username,
      },
      headers: {
        [HeaderNames.USERNAME]: safeUsername,
      },
    });
  }

  // ==================== 文章相关 ====================

  /**
   * 根据ID查询文章
   */
  async getArticleById(id: number): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: `/articles/internal/${id}`,
    });
  }

  /**
   * 批量查询文章
   */
  async getArticleByIds(ids: number[]): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "POST",
      path: "/articles/internal/batch",
      body: { ids },
    });
  }

  /**
   * 根据标题模糊搜索文章
   */
  async getArticlesByTitle(title: string): Promise<Record<string, unknown>> {
    return await this.nacosService.call({
      serviceName: Defaults.SPRING_SERVICE_NAME,
      method: "GET",
      path: "/articles/internal/by-title",
      queryParams: { title },
    });
  }
}
