/** 原子校验并推进扫码会话，保留创建时的过期时间 */
export const WECHAT_TRANSITION = `
redis.replicate_commands()
local raw = redis.call('GET', KEYS[1])
if not raw then return nil end
local remaining = redis.call('PTTL', KEYS[1])
if remaining <= 0 then return nil end
local state = cjson.decode(raw)
local action = ARGV[1]
local token = ARGV[2]
local value = ARGV[3]

if action == 'poll' then
  if state.status == 'confirmed' then
    redis.call('SET', KEYS[1], '{"status":"consumed"}', 'PX', remaining)
    return raw
  end
  local status = state.status == 'confirming' and 'scanned' or state.status
  return cjson.encode({status = status})
end

if action == 'scan' then
  if state.status ~= 'pending' and state.status ~= 'scanned' then return nil end
  local ttl = math.min(tonumber(ARGV[4]), math.floor(remaining / 1000))
  if ttl <= 0 then return nil end
  state.status = 'scanned'
  state.token = token
  state.openId = value
  state.confirmUntil = tonumber(redis.call('TIME')[1]) + ttl
  redis.call('SET', KEYS[1], cjson.encode(state), 'PX', remaining)
  return tostring(ttl)
end

if state.token ~= token then return nil end
if action == 'confirm' or action == 'cancel' then
  if state.status ~= 'scanned' or state.confirmUntil <= tonumber(redis.call('TIME')[1]) then
    return nil
  end
  if action == 'cancel' then
    redis.call('SET', KEYS[1], '{"status":"cancelled"}', 'PX', remaining)
    return 'cancelled'
  end
  state.status = 'confirming'
  redis.call('SET', KEYS[1], cjson.encode(state), 'PX', remaining)
  return state.openId
end

if state.status ~= 'confirming' then return nil end
if action == 'finish' then
  redis.call('SET', KEYS[1], cjson.encode({status = 'confirmed', ticket = value}), 'PX', remaining)
else
  state.status = 'scanned'
  redis.call('SET', KEYS[1], cjson.encode(state), 'PX', remaining)
end
return 'ok'
`;
