package com.hcsy.spring.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.lang.reflect.Method;
import java.lang.reflect.Type;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.openapitools.jackson.nullable.JsonNullable;
import org.springframework.web.method.HandlerMethod;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.config.properties.ServerProperties;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;

import com.fasterxml.jackson.core.type.TypeReference;
import io.swagger.v3.core.converter.AnnotatedType;
import io.swagger.v3.core.converter.ModelConverter;
import io.swagger.v3.core.converter.ModelConverterContext;
import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.Operation;
import io.swagger.v3.oas.models.PathItem;
import io.swagger.v3.oas.models.Paths;
import io.swagger.v3.oas.models.examples.Example;
import io.swagger.v3.oas.models.media.ArraySchema;
import io.swagger.v3.oas.models.media.ComposedSchema;
import io.swagger.v3.oas.models.media.Content;
import io.swagger.v3.oas.models.media.MapSchema;
import io.swagger.v3.oas.models.media.MediaType;
import io.swagger.v3.oas.models.media.Schema;
import io.swagger.v3.oas.models.parameters.Parameter;
import io.swagger.v3.oas.models.parameters.RequestBody;
import io.swagger.v3.oas.models.responses.ApiResponse;
import io.swagger.v3.oas.models.responses.ApiResponses;
import io.swagger.v3.oas.models.servers.Server;
import reactor.core.publisher.Mono;

class SwaggerConfigTest {

    @TempDir
    Path gatewayBlocklistDir;

    private SwaggerConfig config;

    @BeforeEach
    void setUp() {
        config = new SwaggerConfig(new ServerProperties("prod", 9090, "127.0.0.1")) {
            @Override
            List<Path> gatewayBlocklistCandidates() {
                return List.of(gatewayBlocklistDir.resolve("gateway-blocklist.json"));
            }
        };
    }

    @Test
    @DisplayName("按配置端口生成 OpenAPI 基础信息与服务地址")
    void customOpenApiUsesConfiguredServer() {
        OpenAPI openApi = config.customOpenAPI();

        assertThat(openApi.getInfo().getTitle()).isNotBlank();
        assertThat(openApi.getInfo().getVersion()).isNotBlank();
        assertThat(openApi.getServers()).extracting(Server::getUrl).containsExactly("http://localhost:9090");
    }

    @Test
    @DisplayName("JsonNullable 字段按内部实际类型交给上下文解析")
    void jsonNullableModelConverterResolvesContainedType() throws Exception {
        ModelConverter converter = config.jsonNullableModelConverter();
        ModelConverterContext context = mock(ModelConverterContext.class);
        Schema<?> resolved = new Schema<>().type("string");
        when(context.resolve(any(AnnotatedType.class))).thenReturn(resolved);

        Type type = new TypeReference<JsonNullable<String>>() {
        }.getType();
        Schema<?> result = converter.resolve(new AnnotatedType().type(type), context, emptyChain());

        assertThat(result).isSameAs(resolved);
        verify(context).resolve(any(AnnotatedType.class));
    }

    @Test
    @DisplayName("非 JsonNullable 类型继续交给后续转换器处理")
    void jsonNullableModelConverterDelegatesOtherTypes() {
        ModelConverter converter = config.jsonNullableModelConverter();
        Schema<?> delegated = new Schema<>().type("integer");

        Schema<?> result = converter.resolve(new AnnotatedType().type(String.class),
            mock(ModelConverterContext.class), singleChain(delegated));

        assertThat(result).isSameAs(delegated);
    }

    @Test
    @DisplayName("类型缺失且没有后续转换器时返回空")
    void jsonNullableModelConverterHandlesMissingTypeWithoutChain() {
        ModelConverter converter = config.jsonNullableModelConverter();

        Schema<?> result = converter.resolve(new AnnotatedType(), mock(ModelConverterContext.class), emptyChain());

        assertThat(result).isNull();
    }

    @Test
    @DisplayName("缺省 JsonNullable 泛型参数时继续交给后续转换器")
    void jsonNullableModelConverterDelegatesRawNullableType() {
        ModelConverter converter = config.jsonNullableModelConverter();
        Schema<?> delegated = new Schema<>().type("object");

        Schema<?> result = converter.resolve(new AnnotatedType().type(JsonNullable.class),
            mock(ModelConverterContext.class), singleChain(delegated));

        assertThat(result).isSameAs(delegated);
    }

    @Test
    @DisplayName("方法上的业务错误码与权限注解追加对应错误响应")
    void errorResponseCustomizerAddsAnnotatedErrorsAndForbidden() throws Exception {
        HandlerMethod handlerMethod = handlerMethod(new AnnotatedHandler(), "annotated");
        Operation operation = new Operation();

        Operation customized = config.errorResponseCustomizer().customize(operation, handlerMethod);

        ApiResponses responses = customized.getResponses();
        assertThat(responses).containsKeys("404", "409", "403");
        assertThat(responses.get("404").getDescription()).isEqualTo("资源不存在");
        assertThat(responses.get("409").getDescription()).isEqualTo("状态冲突");
        assertThat(responses.get("403").getDescription()).isEqualTo(Messages.FORBIDDEN_DESCRIPTION);
        assertThat(responses.get("404").getContent().get("application/json").getSchema().get$ref())
            .isEqualTo("#/components/schemas/ErrorResponse");
    }

    @Test
    @DisplayName("类上的业务错误码与权限注解同样生效并保留已声明响应")
    void errorResponseCustomizerUsesTypeAnnotationsAndKeepsExistingResponse() throws Exception {
        Operation operation = new Operation();
        ApiResponses existing = new ApiResponses();
        existing.addApiResponse("409", new ApiResponse().description("已有冲突"));
        operation.setResponses(existing);
        existing.addApiResponse("200", new ApiResponse().description("ok"));

        Operation customized = config.errorResponseCustomizer().customize(operation,
            handlerMethod(new ClassAnnotatedHandler(), "plain"));

        assertThat(customized.getResponses().get("409").getDescription()).isEqualTo("已有冲突");
        assertThat(customized.getResponses().get("409").getContent()).isNull();
        assertThat(customized.getResponses()).doesNotContainKey("403");
        assertThat(customized.getResponses().get("200").getDescription()).isEqualTo("ok");
    }

    @Test
    @DisplayName("无错误注解且空响应表时初始化为空响应集合")
    void errorResponseCustomizerInitializesEmptyResponses() throws Exception {
        Operation operation = new Operation();

        Operation customized = config.errorResponseCustomizer().customize(operation,
            handlerMethod(new PlainHandler(), "plain"));

        assertThat(customized.getResponses()).isNotNull();
        assertThat(customized.getResponses()).isEmpty();
    }

    @Test
    @DisplayName("下划线定制器转换 schema、参数、示例、响应并补充错误响应与网关拦截描述")
    void snakeCaseCustomizerTransformsDocument() throws IOException {
        Files.writeString(gatewayBlocklistDir.resolve("gateway-blocklist.json"),
            "{\"uris\": [\"/articles/internal/*\"]}");
        verifySnakeCaseDocument();
    }

    @Test
    @DisplayName("临时目录无黑名单文件时保留原有 403 描述且不注入网关描述")
    void snakeCaseCustomizerWithoutBlocklistKeepsOriginalForbidden() {
        OpenAPI openApi = buildFullDocument();

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        Operation operation = openApi.getPaths().get("/articles/internal/list").getGet();
        assertThat(operation.getResponses().get("403").getDescription()).isEqualTo("旧描述");
    }

    @Test
    @DisplayName("路径模板占位符转为下划线并与路径参数名保持一致")
    void snakeCaseCustomizerTransformsPathTemplatePlaceholders() {
        Operation operation = new Operation();
        operation.setParameters(new ArrayList<>(List.of(
            new Parameter().name("userId").in("path").required(true))));
        operation.setResponses(new ApiResponses());
        Paths paths = new Paths();
        paths.addPathItem("/comments/internal/statistics/user/{userId}", new PathItem().get(operation));
        OpenAPI openApi = new OpenAPI().paths(paths);

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        PathItem transformed = openApi.getPaths().get("/comments/internal/statistics/user/{user_id}");
        assertThat(transformed).isNotNull();
        assertThat(transformed.getGet().getParameters().get(0).getName()).isEqualTo("user_id");
        assertThat(openApi.getPaths().containsKey("/comments/internal/statistics/user/{userId}")).isFalse();
    }

    private void verifySnakeCaseDocument() {
        OpenAPI openApi = buildFullDocument();

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        // 组合 schema 的属性、必填项与示例均转为下划线
        Schema<?> article = openApi.getComponents().getSchemas().get("ArticleVO");
        assertThat(article.getProperties().keySet()).contains("user_name");
        assertThat(article.getRequired()).containsExactly("user_name");
        assertThat(article.getExample()).isInstanceOf(Map.class);
        assertThat(((Map<?, ?>) article.getExample()).keySet().contains("first_name")).isTrue();
        assertThat(((Map<?, ?>) article.getDefault()).keySet().contains("default_key")).isTrue();

        // 数组、Map、组合与 not schema 递归转换
        ArraySchema arraySchema = (ArraySchema) article.getProperties().get("tags");
        assertThat(arraySchema.getItems().getProperties().keySet()).contains("tag_name");
        MapSchema mapSchema = (MapSchema) article.getProperties().get("extra_map");
        assertThat(((Schema<?>) mapSchema.getAdditionalProperties()).getProperties().keySet()).contains("map_key");
        ComposedSchema composed = (ComposedSchema) article.getProperties().get("composed");
        assertThat(composed.getAllOf().get(0).getProperties().keySet()).contains("all_key");
        assertThat(composed.getAnyOf().get(0).getProperties().keySet()).contains("any_key");
        assertThat(composed.getOneOf().get(0).getProperties().keySet()).contains("one_key");
        assertThat(article.getProperties().get("not_schema").getNot().getProperties().keySet()).contains("not_key");

        // Void 数据 schema 归一为 null 类型，非空对象保持原样
        Schema<?> resultVoid = openApi.getComponents().getSchemas().get("ResultVoid");
        assertThat(resultVoid.getProperties().get("data").getType()).isEqualTo("null");
        Schema<?> nonEmpty = openApi.getComponents().getSchemas().get("ResultNonEmptyVoid");
        assertThat(nonEmpty.getProperties().get("data").getType()).isEqualTo("object");

        // 公共错误响应：400/401/500 注入且已存在的 404 只补错误体，非错误状态不补
        Operation operation = openApi.getPaths().get("/articles/internal/list").getGet();
        assertThat(operation.getResponses().keySet()).contains("400", "401", "500", "403", "404", "default",
            "399", "600");
        assertThat(operation.getResponses().get("403").getDescription())
            .isEqualTo(Messages.GATEWAY_FORBIDDEN_DESCRIPTION);
        assertThat(operation.getResponses().get("404").getContent()).isNotNull();
        assertThat(operation.getResponses().get("default").getContent()).isNull();
        assertThat(operation.getResponses().get("399").getContent()).isNull();
        assertThat(operation.getResponses().get("600").getContent()).isNull();

        // 参数名、参数 schema 与示例转换为下划线
        Parameter parameter = operation.getParameters().get(0);
        assertThat(parameter.getName()).isEqualTo("user_id");
        assertThat(parameter.getSchema().getProperties().keySet()).contains("param_key");
        assertThat(((Map<?, ?>) parameter.getExample()).keySet().contains("example_key")).isTrue();
        assertThat(((Map<?, ?>) parameter.getExamples().get("sample").getValue()).keySet()
            .contains("sample_key")).isTrue();

        // 请求体与响应体 schema、示例递归转换
        MediaType requestMedia = operation.getRequestBody().getContent().get("application/json");
        assertThat(requestMedia.getSchema().getProperties().keySet()).contains("body_key");
        assertThat(((Map<?, ?>) requestMedia.getExample()).keySet().contains("body_example")).isTrue();
        assertThat(((Map<?, ?>) requestMedia.getExamples().get("request").getValue()).keySet()
            .contains("request_key")).isTrue();
        MediaType responseMedia = operation.getResponses().get("200").getContent().get("application/json");
        assertThat(responseMedia.getSchema().getProperties().keySet()).contains("response_key");
        assertThat(((Map<?, ?>) responseMedia.getExample()).keySet().contains("response_example")).isTrue();
        assertThat(((Map<?, ?>) responseMedia.getExamples().get("response").getValue()).keySet()
            .contains("response_example_key")).isTrue();

        // 未命中黑名单的路径仅补通用错误响应
        Operation plain = openApi.getPaths().get("/plain").getGet();
        assertThat(plain.getResponses()).doesNotContainKey("403");
        assertThat(plain.getResponses().keySet()).contains("400", "401", "500");
    }

    @Test
    @DisplayName("空组件与空路径时定制器安全跳过")
    void snakeCaseCustomizerHandlesEmptyDocument() {
        OpenAPI empty = new OpenAPI();
        config.snakeCaseOpenApiCustomizer().customise(empty);

        OpenAPI emptyPaths = new OpenAPI().components(new Components()).paths(new Paths());
        config.snakeCaseOpenApiCustomizer().customise(emptyPaths);

        OpenAPI nullSchemaMaps = new OpenAPI()
            .components(new Components().schemas(new HashMap<>()))
            .paths(new Paths());
        config.snakeCaseOpenApiCustomizer().customise(nullSchemaMaps);

        assertThat(empty.getPaths()).isNull();
    }

    @Test
    @DisplayName("可空 schema 处理覆盖各类组合与跳过分支")
    void markNullablePropertiesCoversSchemaVariants() {
        Map<String, Schema> schemas = new LinkedHashMap<>();
        Schema<?> nullable = baseNullableSchema();
        schemas.put("NullableVO", nullable);
        schemas.putAll(nullableTopLevelSchemas());

        OpenAPI openApi = new OpenAPI()
            .components(new Components().schemas(schemas))
            .paths(new Paths());

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        Schema<?> untouched = (Schema<?>) nullable.getProperties().get("required_field");
        assertThat(untouched.getTypes() == null || !untouched.getTypes().contains("null")).isTrue();
        Schema<?> referenced = (Schema<?>) nullable.getProperties().get("ref_field");
        assertThat(referenced.getTypes() == null).isTrue();
        Schema<?> typed = (Schema<?>) nullable.getProperties().get("typed_field");
        assertThat(typed.getTypes()).contains("string", "null");
        Schema<?> nullTyped = (Schema<?>) nullable.getProperties().get("untyped_field");
        assertThat(nullTyped.getTypes() == null).isTrue();
        Schema<?> alreadyNullable = (Schema<?>) nullable.getProperties().get("already_nullable");
        assertThat(alreadyNullable.getTypes()).containsOnlyOnce("null");

        ArraySchema array = (ArraySchema) schemas.get("ArrayTop");
        assertThat(((Schema<?>) (Object) array.getItems().getProperties().get("item_key")).getTypes())
            .contains("null");
        ArraySchema emptyArray = (ArraySchema) schemas.get("EmptyArray");
        assertThat(emptyArray.getItems()).isNull();

        MapSchema map = (MapSchema) schemas.get("MapTop");
        assertThat(((Schema<?>) (Object) ((Schema<?>) map.getAdditionalProperties()).getProperties()
            .get("additional_key")).getTypes()).contains("null");
        MapSchema emptyMap = (MapSchema) schemas.get("EmptyMap");
        assertThat(emptyMap.getAdditionalProperties()).isEqualTo(true);

        ComposedSchema composed = (ComposedSchema) schemas.get("ComposedTop");
        assertThat(((Schema<?>) (Object) composed.getAllOf().get(0).getProperties().get("all_nullable")).getTypes())
            .contains("null");
        assertThat(composed.getAnyOf()).isNull();
        assertThat(((Schema<?>) (Object) composed.getOneOf().get(0).getProperties().get("one_nullable")).getTypes())
            .contains("null");
    }

    private static Map<String, Schema> nullableTopLevelSchemas() {
        Map<String, Schema> schemas = new LinkedHashMap<>();
        ArraySchema array = new ArraySchema();
        array.setItems(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("item_key", new Schema<>().type("string")))));
        schemas.put("ArrayTop", array);
        ArraySchema emptyArray = new ArraySchema();
        emptyArray.setItems(null);
        schemas.put("EmptyArray", emptyArray);

        MapSchema map = new MapSchema();
        map.setAdditionalProperties(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("additional_key", new Schema<>().type("string")))));
        schemas.put("MapTop", map);
        MapSchema emptyMap = new MapSchema();
        emptyMap.setAdditionalProperties(true);
        schemas.put("EmptyMap", emptyMap);

        ComposedSchema composed = new ComposedSchema();
        composed.setAllOf(new ArrayList<>(List.of(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("all_nullable", new Schema<>().type("string")))))));
        composed.setOneOf(new ArrayList<>(List.of(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("one_nullable", new Schema<>().type("string")))))));
        schemas.put("ComposedTop", composed);
        return schemas;
    }

    @Test
    @DisplayName("Void 归一与错误响应注册覆盖空值与已有 schema 分支")
    void normalizeAndRegisterErrorSchemaHandleEdgeCases() {
        Map<String, Schema> schemas = new LinkedHashMap<>();
        schemas.put("ErrorResponse", new Schema<>().type("object"));
        schemas.put(null, new Schema<>().type("object"));
        schemas.put("NormalVO", null);
        schemas.put("NoPropsVoid", new Schema<>());
        schemas.put("NullDataVoid", new Schema<>().properties(new LinkedHashMap<>()));
        schemas.put("StringDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("string")));
        schemas.put("RefDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").$ref("#/components/schemas/X")));
        schemas.put("ArrayDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").items(new Schema<>())));
        schemas.put("PropertiesDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").properties(new LinkedHashMap<>())));
        schemas.put("AdditionalDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").additionalProperties(new Schema<>())));
        schemas.put("AllOfDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").allOf(List.of(new Schema<>()))));
        schemas.put("AnyOfDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").anyOf(List.of(new Schema<>()))));
        schemas.put("OneOfDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").oneOf(List.of(new Schema<>()))));
        schemas.put("EmptyDataVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object")));

        OpenAPI openApi = new OpenAPI()
            .components(new Components().schemas(schemas))
            .paths(new Paths());

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        // 已有 ErrorResponse 时保持原结构
        assertThat(schemas.get("ErrorResponse").getProperties()).isNull();
        assertThat(((Schema<?>) schemas.get("EmptyDataVoid").getProperties().get("data")).getType())
            .isEqualTo("null");
        assertThat(((Schema<?>) schemas.get("StringDataVoid").getProperties().get("data")).getType())
            .isEqualTo("string");
        assertThat(((Schema<?>) schemas.get("RefDataVoid").getProperties().get("data")).getType())
            .isEqualTo("object");
        assertThat(((Schema<?>) schemas.get("ArrayDataVoid").getProperties().get("data")).getType())
            .isEqualTo("object");
    }

    @Test
    @DisplayName("路径下空请求体、空内容与空参数安全跳过")
    void snakeCaseCustomizerHandlesOperationNullSections() {
        Operation noContent = new Operation();
        noContent.setParameters(Arrays.asList((Parameter) null));
        noContent.setRequestBody(new RequestBody());
        ApiResponses responses = new ApiResponses();
        responses.addApiResponse("200", new ApiResponse().description("ok"));
        responses.addApiResponse("500", new ApiResponse().description("err"));
        noContent.setResponses(responses);

        Operation noResponses = new Operation();
        noResponses.setResponses(null);
        noResponses.setRequestBody(new RequestBody().content(new Content()));

        Operation transformed = new Operation();
        transformed.setRequestBody(new RequestBody()
            .content(new Content().addMediaType("application/json", new MediaType())));
        MediaType onlyExample = new MediaType().example("plain");
        transformed.setRequestBody(new RequestBody().content(new Content()
            .addMediaType("text/plain", onlyExample)
            .addMediaType("application/json", new MediaType().schema(null))));
        ApiResponses transformedResponses = new ApiResponses();
        transformedResponses.addApiResponse("200", new ApiResponse()
            .content(new Content().addMediaType("application/json", new MediaType())));
        transformedResponses.addApiResponse("201", new ApiResponse()
            .content(new Content().addMediaType("application/json",
                new MediaType().example("value").examples(new LinkedHashMap<>()))));
        transformed.setResponses(transformedResponses);
        transformed.setParameters(new ArrayList<>(List.of(new Parameter())));

        PathItem pathItem = new PathItem();
        pathItem.setGet(noContent);
        pathItem.setPost(noResponses);
        pathItem.setPut(transformed);

        OpenAPI openApi = new OpenAPI()
            .components(new Components().schemas(new LinkedHashMap<>()))
            .paths(new Paths().addPathItem("/mix", pathItem));

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        assertThat(noContent.getResponses().get("500").getContent()).isNotNull();
        assertThat(transformed.getParameters().get(0).getName()).isNull();
        assertThat(transformedResponses.get("201").getContent().get("application/json").getExamples()).isEmpty();
    }

    @Test
    @DisplayName("未带任何属性与示例的简单 schema 转换保持值不变")
    void transformSchemaKeepsScalarValues() {
        Schema<?> withEmptyCollections = new Schema<>().properties(new LinkedHashMap<>());
        withEmptyCollections.setRequired(new ArrayList<>());
        Schema<?> withNullNot = new Schema<>().not(null);
        Schema<?> simple = new Schema<>().type("string").example("HelloWorld");
        simple.setDefault("DefaultValue");
        PathItem pathItem = new PathItem().post(new Operation()
            .requestBody(new RequestBody().content(new Content()
                .addMediaType("application/json", new MediaType().schema(simple))))
            .responses(new ApiResponses().addApiResponse("200", new ApiResponse()
                .description("ok")
                .content(new Content().addMediaType("application/json",
                    new MediaType().schema(withEmptyCollections).example(List.of("ItemOne"))
                        .examples(new LinkedHashMap<>(Map.of("one", new Example().value(null)))))))));

        OpenAPI openApi = new OpenAPI()
            .components(new Components().schemas(new LinkedHashMap<>(Map.of("Scalar", withNullNot))))
            .paths(new Paths().addPathItem("/scalar", pathItem));

        config.snakeCaseOpenApiCustomizer().customise(openApi);

        assertThat(simple.getExample()).isEqualTo("HelloWorld");
        assertThat(simple.getDefault()).isEqualTo("DefaultValue");
        assertThat(withEmptyCollections.getProperties()).isEmpty();
        assertThat(withNullNot.getNot()).isNull();
    }

    private static Schema<?> baseNullableSchema() {
        Map<String, Schema> properties = new LinkedHashMap<>();
        properties.put("required_field", new Schema<>().type("string"));
        properties.put("ref_field", new Schema<>().$ref("#/components/schemas/Other"));
        properties.put("typed_field", new Schema<>().type("string"));
        properties.put("untyped_field", new Schema<>());
        Schema<?> alreadyNullable = new Schema<>();
        alreadyNullable.addType("null");
        properties.put("already_nullable", alreadyNullable);

        properties.put("empty_array", new ArraySchema());

        MapSchema mapSchema = new MapSchema();
        properties.put("map_field", mapSchema);

        ComposedSchema composed = new ComposedSchema();
        properties.put("composed_field", composed);

        Schema<?> schema = new Schema<>().properties(properties);
        schema.setRequired(List.of("required_field"));
        return schema;
    }

    private static OpenAPI buildFullDocument() {
        Map<String, Schema> schemas = new LinkedHashMap<>();
        schemas.put("ArticleVO", articleSchema());
        schemas.put("ResultVoid", voidSchema());
        schemas.put("ResultNonEmptyVoid", new Schema<>()
            .addProperty("data", new Schema<>().type("object").properties(new LinkedHashMap<>())));
        schemas.put("NullableVO", nullablePathSchema());

        Operation operation = new Operation();
        operation.setParameters(new ArrayList<>(List.of(
            new Parameter().name("userId")
                .schema(new Schema<>().properties(new LinkedHashMap<>(Map.of("paramKey", new Schema<>()))))
                .example(mapOf("exampleKey", "value"))
                .examples(new LinkedHashMap<>(Map.of("sample", new Example().value(mapOf("sampleKey", "v"))))))));
        operation.setRequestBody(new RequestBody().content(new Content()
            .addMediaType("application/json", new MediaType()
                .schema(new Schema<>().properties(new LinkedHashMap<>(Map.of("bodyKey", new Schema<>()))))
                .example(mapOf("bodyExample", "v"))
                .examples(new LinkedHashMap<>(
                    Map.of("request", new Example().value(mapOf("requestKey", "v"))))))));
        ApiResponses responses = new ApiResponses();
        responses.addApiResponse("200", new ApiResponse().description("ok")
            .content(new Content().addMediaType("application/json", new MediaType()
                .schema(new Schema<>().properties(new LinkedHashMap<>(Map.of("responseKey", new Schema<>()))))
                .example(mapOf("responseExample", "v"))
                .examples(new LinkedHashMap<>(
                    Map.of("response", new Example().value(mapOf("responseExampleKey", "v"))))))));
        responses.addApiResponse("403", new ApiResponse().description("旧描述"));
        responses.addApiResponse("404", new ApiResponse().description("missing"));
        responses.addApiResponse("default", new ApiResponse().description("default"));
        responses.addApiResponse("399", new ApiResponse().description("other"));
        responses.addApiResponse("600", new ApiResponse().description("other"));
        operation.setResponses(responses);

        Operation plain = new Operation();
        plain.setResponses(new ApiResponses());

        Paths paths = new Paths();
        paths.addPathItem("/articles/internal/list", new PathItem().get(operation));
        paths.addPathItem("/plain", new PathItem().get(plain));
        return new OpenAPI().components(new Components().schemas(schemas)).paths(paths);
    }

    private static Schema<?> articleSchema() {
        Map<String, Schema> properties = new LinkedHashMap<>();
        properties.put("userName", new Schema<>().type("string"));
        properties.put("tags", arraySchema());
        properties.put("extraMap", mapSchema());
        properties.put("composed", composedSchema());
        properties.put("notSchema", new Schema<>()
            .not(new Schema<>().properties(new LinkedHashMap<>(Map.of("notKey", new Schema<>())))));

        Schema<?> article = new Schema<>().properties(properties);
        article.setRequired(new ArrayList<>(List.of("userName")));
        article.setExample(mapOf("firstName", List.of(mapOf("innerKey", "v"))));
        article.setDefault(mapOf("defaultKey", "v"));
        return article;
    }

    private static ArraySchema arraySchema() {
        ArraySchema array = new ArraySchema();
        array.setItems(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("tagName", new Schema<>()))));
        return array;
    }

    private static MapSchema mapSchema() {
        MapSchema map = new MapSchema();
        map.setAdditionalProperties(new Schema<>()
            .properties(new LinkedHashMap<>(Map.of("mapKey", new Schema<>()))));
        return map;
    }

    private static ComposedSchema composedSchema() {
        ComposedSchema composed = new ComposedSchema();
        composed.setAllOf(new ArrayList<>(List.of(
            new Schema<>().properties(new LinkedHashMap<>(Map.of("allKey", new Schema<>()))))));
        composed.setAnyOf(new ArrayList<>(List.of(
            new Schema<>().properties(new LinkedHashMap<>(Map.of("anyKey", new Schema<>()))))));
        composed.setOneOf(new ArrayList<>(List.of(
            new Schema<>().properties(new LinkedHashMap<>(Map.of("oneKey", new Schema<>()))))));
        return composed;
    }

    private static Schema<?> voidSchema() {
        return new Schema<>().addProperty("data", new Schema<>().type("object"));
    }

    private static Schema<?> nullablePathSchema() {
        return new Schema<>().properties(new LinkedHashMap<>(Map.of("plainKey", new Schema<>().type("string"))));
    }

    private static Map<String, Object> mapOf(String key, Object value) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put(key, value);
        return map;
    }

    private static Iterator<ModelConverter> emptyChain() {
        return new ArrayList<ModelConverter>().iterator();
    }

    private static Iterator<ModelConverter> singleChain(Schema<?> result) {
        ModelConverter next = (type, context, chain) -> result;
        return List.of(next).iterator();
    }

    private static HandlerMethod handlerMethod(Object bean, String methodName) throws Exception {
        Method method = bean.getClass().getMethod(methodName);
        return new HandlerMethod(bean, method);
    }

    private static class AnnotatedHandler {
        @ApiErrorCode(code = "404", description = "资源不存在")
        @ApiErrorCode(code = "409", description = "状态冲突")
        @RequirePermission(roles = { "admin" })
        public Mono<Void> annotated() {
            return Mono.empty();
        }
    }

    @ApiErrorCode(code = "409", description = "类级冲突")
    private static class ClassAnnotatedHandler {
        public Mono<Void> plain() {
            return Mono.empty();
        }
    }

    private static class PlainHandler {
        public Mono<Void> plain() {
            return Mono.empty();
        }
    }

}
