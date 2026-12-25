from types import SimpleNamespace
from typing import Any

import pytest
from google.protobuf import struct_pb2

import app.core.client.grpcCodec as codec_mod

from app.core.client import (
    build_request,
    fill_pb,
    pb_to_value,
    response_to_data,
    value_to_pb,
)
from app.internal.rpc import aiPb2 as ai_pb, analyzePb2 as analyze_pb
from app.internal.rpc.gozero import sqltoolsPb2 as gozero_sql_pb
from app.internal.rpc.nestjs import logPb2 as nestjs_log_pb, toolPb2 as nestjs_tool_pb
from app.internal.rpc.spring import (
    articlePb2 as spring_article_pb,
    sqltoolsPb2 as spring_sql_pb,
    userPb2 as spring_user_pb,
    warehousePb2 as spring_warehouse_pb,
)


def test_nested_message_and_repeated_message_conversion() -> None:
    """验证嵌套 body 消息与 repeated 消息列表双向转换"""
    req = build_request(spring_user_pb.GetUsersByIdsRequest, body={"ids": [3, 5, 8]})
    assert list(req.body.ids) == [3, 5, 8]
    assert pb_to_value(req) == {"body": {"ids": [3, 5, 8]}}

    resp = value_to_pb(
        spring_user_pb.GetUsersByIdsResponse,
        {"data": [{"id": 1, "name": "alice"}, {"id": 2, "name": "bob"}]},
    )
    data = response_to_data(resp)
    assert isinstance(data, list) and len(data) == 2
    assert data[0]["id"] == 1 and data[0]["name"] == "alice"
    assert data[1]["id"] == 2 and data[1]["name"] == "bob"

    batch = value_to_pb(
        spring_user_pb.GetUsersByIdsResponse,
        {"data": [{"id": 1, "authorizations": [{"provider": "github"}]}]},
    )
    item = pb_to_value(batch)["data"][0]
    assert len(item["authorizations"]) == 1
    assert item["authorizations"][0]["provider"] == "github"


def test_repeated_scalar_message_fields() -> None:
    """验证普通消息内 repeated 标量字段与 repeated 消息字段转换"""
    req = build_request(ai_pb.GetConfiguredUserIdsRequest, {})
    assert pb_to_value(req) == {}
    ids_resp = value_to_pb(ai_pb.GetConfiguredUserIdsResponse, {"data": [7, 9]})
    assert pb_to_value(ids_resp) == {"data": [7, 9]}
    assert response_to_data(ids_resp) == [7, 9]


def test_optional_scalar_presence_distinguishes_unset_from_zero_and_false() -> None:
    """验证 optional 标量未设置时不输出键而显式 0 或 False 保留原值与 presence"""
    unset_req = value_to_pb(spring_warehouse_pb.SyncWarehouseRequest, {})
    assert not unset_req.HasField("page")
    assert "page" not in pb_to_value(unset_req)
    assert pb_to_value(unset_req).get("page", 10) == 10

    zero_req = value_to_pb(
        spring_warehouse_pb.SyncWarehouseRequest, {"page": 0, "size": 0}
    )
    assert zero_req.HasField("page") and zero_req.page == 0
    zero_dict = pb_to_value(zero_req)
    assert zero_dict["page"] == 0 and zero_dict["size"] == 0

    unset_bool = spring_warehouse_pb.SyncPage()
    assert "has_more" not in pb_to_value(unset_bool)
    assert bool(pb_to_value(unset_bool).get("force_full")) is False
    false_req = value_to_pb(spring_warehouse_pb.SyncPage, {"has_more": False})
    assert false_req.HasField("has_more") is True
    assert pb_to_value(false_req)["has_more"] is False

    # 同时兼容 json_name 与 proto 字段名输入
    fallback = value_to_pb(spring_warehouse_pb.SyncWarehouseRequest, {"page": 4})
    assert fallback.page == 4


def test_map_string_string_and_map_string_value_roundtrip() -> None:
    """验证 map<string,string> 与 map<string,Value> 的写入与读取"""
    gozero_req = build_request(
        gozero_sql_pb.ExecuteQueryRequest,
        body={"query": "SELECT :a", "params": {"a": "1", "b": "x"}},
    )
    assert dict(gozero_req.body.params) == {"a": "1", "b": "x"}
    assert pb_to_value(gozero_req)["body"]["params"] == {"a": "1", "b": "x"}

    # 非字符串值写入 map<string,string> 时按字符串转换
    converted_req = build_request(
        gozero_sql_pb.ExecuteQueryRequest,
        body={"query": "q", "params": {"n": 3}},
    )
    assert dict(converted_req.body.params) == {"n": "3"}

    spring_req = build_request(
        spring_sql_pb.ExecuteQueryRequest,
        body={
            "query": "SELECT 1",
            "params": {
                "s": "text",
                "n": 42,
                "b": True,
                "nil": None,
                "arr": [1, "two"],
                "obj": {"k": "v"},
            },
        },
    )
    params_map = pb_to_value(spring_req)["body"]["params"]
    assert params_map == {
        "s": "text",
        "n": 42,
        "b": True,
        "nil": None,
        "arr": [1, "two"],
        "obj": {"k": "v"},
    }


@pytest.mark.parametrize(
    "value",
    [
        None,
        "hello",
        123,
        -12.5,
        0.0,
        True,
        False,
        {"a": 1, "b": [True, None, "x"], "nested": {"c": 2.5}},
        [1, [2, 3], {"k": "v"}, None],
    ],
)
def test_google_protobuf_value_all_kinds_bidirectional(value: Any) -> None:
    """验证 google.protobuf.Value 对字符串、数字、布尔、None、嵌套 dict 与嵌套 list 双向转换"""
    pb = value_to_pb(struct_pb2.Value, value)
    assert pb.DESCRIPTOR.full_name == "google.protobuf.Value"
    assert pb_to_value(pb) == value


def test_list_value_rows_and_struct_wkt_conversion() -> None:
    """验证 ListValue 行数组与 Struct 转换结果分别是普通 list 与 dict"""
    lv = value_to_pb(struct_pb2.ListValue, ["row1", 5, None, {"k": True}])
    assert pb_to_value(lv) == ["row1", 5, None, {"k": True}]

    st = value_to_pb(struct_pb2.Struct, {"x": [1, 2], "y": "ok"})
    assert pb_to_value(st) == {"x": [1, 2], "y": "ok"}

    # 普通消息内 repeated ListValue 字段（二维行）转换后是 list[list]
    resp = value_to_pb(
        spring_sql_pb.ExecuteQueryResponse,
        {
            "data": {
                "columns": ["id", "tag"],
                "row_count": 2,
                "rows": [[10, "a"], [20, "b"]],
            }
        },
    )
    data = response_to_data(resp)
    assert data["rows"] == [[10, "a"], [20, "b"]]
    assert isinstance(data["rows"][0], list)
    assert data["columns"] == ["id", "tag"]

    # 普通消息内 repeated Value 字段（Mongo 文档列表）转换后是 Python 字典列表
    mongo_resp = value_to_pb(
        nestjs_tool_pb.QueryMongodbResponse,
        {"data": [{"_id": "m1", "n": 1}, {"_id": "m2", "n": None}]},
    )
    mongo_data = response_to_data(mongo_resp)
    assert mongo_data == [{"_id": "m1", "n": 1}, {"_id": "m2", "n": None}]
    assert isinstance(mongo_data[0], dict)


def test_json_name_mapping_for_row_count_and_mongo_id() -> None:
    """验证 json_name 映射输出原 HTTP 键名 rowCount 与 _id 且输入兼容两种键名"""
    gozero_data_cls = gozero_sql_pb.ExecuteQueryData
    row_msg = value_to_pb(
        gozero_data_cls,
        {"rowCount": 2, "columns": ["id"], "rows": [[1], [2]]},
    )
    assert row_msg.row_count == 2
    row_dict = pb_to_value(row_msg)
    assert row_dict["rowCount"] == 2
    assert "row_count" not in row_dict

    row_by_proto_name = value_to_pb(gozero_data_cls, {"row_count": 7})
    assert row_by_proto_name.row_count == 7

    log_item_cls = nestjs_log_pb.SyncArticleLogsDataListItem
    item = value_to_pb(log_item_cls, {"_id": "mongo-123", "action": "insert"})
    assert item.mongo_id == "mongo-123"
    item_dict = pb_to_value(item)
    assert item_dict["_id"] == "mongo-123"
    assert "mongo_id" not in item_dict

    item2 = value_to_pb(log_item_cls, {"mongo_id": "mongo-456"})
    assert pb_to_value(item2)["_id"] == "mongo-456"


def test_mongo_filter_map_and_pipeline_values_in_nestjs_body() -> None:
    """验证 Mongo 查询 filter map<string, Value> 与聚合 pipeline repeated Value 请求体"""
    req = build_request(
        nestjs_tool_pb.QueryMongodbRequest,
        body={"collection_name": "api_logs", "filter": {"status": 500}, "limit": 20},
    )
    assert req.HasField("body") is True
    assert req.body.collection_name == "api_logs"
    assert pb_to_value(req)["body"]["filter"] == {"status": 500}

    agg = build_request(
        nestjs_tool_pb.AggregateMongodbRequest,
        body={"collection_name": "api_logs", "pipeline": [{"$limit": 5}], "limit": 10},
    )
    assert len(agg.body.pipeline) == 1
    assert pb_to_value(agg)["body"]["pipeline"] == [{"$limit": 5}]


def test_response_to_data_empty_optional_and_scalar_cases() -> None:
    """验证 response_to_data 对空响应、未设置 optional、消息缺失、标量与列表分支的结果"""
    assert response_to_data(spring_warehouse_pb.SyncWarehouseResponse()) is None

    wc_empty = analyze_pb.GetWordcloudUrlResponse()
    assert not wc_empty.HasField("data")
    assert response_to_data(wc_empty) is None

    wc_val = analyze_pb.GetWordcloudUrlResponse()
    wc_val.data = "https://oss.example/wc.png"
    assert response_to_data(wc_val) == "https://oss.example/wc.png"

    assert response_to_data(ai_pb.GetConfiguredUserIdsResponse()) == []
    assert response_to_data(ai_pb.GetConfiguredUserIdsResponse(data=[1, 2])) == [1, 2]

    # 单值消息 data 未设置时返回 None，设置时返回字典
    get_user_resp = spring_user_pb.GetUserByIdResponse()
    assert response_to_data(get_user_resp) is None
    get_user_resp = value_to_pb(
        spring_user_pb.GetUserByIdResponse, {"data": {"id": 12}}
    )
    assert response_to_data(get_user_resp)["id"] == 12

    # 标量 data 直接返回值
    total_resp = value_to_pb(spring_article_pb.GetTotalViewsResponse, {"data": 99})
    assert response_to_data(total_resp) == 99


def test_int64_large_integer_roundtrip_without_precision_loss() -> None:
    """验证大整数 int64 超过 JS 安全整数范围时往返精确不丢精度"""
    big = 9007199254740993
    req = value_to_pb(spring_user_pb.GetUserByIdRequest, {"id": big})
    assert req.id == big
    assert pb_to_value(req)["id"] == big

    resp = value_to_pb(spring_article_pb.GetTotalViewsResponse, {"data": big})
    assert response_to_data(resp) == big
    assert isinstance(response_to_data(resp), int)


def test_fill_pb_mutates_existing_message_and_handles_repeated_properly() -> None:
    """验证 fill_pb 原地填充已有消息且 repeated 字段不通过 setattr 赋列表"""
    msg = spring_user_pb.GetUsersByIdsRequest()
    returned = fill_pb(msg, {"body": {"ids": [4, 6]}})
    assert returned is msg
    assert msg.HasField("body") is True
    assert list(msg.body.ids) == [4, 6]

    # 传入已是 protobuf Message 的值时直接 CopyFrom
    src = spring_user_pb.GetUsersByIdsRequest()
    src.body.ids.extend([11])
    fill_pb(msg, src)
    assert list(msg.body.ids) == [11]

    # 非 Mapping 输入不破坏消息
    fill_pb(msg, "ignored")
    assert list(msg.body.ids) == [11]


def test_grpc_codec_edge_branches_for_wkt_and_scalars() -> None:
    """验证 WKT 空值/非列表/非字典输入与枚举、布尔、字符串、浮点标量转换边界"""
    lv = fill_pb(struct_pb2.ListValue(), None)
    assert pb_to_value(lv) == []
    st = fill_pb(struct_pb2.Struct(), "not-a-dict")
    assert pb_to_value(st) == {}

    target = struct_pb2.Value()
    codec_mod._fill_value(target, struct_pb2.Value(string_value="copy"))
    assert pb_to_value(target) == "copy"
    codec_mod._fill_value(target, (object(),))
    assert isinstance(pb_to_value(target)[0], str)
    tuple_lv = value_to_pb(struct_pb2.ListValue, (1, 2))
    assert pb_to_value(tuple_lv) == [1, 2]

    null_f = struct_pb2.Value.DESCRIPTOR.fields_by_name["null_value"]
    assert codec_mod._scalar_to_py(null_f, "NULL_VALUE") == 0
    assert codec_mod._scalar_to_py(null_f, "0") == 0
    assert codec_mod._scalar_to_py(null_f, 0) == 0
    str_f = struct_pb2.Value.DESCRIPTOR.fields_by_name["string_value"]
    assert codec_mod._scalar_to_py(str_f, 123) == "123"
    bool_f = struct_pb2.Value.DESCRIPTOR.fields_by_name["bool_value"]
    assert codec_mod._scalar_to_py(bool_f, "off") is False
    assert codec_mod._scalar_to_py(bool_f, "TRUE") is True
    assert codec_mod._scalar_to_py(bool_f, 1) is True
    float_f = struct_pb2.Value.DESCRIPTOR.fields_by_name["number_value"]
    assert codec_mod._scalar_to_py(float_f, "1.5") == 1.5
    msg_f = spring_user_pb.GetUsersByIdsRequest.DESCRIPTOR.fields_by_name["body"]
    assert codec_mod._scalar_to_py(msg_f, "raw") == "raw"
    assert codec_mod._scalar_to_py(SimpleNamespace(type=999), "other") == "other"

    body_f = spring_sql_pb.ExecuteQueryRequest.DESCRIPTOR.fields_by_name["body"]
    params_f = body_f.message_type.fields_by_name["params"]
    assert codec_mod._fill_map(st, params_f, "not-mapping") is None
    map_holder = spring_sql_pb.ExecuteQueryRequest()
    assert codec_mod._field_to_value(map_holder.body, params_f) == {}
    plain_f = SimpleNamespace(
        name="s",
        is_repeated=False,
        message_type=None,
        type=str_f.type,
        has_presence=False,
    )
    assert codec_mod._field_to_value(SimpleNamespace(s="plain"), plain_f) == "plain"
    rep_f = spring_user_pb.GetUsersByIdsRequest.DESCRIPTOR.fields_by_name["body"]
    populated = spring_user_pb.GetUsersByIdsRequest(body={"ids": [1]})
    assert codec_mod._field_to_value(populated, rep_f) == {"ids": [1]}
    empty_holder = spring_user_pb.GetUsersByIdsRequest()
    assert codec_mod._field_to_value(empty_holder, rep_f) is None
