#!/usr/bin/env python3
"""直接扫描各服务已提交的 OpenAPI schema 生成强类型 gRPC proto 契约，无需维护路由登记表

数据源：
  - spring/docs/openapi.json、nestjs/docs/openapi.json、fastapi/docs/openapi.json、gozero/app/docs/openapi.json
  - 已发布 proto 快照（proto/**）中的「路径+方法 -> RPC 名」与 service 名，保证已发布契约命名永不漂移

约定：
  - 路由枚举：OpenAPI 中路径含 /internal/（或以 /internal 结尾）的全部 operation 自动纳入 gRPC 契约，
    /task/* 已对外化为管理员接口不含 internal 自然排除；无 internal 标记的对外接口一律不生成
  - 全部 18 个 proto（含 fastapi/search 搜索域 5 个 RPC）均由本生成器产出，禁止手工编辑
  - RPC 命名：已发布接口沿用 proto 快照中的名字；新增接口按各服务 operationId 推导
    （Spring 首字母大写、NestJS 去 Controller 前缀、GoZero 去 Handler 后缀、FastAPI 登记例外）
  - 幂等性：GET 恒为只读幂等；POST 默认非幂等写，仅 READONLY_POST_PATHS 中人工确认的只读查询标记为幂等，
    宁可少回退也不让非幂等写被自动重发
  - <Rpc>Request：路径/查询参数平铺为强类型标量字段（非必填查询参数用 optional），请求体 DTO 以强类型 body 消息字段承载
  - <Rpc>Response：业务 data 为强类型消息/数组/标量字段 data（HTTP data 恒为 null 时生成空消息）
  - 字段名统一 lower_snake_case，并通过 [json_name = "<原HTTP键名>"] 保留原始 JSON 键名映射
  - 仅真正动态的结构（SQL 动态参数/二维行、Mongo 文档、MapDataVO 动态值）使用 google.protobuf.Value/ListValue
  - 字段编号持久化分配：已发布字段严格保留原编号与原文件顺序，新字段从最大编号+1 追加，删除编号写入 reserved
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DOCS = {
    "spring": ROOT / "spring" / "docs" / "openapi.json",
    "nestjs": ROOT / "nestjs" / "docs" / "openapi.json",
    "fastapi": ROOT / "fastapi" / "docs" / "openapi.json",
    "gozero": ROOT / "gozero" / "app" / "docs" / "openapi.json",
}

# OpenAPI 注解中与实际 DTO 类型不一致的字段级 schema 修正（键：provider + schema名 + 字段名）
SCHEMA_FIELD_OVERRIDES: dict[tuple[str, str, str], dict[str, Any]] = {
    # NestJS AggregateMongoDto.pipeline 源码为 Record<string, unknown>[]，Swagger 因 @Type 误标为 string[]
    ("nestjs", "AggregateMongoDto", "pipeline"): {
        "type": "array",
        "items": {"type": "object", "description": "聚合管道阶段对象"},
    },
}

# 各服务内部接口资源前缀到 gRPC 业务域的映射（prefix 为 /internal/ 之前的资源路径）
DOMAIN_BY_PREFIX: dict[str, dict[str, str]] = {
    "fastapi": {
        "/ai-users": "ai",
        "/analyze": "analyze",
        "/algorithm": "search",
        "/graph-search": "search",
        "/vector-search": "search",
    },
    "gozero": {"/sql-tools": "sqltools"},
    "nestjs": {
        "/upload": "file",
        "/api-logs": "log",
        "/article-logs": "log",
        "/log-deletions": "log",
        "/email": "message",
        "/sms": "message",
        "/mongo-tools": "tool",
        "/sql-tools": "tool",
    },
    "spring": {
        "/articles": "article",
        "/category": "category",
        "/collects": "collect",
        "/comments": "comment",
        "/focus": "focus",
        "/likes": "like",
        "/oss": "oss",
        "/sql-tools": "sqltools",
        "/users": "user",
        "/warehouse": "warehouse",
    },
}

# 人工确认的只读 POST 查询路径（POST 默认按非幂等写处理，只有登记在此处的查询才允许瞬时失败回退 HTTP）
READONLY_POST_PATHS: set[tuple[str, str]] = {
    ("gozero", "/sql-tools/internal/query"),
    ("nestjs", "/mongo-tools/internal/query"),
    ("nestjs", "/mongo-tools/internal/aggregate"),
    ("nestjs", "/sql-tools/internal/query"),
    ("spring", "/sql-tools/internal/query"),
    ("spring", "/articles/internal/batch"),
    ("spring", "/articles/internal/stats/batch"),
    ("spring", "/category/internal/batch"),
    ("spring", "/category/internal/sub/batch"),
    ("spring", "/comments/internal/batch"),
    ("spring", "/users/internal/batch"),
    ("fastapi", "/graph-search/internal/enhance"),
    ("fastapi", "/vector-search/internal/enhance"),
}

# FastAPI 自动生成的 operationId 是「函数名_路径_方法」拼接，无法反推出稳定 RPC 名，逐个登记语义化命名
FASTAPI_RPC_NAME_OVERRIDES: dict[tuple[str, str], str] = {
    ("/graph-search/internal/enhance", "POST"): "EnhanceGraph",
    ("/vector-search/internal/enhance", "POST"): "EnhanceVector",
    ("/algorithm/internal/search/weights", "GET"): "GetSearchWeights",
    ("/algorithm/internal/search/script", "GET"): "GetSearchScript",
    ("/algorithm/internal/search/script-params", "GET"): "GetSearchScriptParams",
    ("/analyze/internal/wordcloud-url", "GET"): "GetWordcloudUrl",
    ("/ai-users/internal/configured-user-ids", "GET"): "GetConfiguredUserIds",
}

# 响应 data 类型的个别覆盖（OpenAPI 标注与实际返回结构不一致时使用）
RESPONSE_TYPE_OVERRIDES: dict[tuple[str, str, str], str] = {
    ("fastapi", "/analyze/internal/wordcloud-url", "GET"): "optional string",
}

# 调用方约束：要求特定来源服务名才能调用的内部接口（其余接口不校验来源）
REQUIRED_SERVICE_NAMES: dict[tuple[str, str, str], str] = {
    ("nestjs", "/email/internal/code", "POST"): "spring",
    ("nestjs", "/sms/internal/code", "POST"): "spring",
}

PROTO_KEYWORDS = {
    "syntax",
    "import",
    "weak",
    "public",
    "package",
    "option",
    "optional",
    "required",
    "repeated",
    "group",
    "oneof",
    "map",
    "extensions",
    "to",
    "max",
    "reserved",
    "enum",
    "message",
    "extend",
    "service",
    "rpc",
    "returns",
    "stream",
    "true",
    "false",
    "string",
    "bytes",
    "int32",
    "int64",
    "uint32",
    "uint64",
    "sint32",
    "sint64",
    "fixed32",
    "fixed64",
    "sfixed32",
    "sfixed64",
    "float",
    "double",
    "bool",
}


def to_snake(name: str) -> str:
    """把任意驼峰或 kebab 键名转换为合法 lower_snake_case proto 字段名"""
    if name == "_id":
        return "mongo_id"
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).replace("-", "_").lower()
    s = re.sub(r"[^a-z0-9_]", "_", s).lstrip("_")
    if not s or not s[0].isalpha():
        s = f"f_{s}"
    if s in PROTO_KEYWORDS:
        s = f"{s}_field"
    return s


def to_pascal_part(part: str) -> str:
    """单个英文/数字词转首字母大写"""
    return (part[:1].upper() + part[1:]) if part else ""


def pascal_from_label(label: str) -> str:
    """把字段标签转为合法的 PascalCase 消息名片段"""
    parts = [p for p in re.split(r"[^A-Za-z0-9]+|_+", label) if p]
    out = "".join(to_pascal_part(p) for p in parts)
    if not out:
        return "Value"
    if out[0].isdigit():
        out = f"V{out}"
    return out


def schema_message_name(schema_name: str) -> str:
    """把 OpenAPI 组件 schema 名清理为合法 proto message 名（保留 VO/DTO 原始缩写风格）"""
    clean = re.sub(r"[^A-Za-z0-9]", "", schema_name)
    if not clean:
        return "AnonymousModel"
    if clean[0].isdigit():
        clean = f"M{clean}"
    return clean[0].upper() + clean[1:]


def clean_comment(text: str, fallback: str) -> str:
    """压缩为单行中文注释并去掉结尾句号"""
    raw = (text or fallback or "字段说明").replace("\n", " ").replace("\r", " ")
    raw = re.sub(r"\s+", " ", raw).strip().rstrip("。").strip()
    return raw[:110] if raw else fallback


def clean_nullable(schema: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """展开 OpenAPI 3.1 type 数组与单非空分支 anyOf/oneOf 的 null 分支，返回非空 schema 与是否可空"""
    if not isinstance(schema, dict) or not schema:
        return {}, True
    s = dict(schema)
    t = s.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        has_null = "null" in t or len(non_null) < len(t)
        s["type"] = non_null[0] if non_null else "null"
        return s, has_null
    for uk in ("anyOf", "oneOf"):
        if uk in s:
            opts = [
                x
                for x in s[uk]
                if not (isinstance(x, dict) and x.get("type") == "null")
            ]
            has_null = len(opts) != len(s[uk])
            if len(opts) == 1 and isinstance(opts[0], dict) and opts[0]:
                out, inner_null = clean_nullable(opts[0])
                return out, has_null or inner_null
            return s, has_null
    return s, False


class ProtoDomainBuilder:
    """单个 proto 文件（provider + domain）的强类型消息与 service 构建器"""

    def __init__(
        self,
        provider: str,
        domain: str,
        service: str,
        doc: dict[str, Any],
        routes: list[dict[str, Any]],
    ) -> None:
        self.provider = provider
        self.domain = domain
        self.service = service
        self.pkg = f"{provider}.{domain}"
        self.doc = doc
        self.routes = routes
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.msg_comments: dict[str, str] = {}
        self.schema_to_msg: dict[str, str] = {}
        self.reserved_names = {f"{r['rpc']}Request" for r in routes} | {
            f"{r['rpc']}Response" for r in routes
        }
        self.used_names: set[str] = set(self.reserved_names)
        self.needs_struct = False
        self.enum_ids: list[str] = []

    def resolve_ref_schema(self, s: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        s, nullable = clean_nullable(s)
        seen = 0
        while isinstance(s, dict) and "$ref" in s and seen < 30:
            name = s["$ref"].split("/")[-1]
            target = self.doc.get("components", {}).get("schemas", {}).get(name)
            if target is None:
                raise ValueError(f"[{self.pkg}] OpenAPI 缺少 schema: {name}")
            s = target
            s, inner_null = clean_nullable(s)
            nullable = nullable or inner_null
            seen += 1
        return s, nullable

    def ensure_ref_message(self, ref_name: str) -> str:
        """为 $ref 组件 schema 注册并生成强类型 message，支持自引用与循环引用"""
        if ref_name in self.schema_to_msg:
            return self.schema_to_msg[ref_name]
        base_name = schema_message_name(ref_name)
        msg_name = base_name
        if msg_name in self.used_names:
            idx = 2
            while f"{base_name}M{idx}" in self.used_names:
                idx += 1
            msg_name = f"{base_name}M{idx}"
        self.used_names.add(msg_name)
        self.schema_to_msg[ref_name] = msg_name
        self.messages[msg_name] = []
        raw_schema = self.doc["components"]["schemas"][ref_name]
        self.msg_comments[msg_name] = clean_comment(
            raw_schema.get("description", ""), f"{ref_name} 契约结构"
        )

        props = raw_schema.get("properties") or {}
        required = set(raw_schema.get("required") or [])
        for pname in sorted(props.keys()):
            field_schema = SCHEMA_FIELD_OVERRIDES.get(
                (self.provider, ref_name, pname), props[pname]
            )
            self._add_field(
                msg_name,
                pname,
                field_schema,
                pname in required,
                f"{msg_name}{pascal_from_label(pname)}",
            )
        return msg_name

    def _add_field(
        self,
        msg_name: str,
        raw_key: str,
        raw_schema: dict[str, Any],
        is_required: bool,
        inline_hint: str,
    ) -> None:
        base_field = to_snake(raw_key)
        existing_fields = self.messages[msg_name]
        existing_names = {f["name"] for f in existing_fields}
        fname = base_field
        if fname in existing_names:
            idx = 2
            while f"{base_field}_{idx}" in existing_names:
                idx += 1
            fname = f"{base_field}_{idx}"

        type_str, optional = self.schema_type(raw_schema, is_required, inline_hint)
        used_json_names = {f["json_name"] for f in existing_fields}
        if raw_key in used_json_names:
            raise ValueError(f"[{self.pkg}.{msg_name}] 重复 json_name: {raw_key}")
        desc = raw_schema.get("description", "") if isinstance(raw_schema, dict) else ""
        existing_fields.append(
            {
                "name": fname,
                "type": type_str,
                "optional": optional,
                "json_name": raw_key,
                "comment": clean_comment(desc, f"字段 {raw_key}"),
            }
        )

    def schema_type(
        self, raw_schema: dict[str, Any], is_required: bool, inline_hint: str
    ) -> tuple[str, bool]:
        """把 OpenAPI schema 映射为 proto 类型字符串与是否使用 optional 标量修饰"""
        if isinstance(raw_schema, dict) and "$ref" in raw_schema:
            _, nullable = clean_nullable(raw_schema)
            msg_name = self.ensure_ref_message(raw_schema["$ref"].split("/")[-1])
            return msg_name, False

        s, nullable = clean_nullable(raw_schema)
        if "$ref" in s:
            msg_name = self.ensure_ref_message(s["$ref"].split("/")[-1])
            return msg_name, False

        t = s.get("type")
        if isinstance(t, list):
            non_null = [x for x in t if x != "null"]
            t = non_null[0] if non_null else "null"
            nullable = True
        opt = (not is_required) or nullable

        if t in ("string", "boolean", "integer", "number"):
            mapping = {
                "string": "string",
                "boolean": "bool",
                "integer": "int64",
                "number": "double",
            }
            return mapping[t], opt
        if t == "null" or not s:
            return "string", True
        if t == "array":
            item_schema = s.get("items") or {}
            is_clean, _ = clean_nullable(item_schema)
            # 二维数组（如 SQL rows [][]string / 动态行）用 ListValue 保留原生二维列表语义
            it = is_clean
            if "$ref" not in it and (
                it.get("type") == "array"
                or (isinstance(it.get("type"), list) and "array" in it["type"])
            ):
                self.needs_struct = True
                return "repeated google.protobuf.ListValue", False
            it_clean, _ = clean_nullable(item_schema)
            if "$ref" not in it_clean and (
                it_clean.get("type") == "object"
                or "properties" in it_clean
                or "additionalProperties" in it_clean
            ):
                if it_clean.get("properties"):
                    item_type, _ = self.schema_type(
                        item_schema, True, f"{inline_hint}Item"
                    )
                    return f"repeated {item_type}", False
                self.needs_struct = True
                return "repeated google.protobuf.Value", False
            it_type, _ = self.schema_type(item_schema, True, f"{inline_hint}Item")
            if it_type.startswith("map<"):
                # proto 不支持 repeated map，改用 ListValue 表达对象数组
                self.needs_struct = True
                return "repeated google.protobuf.ListValue", False
            return f"repeated {it_type}", False
        if t == "object" or s.get("properties"):
            props = s.get("properties") or {}
            if props:
                msg_name = self._ensure_inline_message(inline_hint, s)
                return msg_name, False
            ap = s.get("additionalProperties")
            if isinstance(ap, dict) and ap:
                ap_c, _ = clean_nullable(ap)
                ap_type = ap_c.get("type")
                prim = {
                    "string": "string",
                    "integer": "int64",
                    "number": "double",
                    "boolean": "bool",
                }.get(ap_type)
                if prim:
                    return f"map<string, {prim}>", False
            self.needs_struct = True
            return "map<string, google.protobuf.Value>", False
        # 其它 union / 混合类型退化为 JSON Value（保持类型标注强在外层字段，仅该动态值灵活承载）
        self.needs_struct = True
        return "google.protobuf.Value", False

    def _ensure_inline_message(self, inline_hint: str, schema: dict[str, Any]) -> str:
        base = schema_message_name(inline_hint)
        msg_name = base
        idx = 2
        while msg_name in self.used_names:
            msg_name = f"{base}M{idx}"
            idx += 1
        self.used_names.add(msg_name)
        self.messages[msg_name] = []
        self.msg_comments[msg_name] = clean_comment(
            schema.get("description", ""), f"{msg_name} 内联对象结构"
        )
        props = schema.get("properties") or {}
        required = set(schema.get("required") or [])
        for pname in sorted(props.keys()):
            self._add_field(
                msg_name,
                pname,
                props[pname],
                pname in required,
                f"{msg_name}{pascal_from_label(pname)}",
            )
        return msg_name

    def build_request(self, route: dict[str, Any], op: dict[str, Any]) -> str:
        req_name = f"{route['rpc']}Request"
        self.messages[req_name] = []
        self.msg_comments[req_name] = (
            f"{route['rpc']} 强类型请求参数（{route['http_method']} {route['http_path']}）"
        )

        params = list(op.get("parameters") or [])
        params.sort(
            key=lambda p: (0 if p.get("in") == "path" else 1, str(p.get("name", "")))
        )
        existing_names: set[str] = set()
        param_names_for_check: list[str] = []
        for p in params:
            if p.get("in") not in ("path", "query"):
                continue
            raw_name = str(p["name"])
            fname = to_snake(raw_name)
            if fname in existing_names:
                raise ValueError(f"[{self.pkg}.{req_name}] 参数名冲突: {raw_name}")
            existing_names.add(fname)
            param_names_for_check.append(fname)
            t = (p.get("schema") or {}).get("type")
            prim = {"integer": "int64", "number": "double", "boolean": "bool"}.get(
                t, "string"
            )
            optional = not p.get("required", False)
            self.messages[req_name].append(
                {
                    "name": fname,
                    "type": prim,
                    "optional": optional,
                    "json_name": raw_name,
                    "comment": clean_comment(
                        p.get("description", ""), f"{p.get('in')} 参数 {raw_name}"
                    ),
                }
            )

        rb_content = (op.get("requestBody") or {}).get("content") or {}
        rb_schema = (rb_content.get("application/json") or {}).get("schema")
        if rb_schema is None and rb_content:
            rb_schema = next(iter(rb_content.values())).get("schema")
        if rb_schema:
            body_type, _ = self.schema_type(rb_schema, True, f"{route['rpc']}Body")
            if body_type not in self.messages:
                raise ValueError(
                    f"[{self.pkg}.{req_name}] 请求体应为具体对象消息而非 {body_type}"
                )
            self.messages[req_name].append(
                {
                    "name": "body",
                    "type": body_type,
                    "optional": False,
                    "json_name": "body",
                    "comment": "原 HTTP JSON 请求体对应的强类型消息",
                }
            )
        return req_name

    def build_response(self, route: dict[str, Any], op: dict[str, Any]) -> str:
        resp_name = f"{route['rpc']}Response"
        self.messages[resp_name] = []
        self.msg_comments[resp_name] = (
            f"{route['rpc']} 强类型响应（{route['http_method']} {route['http_path']}，成功直接返回 data）"
        )

        override = route.get("response_type_override") or ""
        if override:
            s, opt = clean_nullable(
                {"type": "string"} if override == "optional string" else {}
            )
            self.messages[resp_name].append(
                {
                    "name": "data",
                    "type": s.get("type", "string"),
                    "optional": True if override.startswith("optional") else opt,
                    "json_name": "data",
                    "comment": "业务结果 data（字符串值，未设置表示 null）",
                }
            )
            return resp_name

        content = op.get("responses", {}).get("200", {}).get("content", {})
        r200 = (content.get("application/json") or {}).get("schema")
        if r200 is None and content:
            r200 = next(iter(content.values())).get("schema")
        env, _ = self.resolve_ref_schema(r200 or {})
        if "properties" in env and "data" in (env.get("properties") or {}):
            d_raw = env["properties"]["data"]
        elif env.get("type") == "null":
            d_raw = {"type": "null"}
        else:
            d_raw = env

        d_clean, d_nullable = clean_nullable(d_raw)
        if not d_clean or d_clean.get("type") == "null":
            return resp_name

        # 直接 $ref 时检查目标是否为纯 null/空 schema
        if "$ref" in d_clean:
            target = self.doc["components"]["schemas"][d_clean["$ref"].split("/")[-1]]
            target_clean, _ = clean_nullable(target)
            if not target_clean or target_clean.get("type") == "null":
                return resp_name

        type_str, opt = self.schema_type(d_raw, not d_nullable, f"{route['rpc']}Data")
        self.messages[resp_name].append(
            {
                "name": "data",
                "type": type_str,
                "optional": opt
                if not type_str.startswith(("repeated ", "map<"))
                else False,
                "json_name": "data",
                "comment": "业务结果数据（不套外层 code/msg 包装）",
            }
        )
        return resp_name

    def load_existing_layout(
        self,
    ) -> tuple[
        dict[str, dict[str, int]],
        dict[str, list[str]],
        dict[str, int],
        dict[str, set[int]],
    ]:
        """读取已提交同名 proto 文件中各消息的字段编号、字段顺序与 reserved 编号，用于编号持久化"""
        out_path = ROOT / "proto" / self.provider / self.domain / f"{self.domain}.proto"
        nums: dict[str, dict[str, int]] = {}
        orders: dict[str, list[str]] = {}
        max_num: dict[str, int] = {}
        reserved: dict[str, set[int]] = {}
        if not out_path.exists():
            return nums, orders, max_num, reserved
        text = out_path.read_text(encoding="utf-8")
        for m in re.finditer(r"message\s+(\w+)\s*\{(.*?)\n\}", text, re.DOTALL):
            name, body = m.group(1), m.group(2)
            nmap: dict[str, int] = {}
            order: list[str] = []
            rset: set[int] = set()
            for rm in re.finditer(r"^\s*reserved\s+([^;]+);", body, re.MULTILINE):
                for part in rm.group(1).split(","):
                    part = part.strip()
                    if not part:
                        continue
                    if " to " in part:
                        a, b = part.split(" to ", 1)
                        a, b = a.strip(), b.strip()
                        if b == "max":
                            b = "536870911"
                        if a.isdigit() and b.isdigit():
                            rset.update(range(int(a), min(int(b), int(a) + 10000) + 1))
                    elif part.isdigit():
                        rset.add(int(part))
            for fm in re.finditer(
                r"^\s*(?:optional\s+|repeated\s+|required\s+)?[\w.<> ,]+\s+(\w+)\s*=\s*(\d+)\s*(?:\[|;)",
                body,
                re.MULTILINE,
            ):
                fname, fnum = fm.group(1), int(fm.group(2))
                if fname not in nmap:
                    nmap[fname] = fnum
                    order.append(fname)
            nums[name] = nmap
            orders[name] = order
            max_num[name] = max(list(nmap.values()) + list(rset) + [0])
            reserved[name] = rset
        return nums, orders, max_num, reserved

    def render(self) -> str:
        go_pkg = f"app/internal/rpc/{self.provider}/{self.domain}pb;{self.domain}pb"
        lines = [
            'syntax = "proto3";',
            "",
            f"package {self.pkg};",
            "",
        ]
        if self.needs_struct:
            lines.append('import "google/protobuf/struct.proto";')
            lines.append("")
        lines += [
            f'option go_package = "{go_pkg}";',
            "",
            f"// {self.service} 承载 {self.provider} 服务 {self.domain} 域内部强类型接口契约",
            f"service {self.service} {{",
        ]
        req_names: list[str] = []
        resp_names: list[str] = []
        for r in self.routes:
            req_name = f"{r['rpc']}Request"
            resp_name = f"{r['rpc']}Response"
            req_names.append(req_name)
            resp_names.append(resp_name)
            kind_label = (
                "只读幂等，允许瞬时故障回退 HTTP"
                if r["idempotent"]
                else "非幂等写/操作，禁止运行时自动回退 HTTP"
            )
            lines.append(
                f"  // {r['rpc']} 对应内部 HTTP 接口：{r['http_method']} {r['http_path']}（{kind_label}）"
            )
            lines.append(f"  rpc {r['rpc']}({req_name}) returns ({resp_name});")
        lines.append("}")
        lines.append("")

        ex_nums, ex_orders, ex_max_num, ex_reserved = self.load_existing_layout()
        emitted: set[str] = set()
        order = []
        for n in req_names + resp_names:
            if n not in order:
                order.append(n)
        for n in sorted(self.messages.keys()):
            if n not in order:
                order.append(n)

        for name in order:
            if name in emitted or name not in self.messages:
                continue
            emitted.add(name)
            raw_fields = sorted(self.messages[name], key=lambda f: f["name"])
            nums = ex_nums.get(name, {})
            reserved_set = ex_reserved.get(name, set())
            if name in ex_nums:
                # 已存在的字段严格保留原编号并按原文件字段顺序排列；新字段排在老字段之后
                order_index = {
                    fname: i for i, fname in enumerate(ex_orders.get(name, []))
                }
                old_fields = [f for f in raw_fields if f["name"] in nums]
                old_fields.sort(
                    key=lambda f: order_index.get(f["name"], len(order_index))
                )
                new_fields = [f for f in raw_fields if f["name"] not in nums]
                fields = old_fields + new_fields
            else:
                fields = raw_fields

            lines.append(f"// {self.msg_comments.get(name, name)}")
            if not fields:
                lines.append(f"message {name} {{}}")
                lines.append("")
                continue
            lines.append(f"message {name} {{")
            assigned_numbers: set[int] = set()
            pending: list[tuple[dict[str, Any], int]] = []
            next_new_num = ex_max_num.get(name, 0) + 1
            for f in fields:
                if f["name"] in nums:
                    fnum = nums[f["name"]]
                else:
                    while (
                        next_new_num in reserved_set or next_new_num in assigned_numbers
                    ):
                        next_new_num += 1
                    fnum = next_new_num
                    next_new_num += 1
                assigned_numbers.add(fnum)
                pending.append((f, fnum))

            # 已删除老字段释放的编号写入 reserved，防止未来新字段复用造成 wire 误读
            removed_nums = sorted(
                set(ex_nums.get(name, {}).values()) - assigned_numbers
            )
            if removed_nums:
                reserved_stmt = ", ".join(str(n) for n in removed_nums)
                lines.append(f"  reserved {reserved_stmt};")

            for f, fnum in pending:
                is_message_or_map_or_rep = (
                    f["type"].startswith(("repeated ", "map<"))
                    or f["type"] in self.messages
                )
                opt_kw = (
                    "optional "
                    if (f["optional"] and not is_message_or_map_or_rep)
                    else ""
                )
                jn = json.dumps(f["json_name"], ensure_ascii=False)
                lines.append(f"  // {f['comment']}")
                lines.append(
                    f"  {opt_kw}{f['type']} {f['name']} = {fnum} [json_name = {jn}];"
                )
            lines.append("}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def norm_http_path(path: str) -> str:
    return re.sub(r":(\w+)", r"{\1}", path)


def _route_key(path: str) -> str:
    """路由匹配键：路径参数统一为 {}，忽略 proto 快照与 OpenAPI 之间的参数名差异"""
    return re.sub(r"\{[^}]+\}", "{}", norm_http_path(path))


def load_published_rpc_names() -> dict[tuple[str, str, str], str]:
    """从已发布 proto 快照提取「provider+路径+方法 -> RPC 名」，冻结已发布契约的命名"""
    names: dict[tuple[str, str, str], str] = {}
    for provider in DOMAIN_BY_PREFIX:
        for proto_path in sorted((ROOT / "proto" / provider).rglob("*.proto")):
            text = proto_path.read_text(encoding="utf-8")
            for m in re.finditer(
                r"//\s*(\w+)\s*对应内部 HTTP 接口：(\w+)\s+([^\s（(]+)", text
            ):
                rpc, method, path = m.group(1), m.group(2), m.group(3)
                names[(provider, _route_key(path), method)] = rpc
    return names


def load_published_rpc_order() -> dict[tuple[str, str], list[str]]:
    """从已发布 proto 快照提取各 service 块内 RPC 声明顺序，保证重生成时声明顺序与已发布一致"""
    order: dict[tuple[str, str], list[str]] = {}
    for provider in DOMAIN_BY_PREFIX:
        for proto_path in sorted((ROOT / "proto" / provider).rglob("*.proto")):
            text = proto_path.read_text(encoding="utf-8")
            rpcs = re.findall(r"^\s*rpc\s+(\w+)\(", text, re.MULTILINE)
            if rpcs:
                order[(provider, proto_path.stem)] = rpcs
    return order


def load_published_service_names() -> dict[tuple[str, str], str]:
    """从已发布 proto 快照提取各业务域的 service 名（如 ArticleLikeInternalService），冻结命名"""
    names: dict[tuple[str, str], str] = {}
    for provider in DOMAIN_BY_PREFIX:
        for proto_path in sorted((ROOT / "proto" / provider).rglob("*.proto")):
            text = proto_path.read_text(encoding="utf-8")
            m = re.search(r"service\s+(\w+)\s*\{", text)
            if m:
                names[(provider, proto_path.stem)] = m.group(1)
    return names


def derive_rpc_name(provider: str, path: str, method: str, op: dict[str, Any]) -> str:
    """按各服务 operationId 约定推导新增接口的 RPC 名"""
    if provider == "fastapi":
        override = FASTAPI_RPC_NAME_OVERRIDES.get((path, method))
        if override:
            return override
        raise ValueError(
            f"FastAPI 新增内部接口需在 FASTAPI_RPC_NAME_OVERRIDES 登记语义化 RPC 名: {method} {path}"
        )
    oid = op.get("operationId") or ""
    if provider == "spring":
        if not oid:
            raise ValueError(f"Spring operationId 缺失: {method} {path}")
        return oid[:1].upper() + oid[1:]
    if provider == "nestjs":
        name = oid.split("_", 1)[-1]
        if not name:
            raise ValueError(f"NestJS operationId 无法推导: {method} {path} oid={oid}")
        return name[:1].upper() + name[1:]
    if provider == "gozero":
        m = re.search(r"([A-Za-z0-9]+)Handler$", oid)
        if m:
            return m.group(1)[:1].upper() + m.group(1)[1:]
        raise ValueError(f"GoZero operationId 无法推导: {method} {path} oid={oid}")
    raise ValueError(f"未知 provider: {provider}")


def derive_routes(
    docs: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """扫描 OpenAPI 派生全部内部 gRPC 路由：枚举 internal 接口、映射业务域、推导命名与幂等性"""
    published = load_published_rpc_names()
    service_names = load_published_service_names()
    routes: list[dict[str, Any]] = []
    for provider, doc in docs.items():
        for raw_path, item in doc["paths"].items():
            if "/internal/" not in raw_path and not raw_path.endswith("/internal"):
                continue
            path = norm_http_path(raw_path)
            prefix = (
                path.split("/internal/")[0]
                if "/internal/" in path
                else path[: -len("/internal")]
            )
            domain = DOMAIN_BY_PREFIX[provider].get(prefix)
            if not domain:
                raise ValueError(
                    f"内部接口资源前缀未在 DOMAIN_BY_PREFIX 登记: {provider} {prefix}（{path}）"
                )
            for m, op in item.items():
                if m not in ("get", "post", "put", "delete", "patch"):
                    continue
                method = m.upper()
                rpc = published.get((provider, _route_key(path), method))
                if rpc is None:
                    rpc = derive_rpc_name(provider, path, method, op)
                idempotent = (
                    True if method == "GET" else (provider, path) in READONLY_POST_PATHS
                )
                routes.append(
                    {
                        "provider": provider,
                        "domain": domain,
                        "service": service_names.get(
                            (provider, domain), f"{domain.capitalize()}InternalService"
                        ),
                        "rpc": rpc,
                        "http_method": method,
                        "http_path": path,
                        "idempotent": idempotent,
                        "required_service_name": REQUIRED_SERVICE_NAMES.get(
                            (provider, path, method), ""
                        ),
                        "response_type_override": RESPONSE_TYPE_OVERRIDES.get(
                            (provider, path, method), ""
                        ),
                    }
                )
    return routes


def generate_all() -> dict[Path, str]:
    docs = {k: json.loads(v.read_text(encoding="utf-8")) for k, v in DOCS.items()}
    routes = derive_routes(docs)
    published_order = load_published_rpc_order()
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for r in routes:
        key = (r["provider"], r["domain"], r["service"])
        grouped.setdefault(key, []).append(r)
    # 各 service 内 RPC 按已发布快照的声明顺序排列，新增 RPC 追加在末尾，保证已发布契约零 diff
    for (provider, domain, _service), group in grouped.items():
        order = published_order.get((provider, domain), [])
        rank = {rpc: i for i, rpc in enumerate(order)}
        group.sort(key=lambda r: rank.get(r["rpc"], len(rank)))

    outputs: dict[Path, str] = {}
    for (provider, domain, service), group in sorted(grouped.items()):
        b = ProtoDomainBuilder(provider, domain, service, docs[provider], group)
        # 先构建全部 request/response，确保内联消息与引用消息都注册后再渲染
        meta = []
        for r in group:
            http_path = norm_http_path(r["http_path"])
            op = (docs[provider]["paths"].get(http_path) or {}).get(
                r["http_method"].lower()
            )
            if not op:
                raise ValueError(
                    f"OpenAPI 未找到 {provider} {r['http_method']} {http_path}（RPC {r['rpc']}）"
                )
            # 构造阶段也同步生成 Request/Response 字段并缓存
            req_name = f"{r['rpc']}Request"
            resp_name = f"{r['rpc']}Response"
            meta.append((r, op, req_name, resp_name))

        # 先构建非 req/resp 的外部引用消息，再构建 req/resp（其内部逻辑幂等）
        # build_request / build_response 会注册 messages，若重复调用需先清空
        built_reqs: dict[str, list[dict[str, Any]]] = {}
        built_resps: dict[str, list[dict[str, Any]]] = {}
        # 临时保存 build 方法调用：逐个构建并保留结果
        for r, op, req_name, resp_name in meta:
            # 清理同名以支持重复构建安全
            b.messages.pop(req_name, None)
            b.messages.pop(resp_name, None)
            b.build_request(r, op)
            b.build_response(r, op)
            built_reqs[req_name] = b.messages[req_name]
            built_resps[resp_name] = b.messages[resp_name]

        out_path = ROOT / "proto" / provider / domain / f"{domain}.proto"
        content = b.render()
        # render 内字段编号持久化分配：已有字段保持原编号与原顺序，新字段追加尾部并取新编号
        outputs[out_path] = content
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="从 OpenAPI schema 生成强类型 proto 契约"
    )
    parser.add_argument(
        "--check", action="store_true", help="只检查产物是否与生成器一致，不写文件"
    )
    args = parser.parse_args()

    outputs = generate_all()
    changed: list[str] = []
    for path, content in sorted(outputs.items(), key=lambda kv: str(kv[0])):
        existing = path.read_text(encoding="utf-8") if path.exists() else None
        if existing != content:
            changed.append(str(path.relative_to(ROOT)))
            if not args.check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")

    if args.check and changed:
        for p in changed:
            print(f"[ERROR] proto 契约与 OpenAPI 生成器不同步: {p}")
        return 1
    docs = {k: json.loads(v.read_text(encoding="utf-8")) for k, v in DOCS.items()}
    route_count = len(derive_routes(docs))
    print(
        f"[INFO] 强类型 proto 生成{'检查通过' if args.check else '完成'}：{len(outputs)} 个文件，{route_count} 个 RPC"
        + (f"，更新 {len(changed)} 个" if changed else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
