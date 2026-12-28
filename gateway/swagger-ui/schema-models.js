/**
 * Swagger UI 数据模型面板（类似 Apifox 的数据模型视图）
 *
 * 数据源为当前服务 OpenAPI 的 components.schemas（不按外部/内部模式裁剪模型本身），
 * 左侧为模型搜索、引用模块筛选与模型列表，右侧为字段表、$ref 跳转、嵌套展开与引用接口列表。
 */
(function (root) {
  "use strict";

  var METHODS = ["get", "post", "put", "delete", "patch"];
  var state = {
    initialized: false,
    panel: null,
    sidebarList: null,
    detailEl: null,
    countEl: null,
    summaryEl: null,
    onJumpToInterface: null,
    spec: null,
    models: {},
    modelRefs: {},
    usage: {},
    tagsByModel: {},
    tagList: [],
    selected: "",
    search: "",
    moduleFilter: "",
    itemsContainer: null,
  };

  // ==================== Schema 工具（纯函数，浏览器与 Node 测试共用） ====================

  function refModelName(schema) {
    if (!schema || typeof schema.$ref !== "string") return "";
    var prefix = "#/components/schemas/";
    if (schema.$ref.indexOf(prefix) !== 0) return "";
    return decodeURIComponent(schema.$ref.slice(prefix.length));
  }

  function isNullable(schema) {
    if (!schema || typeof schema !== "object") return false;
    if (schema.nullable === true) return true;
    if (Array.isArray(schema.type) && schema.type.indexOf("null") >= 0) return true;
    if (Array.isArray(schema.oneOf)) {
      return schema.oneOf.some(function (item) {
        return item && (item.type === "null" || isNullable(item));
      });
    }
    if (Array.isArray(schema.anyOf)) {
      return schema.anyOf.some(function (item) {
        return item && (item.type === "null" || isNullable(item));
      });
    }
    return false;
  }

  function typeText(schema, depth) {
    if (!schema || typeof schema !== "object") return "any";
    if ((depth || 0) > 8) return "object";
    var ref = refModelName(schema);
    if (ref) return ref;
    if (Array.isArray(schema.allOf) && schema.allOf.length) {
      return (
        schema.allOf
          .map(function (s) {
            return typeText(s, (depth || 0) + 1);
          })
          .join(" & ") + (isNullable(schema) ? " | null" : "")
      );
    }
    var union = schema.oneOf || schema.anyOf;
    if (Array.isArray(union) && union.length) {
      return union
        .map(function (s) {
          return typeText(s, (depth || 0) + 1);
        })
        .join(" | ");
    }
    if (Array.isArray(schema.type)) {
      var types = schema.type.filter(function (t) {
        return t !== "null";
      });
      var label = types.length
        ? types
            .map(function (t) {
              return typeText({ type: t }, (depth || 0) + 1);
            })
            .join(" | ")
        : "null";
      if (schema.type.indexOf("null") >= 0) label += " | null";
      return label;
    }
    var t = schema.type || (schema.properties ? "object" : "");
    if (t === "array") {
      return "array<" + typeText(schema.items || {}, (depth || 0) + 1) + ">";
    }
    if (t === "object") {
      var ap = schema.additionalProperties;
      if (ap && typeof ap === "object") {
        return "map<string, " + typeText(ap, (depth || 0) + 1) + ">";
      }
      return "object";
    }
    if (t === "string" || t === "integer" || t === "number") {
      return schema.format ? t + "(" + schema.format + ")" : t || "any";
    }
    return t || "any";
  }

  function directRefLinkName(schema) {
    if (!schema || typeof schema !== "object") return "";
    var direct = refModelName(schema);
    if (direct) return direct;
    if (schema.type === "array" && schema.items) {
      return refModelName(schema.items);
    }
    return "";
  }

  function compactValue(value, maxLength) {
    if (value === undefined) return "";
    var text;
    try {
      text = JSON.stringify(value);
    } catch (e) {
      text = String(value);
    }
    if (text === undefined) text = String(value);
    var limit = maxLength || 80;
    return text.length > limit ? text.slice(0, limit - 1) + "…" : text;
  }

  function collectRefsDeep(node, out, seen) {
    if (!node || typeof node !== "object") return;
    var seenObjs = seen || new Set();
    if (seenObjs.has(node)) return;
    seenObjs.add(node);
    var ref = refModelName(node);
    if (ref) out.add(ref);
    if (Array.isArray(node)) {
      node.forEach(function (item) {
        collectRefsDeep(item, out, seenObjs);
      });
      return;
    }
    Object.keys(node).forEach(function (key) {
      if (key === "$ref") return;
      collectRefsDeep(node[key], out, seenObjs);
    });
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function buildSample(schema, depth, seenRefs) {
    if (!schema || typeof schema !== "object") return null;
    var d = depth || 0;
    if (d > 4) return null;
    var ref = refModelName(schema);
    if (ref) {
      var seen = seenRefs || new Set();
      if (seen.has(ref) || !state.models[ref]) return null;
      var nextSeen = new Set(seen);
      nextSeen.add(ref);
      return buildSample(state.models[ref], d + 1, nextSeen);
    }
    if (schema.example !== undefined) return schema.example;
    if (schema.default !== undefined) return schema.default;
    if (Array.isArray(schema.enum) && schema.enum.length) return schema.enum[0];
    if (Array.isArray(schema.allOf) && schema.allOf.length) {
      var merged = {};
      schema.allOf.forEach(function (part) {
        var value = buildSample(part, d + 1, seenRefs);
        if (value && typeof value === "object" && !Array.isArray(value)) {
          Object.keys(value).forEach(function (k) {
            merged[k] = value[k];
          });
        }
      });
      return merged;
    }
    var union = schema.oneOf || schema.anyOf;
    if (Array.isArray(union) && union.length) return buildSample(union[0], d + 1, seenRefs);
    var type = schema.type;
    if (Array.isArray(type)) type = type.filter(function (t) { return t !== "null"; })[0];
    if (type === "object" || schema.properties || schema.additionalProperties) {
      var obj = {};
      var props = collectProps(schema, new Set(), 0).props;
      Object.keys(props).slice(0, 30).forEach(function (key) {
        obj[key] = buildSample(props[key], d + 1, seenRefs);
      });
      return obj;
    }
    if (type === "array") {
      var item = buildSample(schema.items || {}, d + 1, seenRefs);
      return item === null || item === undefined ? [] : [item];
    }
    if (type === "string") {
      if (schema.format === "date-time") return "2026-01-01T00:00:00Z";
      if (schema.format === "date") return "2026-01-01";
      return schema.format === "email" ? "user@example.com" : "string";
    }
    if (type === "integer") return 0;
    if (type === "number") return 0.0;
    if (type === "boolean") return false;
    return null;
  }

  // 合并 allOf / $ref 下的对象属性与 required 列表（仅用于字段表展示，不改动原模型）
  function collectProps(schema, seenRefs, depth) {
    var result = { props: {}, required: [] };
    if (!schema || typeof schema !== "object" || (depth || 0) > 8) return result;
    var ref = refModelName(schema);
    if (ref) {
      if (seenRefs.has(ref) || !state.models[ref]) return result;
      var next = new Set(seenRefs);
      next.add(ref);
      return collectProps(state.models[ref], next, (depth || 0) + 1);
    }
    function mergeInto(target) {
      var child = collectProps(target, new Set(seenRefs), (depth || 0) + 1);
      Object.keys(child.props).forEach(function (key) {
        result.props[key] = child.props[key];
      });
      child.required.forEach(function (key) {
        if (result.required.indexOf(key) < 0) result.required.push(key);
      });
    }
    if (Array.isArray(schema.allOf)) schema.allOf.forEach(mergeInto);
    if (schema.properties && typeof schema.properties === "object") {
      Object.keys(schema.properties).forEach(function (key) {
        result.props[key] = schema.properties[key];
      });
    }
    if (Array.isArray(schema.required)) {
      schema.required.forEach(function (key) {
        if (result.required.indexOf(key) < 0) result.required.push(key);
      });
    }
    return result;
  }

  // 内联嵌套结构（没有可跳转的 $ref 链接时支持展开子表）
  function inlineSubSchema(schema) {
    if (!schema || typeof schema !== "object") return null;
    if (refModelName(schema)) return null;
    if (Array.isArray(schema.allOf) && schema.allOf.length) return schema;
    if (schema.properties && Object.keys(schema.properties).length) return schema;
    if (schema.type === "array" && schema.items) {
      var itemSub = inlineSubSchema(schema.items);
      if (itemSub) return itemSub;
    }
    if (schema.additionalProperties && typeof schema.additionalProperties === "object") {
      return inlineSubSchema(schema.additionalProperties);
    }
    return null;
  }

  function computeIndexes(spec) {
    state.models = (spec && spec.components && spec.components.schemas) || {};
    var names = Object.keys(state.models);
    state.modelRefs = {};
    var modelRefSets = {};
    names.forEach(function (name) {
      var set = new Set();
      collectRefsDeep(state.models[name], set, new Set());
      set.delete(name);
      modelRefSets[name] = set;
    });
    function transitive(name, visiting) {
      if (state.modelRefs[name]) return state.modelRefs[name];
      var visit = visiting || new Set();
      if (visit.has(name)) return new Set();
      visit.add(name);
      var out = new Set();
      (modelRefSets[name] || new Set()).forEach(function (ref) {
        if (ref === name) return;
        out.add(ref);
        transitive(ref, visit).forEach(function (r2) {
          out.add(r2);
        });
      });
      visit.delete(name);
      state.modelRefs[name] = out;
      return out;
    }
    names.forEach(function (name) {
      transitive(name, new Set());
    });

    state.usage = {};
    names.forEach(function (name) {
      state.usage[name] = [];
    });
    var usageKeys = {};
    names.forEach(function (name) {
      usageKeys[name] = {};
    });

    var paths = (spec && spec.paths) || {};
    Object.keys(paths).forEach(function (path) {
      var item = paths[path];
      if (!item || typeof item !== "object") return;
      METHODS.forEach(function (method) {
        var op = item[method];
        if (!op || typeof op !== "object") return;
        var direct = new Set();
        collectRefsDeep(op, direct, new Set());
        var usedModels = new Set();
        direct.forEach(function (ref) {
          usedModels.add(ref);
          var nested = state.modelRefs[ref] || new Set();
          nested.forEach(function (n) {
            usedModels.add(n);
          });
        });
        var tag = (Array.isArray(op.tags) && op.tags[0]) || "未分组";
        usedModels.forEach(function (modelName) {
          if (!state.usage[modelName]) return;
          var key = method + " " + path;
          if (usageKeys[modelName][key]) return;
          usageKeys[modelName][key] = true;
          state.usage[modelName].push({
            method: method.toUpperCase(),
            path: path,
            tag: tag,
            operationId: op.operationId || "",
          });
        });
      });
    });

    var tagSet = {};
    state.tagsByModel = {};
    names.forEach(function (name) {
      var tags = [];
      state.usage[name].forEach(function (u) {
        if (tags.indexOf(u.tag) < 0) tags.push(u.tag);
        tagSet[u.tag] = true;
      });
      tags.sort();
      state.tagsByModel[name] = tags;
    });
    state.tagList = Object.keys(tagSet).sort();
  }

  function isInternalPath(path) {
    return /^\/[^/]+\/internal(?:\/|$)/.test(path || "");
  }

  function formatDescDetails(prop) {
    var lines = [];
    if (prop && prop.description) lines.push(String(prop.description));
    var extras = [];
    if (prop && Array.isArray(prop.enum) && prop.enum.length) {
      extras.push("枚举: " + prop.enum.map(function (v) { return String(v); }).join(" / "));
    }
    if (prop && prop.default !== undefined) {
      extras.push("默认: " + compactValue(prop.default, 60));
    }
    if (extras.length) lines.push(extras.join("；"));
    return lines;
  }

  // ==================== 渲染 ====================

  function renderFieldTable(schema, depth) {
    var wrap = el("div", "schema-table-wrap");
    var collected = collectProps(schema, new Set(), 0);
    var propNames = Object.keys(collected.props).sort(function (a, b) {
      return a.localeCompare(b, "zh-Hans-CN");
    });
    if (!propNames.length) {
      wrap.appendChild(el("div", "schema-muted", "无可展示的子字段定义"));
      return wrap;
    }
    var table = el("table", "schema-field-table");
    var thead = el("thead");
    var headRow = el("tr");
    ["字段名", "类型", "必填", "说明", "示例"].forEach(function (h) {
      headRow.appendChild(el("th", "", h));
    });
    thead.appendChild(headRow);
    table.appendChild(thead);
    var tbody = el("tbody");
    propNames.forEach(function (name) {
      var prop = collected.props[name] || {};
      var req = collected.required.indexOf(name) >= 0;
      var tr = el("tr");
      var nameTd = el("td", "schema-col-name");
      nameTd.appendChild(el("code", "", name));
      var linkName = directRefLinkName(prop);
      var sub = inlineSubSchema(prop);

      var typeTd = el("td", "schema-col-type");
      if (linkName && state.models[linkName]) {
        var linkBtn = el("button", "schema-ref-link", typeText(prop));
        linkBtn.type = "button";
        linkBtn.title = "跳转到数据模型 " + linkName;
        linkBtn.addEventListener("click", function () {
          selectModel(linkName, true);
        });
        typeTd.appendChild(linkBtn);
      } else {
        typeTd.appendChild(el("span", "schema-type-text", typeText(prop)));
      }

      var reqTd = el("td", "schema-col-req");
      reqTd.appendChild(el("span", req ? "schema-req-yes" : "schema-req-no", req ? "必填" : "可选"));

      var descTd = el("td", "schema-col-desc");
      var lines = formatDescDetails(prop);
      lines.forEach(function (line, index) {
        if (index > 0) descTd.appendChild(document.createElement("br"));
        descTd.appendChild(document.createTextNode(line));
      });
      if (!lines.length) descTd.appendChild(el("span", "schema-muted", "-"));

      var exTd = el("td", "schema-col-example");
      var exampleVal = prop.example !== undefined ? prop.example : prop.default;
      if (exampleVal === undefined && Array.isArray(prop.enum) && prop.enum.length) {
        exampleVal = prop.enum[0];
      }
      if (exampleVal !== undefined) {
        var exCode = el("code", "schema-example-code", compactValue(exampleVal, 80));
        exCode.title = compactValue(exampleVal, 1000);
        exTd.appendChild(exCode);
      } else {
        exTd.appendChild(el("span", "schema-muted", "-"));
      }

      if (sub && depth < 3) {
        var expandBtn = el("button", "schema-expand-btn", "▸");
        expandBtn.type = "button";
        expandBtn.title = "展开内联子字段";
        var childRow = el("tr", "schema-subrow");
        childRow.hidden = true;
        var childTd = el("td", "");
        childTd.colSpan = 5;
        childRow.appendChild(childTd);
        var childRendered = false;
        expandBtn.addEventListener("click", function () {
          childRow.hidden = !childRow.hidden;
          expandBtn.textContent = childRow.hidden ? "▸" : "▾";
          if (!childRow.hidden && !childRendered) {
            childRendered = true;
            childTd.appendChild(renderFieldTable(sub, depth + 1));
          }
        });
        nameTd.appendChild(expandBtn);
        tbody.appendChild(tr);
        tbody.appendChild(childRow);
      } else {
        tbody.appendChild(tr);
      }
      [nameTd, typeTd, reqTd, descTd, exTd].forEach(function (cell) {
        if (cell.parentNode !== tr) tr.appendChild(cell);
      });
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function renderDetail() {
    if (!state.detailEl) return;
    state.detailEl.innerHTML = "";
    var name = state.selected;
    if (!name || !state.models[name]) {
      var empty = el("div", "schema-card schema-muted", state.countEl && Number(state.countEl.textContent) === 0 ? "当前服务没有 components.schemas 数据模型" : "请在左侧选择一个数据模型");
      state.detailEl.appendChild(empty);
      return;
    }
    var model = state.models[name];

    var headCard = el("section", "schema-card schema-model-card");
    var headRow = el("div", "schema-model-head");
    headRow.appendChild(el("h2", "schema-model-title", name));
    var kindLabel = Array.isArray(model.type) ? model.type.join(" | ") : model.type || (model.properties ? "object" : "schema");
    headRow.appendChild(el("span", "schema-type-badge", kindLabel));
    var propsInfo = collectProps(model, new Set(), 0);
    var propCount = Object.keys(propsInfo.props).length;
    if (propCount) headRow.appendChild(el("span", "schema-count-badge", propCount + " 个字段"));
    headCard.appendChild(headRow);
    if (model.description) headCard.appendChild(el("div", "schema-desc", model.description));

    var usage = state.usage[name] || [];
    var usageWrap = el("div", "schema-usage-block");
    usageWrap.appendChild(el("div", "schema-section-label", "引用接口（" + usage.length + "）"));
    if (!usage.length) {
      usageWrap.appendChild(el("div", "schema-muted", "当前服务 paths 中未引用到该模型（可能为公共基础模型或仅被其他服务引用）"));
    } else {
      var chips = el("div", "schema-usage-chips");
      usage.forEach(function (u) {
        var btn = el("button", "schema-usage-chip", u.method + " " + u.path);
        btn.type = "button";
        btn.title = u.tag + " · 点击切换到对应接口页定位该接口";
        btn.addEventListener("click", function () {
          if (typeof state.onJumpToInterface === "function") {
            state.onJumpToInterface({
              method: u.method,
              path: u.path,
              tag: u.tag,
              internal: isInternalPath(u.path),
            });
          }
        });
        chips.appendChild(btn);
      });
      usageWrap.appendChild(chips);
    }
    headCard.appendChild(usageWrap);
    state.detailEl.appendChild(headCard);

    var fieldsCard = el("section", "schema-card");
    var fieldsHead = el("div", "schema-card-head");
    fieldsHead.appendChild(el("h3", "schema-section-title", "字段定义"));
    if (propCount) fieldsHead.appendChild(el("span", "schema-count-badge", propCount + " 项"));
    fieldsCard.appendChild(fieldsHead);
    fieldsCard.appendChild(renderFieldTable(model, 0));
    state.detailEl.appendChild(fieldsCard);

    var sampleCard = el("section", "schema-card schema-sample-card");
    var sampleDetails = el("details", "schema-details");
    sampleDetails.open = true;
    sampleDetails.appendChild(el("summary", "schema-summary", "示例 JSON"));
    var sampleText;
    try {
      sampleText = JSON.stringify(buildSample(model, 0, new Set()), null, 2);
    } catch (e) {
      sampleText = String(e && e.message ? e.message : e);
    }
    if (sampleText.length > 30000) sampleText = sampleText.slice(0, 30000) + "\n…（示例过长已截断）";
    sampleDetails.appendChild(el("pre", "schema-sample-pre", sampleText));
    sampleCard.appendChild(sampleDetails);
    state.detailEl.appendChild(sampleCard);
  }

  function modelMatchesFilter(name) {
    var q = state.search.trim().toLowerCase();
    if (q) {
      var model = state.models[name] || {};
      var desc = String(model.description || "").toLowerCase();
      var inProps = Object.keys(collectProps(model, new Set(), 0).props).some(function (k) {
        return k.toLowerCase().indexOf(q) >= 0;
      });
      if (name.toLowerCase().indexOf(q) < 0 && desc.indexOf(q) < 0 && !inProps) return false;
    }
    if (state.moduleFilter && state.tagsByModel[name] && state.tagsByModel[name].indexOf(state.moduleFilter) < 0) {
      return false;
    }
    return true;
  }

  function renderSidebarItems() {
    if (!state.itemsContainer) return;
    var container = state.itemsContainer;
    container.innerHTML = "";
    var names = Object.keys(state.models).sort().filter(modelMatchesFilter);
    if (state.summaryEl) {
      state.summaryEl.textContent = names.length === Object.keys(state.models).length
        ? "共 " + names.length + " 个模型"
        : "筛选出 " + names.length + " / " + Object.keys(state.models).length + " 个模型";
    }
    if (!names.length) {
      container.appendChild(el("div", "schema-muted schema-empty-item", "无匹配模型"));
      return;
    }
    names.forEach(function (name) {
      var btn = el("button", "schema-model-item" + (name === state.selected ? " active" : ""));
      btn.type = "button";
      btn.setAttribute("data-model", name);
      btn.title = (state.models[name] && state.models[name].description) || name;
      var indicator = el("span", "tag-indicator");
      btn.appendChild(indicator);
      btn.appendChild(el("span", "tag-label", name));
      var count = Object.keys(collectProps(state.models[name], new Set(), 0).props).length;
      if (count) btn.appendChild(el("span", "tag-count", count));
      btn.addEventListener("click", function () {
        selectModel(name, true);
        if (typeof state.closeMobileDrawer === "function") state.closeMobileDrawer();
      });
      container.appendChild(btn);
    });
  }

  function renderSidebarModels() {
    if (!state.sidebarList) state.sidebarList = document.getElementById("sidebarTagList");
    if (!state.sidebarList) return;
    state.sidebarList.innerHTML = "";

    var tools = el("div", "schema-sidebar-tools");
    var search = document.createElement("input");
    search.type = "search";
    search.className = "schema-search-input";
    search.placeholder = "搜索模型名、字段或说明";
    search.value = state.search;
    search.setAttribute("aria-label", "搜索数据模型");
    search.addEventListener("input", function () {
      state.search = search.value;
      renderSidebarItems();
    });
    tools.appendChild(search);

    var select = document.createElement("select");
    select.className = "schema-module-select";
    select.setAttribute("aria-label", "按引用模块筛选模型");
    var optAll = document.createElement("option");
    optAll.value = "";
    optAll.textContent = "全部模块（按引用接口）";
    select.appendChild(optAll);
    state.tagList.forEach(function (tag) {
      var opt = document.createElement("option");
      opt.value = tag;
      opt.textContent = tag;
      select.appendChild(opt);
    });
    select.value = state.tagList.indexOf(state.moduleFilter) >= 0 ? state.moduleFilter : "";
    state.moduleFilter = select.value;
    select.addEventListener("change", function () {
      state.moduleFilter = select.value;
      renderSidebarItems();
    });
    tools.appendChild(select);
    state.sidebarList.appendChild(tools);

    state.summaryEl = el("div", "schema-sidebar-summary", "");
    state.sidebarList.appendChild(state.summaryEl);
    state.itemsContainer = el("div", "schema-model-items");
    state.sidebarList.appendChild(state.itemsContainer);
    renderSidebarItems();
  }

  function selectModel(name, scrollSidebar) {
    if (!name || !state.models[name]) return;
    state.selected = name;
    renderDetail();
    if (state.itemsContainer) {
      var activeFound = null;
      Array.prototype.forEach.call(state.itemsContainer.children, function (child) {
        var isMatch = child.getAttribute && child.getAttribute("data-model") === name;
        if (child.classList) child.classList.toggle("active", !!isMatch);
        if (isMatch) activeFound = child;
      });
      if (!activeFound && scrollSidebar) {
        // 目标模型被当前筛选隐藏时清空筛选后重新显示
        state.search = "";
        state.moduleFilter = "";
        renderSidebarModels();
        return;
      }
      if (activeFound && scrollSidebar && activeFound.scrollIntoView) {
        activeFound.scrollIntoView({ block: "nearest" });
      }
    } else if (scrollSidebar) {
      renderSidebarModels();
    }
  }

  function init(options) {
    options = options || {};
    state.onJumpToInterface = options.onJumpToInterface || null;
    state.closeMobileDrawer = options.closeMobileDrawer || null;
    state.panel = options.panel || document.getElementById("schema-models");
    state.sidebarList = options.sidebarList || document.getElementById("sidebarTagList");
    if (!state.panel) return;
    if (!state.initialized || !state.detailEl || !state.panel.contains(state.detailEl)) {
      state.panel.innerHTML = "";
      var header = el("div", "schema-models-header");
      var titleRow = el("div", "schema-header-title-row");
      titleRow.appendChild(el("div", "schema-title", "数据模型"));
      state.countEl = el("span", "schema-count-badge", "0");
      titleRow.appendChild(state.countEl);
      header.appendChild(titleRow);
      header.appendChild(
        el(
          "div",
          "schema-hint",
          "展示当前服务 OpenAPI components.schemas 的全部数据模型：支持字段/说明搜索、按引用模块筛选、$ref 模型跳转、内联嵌套字段展开与引用接口定位。"
        )
      );
      state.panel.appendChild(header);
      state.detailEl = el("div", "schema-detail");
      state.panel.appendChild(state.detailEl);
      state.initialized = true;
    }
  }

  function setLoading(text) {
    if (state.detailEl) {
      state.detailEl.innerHTML = "";
      state.detailEl.appendChild(el("div", "schema-card schema-muted", text || "正在加载数据模型..."));
    }
  }

  function loadSpecData(spec) {
    state.spec = spec || {};
    computeIndexes(state.spec);
    var names = Object.keys(state.models).sort();
    if (state.countEl) state.countEl.textContent = String(names.length);
    if (state.selected && !state.models[state.selected]) {
      state.selected = names[0] || "";
    } else if (!state.selected) {
      state.selected = names[0] || "";
    }
    renderSidebarModels();
    renderDetail();
    return names.length;
  }

  root.MixSchemaModels = {
    init: init,
    setLoading: setLoading,
    loadSpecData: loadSpecData,
    showSidebarModels: renderSidebarModels,
    selectModel: selectModel,
    formatType: typeText,
    refModelName: refModelName,
    isInternalPath: isInternalPath,
  };
})(typeof window !== "undefined" ? window : globalThis);
