import {
  Body,
  Controller,
  Get,
  Header,
  HttpCode,
  Post,
  Query,
} from "@nestjs/common";
import {
  ApiOperation,
  ApiResponse as ApiErrorResponse,
  ApiTags,
} from "@nestjs/swagger";
import {
  ApiResponse,
  ApiResponseModel,
  success,
  SwaggerNullData,
  SwaggerWechatQrcodeData,
  SwaggerWechatSessionData,
  SwaggerWechatLoginData,
  SwaggerWechatStatusData,
} from "src/common/utils";
import { ApiLog } from "src/framework/decorators";
import {
  WechatMiniProgramConfirmDto,
  WechatMiniProgramDirectLoginDto,
  WechatMiniProgramLoginDto,
  WechatQrcodeQueryDto,
  WechatQrcodeStatusQueryDto,
} from "./dto";
import { WechatService } from "./wechat.service";

/** 微信小程序扫码登录控制器，提供出码、状态轮询与小程序两个回调接口 */
@Controller("wechat")
@ApiTags("微信小程序登录模块")
export class WechatController {
  /** 注入扫码登录服务 */
  constructor(private readonly wechatService: WechatService) {}

  /** 生成小程序码与扫码会话，绑定用途要求登录 */
  @Header("Cache-Control", "no-store")
  @Get("qrcode")
  @ApiOperation({
    summary: "生成微信小程序码",
    description: "登录用途可匿名访问，intent=bind 需要登录并绑定至当前账号",
  })
  @ApiErrorResponse({ status: 401, description: "绑定用途需要登录" })
  @ApiErrorResponse({ status: 503, description: "Redis 未就绪或微信配置缺失" })
  @ApiLog({
    message: "生成微信小程序码",
    skipMq: true,
    excludeFields: ["qrcode", "ticket", "scene"],
  })
  @ApiResponseModel({ data: SwaggerWechatQrcodeData })
  async createQrcode(@Query() query: WechatQrcodeQueryDto) {
    return success(
      await this.wechatService.createQrcode(query.redirect, query.intent),
    );
  }

  /** 轮询扫码状态，确认态返回一次性登录票据 */
  @Header("Cache-Control", "no-store")
  @Get("qrcode/status")
  @ApiOperation({
    summary: "查询扫码状态",
    description:
      "登录确认态携带一次性票据，绑定成功返回 bound，绑定失败返回 failed 与失败原因",
  })
  @ApiLog({
    message: "查询微信扫码状态",
    skipMq: true,
    excludeFields: ["ticket"],
  })
  @ApiResponseModel({ data: SwaggerWechatStatusData })
  async getQrcodeStatus(@Query() query: WechatQrcodeStatusQueryDto) {
    return success(await this.wechatService.getQrcodeStatus(query.ticket));
  }

  /** 小程序使用微信凭证建立本站登录会话 */
  @HttpCode(200)
  @Header("Cache-Control", "no-store")
  @Post("miniprogram/direct-login")
  @ApiOperation({
    summary: "微信小程序独立登录",
    description: "使用 wx.login 的 code 换取本站访问令牌与刷新令牌",
  })
  @ApiLog({
    message: "微信小程序独立登录",
    excludeFields: ["code", "access_token", "refresh_token"],
  })
  @ApiResponseModel({ data: SwaggerWechatLoginData })
  async directLogin(@Body() dto: WechatMiniProgramDirectLoginDto) {
    return success(await this.wechatService.directLogin(dto.code));
  }

  /** 小程序扫码后换取确认令牌 */
  @HttpCode(200)
  @Header("Cache-Control", "no-store")
  @Post("miniprogram/login")
  @ApiOperation({
    summary: "小程序扫码换取确认令牌",
    description:
      "小程序用 wx.login 的 code 与 scene 换取确认令牌，此时不创建账号",
  })
  @ApiLog({
    message: "小程序扫码换取确认令牌",
    excludeFields: ["code", "scene", "confirmToken", "confirm_token"],
  })
  @ApiResponseModel({ data: SwaggerWechatSessionData })
  async miniProgramLogin(@Body() dto: WechatMiniProgramLoginDto) {
    return success(await this.wechatService.createMiniProgramSession(dto));
  }

  /** 小程序确认或取消本次扫码 */
  @HttpCode(200)
  @Header("Cache-Control", "no-store")
  @Post("miniprogram/confirm")
  @ApiOperation({
    summary: "小程序确认扫码",
    description: "按扫码用途签发登录票据或绑定账号，取消则终止本次扫码",
  })
  @ApiErrorResponse({ status: 409, description: "该微信已绑定其他账号" })
  @ApiErrorResponse({ status: 502, description: "微信绑定或登录票据签发失败" })
  @ApiLog({
    message: "小程序确认扫码",
    excludeFields: ["confirmToken", "confirm_token", "scene"],
  })
  @ApiResponseModel({ data: SwaggerNullData })
  async miniProgramConfirm(
    @Body() dto: WechatMiniProgramConfirmDto,
  ): Promise<ApiResponse<null>> {
    await this.wechatService.confirmLogin(dto);
    return success(null);
  }
}
