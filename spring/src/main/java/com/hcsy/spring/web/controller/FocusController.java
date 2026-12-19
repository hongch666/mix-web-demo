package com.hcsy.spring.web.controller;

import java.util.List;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.FocusDTO;
import com.hcsy.spring.entity.vo.CountVO;
import com.hcsy.spring.entity.vo.FocusCheckVO;
import com.hcsy.spring.entity.vo.FocusFollowerIdsVO;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.entity.vo.FocusUserVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;
import com.hcsy.spring.web.sync.annotation.ArticleSync;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 用户关注控制器，聚合 /focus 下的关注与取关、关注与粉丝列表查询及各类关注统计接口
 */
@RestController
@RequestMapping("/focus")
@RequiredArgsConstructor
@Tag(name = "用户关注模块", description = "用户关注功能相关API，包括关注、取消关注、关注列表、粉丝列表、关注统计等")
public class FocusController {

    private final FocusService focusService;

    /**
     * 按关注记录游标返回作者粉丝 ID，供 GoZero 关注作者通知消费者分批读取
     */
    @GetMapping("/internal/follower-ids/{user_id}")
    @Operation(summary = "内部获取作者粉丝ID", description = "按关注记录游标分页返回作者的粉丝用户ID")
    @RequireInternalToken
    @ApiLog(value = "内部获取作者粉丝ID列表", skipMq = true)
    public Mono<Result<FocusFollowerIdsVO>> getFollowerIds(
        @PathVariable("user_id") Long authorId,
        @RequestParam(name = "after_id", defaultValue = "0") long afterId,
        @RequestParam(defaultValue = "500") int limit) {
        return focusService.getFollowerIds(authorId, afterId, limit).map(Result::success);
    }

    /** 为指定用户新增一条关注记录，重复关注时返回409冲突 */
    @PostMapping
    @Operation(summary = "新增关注", description = "用户关注另一个用户")
    @ApiErrorCode(code = "409", description = "已经关注过该用户")
    @ArticleSync(action = SyncAction.FOCUS, resource = SyncResource.FOCUS, description = "关注了1个用户")
    @ApiLog("新增关注")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.BODY,
        paramName = "userId")
    public Mono<Result<Void>> addFocus(@Valid @RequestBody FocusDTO dto) {
        return focusService.addFocus(dto.getUserId(), dto.getFocusId())
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.FOCUS_FAIL)));
    }

    /** 按用户ID与被关注用户ID取消关注 */
    @DeleteMapping
    @Operation(summary = "取消关注", description = "用户取消关注另一个用户")
    @ApiErrorCode(code = "409", description = "关注记录不存在")
    @ArticleSync(action = SyncAction.UNFOCUS, resource = SyncResource.FOCUS, description = "取消关注了1个用户")
    @ApiLog("取消关注")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<Void>> removeFocus(
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id", required = true) Long userId,
        @Parameter(description = "关注用户ID", required = true) @RequestParam(value = "focus_id",
            required = true) Long focusId) {
        return focusService.removeFocus(userId, focusId)
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.UNFOCUS_FAIL)));
    }

    /** 查询指定用户是否已关注某个用户，返回布尔结果 */
    @GetMapping("/check")
    @Operation(summary = "检查关注状态", description = "查询用户是否关注了某个用户")
    @ApiLog("检查关注状态")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<FocusCheckVO>> isFocused(
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id", required = true) Long userId,
        @Parameter(description = "关注用户ID", required = true) @RequestParam(value = "focus_id",
            required = true) Long focusId) {
        return focusService.isFocused(userId, focusId)
            .map(focused -> Result.success(new FocusCheckVO(focused)));
    }

    /** 分页返回指定用户关注的所有作者信息 */
    @GetMapping("/authors/{user_id}")
    @Operation(summary = "查询用户的所有关注作者", description = "分页查询某个用户关注的所有作者信息")
    @ApiLog("查询用户关注")
    public Mono<Result<PageVO<FocusUserVO>>> listUserFocuses(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId,
        @Parameter(description = "页码", required = false) @RequestParam(defaultValue = "1") int page,
        @Parameter(description = "每页数量", required = false) @RequestParam(defaultValue = "10") int size) {
        return focusService.listUserFocuses(userId, page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 分页返回指定用户的所有粉丝信息 */
    @GetMapping("/followers/{user_id}")
    @Operation(summary = "查询用户的所有粉丝", description = "分页查询某个用户的所有粉丝信息")
    @ApiLog("查询用户粉丝")
    public Mono<Result<PageVO<FocusUserVO>>> listUserFollowers(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId,
        @Parameter(description = "页码", required = false) @RequestParam(defaultValue = "1") int page,
        @Parameter(description = "每页数量", required = false) @RequestParam(defaultValue = "10") int size) {
        return focusService.listUserFollowers(userId, page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 返回指定用户的关注人数 */
    @GetMapping("/count/focus/{user_id}")
    @Operation(summary = "获取用户的关注数", description = "查询用户关注的人数")
    @ApiLog("查询关注数")
    public Mono<Result<CountVO>> getFocusCount(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId) {
        return focusService.getFocusCountByUserId(userId)
            .map(count -> Result.success(new CountVO(count)));
    }

    /** 返回指定用户的粉丝数量 */
    @GetMapping("/count/follower/{user_id}")
    @Operation(summary = "获取用户的粉丝数", description = "查询用户的粉丝数量")
    @ApiLog("查询粉丝数")
    public Mono<Result<CountVO>> getFollowerCount(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId) {
        return focusService.getFollowerCountByUserId(userId)
            .map(count -> Result.success(new CountVO(count)));
    }

    /** 内部接口，返回指定用户的粉丝数量 */
    @GetMapping("/internal/statistics/follower/{userId}")
    @Operation(summary = "获取用户粉丝数（内部）", description = "返回指定用户的粉丝数量，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户粉丝数", skipMq = true)
    public Mono<Result<Long>> getFollowerCountInternal(@PathVariable Long userId) {
        return focusService.getFollowerCountByUserId(userId).map(Result::success);
    }

    /** 内部接口，返回指定用户在起止时间段内新增的粉丝数 */
    @GetMapping("/internal/statistics/followers-in-period/{userId}")
    @Operation(summary = "获取时间段内粉丝数（内部）", description = "获取指定时间段内的新增粉丝数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取时间段内粉丝数", skipMq = true)
    public Mono<Result<Long>> getFollowersInPeriod(
        @PathVariable Long userId,
        @RequestParam @org.springframework.format.annotation.DateTimeFormat(
            iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE_TIME) java.time.LocalDateTime startDate,
        @RequestParam @org.springframework.format.annotation.DateTimeFormat(
            iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE_TIME) java.time.LocalDateTime endDate) {
        return focusService.getFollowersInPeriod(userId, startDate, endDate).map(Result::success);
    }

    /** 内部接口，返回指定用户在时间段内每天的关注数分布 */
    @GetMapping("/internal/statistics/daily-follows/{userId}")
    @Operation(summary = "获取每日关注数（内部）", description = "获取指定时间段内每天的关注数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取每日关注数", skipMq = true)
    public Mono<Result<MapDataVO>> getDailyFollows(
        @PathVariable Long userId,
        @RequestParam @org.springframework.format.annotation.DateTimeFormat(
            iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE_TIME) java.time.LocalDateTime startDate,
        @RequestParam @org.springframework.format.annotation.DateTimeFormat(
            iso = org.springframework.format.annotation.DateTimeFormat.ISO.DATE_TIME) java.time.LocalDateTime endDate) {
        return focusService.getDailyFollows(userId, startDate, endDate).map(Result::success);
    }

    /** 内部接口，返回指定用户的总关注数 */
    @GetMapping("/internal/statistics/total-follows/{userId}")
    @Operation(summary = "获取总关注数（内部）", description = "获取用户的总关注数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取总关注数", skipMq = true)
    public Mono<Result<Long>> getTotalFollows(@PathVariable Long userId) {
        return focusService.getTotalFollows(userId).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回关注关系表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取关注表数据用于Neo4j同步（内部）", description = "获取关注表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步关注数据", skipMq = true)
    public Mono<Result<List<FocusSyncVO>>> getNeo4jSyncFocus(
        @RequestParam(required = false) String updatedAfter) {
        return focusService.getNeo4jSyncFocus(updatedAfter).map(Result::success);
    }
}
