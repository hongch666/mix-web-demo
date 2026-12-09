/** 扫码会话在 Redis 中的服务端载荷 */
export interface WechatSceneState {
  status: string;
  intent?: "login" | "bind";
  userId?: number;
  openId?: string;
}

/**
 * 原子校验并推进扫码会话，保留创建时的过期时间
 *
 * 不使用 redis.replicate_commands 与 redis.call('TIME')：部分服务端已移除前者的函数，且把 TIME 视为非确定性命令后禁止其后的写命令，报 Write commands not allowed after non deterministic commands，因此当前时间统一由调用方通过 ARGV[5] 传入，脚本保持确定性
 */
export const WECHAT_TRANSITION = `
local raw = redis.call('GET', KEYS[1])
if not raw then return nil end
local remaining = redis.call('PTTL', KEYS[1])
if remaining <= 0 then return nil end
local state = cjson.decode(raw)
local action = ARGV[1]
local token = ARGV[2]
local value = ARGV[3]
local now = tonumber(ARGV[5]) or 0

if action == 'poll' then
  if state.status == 'confirmed' then
    redis.call('SET', KEYS[1], '{"status":"consumed"}', 'PX', remaining)
    return raw
  end
  local status = state.status == 'confirming' and 'scanned' or state.status
  return cjson.encode({status = status, reason = state.reason})
end

if action == 'scan' then
  if state.status ~= 'pending' and state.status ~= 'scanned' then return nil end
  local ttl = math.min(tonumber(ARGV[4]), math.floor(remaining / 1000))
  if ttl <= 0 or now <= 0 then return nil end
  state.status = 'scanned'
  state.token = token
  state.openId = value
  state.confirmUntil = now + ttl
  redis.call('SET', KEYS[1], cjson.encode(state), 'PX', remaining)
  return tostring(ttl)
end

if state.token ~= token then return nil end
if action == 'confirm' or action == 'cancel' then
  if state.status ~= 'scanned' or state.confirmUntil <= now then
    return nil
  end
  if action == 'cancel' then
    redis.call('SET', KEYS[1], '{"status":"cancelled"}', 'PX', remaining)
    return 'cancelled'
  end
  state.status = 'confirming'
  local claimed = cjson.encode(state)
  redis.call('SET', KEYS[1], claimed, 'PX', remaining)
  return claimed
end

if state.status ~= 'confirming' then return nil end
if state.intent == 'bind' then
  if action == 'bind' then
    redis.call('SET', KEYS[1], '{"status":"bound"}', 'PX', remaining)
  elseif action == 'fail' then
    redis.call('SET', KEYS[1], cjson.encode({status = 'failed', reason = value}), 'PX', remaining)
  else
    return nil
  end
  return 'ok'
end

if action == 'finish' then
  redis.call('SET', KEYS[1], cjson.encode({status = 'confirmed', ticket = value}), 'PX', remaining)
elseif action == 'rollback' then
  state.status = 'scanned'
  redis.call('SET', KEYS[1], cjson.encode(state), 'PX', remaining)
else
  return nil
end
return 'ok'
`;
