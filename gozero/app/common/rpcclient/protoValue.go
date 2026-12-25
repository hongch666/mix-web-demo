package rpcclient

import (
	"encoding/json"
	"fmt"
	"math"
	"reflect"
	"strconv"

	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/reflect/protoreflect"
	"google.golang.org/protobuf/types/known/structpb"
)

const (
	googleProtobufValueFullName     protoreflect.FullName = "google.protobuf.Value"
	googleProtobufListValueFullName protoreflect.FullName = "google.protobuf.ListValue"
	googleProtobufStructFullName    protoreflect.FullName = "google.protobuf.Struct"
	maxSafeIntegerFloat                                   = float64(1<<53 - 1)
)

// MapToProto 按描述符与 json_name 将 map 数据递归填充到强类型 protobuf 消息
func MapToProto(data map[string]any, msg proto.Message) error {
	if msg == nil || data == nil {
		return nil
	}
	return fillMapToReflect(msg.ProtoReflect(), data)
}

// ProtoToMap 按描述符与 json_name 将强类型 protobuf 消息递归转换为 map，int64 保持 Go int64 类型
func ProtoToMap(msg proto.Message) map[string]any {
	if msg == nil {
		return nil
	}
	return protoMessageToMap(msg.ProtoReflect())
}

// fillMapToReflect 遍历消息描述符字段并从 map 按键填充，优先匹配 json_name 后回退 proto 字段名
func fillMapToReflect(m protoreflect.Message, data map[string]any) error {
	fields := m.Descriptor().Fields()
	for i := 0; i < fields.Len(); i++ {
		fd := fields.Get(i)
		raw, ok := data[fd.JSONName()]
		if !ok {
			raw, ok = data[string(fd.Name())]
		}
		if !ok {
			continue
		}
		if raw == nil && !fd.IsMap() && !fd.IsList() {
			// 非列表字段显式 nil 时仅 google.protobuf.Value 编码为 NullValue，其余保持未设置
			if fd.Kind() != protoreflect.MessageKind || fd.Message().FullName() != googleProtobufValueFullName {
				continue
			}
		}
		if err := setFieldFromAny(m, fd, raw); err != nil {
			return fmt.Errorf("field %s: %w", fd.Name(), err)
		}
	}
	return nil
}

// setFieldFromAny 按 map、repeated 或单值字段类型写入反射值
func setFieldFromAny(m protoreflect.Message, fd protoreflect.FieldDescriptor, raw any) error {
	switch {
	case fd.IsMap():
		entries, err := toStringAnyMap(raw)
		if err != nil {
			return err
		}
		mp := m.Mutable(fd).Map()
		keyDesc := fd.MapKey()
		valDesc := fd.MapValue()
		for k, v := range entries {
			kv, err := scalarToReflect(keyDesc.Kind(), k)
			if err != nil {
				return err
			}
			key := kv.MapKey()
			if valDesc.Kind() == protoreflect.MessageKind {
				if v == nil && valDesc.Message().FullName() != googleProtobufValueFullName {
					continue
				}
				if fillErr := fillMessageFromAny(mp.Mutable(key).Message(), v); fillErr != nil {
					return fillErr
				}
				continue
			}
			pv, err := scalarToReflect(valDesc.Kind(), v)
			if err != nil {
				return err
			}
			mp.Set(key, pv)
		}
		return nil
	case fd.IsList():
		items, err := toAnySlice(raw)
		if err != nil {
			return err
		}
		list := m.Mutable(fd).List()
		for _, item := range items {
			if fd.Kind() == protoreflect.MessageKind {
				if item == nil && fd.Message().FullName() != googleProtobufValueFullName {
					continue
				}
				if err := fillMessageFromAny(list.AppendMutable().Message(), item); err != nil {
					return err
				}
				continue
			}
			pv, err := scalarToReflect(fd.Kind(), item)
			if err != nil {
				return err
			}
			list.Append(pv)
		}
		return nil
	default:
		if fd.Kind() == protoreflect.MessageKind {
			return fillMessageFromAny(m.Mutable(fd).Message(), raw)
		}
		pv, err := scalarToReflect(fd.Kind(), raw)
		if err != nil {
			return err
		}
		m.Set(fd, pv)
		return nil
	}
}

// fillMessageFromAny 填充子消息，google.protobuf.Value/ListValue/Struct 走官方构造器后深拷贝
func fillMessageFromAny(sub protoreflect.Message, raw any) error {
	switch sub.Descriptor().FullName() {
	case googleProtobufValueFullName:
		sv, err := buildStructValue(raw)
		if err != nil {
			return err
		}
		copyIntoReflect(sub, sv)
		return nil
	case googleProtobufListValueFullName:
		lv, err := buildListValue(raw)
		if err != nil {
			return err
		}
		copyIntoReflect(sub, lv)
		return nil
	case googleProtobufStructFullName:
		st, err := buildStruct(raw)
		if err != nil {
			return err
		}
		copyIntoReflect(sub, st)
		return nil
	default:
		mp, err := toStringAnyMap(raw)
		if err != nil {
			return err
		}
		return fillMapToReflect(sub, mp)
	}
}

// copyIntoReflect 将已构造的官方 WKT 消息深拷贝到目标子消息引用
func copyIntoReflect(dst protoreflect.Message, src proto.Message) {
	proto.Reset(dst.Interface())
	proto.Merge(dst.Interface(), src)
}

// buildStructValue 构造 google.protobuf.Value，动态数字底层为 double，仅 ±(2^53-1) 内整数精确；普通 int64 字段走原生整型不受影响
func buildStructValue(raw any) (*structpb.Value, error) {
	return structpb.NewValue(normalizeComposite(raw))
}

// buildListValue 将 Go slice 归一化为 google.protobuf.ListValue
func buildListValue(raw any) (*structpb.ListValue, error) {
	items, err := toAnySlice(raw)
	if err != nil {
		return nil, err
	}
	normItems := make([]any, 0, len(items))
	for _, item := range items {
		normItems = append(normItems, normalizeComposite(item))
	}
	return structpb.NewList(normItems)
}

// buildStruct 将字符串键 map 归一化为 google.protobuf.Struct
func buildStruct(raw any) (*structpb.Struct, error) {
	entries, err := toStringAnyMap(raw)
	if err != nil {
		return nil, err
	}
	norm := make(map[string]any, len(entries))
	for k, v := range entries {
		norm[k] = normalizeComposite(v)
	}
	return structpb.NewStruct(norm)
}

// normalizeComposite 递归把任意类型的 map/slice 转成 structpb 支持的 map[string]any 与 []any
func normalizeComposite(raw any) any {
	if raw == nil {
		return nil
	}
	switch v := raw.(type) {
	case map[string]any:
		out := make(map[string]any, len(v))
		for k, val := range v {
			out[k] = normalizeComposite(val)
		}
		return out
	case []any:
		out := make([]any, 0, len(v))
		for _, item := range v {
			out = append(out, normalizeComposite(item))
		}
		return out
	}
	rv := reflect.ValueOf(raw)
	switch rv.Kind() {
	case reflect.Map:
		if rv.Type().Key().Kind() != reflect.String {
			return raw
		}
		out := make(map[string]any, rv.Len())
		iter := rv.MapRange()
		for iter.Next() {
			out[iter.Key().String()] = normalizeComposite(iter.Value().Interface())
		}
		return out
	case reflect.Slice, reflect.Array:
		if _, ok := raw.([]byte); ok {
			return raw
		}
		out := make([]any, 0, rv.Len())
		for i := 0; i < rv.Len(); i++ {
			out = append(out, normalizeComposite(rv.Index(i).Interface()))
		}
		return out
	default:
		return raw
	}
}

// protoMessageToMap 遍历消息字段按 json_name 输出 map，带 presence 且未设置的字段跳过
func protoMessageToMap(m protoreflect.Message) map[string]any {
	fields := m.Descriptor().Fields()
	out := make(map[string]any, fields.Len())
	for i := 0; i < fields.Len(); i++ {
		fd := fields.Get(i)
		if fd.HasPresence() && !m.Has(fd) {
			continue
		}
		switch {
		case fd.IsMap():
			out[fd.JSONName()] = reflectMapToGoMap(m.Get(fd).Map(), fd.MapValue())
		case fd.IsList():
			out[fd.JSONName()] = reflectListToAnySlice(m.Get(fd).List(), fd)
		default:
			out[fd.JSONName()] = singleReflectToAny(fd, m.Get(fd))
		}
	}
	return out
}

// reflectMapToGoMap 将 protobuf map 读取为 map[string]any
func reflectMapToGoMap(mp protoreflect.Map, valDesc protoreflect.FieldDescriptor) map[string]any {
	out := make(map[string]any, mp.Len())
	mp.Range(func(k protoreflect.MapKey, v protoreflect.Value) bool {
		out[k.Value().String()] = singleReflectToAny(valDesc, v)
		return true
	})
	return out
}

// reflectListToAnySlice 将 protobuf repeated 字段读取为非 nil 的 []any
func reflectListToAnySlice(list protoreflect.List, fd protoreflect.FieldDescriptor) []any {
	out := make([]any, 0, list.Len())
	for i := 0; i < list.Len(); i++ {
		out = append(out, singleReflectToAny(fd, list.Get(i)))
	}
	return out
}

// singleReflectToAny 提取单个消息或标量值为 Go 业务对象，int64 保持 int64
func singleReflectToAny(fd protoreflect.FieldDescriptor, v protoreflect.Value) any {
	if fd.Kind() == protoreflect.MessageKind || fd.Kind() == protoreflect.GroupKind {
		sub := v.Message()
		switch sub.Descriptor().FullName() {
		case googleProtobufValueFullName:
			if sv, ok := sub.Interface().(*structpb.Value); ok {
				return structValueToAny(sv)
			}
		case googleProtobufListValueFullName:
			if lv, ok := sub.Interface().(*structpb.ListValue); ok {
				return listValueToAny(lv)
			}
		case googleProtobufStructFullName:
			if st, ok := sub.Interface().(*structpb.Struct); ok {
				return structFieldsToMap(st)
			}
		}
		return protoMessageToMap(sub)
	}
	switch fd.Kind() {
	case protoreflect.BoolKind:
		return v.Bool()
	case protoreflect.StringKind:
		return v.String()
	case protoreflect.Int32Kind, protoreflect.Sint32Kind, protoreflect.Sfixed32Kind,
		protoreflect.Int64Kind, protoreflect.Sint64Kind, protoreflect.Sfixed64Kind:
		return v.Int()
	case protoreflect.Uint32Kind, protoreflect.Fixed32Kind, protoreflect.Uint64Kind, protoreflect.Fixed64Kind:
		return v.Uint()
	case protoreflect.FloatKind, protoreflect.DoubleKind:
		return v.Float()
	case protoreflect.EnumKind:
		return int32(v.Enum())
	default:
		return nil
	}
}

// structValueToAny 提取 google.protobuf.Value 为 Go 值，double 安全整数范围 ±(2^53-1) 内的整数值还原为 int64，范围外或非整数保留 float64 并受 IEEE754 double 精度上限约束
func structValueToAny(sv *structpb.Value) any {
	if sv == nil {
		return nil
	}
	switch k := sv.Kind.(type) {
	case *structpb.Value_NumberValue:
		f := k.NumberValue
		if f == math.Trunc(f) && f >= -maxSafeIntegerFloat && f <= maxSafeIntegerFloat {
			return int64(f)
		}
		return f
	case *structpb.Value_StringValue:
		return k.StringValue
	case *structpb.Value_BoolValue:
		return k.BoolValue
	case *structpb.Value_StructValue:
		return structFieldsToMap(k.StructValue)
	case *structpb.Value_ListValue:
		return listValueToAny(k.ListValue)
	default:
		return nil
	}
}

// listValueToAny 提取 google.protobuf.ListValue 为 []any
func listValueToAny(lv *structpb.ListValue) []any {
	if lv == nil {
		return []any{}
	}
	out := make([]any, 0, len(lv.Values))
	for _, item := range lv.Values {
		out = append(out, structValueToAny(item))
	}
	return out
}

// structFieldsToMap 提取 google.protobuf.Struct 的 fields 为 map[string]any
func structFieldsToMap(st *structpb.Struct) map[string]any {
	if st == nil {
		return map[string]any{}
	}
	out := make(map[string]any, len(st.Fields))
	for k, v := range st.Fields {
		out[k] = structValueToAny(v)
	}
	return out
}

// scalarToReflect 按目标标量 Kind 构造类型匹配的 protoreflect.Value
func scalarToReflect(kind protoreflect.Kind, raw any) (protoreflect.Value, error) {
	switch kind {
	case protoreflect.StringKind:
		if s, ok := raw.(string); ok {
			return protoreflect.ValueOfString(s), nil
		}
		return protoreflect.ValueOfString(fmt.Sprint(raw)), nil
	case protoreflect.BoolKind:
		b, err := toBool(raw)
		if err != nil {
			return protoreflect.Value{}, err
		}
		return protoreflect.ValueOfBool(b), nil
	case protoreflect.Int32Kind, protoreflect.Sint32Kind, protoreflect.Sfixed32Kind:
		v, err := toInt64(raw)
		return protoreflect.ValueOfInt32(int32(v)), err
	case protoreflect.Int64Kind, protoreflect.Sint64Kind, protoreflect.Sfixed64Kind:
		v, err := toInt64(raw)
		return protoreflect.ValueOfInt64(v), err
	case protoreflect.Uint32Kind, protoreflect.Fixed32Kind:
		v, err := toUint64(raw)
		return protoreflect.ValueOfUint32(uint32(v)), err
	case protoreflect.Uint64Kind, protoreflect.Fixed64Kind:
		v, err := toUint64(raw)
		return protoreflect.ValueOfUint64(v), err
	case protoreflect.FloatKind:
		f, err := toFloat64(raw)
		return protoreflect.ValueOfFloat32(float32(f)), err
	case protoreflect.DoubleKind:
		f, err := toFloat64(raw)
		return protoreflect.ValueOfFloat64(f), err
	case protoreflect.EnumKind:
		v, err := toInt64(raw)
		return protoreflect.ValueOfEnum(protoreflect.EnumNumber(v)), err
	default:
		return protoreflect.Value{}, fmt.Errorf("unsupported scalar kind %s", kind)
	}
}

// toBool 将布尔或可解析字符串转为 bool，避免 bool("false") 误判
func toBool(raw any) (bool, error) {
	switch v := raw.(type) {
	case bool:
		return v, nil
	case string:
		return strconv.ParseBool(v)
	default:
		return false, fmt.Errorf("cannot convert %T to bool", raw)
	}
}

// toInt64 将整数、浮点、json.Number 或数字字符串转为 int64
func toInt64(raw any) (int64, error) {
	switch v := raw.(type) {
	case int:
		return int64(v), nil
	case int8:
		return int64(v), nil
	case int16:
		return int64(v), nil
	case int32:
		return int64(v), nil
	case int64:
		return v, nil
	case uint:
		return int64(v), nil
	case uint8:
		return int64(v), nil
	case uint16:
		return int64(v), nil
	case uint32:
		return int64(v), nil
	case uint64:
		if v > math.MaxInt64 {
			return 0, fmt.Errorf("uint64 value %d overflows int64", v)
		}
		return int64(v), nil
	case float32:
		return int64(v), nil
	case float64:
		return int64(v), nil
	case json.Number:
		if n, err := v.Int64(); err == nil {
			return n, nil
		}
		f, err := v.Float64()
		return int64(f), err
	case string:
		return strconv.ParseInt(v, 10, 64)
	default:
		return 0, fmt.Errorf("cannot convert %T to int64", raw)
	}
}

// toUint64 将无符号或正整数数值转为 uint64
func toUint64(raw any) (uint64, error) {
	n, err := toInt64(raw)
	if err != nil {
		return 0, err
	}
	if n < 0 {
		return 0, fmt.Errorf("negative value %d cannot convert to uint64", n)
	}
	return uint64(n), nil
}

// toFloat64 将数值或数字字符串转为 float64
func toFloat64(raw any) (float64, error) {
	switch v := raw.(type) {
	case float64:
		return v, nil
	case float32:
		return float64(v), nil
	case json.Number:
		return v.Float64()
	case string:
		return strconv.ParseFloat(v, 64)
	default:
		n, err := toInt64(raw)
		return float64(n), err
	}
}

// toAnySlice 将任意 slice 或数组类型转换为 []any
func toAnySlice(raw any) ([]any, error) {
	if raw == nil {
		return []any{}, nil
	}
	if items, ok := raw.([]any); ok {
		return items, nil
	}
	rv := reflect.ValueOf(raw)
	if rv.Kind() != reflect.Slice && rv.Kind() != reflect.Array {
		return nil, fmt.Errorf("expected slice for repeated field, got %T", raw)
	}
	out := make([]any, 0, rv.Len())
	for i := 0; i < rv.Len(); i++ {
		out = append(out, rv.Index(i).Interface())
	}
	return out, nil
}

// toStringAnyMap 将字符串键 map 类型转换为 map[string]any，nil 输入返回空 map
func toStringAnyMap(raw any) (map[string]any, error) {
	if raw == nil {
		return map[string]any{}, nil
	}
	if mp, ok := raw.(map[string]any); ok {
		return mp, nil
	}
	rv := reflect.ValueOf(raw)
	if rv.Kind() != reflect.Map || rv.Type().Key().Kind() != reflect.String {
		return nil, fmt.Errorf("expected map with string keys, got %T", raw)
	}
	out := make(map[string]any, rv.Len())
	iter := rv.MapRange()
	for iter.Next() {
		out[iter.Key().String()] = iter.Value().Interface()
	}
	return out, nil
}
