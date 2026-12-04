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
  SwaggerWechatStatusData,
} from "src/common/utils";
import { ApiLog } from "src/framework/decorators";
import {
  WechatMiniProgramConfirmDto,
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

  /** 生成小程序码与扫码会话，供网页展示二维码 */
  @Header("Cache-Control", "no-store")
  @Get("qrcode")
  @ApiOperation({
    summary: "生成微信小程序码",
    description: "返回扫码会话标识与 base64 小程序码，网页展示后轮询状态接口",
  })
  @ApiErrorResponse({ status: 503, description: "Redis 未就绪或微信配置缺失" })
  @ApiLog({
    message: "生成微信小程序码",
    skipMq: true,
    excludeFields: ["qrcode", "ticket", "scene"],
  })
  @ApiResponseModel({ data: SwaggerWechatQrcodeData })
  async createQrcode(@Query() query: WechatQrcodeQueryDto) {
    return success(await this.wechatService.createQrcode(query.redirect));
  }

  /** 轮询扫码状态，确认态返回一次性登录票据 */
  @Header("Cache-Control", "no-store")
  @Get("qrcode/status")
  @ApiOperation({
    summary: "查询扫码状态",
    description:
      "返回 pending、scanned、confirmed、consumed、cancelled 或 expired，确认态携带登录票据",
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

  /** 小程序确认或取消登录 */
  @HttpCode(200)
  @Header("Cache-Control", "no-store")
  @Post("miniprogram/confirm")
  @ApiOperation({
    summary: "小程序确认登录",
    description:
      "用户在小程序内确认后创建账号并签发登录票据，取消则终止本次扫码",
  })
  @ApiLog({
    message: "小程序确认登录",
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
