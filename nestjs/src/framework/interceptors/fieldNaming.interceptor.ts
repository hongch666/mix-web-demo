import {
  CallHandler,
  ExecutionContext,
  Injectable,
  NestInterceptor,
} from "@nestjs/common";
import { Observable } from "rxjs";
import { map } from "rxjs/operators";
import { transformResponseKeys } from "src/common/utils";

type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

/**
 * 对外字段命名转换拦截器，在 createApp 中全局注册，使响应字段以下划线风格输出以匹配前端契约
 */
@Injectable()
export class FieldNamingInterceptor implements NestInterceptor {
  /**
   * 将响应数据中的对象键从驼峰统一转换为下划线命名后返回给客户端
   */
  intercept(
    context: ExecutionContext,
    next: CallHandler,
  ): Observable<JsonValue> {
    if (context.getType() !== "http") {
      return next.handle();
    }
    return next
      .handle()
      .pipe(map((data: unknown) => transformResponseKeys(data) as JsonValue));
  }
}
