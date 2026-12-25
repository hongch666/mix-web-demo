package com.hcsy.spring.rpc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.HashSet;
import java.util.Set;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.protobuf.DescriptorProtos;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;

class GrpcMessageConverterTest {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();

    @Test
    void convertsSqlQueryDtoNestedMapOfValueAndScalarFieldsBothWays() throws Exception {
        Descriptors.Descriptor sqlDto = registry.methodDescriptor(
            "/spring.sqltools.SqlToolsInternalService/ExecuteQuery").getInputType()
            .findFieldByName("body").getMessageType();
        JsonNode input = objectMapper.readTree("""
            {
              "query": "SELECT * FROM user WHERE id = $1",
              "params": {
                "s": "abc",
                "n": 42,
                "f": 3.5,
                "b": true,
                "nil": null,
                "arr": [1, "two", false],
                "obj": {"k": 1, "nested": [null, "x"]}
              }
            }
            """);

        DynamicMessage message = GrpcMessageConverter.toDynamicMessage(sqlDto, input);
        DynamicMessage parsed = DynamicMessage.parseFrom(sqlDto, message.toByteArray());
        JsonNode output = GrpcMessageConverter.toJsonNode(parsed);

        assertThat(output.get("query").asText()).isEqualTo("SELECT * FROM user WHERE id = $1");
        JsonNode params = output.get("params");
        assertThat(params.get("s").asText()).isEqualTo("abc");
        assertThat(params.get("n").isIntegralNumber()).isTrue();
        assertThat(params.get("n").intValue()).isEqualTo(42);
        assertThat(params.get("f").asDouble()).isEqualTo(3.5d);
        assertThat(params.get("b").booleanValue()).isTrue();
        assertThat(params.get("nil").isNull()).isTrue();
        assertThat(params.get("arr").size()).isEqualTo(3);
        assertThat(params.get("arr").get(1).asText()).isEqualTo("two");
        assertThat(params.get("obj").get("k").intValue()).isEqualTo(1);
        assertThat(params.get("obj").get("nested").get(0).isNull()).isTrue();
        assertThat(params.get("obj").get("nested").get(1).asText()).isEqualTo("x");
    }

    @Test
    void convertsSqlQueryResultRowsAsTwoDimensionalListValues() throws Exception {
        Descriptors.Descriptor resultType = registry.methodDescriptor(
            "/spring.sqltools.SqlToolsInternalService/ExecuteQuery").getOutputType()
            .findFieldByName("data").getMessageType();
        ObjectNode input = objectMapper.createObjectNode();
        input.put("row_count", 2);
        input.set("columns", objectMapper.createArrayNode().add("id").add("name"));
        input.set("rows", objectMapper.createArrayNode()
            .add(objectMapper.createArrayNode().add(9007199254740992L).add("alice"))
            .add(objectMapper.createArrayNode().add(0).add("bob")));

        DynamicMessage message = GrpcMessageConverter.toDynamicMessage(resultType, input);
        DynamicMessage parsed = DynamicMessage.parseFrom(resultType, message.toByteArray());
        JsonNode output = GrpcMessageConverter.toJsonNode(parsed);

        assertThat(output.get("row_count").asLong()).isEqualTo(2L);
        assertThat(output.get("columns").get(0).asText()).isEqualTo("id");
        assertThat(output.get("rows").size()).isEqualTo(2);
        assertThat(output.get("rows").get(0).get(0).asLong()).isEqualTo(9007199254740992L);
        assertThat(output.get("rows").get(0).get(1).asText()).isEqualTo("alice");
        assertThat(output.get("rows").get(1).get(0).asLong()).isZero();
    }

    @Test
    void handlesOptionalScalarPresenceAndLargeInt64Precision() throws Exception {
        Descriptors.Descriptor customDesc = buildCustomDescriptor();
        JsonNode unsetInput = objectMapper.readTree("{\"labels\":{\"k\":\"v\"}}");
        DynamicMessage unsetMsg = GrpcMessageConverter.toDynamicMessage(customDesc, unsetInput);
        Descriptors.FieldDescriptor optField = customDesc.findFieldByName("opt_count");
        assertThat(unsetMsg.hasField(optField)).isFalse();
        JsonNode unsetJson = GrpcMessageConverter.toJsonNode(unsetMsg);
        assertThat(unsetJson.has("opt_count")).isFalse();
        assertThat(unsetJson.get("labels").get("k").asText()).isEqualTo("v");

        JsonNode zeroInput = objectMapper.readTree("{\"opt_count\":0,\"opt_flag\":false}");
        DynamicMessage zeroMsg = GrpcMessageConverter.toDynamicMessage(customDesc, zeroInput);
        assertThat(zeroMsg.hasField(optField)).isTrue();
        JsonNode zeroJson = GrpcMessageConverter.toJsonNode(zeroMsg);
        assertThat(zeroJson.get("opt_count").asLong()).isZero();
        assertThat(zeroJson.get("opt_flag").booleanValue()).isFalse();

        Descriptors.FieldDescriptor nonOptField = customDesc.findFieldByName("plain_count");
        DynamicMessage defaultMsg = GrpcMessageConverter.toDynamicMessage(customDesc, objectMapper.readTree("{}"));
        assertThat(defaultMsg.hasField(nonOptField)).isFalse();
        assertThat(GrpcMessageConverter.toJsonNode(defaultMsg).get("plain_count").asLong()).isZero();

        long bigInt = 9007199254740993L;
        DynamicMessage bigMsg = GrpcMessageConverter.toDynamicMessage(customDesc,
            objectMapper.readTree("{\"plain_count\":" + bigInt + ",\"opt_count\":" + bigInt + "}"));
        DynamicMessage reparsed = DynamicMessage.parseFrom(customDesc, bigMsg.toByteArray());
        JsonNode bigJson = GrpcMessageConverter.toJsonNode(reparsed);
        assertThat(bigJson.get("plain_count").asLong()).isEqualTo(bigInt);
        assertThat(bigJson.get("opt_count").asLong()).isEqualTo(bigInt);
        assertThat(GrpcMessageConverter.toDynamicMessage(customDesc, bigJson).getField(optField))
            .isEqualTo(bigInt);
    }

    @Test
    void respectsExplicitJsonNameOverProtoFieldNameAndFallbackName() throws Exception {
        Descriptors.Descriptor customDesc = buildCustomDescriptor();
        Descriptors.FieldDescriptor customJsonField = customDesc.findFieldByName("row_count");
        assertThat(customJsonField.getJsonName()).isEqualTo("rowCount");

        DynamicMessage fromJsonName = GrpcMessageConverter.toDynamicMessage(customDesc,
            objectMapper.readTree("{\"rowCount\":77}"));
        DynamicMessage fromProtoName = GrpcMessageConverter.toDynamicMessage(customDesc,
            objectMapper.readTree("{\"row_count\":88}"));
        assertThat(fromJsonName.getField(customJsonField)).isEqualTo(77L);
        assertThat(fromProtoName.getField(customJsonField)).isEqualTo(88L);
        assertThat(GrpcMessageConverter.toJsonNode(fromJsonName).get("rowCount").asLong()).isEqualTo(77L);
        assertThat(GrpcMessageConverter.toJsonNode(fromJsonName).has("row_count")).isFalse();

        Descriptors.Descriptor mongoItem = findTopLevelMessage("SyncApiLogsDataListItem");
        Descriptors.FieldDescriptor mongoId = mongoItem.findFieldByName("mongo_id");
        DynamicMessage mongoMsg = GrpcMessageConverter.toDynamicMessage(mongoItem,
            objectMapper.readTree("{\"_id\":\"mongo-1\"}"));
        assertThat(mongoMsg.getField(mongoId)).isEqualTo("mongo-1");
        assertThat(GrpcMessageConverter.toJsonNode(mongoMsg).get("_id").asText()).isEqualTo("mongo-1");
        assertThat(GrpcMessageConverter.toJsonNode(mongoMsg).has("mongo_id")).isFalse();
    }

    @Test
    void convertsRealNestedAndRepeatedMessages() throws Exception {
        Descriptors.Descriptor batchRequest = registry.methodDescriptor(
            "/spring.user.UserInternalService/GetUsersByIds").getInputType();
        JsonNode bodyInput = objectMapper.readTree("{\"body\":{\"ids\":[3,4,5]}}");
        DynamicMessage request = GrpcMessageConverter.toDynamicMessage(batchRequest, bodyInput);
        JsonNode requestJson = GrpcMessageConverter.toJsonNode(request);
        assertThat(requestJson.get("body").get("ids").get(2).asLong()).isEqualTo(5L);

        Descriptors.Descriptor categoryResp = registry.methodDescriptor(
            "/spring.category.CategoryInternalService/GetAllCategories").getOutputType();
        JsonNode categoryData = objectMapper.readTree(
            "[{\"id\":1,\"name\":\"c\",\"sub_categories\":[{\"id\":2,\"name\":\"s\"}]}]");
        ObjectNode wrapped = objectMapper.createObjectNode();
        wrapped.set("data", categoryData);
        DynamicMessage response = GrpcMessageConverter.toDynamicMessage(categoryResp, wrapped);
        JsonNode roundTrip = GrpcMessageConverter.toJsonNode(response);
        assertThat(roundTrip.get("data").get(0).get("sub_categories").get(0).get("id").asLong())
            .isEqualTo(2L);
    }

    @Test
    void convertsStandaloneWktValueListValueAndNullKind() throws Exception {
        Descriptors.Descriptor sqlResult = registry.methodDescriptor(
            "/spring.sqltools.SqlToolsInternalService/ExecuteQuery").getOutputType()
            .findFieldByName("data").getMessageType();
        Descriptors.Descriptor listValueType = sqlResult.findFieldByName("rows").getMessageType();
        Descriptors.Descriptor valueType = listValueType.findFieldByName("values").getMessageType();

        DynamicMessage listMsg = GrpcMessageConverter.toDynamicMessage(listValueType,
            objectMapper.readTree("[1,\"a\",true,null,{\"x\":2},[3]]"));
        JsonNode listJson = GrpcMessageConverter.toJsonNode(listMsg);
        assertThat(listJson.isArray()).isTrue();
        assertThat(listJson.get(4).get("x").intValue()).isEqualTo(2);
        assertThat(listJson.get(5).get(0).intValue()).isEqualTo(3);

        DynamicMessage emptyValue = GrpcMessageConverter.toDynamicMessage(valueType,
            objectMapper.readTree("null"));
        assertThat(GrpcMessageConverter.toJsonNode(emptyValue).isNull()).isTrue();

        DynamicMessage unsetKindValue = DynamicMessage.newBuilder(valueType).build();
        assertThat(GrpcMessageConverter.toJsonNode(unsetKindValue).isNull()).isTrue();

        for (String json : new String[] {
            "9007199254740991",
            "\"text\"",
            "false",
            "{\"a\":[1,2,{\"b\":null}]}" }) {
            DynamicMessage valueMsg = GrpcMessageConverter.toDynamicMessage(valueType,
                objectMapper.readTree(json));
            JsonNode valueJson = GrpcMessageConverter.toJsonNode(valueMsg);
            assertThat(valueJson).isEqualTo(objectMapper.readTree(json));
        }
    }

    @Test
    void convertsScalarsEnumsMapEdgeCasesAndStandaloneStructWkt() throws Exception {
        Descriptors.Descriptor extended = buildExtendedScalarDescriptor();
        Descriptors.Descriptor structType = wktType("Struct");
        Descriptors.Descriptor valueType = wktType("Value");
        Descriptors.Descriptor listValueType = wktType("ListValue");

        // 非对象输入直接返回默认消息；null 输入同样返回默认实例
        assertThat(GrpcMessageConverter.toDynamicMessage(extended, objectMapper.readTree("\"str\""))
            .getAllFields()).isEmpty();
        assertThat(GrpcMessageConverter.toDynamicMessage(extended, null).getAllFields()).isEmpty();

        // 字符串形式标量与数字枚举名、未知枚举名报错
        DynamicMessage fromText = GrpcMessageConverter.toDynamicMessage(extended,
            objectMapper.readTree("{\"count\":\"12\",\"ratio\":\"1.5\",\"weight\":\"2.5\","
                + "\"flag\":\"true\",\"label\":123,\"color\":\"BLUE\",\"tags\":{\"k\":\"v\",\"nil\":null}}"));
        assertThat(fromText.getField(extended.findFieldByName("count"))).isEqualTo(12);
        assertThat((Float) fromText.getField(extended.findFieldByName("ratio"))).isEqualTo(1.5f);
        assertThat((Double) fromText.getField(extended.findFieldByName("weight"))).isEqualTo(2.5d);
        assertThat(fromText.getField(extended.findFieldByName("flag"))).isEqualTo(true);
        assertThat(fromText.getField(extended.findFieldByName("label"))).isEqualTo("123");
        JsonNode extendedJson = GrpcMessageConverter.toJsonNode(fromText);
        assertThat(extendedJson.get("color").asText()).isEqualTo("BLUE");
        assertThat(extendedJson.get("tags").get("k").asText()).isEqualTo("v");
        assertThat(extendedJson.get("tags").has("nil")).isFalse();

        // 数字枚举有效值与未知值回退按名称解析失败后抛异常
        DynamicMessage enumNum = GrpcMessageConverter.toDynamicMessage(extended,
            objectMapper.readTree("{\"color\":1}"));
        assertThat(GrpcMessageConverter.toJsonNode(enumNum).get("color").asText()).isEqualTo("GREEN");
        assertThatThrownBy(() -> GrpcMessageConverter.toDynamicMessage(extended,
            objectMapper.readTree("{\"color\":99}")))
            .isInstanceOf(IllegalArgumentException.class)
            .hasMessageContaining("未知枚举值");
        assertThatThrownBy(() -> GrpcMessageConverter.toDynamicMessage(extended,
            objectMapper.readTree("{\"color\":\"NOPE\"}")))
            .isInstanceOf(IllegalArgumentException.class);

        // map<string, Value> 允许 null 值转 NullValue 枚举，map 项为 null 时跳过
        ObjectNode valueMapJson = objectMapper.createObjectNode();
        valueMapJson.set("a", objectMapper.nullNode());
        valueMapJson.put("b", "plain");
        ObjectNode root = objectMapper.createObjectNode().put("count", 5);
        root.set("value_tags", valueMapJson);
        root.put("count", 5);
        DynamicMessage valueMapMsg = GrpcMessageConverter.toDynamicMessage(extended, root);
        JsonNode valueMapOut = GrpcMessageConverter.toJsonNode(valueMapMsg).get("valueTags");
        assertThat(valueMapOut.get("a").isNull()).isTrue();
        assertThat(valueMapOut.get("b").asText()).isEqualTo("plain");

        // google.protobuf.Value 消息字段显式传 null 时构造 NullValue
        root.set("any", objectMapper.nullNode());
        DynamicMessage withNullValueMsg = GrpcMessageConverter.toDynamicMessage(extended, root);
        assertThat(GrpcMessageConverter.toJsonNode(withNullValueMsg).get("any").isNull()).isTrue();

        // Struct / ListValue 顶层转换与非标准输入分支
        DynamicMessage structMsg = GrpcMessageConverter.toDynamicMessage(structType,
            objectMapper.readTree("{\"a\":[1,2.5,3.75],\"b\":\"x\",\"c\":null}"));
        JsonNode structOut = GrpcMessageConverter.toJsonNode(structMsg);
        assertThat(structOut.get("a").size()).isEqualTo(3);
        assertThat(GrpcMessageConverter.toDynamicMessage(structType, objectMapper.readTree("[1]"))
            .getAllFields()).isEmpty();
        assertThat(GrpcMessageConverter.toDynamicMessage(structType, null).getAllFields()).isEmpty();
        assertThat(GrpcMessageConverter.toDynamicMessage(listValueType, objectMapper.readTree("{}")).getAllFields())
            .isEmpty();
        assertThat(GrpcMessageConverter.toJsonNode(
            GrpcMessageConverter.toDynamicMessage(valueType, objectMapper.getNodeFactory().missingNode()))
            .isNull()).isTrue();

        // numberValueToJson 大整数与非整数/无穷小分支
        assertThat(GrpcMessageConverter.toJsonNode(GrpcMessageConverter.toDynamicMessage(valueType,
            objectMapper.readTree("2147483648"))).asLong()).isEqualTo(2147483648L);
        assertThat(GrpcMessageConverter.toJsonNode(GrpcMessageConverter.toDynamicMessage(valueType,
            objectMapper.readTree("1e100"))).asDouble()).isEqualTo(1e100d);
        assertThat(GrpcMessageConverter.toJsonNode(GrpcMessageConverter.toDynamicMessage(valueType,
            objectMapper.readTree("1.25"))).asDouble()).isEqualTo(1.25d);
    }

    private Descriptors.Descriptor findTopLevelMessage(String messageName) {
        for (String path : registry.allRpcPaths()) {
            for (Descriptors.Descriptor messageType : registry.methodDescriptor(path)
                .getInputType().getFile().getMessageTypes()) {
                if (messageType.getName().equals(messageName)) {
                    return messageType;
                }
            }
        }
        throw new IllegalStateException("未找到测试消息: " + messageName);
    }

    private Descriptors.Descriptor wktType(String name) throws Exception {
        Set<Descriptors.FileDescriptor> visited = new HashSet<>();
        for (String path : registry.allRpcPaths()) {
            Descriptors.Descriptor found = findWktInFile(registry.methodDescriptor(path).getInputType().getFile(), name,
                visited);
            if (found != null) {
                return found;
            }
        }
        throw new IllegalStateException("未找到 WKT 类型: " + name);
    }

    private Descriptors.Descriptor findWktInFile(Descriptors.FileDescriptor file, String name,
        Set<Descriptors.FileDescriptor> visited) {
        if (!visited.add(file)) {
            return null;
        }
        if (file.getPackage().equals("google.protobuf")) {
            Descriptors.Descriptor found = file.findMessageTypeByName(name);
            if (found != null) {
                return found;
            }
        }
        for (Descriptors.FileDescriptor dep : file.getDependencies()) {
            Descriptors.Descriptor found = findWktInFile(dep, name, visited);
            if (found != null) {
                return found;
            }
        }
        return null;
    }

    private Descriptors.Descriptor buildExtendedScalarDescriptor() throws Exception {
        Descriptors.FileDescriptor structFile = wktType("Value").getFile();
        DescriptorProtos.EnumDescriptorProto colorEnum = DescriptorProtos.EnumDescriptorProto.newBuilder()
            .setName("Color")
            .addValue(DescriptorProtos.EnumValueDescriptorProto.newBuilder().setName("RED").setNumber(0))
            .addValue(DescriptorProtos.EnumValueDescriptorProto.newBuilder().setName("GREEN").setNumber(1))
            .addValue(DescriptorProtos.EnumValueDescriptorProto.newBuilder().setName("BLUE").setNumber(2))
            .build();
        DescriptorProtos.DescriptorProto tagsEntry = mapEntryProto("TagsEntry",
            DescriptorProtos.FieldDescriptorProto.Type.TYPE_STRING, null);
        DescriptorProtos.DescriptorProto valueTagsEntry = mapEntryProto("ValueTagsEntry",
            DescriptorProtos.FieldDescriptorProto.Type.TYPE_MESSAGE, ".google.protobuf.Value");
        DescriptorProtos.DescriptorProto.Builder mb = DescriptorProtos.DescriptorProto.newBuilder()
            .setName("ExtendedSample")
            .addField(simpleField("count", 1, DescriptorProtos.FieldDescriptorProto.Type.TYPE_INT32, null))
            .addField(simpleField("ratio", 2, DescriptorProtos.FieldDescriptorProto.Type.TYPE_FLOAT, null))
            .addField(simpleField("weight", 3, DescriptorProtos.FieldDescriptorProto.Type.TYPE_DOUBLE, null))
            .addField(simpleField("flag", 4, DescriptorProtos.FieldDescriptorProto.Type.TYPE_BOOL, null))
            .addField(simpleField("label", 5, DescriptorProtos.FieldDescriptorProto.Type.TYPE_STRING, null))
            .addField(simpleField("color", 6, DescriptorProtos.FieldDescriptorProto.Type.TYPE_ENUM,
                ".custom.ext.ExtendedSample.Color"))
            .addField(mapField("tags", 7, ".custom.ext.ExtendedSample.TagsEntry"))
            .addField(mapField("value_tags", 8, ".custom.ext.ExtendedSample.ValueTagsEntry"))
            .addField(simpleField("any", 9, DescriptorProtos.FieldDescriptorProto.Type.TYPE_MESSAGE,
                ".google.protobuf.Value"))
            .addNestedType(tagsEntry)
            .addNestedType(valueTagsEntry)
            .addEnumType(colorEnum);
        DescriptorProtos.FileDescriptorProto file = DescriptorProtos.FileDescriptorProto.newBuilder()
            .setName("custom_extended_sample.proto").setPackage("custom.ext").setSyntax("proto3")
            .addDependency("google/protobuf/struct.proto")
            .addMessageType(mb).build();
        return Descriptors.FileDescriptor.buildFrom(file, new Descriptors.FileDescriptor[] { structFile })
            .findMessageTypeByName("ExtendedSample");
    }

    private DescriptorProtos.FieldDescriptorProto mapField(String name, int number, String typeName) {
        return DescriptorProtos.FieldDescriptorProto.newBuilder().setName(name).setNumber(number)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_MESSAGE)
            .setLabel(DescriptorProtos.FieldDescriptorProto.Label.LABEL_REPEATED)
            .setTypeName(typeName).build();
    }

    private DescriptorProtos.DescriptorProto mapEntryProto(String name,
        DescriptorProtos.FieldDescriptorProto.Type valueType, String valueTypeName) {
        DescriptorProtos.FieldDescriptorProto.Builder value = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("value").setNumber(2).setType(valueType);
        if (valueTypeName != null) {
            value.setTypeName(valueTypeName);
        }
        return DescriptorProtos.DescriptorProto.newBuilder().setName(name)
            .setOptions(DescriptorProtos.MessageOptions.newBuilder().setMapEntry(true))
            .addField(DescriptorProtos.FieldDescriptorProto.newBuilder().setName("key").setNumber(1)
                .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_STRING))
            .addField(value)
            .build();
    }

    private DescriptorProtos.FieldDescriptorProto simpleField(String name, int number,
        DescriptorProtos.FieldDescriptorProto.Type type, String typeName) {
        DescriptorProtos.FieldDescriptorProto.Builder builder = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName(name).setNumber(number).setType(type);
        if (typeName != null) {
            builder.setTypeName(typeName);
        }
        return builder.build();
    }

    private Descriptors.Descriptor buildCustomDescriptor() throws Exception {
        DescriptorProtos.FieldDescriptorProto optCount = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("opt_count").setJsonName("opt_count").setNumber(1)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_INT64)
            .setProto3Optional(true).setOneofIndex(0).build();
        DescriptorProtos.FieldDescriptorProto optFlag = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("opt_flag").setJsonName("opt_flag").setNumber(2)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_BOOL)
            .setProto3Optional(true).setOneofIndex(1).build();
        DescriptorProtos.FieldDescriptorProto plainCount = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("plain_count").setJsonName("plain_count").setNumber(3)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_INT64).build();
        DescriptorProtos.FieldDescriptorProto rowCount = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("row_count").setNumber(4)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_INT64)
            .setJsonName("rowCount").build();
        DescriptorProtos.FieldDescriptorProto labels = DescriptorProtos.FieldDescriptorProto.newBuilder()
            .setName("labels").setNumber(5)
            .setLabel(DescriptorProtos.FieldDescriptorProto.Label.LABEL_REPEATED)
            .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_MESSAGE)
            .setTypeName(".custom.ConverterSample.LabelsEntry").build();
        DescriptorProtos.DescriptorProto labelsEntry = DescriptorProtos.DescriptorProto.newBuilder()
            .setName("LabelsEntry")
            .setOptions(DescriptorProtos.MessageOptions.newBuilder().setMapEntry(true))
            .addField(DescriptorProtos.FieldDescriptorProto.newBuilder().setName("key").setNumber(1)
                .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_STRING))
            .addField(DescriptorProtos.FieldDescriptorProto.newBuilder().setName("value").setNumber(2)
                .setType(DescriptorProtos.FieldDescriptorProto.Type.TYPE_STRING))
            .build();
        DescriptorProtos.DescriptorProto message = DescriptorProtos.DescriptorProto.newBuilder()
            .setName("ConverterSample")
            .addField(optCount).addField(optFlag).addField(plainCount).addField(rowCount).addField(labels)
            .addNestedType(labelsEntry)
            .addOneofDecl(DescriptorProtos.OneofDescriptorProto.newBuilder().setName("_opt_count"))
            .addOneofDecl(DescriptorProtos.OneofDescriptorProto.newBuilder().setName("_opt_flag"))
            .build();
        DescriptorProtos.FileDescriptorProto file = DescriptorProtos.FileDescriptorProto.newBuilder()
            .setName("custom_converter_sample.proto").setPackage("custom").setSyntax("proto3")
            .addMessageType(message).build();
        return Descriptors.FileDescriptor.buildFrom(file, new Descriptors.FileDescriptor[0])
            .findMessageTypeByName("ConverterSample");
    }
}
