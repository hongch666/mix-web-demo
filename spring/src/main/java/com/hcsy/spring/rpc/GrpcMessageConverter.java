package com.hcsy.spring.rpc;

import java.util.List;
import java.util.Map;

import com.hcsy.spring.common.constants.Messages;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.NullNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.protobuf.Descriptors;
import com.google.protobuf.Descriptors.FieldDescriptor.JavaType;
import com.google.protobuf.DynamicMessage;
import com.google.protobuf.Message;

/**
 * 基于 protobuf 描述符在 DynamicMessage 与 Jackson JsonNode 之间递归双向转换并支持 Well-Known Types
 */
public final class GrpcMessageConverter {

    private static final String VALUE_FULL_NAME = "google.protobuf.Value";
    private static final String LIST_VALUE_FULL_NAME = "google.protobuf.ListValue";
    private static final String STRUCT_FULL_NAME = "google.protobuf.Struct";
    private static final String KEY_FIELD = "key";
    private static final String VALUE_FIELD = "value";
    private static final JsonNodeFactory FACTORY = JsonNodeFactory.instance;

    /** 禁止实例化工具类 */
    private GrpcMessageConverter() {
    }

    /**
     * 将 protobuf Message 按描述符字段转为 JsonNode，键名优先使用 jsonName 并处理 Value/Struct/ListValue
     */
    public static JsonNode toJsonNode(Message message) {
        String fullName = message.getDescriptorForType().getFullName();
        if (VALUE_FULL_NAME.equals(fullName)) {
            return valueToJson(message);
        }
        if (LIST_VALUE_FULL_NAME.equals(fullName)) {
            return listValueToJson(message);
        }
        if (STRUCT_FULL_NAME.equals(fullName)) {
            return structToJson(message);
        }
        ObjectNode result = FACTORY.objectNode();
        for (Descriptors.FieldDescriptor field : message.getDescriptorForType().getFields()) {
            if (field.isMapField()) {
                result.set(field.getJsonName(), mapToJson(message, field));
                continue;
            }
            if (field.isRepeated()) {
                ArrayNode array = FACTORY.arrayNode();
                for (Object item : (List<?>) message.getField(field)) {
                    array.add(singleToJson(field, item));
                }
                result.set(field.getJsonName(), array);
                continue;
            }
            if (field.hasPresence() && !message.hasField(field)) {
                continue;
            }
            result.set(field.getJsonName(), singleToJson(field, message.getField(field)));
        }
        return result;
    }

    /**
     * 将 JsonNode 按目标描述符构建为 DynamicMessage，兼容 jsonName 与 proto 字段名两种输入键
     */
    public static DynamicMessage toDynamicMessage(Descriptors.Descriptor descriptor, JsonNode node) {
        String fullName = descriptor.getFullName();
        if (VALUE_FULL_NAME.equals(fullName)) {
            return valueFromJson(descriptor, node);
        }
        if (LIST_VALUE_FULL_NAME.equals(fullName)) {
            return listValueFromJson(descriptor, node);
        }
        if (STRUCT_FULL_NAME.equals(fullName)) {
            return structFromJson(descriptor, node);
        }
        DynamicMessage.Builder builder = DynamicMessage.newBuilder(descriptor);
        if (node == null || !node.isObject()) {
            return builder.build();
        }
        for (Descriptors.FieldDescriptor field : descriptor.getFields()) {
            JsonNode valueNode = findFieldNode(node, field);
            if (field.isMapField()) {
                if (valueNode != null && valueNode.isObject()) {
                    addMapEntries(builder, field, valueNode);
                }
                continue;
            }
            if (field.isRepeated()) {
                if (valueNode != null && valueNode.isArray()) {
                    for (JsonNode item : valueNode) {
                        if (!item.isNull()) {
                            builder.addRepeatedField(field, singleFromJson(field, item));
                        }
                    }
                }
                continue;
            }
            if (valueNode == null) {
                continue;
            }
            if (valueNode.isNull()) {
                if (field.getJavaType() == JavaType.MESSAGE
                    && VALUE_FULL_NAME.equals(field.getMessageType().getFullName())) {
                    builder.setField(field, valueFromJson(field.getMessageType(), valueNode));
                }
                continue;
            }
            builder.setField(field, singleFromJson(field, valueNode));
        }
        return builder.build();
    }

    private static JsonNode valueToJson(Message message) {
        for (Descriptors.FieldDescriptor field : message.getDescriptorForType().getFields()) {
            if (!message.hasField(field)) {
                continue;
            }
            Object value = message.getField(field);
            return switch (field.getName()) {
                case "number_value" -> numberValueToJson(((Number) value).doubleValue());
                case "string_value" -> FACTORY.textNode((String) value);
                case "bool_value" -> FACTORY.booleanNode((Boolean) value);
                case "struct_value", "list_value" -> toJsonNode((Message) value);
                default -> NullNode.getInstance();
            };
        }
        return NullNode.getInstance();
    }

    private static JsonNode numberValueToJson(double value) {
        if (!Double.isInfinite(value) && !Double.isNaN(value) && value == Math.rint(value)) {
            if (value >= Integer.MIN_VALUE && value <= Integer.MAX_VALUE) {
                return FACTORY.numberNode((int) value);
            }
            if (value >= Long.MIN_VALUE && value <= Long.MAX_VALUE) {
                return FACTORY.numberNode((long) value);
            }
        }
        return FACTORY.numberNode(value);
    }

    private static JsonNode listValueToJson(Message message) {
        Descriptors.FieldDescriptor valuesField = message.getDescriptorForType().findFieldByName("values");
        ArrayNode array = FACTORY.arrayNode();
        for (Object item : (List<?>) message.getField(valuesField)) {
            array.add(toJsonNode((Message) item));
        }
        return array;
    }

    private static JsonNode structToJson(Message message) {
        Descriptors.FieldDescriptor fieldsField = message.getDescriptorForType().findFieldByName("fields");
        return mapToJson(message, fieldsField);
    }

    private static ObjectNode mapToJson(Message message, Descriptors.FieldDescriptor mapField) {
        ObjectNode object = FACTORY.objectNode();
        Descriptors.Descriptor entryType = mapField.getMessageType();
        Descriptors.FieldDescriptor keyField = entryType.findFieldByName(KEY_FIELD);
        Descriptors.FieldDescriptor valueField = entryType.findFieldByName(VALUE_FIELD);
        for (Object entryObj : (List<?>) message.getField(mapField)) {
            Message entry = (Message) entryObj;
            String key = String.valueOf(entry.getField(keyField));
            Object value = entry.getField(valueField);
            object.set(key, singleToJson(valueField, value));
        }
        return object;
    }

    private static JsonNode singleToJson(Descriptors.FieldDescriptor field, Object value) {
        if (value instanceof Message subMessage) {
            return toJsonNode(subMessage);
        }
        return switch (field.getJavaType()) {
            case INT -> FACTORY.numberNode(((Number) value).intValue());
            case LONG -> FACTORY.numberNode(((Number) value).longValue());
            case FLOAT -> FACTORY.numberNode(((Number) value).floatValue());
            case DOUBLE -> FACTORY.numberNode(((Number) value).doubleValue());
            case BOOLEAN -> FACTORY.booleanNode((Boolean) value);
            case STRING -> FACTORY.textNode(String.valueOf(value));
            case ENUM -> FACTORY.textNode(((Descriptors.EnumValueDescriptor) value).getName());
            default -> FACTORY.textNode(String.valueOf(value));
        };
    }

    private static DynamicMessage valueFromJson(Descriptors.Descriptor valueType, JsonNode node) {
        DynamicMessage.Builder builder = DynamicMessage.newBuilder(valueType);
        if (node == null || node.isNull()) {
            Descriptors.FieldDescriptor nullField = valueType.findFieldByName("null_value");
            builder.setField(nullField, nullField.getEnumType().findValueByNumber(0));
            return builder.build();
        }
        if (node.isBoolean()) {
            builder.setField(valueType.findFieldByName("bool_value"), node.booleanValue());
        } else if (node.isNumber()) {
            builder.setField(valueType.findFieldByName("number_value"), node.doubleValue());
        } else if (node.isTextual()) {
            builder.setField(valueType.findFieldByName("string_value"), node.textValue());
        } else if (node.isArray()) {
            Descriptors.FieldDescriptor listField = valueType.findFieldByName("list_value");
            builder.setField(listField, listValueFromJson(listField.getMessageType(), node));
        } else if (node.isObject()) {
            Descriptors.FieldDescriptor structField = valueType.findFieldByName("struct_value");
            builder.setField(structField, structFromJson(structField.getMessageType(), node));
        } else {
            Descriptors.FieldDescriptor nullField = valueType.findFieldByName("null_value");
            builder.setField(nullField, nullField.getEnumType().findValueByNumber(0));
        }
        return builder.build();
    }

    private static DynamicMessage listValueFromJson(Descriptors.Descriptor listValueType, JsonNode node) {
        DynamicMessage.Builder builder = DynamicMessage.newBuilder(listValueType);
        Descriptors.FieldDescriptor valuesField = listValueType.findFieldByName("values");
        if (node != null && node.isArray()) {
            for (JsonNode item : node) {
                builder.addRepeatedField(valuesField, valueFromJson(valuesField.getMessageType(), item));
            }
        }
        return builder.build();
    }

    private static DynamicMessage structFromJson(Descriptors.Descriptor structType, JsonNode node) {
        DynamicMessage.Builder builder = DynamicMessage.newBuilder(structType);
        Descriptors.FieldDescriptor fieldsField = structType.findFieldByName("fields");
        if (node != null && node.isObject()) {
            addMapEntries(builder, fieldsField, node);
        }
        return builder.build();
    }

    private static void addMapEntries(DynamicMessage.Builder builder, Descriptors.FieldDescriptor mapField,
        JsonNode objectNode) {
        Descriptors.Descriptor entryType = mapField.getMessageType();
        Descriptors.FieldDescriptor keyField = entryType.findFieldByName(KEY_FIELD);
        Descriptors.FieldDescriptor valueField = entryType.findFieldByName(VALUE_FIELD);
        for (Map.Entry<String, JsonNode> entry : objectNode.properties()) {
            JsonNode item = entry.getValue();
            if (item == null || (item.isNull() && valueField.getJavaType() != JavaType.MESSAGE)) {
                continue;
            }
            DynamicMessage entryMessage = DynamicMessage.newBuilder(entryType)
                .setField(keyField, entry.getKey())
                .setField(valueField, singleFromJson(valueField, item))
                .build();
            builder.addRepeatedField(mapField, entryMessage);
        }
    }

    private static Object singleFromJson(Descriptors.FieldDescriptor field, JsonNode node) {
        if (field.getJavaType() == JavaType.MESSAGE) {
            return toDynamicMessage(field.getMessageType(), node);
        }
        return scalarFromJson(field, node);
    }

    private static Object scalarFromJson(Descriptors.FieldDescriptor field, JsonNode node) {
        return switch (field.getJavaType()) {
            case INT -> node.isNumber() ? node.intValue() : Integer.parseInt(node.asText().trim());
            case LONG -> node.isNumber() ? node.longValue() : Long.parseLong(node.asText().trim());
            case FLOAT -> node.isNumber() ? node.floatValue() : Float.parseFloat(node.asText().trim());
            case DOUBLE -> node.isNumber() ? node.doubleValue() : Double.parseDouble(node.asText().trim());
            case BOOLEAN -> node.isBoolean() ? node.booleanValue() : Boolean.parseBoolean(node.asText().trim());
            case STRING -> node.isTextual() ? node.textValue() : node.asText();
            case ENUM -> enumFromJson(field, node);
            default ->
                throw new IllegalArgumentException(Messages.GRPC_FIELD_TYPE_UNSUPPORTED_PREFIX + field.getFullName());
        };
    }

    private static Descriptors.EnumValueDescriptor enumFromJson(Descriptors.FieldDescriptor field, JsonNode node) {
        if (node.isNumber()) {
            Descriptors.EnumValueDescriptor value = field.getEnumType().findValueByNumber(node.intValue());
            if (value != null) {
                return value;
            }
        }
        Descriptors.EnumValueDescriptor value = field.getEnumType().findValueByName(node.asText());
        if (value != null) {
            return value;
        }
        throw new IllegalArgumentException(
            Messages.GRPC_ENUM_VALUE_UNKNOWN_PREFIX + node.asText() + " for " + field.getFullName());
    }

    private static JsonNode findFieldNode(JsonNode node, Descriptors.FieldDescriptor field) {
        JsonNode value = node.get(field.getJsonName());
        return value != null ? value : node.get(field.getName());
    }
}
