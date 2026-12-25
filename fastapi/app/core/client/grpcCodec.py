from collections.abc import Mapping
from typing import Any, cast

from google.protobuf import message_factory, struct_pb2
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

_VALUE_FULL_NAME: str = "google.protobuf.Value"
_LIST_VALUE_FULL_NAME: str = "google.protobuf.ListValue"
_STRUCT_FULL_NAME: str = "google.protobuf.Struct"
# google.protobuf.Value 的 number_value 底层为 IEEE 754 double，超过 2^53 的整数无法精确表示，仅在此安全范围内把整值浮点还原为 int
_SAFE_DOUBLE_INT_LIMIT: float = float(2**53)
_INT_TYPES: frozenset[int] = frozenset(
    {
        FieldDescriptor.TYPE_INT64,
        FieldDescriptor.TYPE_INT32,
        FieldDescriptor.TYPE_UINT64,
        FieldDescriptor.TYPE_UINT32,
        FieldDescriptor.TYPE_SINT64,
        FieldDescriptor.TYPE_SINT32,
        FieldDescriptor.TYPE_FIXED64,
        FieldDescriptor.TYPE_FIXED32,
        FieldDescriptor.TYPE_SFIXED64,
        FieldDescriptor.TYPE_SFIXED32,
    }
)
_FLOAT_TYPES: frozenset[int] = frozenset(
    {FieldDescriptor.TYPE_DOUBLE, FieldDescriptor.TYPE_FLOAT}
)


def pb_to_value(msg: Message) -> Any:
    """按描述符把 protobuf 消息递归转换为 Python dict/list/标量，优先使用 json_name 作为字典键"""
    full_name: str = msg.DESCRIPTOR.full_name
    if full_name == _VALUE_FULL_NAME:
        return _value_to_py(msg)
    if full_name == _LIST_VALUE_FULL_NAME:
        lv: Any = msg
        return [pb_to_value(item) for item in lv.values]
    if full_name == _STRUCT_FULL_NAME:
        st: Any = msg
        return {str(k): pb_to_value(v) for k, v in st.fields.items()}

    result: dict[str, Any] = {}
    for f in cast(list[Any], list(msg.DESCRIPTOR.fields)):
        key: str = f.json_name or f.name
        if _is_map_field(f):
            result[key] = _map_to_dict(msg, f)
        elif f.is_repeated:
            container: Any = getattr(msg, f.name)
            result[key] = [
                pb_to_value(item) if f.type == FieldDescriptor.TYPE_MESSAGE else item
                for item in container
            ]
        elif f.type == FieldDescriptor.TYPE_MESSAGE:
            if msg.HasField(f.name):
                result[key] = pb_to_value(getattr(msg, f.name))
        elif f.has_presence:
            if msg.HasField(f.name):
                result[key] = getattr(msg, f.name)
        else:
            result[key] = getattr(msg, f.name)
    return result


def response_to_data(resp: Message) -> Any:
    """提取强类型响应消息中的 data 字段并转换为 Python 值，空响应或未设置的可空 data 返回 None"""
    data_field: Any = resp.DESCRIPTOR.fields_by_name.get("data")
    if data_field is None:
        return None
    if (
        not data_field.is_repeated
        and (data_field.type == FieldDescriptor.TYPE_MESSAGE or data_field.has_presence)
        and not resp.HasField("data")
    ):
        return None
    return _field_to_value(resp, data_field)


def value_to_pb[M: Message](msg_cls: type[M], value: Any) -> M:
    """按 msg_cls 创建新的 protobuf 消息并把 Python dict/list/标量递归填充进去"""
    msg: M = msg_cls()
    fill_pb(msg, value)
    return msg


def fill_pb(msg: Message, value: Any) -> Message:
    """把 Python 值原地填充到已有 protobuf 消息中，支持 WKT Value/ListValue/Struct 与普通消息"""
    full_name: str = msg.DESCRIPTOR.full_name
    if full_name == _VALUE_FULL_NAME:
        _fill_value(msg, value)
        return msg
    if full_name == _LIST_VALUE_FULL_NAME:
        lv: Any = msg
        if value is not None and isinstance(value, (list, tuple)):
            for item in value:
                fill_pb(lv.values.add(), item)
        return msg
    if full_name == _STRUCT_FULL_NAME:
        st: Any = msg
        if isinstance(value, Mapping):
            for k, v in value.items():
                sub: struct_pb2.Value = struct_pb2.Value()
                _fill_value(sub, v)
                st.fields[str(k)].CopyFrom(sub)
        return msg
    if isinstance(value, Message):
        msg.CopyFrom(value)
        return msg
    if not isinstance(value, Mapping):
        return msg

    for f in cast(list[Any], list(msg.DESCRIPTOR.fields)):
        if f.json_name in value:
            raw: Any = value[f.json_name]
        elif f.name in value:
            raw = value[f.name]
        else:
            continue

        if _is_map_field(f):
            _fill_map(msg, f, raw)
        elif f.is_repeated:
            if isinstance(raw, (list, tuple)):
                container: Any = getattr(msg, f.name)
                if f.type == FieldDescriptor.TYPE_MESSAGE:
                    for item in raw:
                        fill_pb(container.add(), item)
                else:
                    container.extend(_scalar_to_py(f, item) for item in raw)
        elif f.type == FieldDescriptor.TYPE_MESSAGE:
            if raw is not None and f.message_type is not None:
                sub_cls: type[Message] = message_factory.GetMessageClass(f.message_type)
                filled: Message = value_to_pb(sub_cls, raw)
                getattr(msg, f.name).CopyFrom(filled)
        elif raw is not None:
            setattr(msg, f.name, _scalar_to_py(f, raw))
    return msg


def build_request[M: Message](
    msg_cls: type[M], params: Mapping[str, Any] | None = None, body: Any = None
) -> M:
    """按顶层查询/路径参数 dict 与可选 body 值组装强类型 Request 消息"""
    payload: dict[str, Any] = dict(params) if params else {}
    if body is not None:
        payload["body"] = body
    return value_to_pb(msg_cls, payload)


def _is_map_field(f: Any) -> bool:
    """判断字段是否为 map 类型字段"""
    return (
        f.is_repeated
        and f.message_type is not None
        and bool(f.message_type.GetOptions().map_entry)
    )


def _map_to_dict(msg: Message, f: Any) -> dict[str, Any]:
    """把 protobuf map 字段读取为 Python dict，消息值递归转换"""
    if f.message_type is None:
        return {}
    value_f: Any = f.message_type.fields_by_name["value"]
    entries: Any = getattr(msg, f.name)
    return {
        str(k): pb_to_value(v) if value_f.type == FieldDescriptor.TYPE_MESSAGE else v
        for k, v in entries.items()
    }


def _field_to_value(msg: Message, f: Any) -> Any:
    """按字段描述符提取单个字段的 Python 值，供 response_to_data 精确处理 data 字段"""
    if _is_map_field(f):
        return _map_to_dict(msg, f)
    if f.is_repeated:
        container: Any = getattr(msg, f.name)
        return [
            pb_to_value(item) if f.type == FieldDescriptor.TYPE_MESSAGE else item
            for item in container
        ]
    if f.type == FieldDescriptor.TYPE_MESSAGE:
        return pb_to_value(getattr(msg, f.name)) if msg.HasField(f.name) else None
    if f.has_presence:
        return getattr(msg, f.name) if msg.HasField(f.name) else None
    return getattr(msg, f.name)


def _fill_map(msg: Message, f: Any, raw: Any) -> None:
    """按 map value 描述符类型把 Python 字典填充到 protobuf map 字段"""
    if not isinstance(raw, Mapping) or f.message_type is None:
        return
    value_f: Any = f.message_type.fields_by_name["value"]
    entries: Any = getattr(msg, f.name)
    for k, v in raw.items():
        key_str: str = str(k)
        if value_f.type == FieldDescriptor.TYPE_MESSAGE:
            if value_f.message_type is not None:
                sub_cls: type[Message] = message_factory.GetMessageClass(
                    value_f.message_type
                )
                entries[key_str].CopyFrom(value_to_pb(sub_cls, v))
        else:
            entries[key_str] = _scalar_to_py(value_f, v)


def _value_to_py(msg: Message) -> Any:
    """把 google.protobuf.Value 消息解包为 Python None/布尔/数字/字符串/列表/字典"""
    kind: str | None = msg.WhichOneof("kind")
    v: Any = msg
    if kind is None or kind == "null_value":
        return None
    if kind == "number_value":
        # double 精度边界：大整数经 float64 编码后末位可能舍入，调用方对超大整数应使用强类型 int64 字段而非 Value
        num: float = float(v.number_value)
        if num.is_integer() and abs(num) <= _SAFE_DOUBLE_INT_LIMIT:
            return int(num)
        return num
    if kind == "string_value":
        return str(v.string_value)
    if kind == "bool_value":
        return bool(v.bool_value)
    if kind == "struct_value":
        return {str(k): pb_to_value(item) for k, item in v.struct_value.fields.items()}
    if kind == "list_value":
        return [pb_to_value(item) for item in v.list_value.values]
    return None


def _fill_value(target: Message, value: Any) -> None:
    """把任意 Python 值编码写入 google.protobuf.Value 消息"""
    v: Any = target
    if isinstance(value, Message):
        target.CopyFrom(value)
    elif value is None:
        v.null_value = 0
    elif isinstance(value, bool):
        v.bool_value = value
    elif isinstance(value, (int, float)):
        v.number_value = float(value)
    elif isinstance(value, str):
        v.string_value = value
    elif isinstance(value, Mapping):
        for k, item in value.items():
            sub: struct_pb2.Value = struct_pb2.Value()
            _fill_value(sub, item)
            v.struct_value.fields[str(k)].CopyFrom(sub)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _fill_value(v.list_value.values.add(), item)
    else:
        v.string_value = str(value)


def _scalar_to_py(f: Any, value: Any) -> Any:
    """按标量字段类型把输入值转换为 protobuf 标量可接受的 Python 类型"""
    if f.type == FieldDescriptor.TYPE_BOOL:
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if f.type == FieldDescriptor.TYPE_STRING:
        return value if isinstance(value, str) else str(value)
    if f.type in _INT_TYPES:
        return int(value)
    if f.type in _FLOAT_TYPES:
        return float(value)
    if f.type == FieldDescriptor.TYPE_ENUM:
        if isinstance(value, str) and f.enum_type is not None:
            enum_val = f.enum_type.values_by_name.get(value)
            if enum_val is not None:
                return enum_val.number
        return int(value)
    return value
