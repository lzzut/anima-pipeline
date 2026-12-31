import copy

MAX_NODES = 350
ERROR_HINT = "请从 ComfyUI 导出 API 格式"
BASE_WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
CONTROL_VALUES = {"fixed", "randomize", "increment", "decrement"}
OUTPUT_TYPES = {"SaveImage", "PreviewImage"}
IGNORED_TYPES = {"Note", "MarkdownNote"}


def fail(reason):
    raise ValueError(f"{reason}；{ERROR_HINT}")


def convert(document, info):
    if not isinstance(document, dict):
        fail("工作流必须是 JSON 对象")
    if isinstance(document.get("nodes"), list):
        return convert_ui_graph(document, info)
    if "prompt" in document:
        prompt_graph = document.get("prompt")
        if not isinstance(prompt_graph, dict):
            fail("prompt 字段必须是 API 节点字典")
        return convert_api_graph(prompt_graph)
    return convert_api_graph(document)


def convert_api_graph(graph):
    if not isinstance(graph, dict):
        fail("工作流必须是 JSON 对象")
    if len(graph) > MAX_NODES:
        fail(f"工作流节点数量超过 {MAX_NODES} 个上限")
    converted = {}
    for raw_id, raw_node in graph.items():
        node_id = str(raw_id)
        if node_id in converted:
            fail(f"节点 ID 规范化后重复: {node_id}")
        if not isinstance(raw_node, dict):
            fail(f"节点 {node_id} 必须是 JSON 对象")
        class_type = raw_node.get("class_type")
        inputs = raw_node.get("inputs")
        if not isinstance(class_type, str) or not class_type:
            fail(f"节点 {node_id} 缺少有效的 class_type")
        if not isinstance(inputs, dict):
            fail(f"节点 {node_id} 缺少有效的 inputs 字典")
        converted[node_id] = {
            "class_type": class_type,
            "inputs": copy.deepcopy(inputs),
        }
    return converted


def convert_ui_graph(document, info):
    if not isinstance(info, dict):
        fail("节点规格 info 必须是对象")
    raw_nodes = document.get("nodes")
    if not isinstance(raw_nodes, list):
        fail("画布 nodes 必须是数组")
    raw_links = document.get("links", [])
    if not isinstance(raw_links, list):
        fail("画布 links 必须是数组")
    links = parse_links(raw_links)
    nodes_by_id = {}
    for raw_node in raw_nodes:
        if not isinstance(raw_node, dict):
            fail("画布节点必须是 JSON 对象")
        raw_id = raw_node.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)):
            fail("画布节点缺少有效 ID")
        node_id = str(raw_id)
        if not node_id:
            fail("画布节点 ID 不能为空")
        if node_id in nodes_by_id:
            fail(f"画布节点 ID 重复: {node_id}")
        nodes_by_id[node_id] = raw_node
    subgraph_ids = collect_subgraph_ids(document)
    roots = []
    for node_id, node in nodes_by_id.items():
        node_type = node.get("type")
        if isinstance(node_type, str) and node_type in OUTPUT_TYPES:
            roots.append(node_id)
    if not roots:
        return {}
    output = {}
    context = {
        "nodes_by_id": nodes_by_id,
        "links": links,
        "info": info,
        "subgraph_ids": subgraph_ids,
        "output": output,
        "processing": set(),
    }
    for root_id in roots:
        process_node(root_id, context)
    return {
        node_id: output[node_id]
        for node_id in sorted(output, key=node_sort_key)
    }


def node_sort_key(node_id):
    if node_id.isdigit():
        return (0, int(node_id), node_id)
    return (1, 0, node_id)


def collect_subgraph_ids(document):
    identifiers = set()
    containers = []
    definitions = document.get("definitions")
    if isinstance(definitions, dict):
        containers.append(definitions.get("subgraphs"))
    containers.append(document.get("subgraphs"))
    for container in containers:
        if isinstance(container, list):
            for item in container:
                if isinstance(item, dict):
                    for field in ("id", "name"):
                        value = item.get(field)
                        if isinstance(value, str) and value:
                            identifiers.add(value)
        elif isinstance(container, dict):
            for key, item in container.items():
                if isinstance(key, str) and key:
                    identifiers.add(key)
                if isinstance(item, dict):
                    for field in ("id", "name"):
                        value = item.get(field)
                        if isinstance(value, str) and value:
                            identifiers.add(value)
    return identifiers


def is_subgraph_node(node, subgraph_ids):
    node_type = node.get("type")
    if isinstance(node_type, str):
        lowered = node_type.lower()
        if (
            "subgraph" in lowered
            or node_type.startswith("workflow>")
            or node_type in subgraph_ids
        ):
            return True
    if node.get("subgraph") is not None:
        return True
    properties = node.get("properties")
    if isinstance(properties, dict) and properties.get("subgraph") is not None:
        return True
    return False


def ensure_active_node(node_id, node):
    mode = node.get("mode", 0)
    if mode is None:
        mode = 0
    if mode != 0:
        fail(f"节点 {node_id}（{node.get('type')}）处于旁路或禁用状态")


def parse_links(raw_links):
    links = {}
    for raw_link in raw_links:
        if isinstance(raw_link, (list, tuple)):
            if len(raw_link) < 3:
                fail("画布连线格式无法识别")
            raw_id = raw_link[0]
            raw_origin = raw_link[1]
            raw_slot = raw_link[2]
        elif isinstance(raw_link, dict):
            raw_id = raw_link.get("id")
            raw_origin = raw_link.get("origin_id")
            raw_slot = raw_link.get("origin_slot")
        else:
            fail("画布连线格式无法识别")
        if raw_id is None or raw_origin is None or raw_slot is None:
            fail("画布连线缺少起点信息")
        if (
            isinstance(raw_slot, bool)
            or not isinstance(raw_slot, int)
            or raw_slot < 0
        ):
            fail("画布连线输出槽位无效")
        link_id = str(raw_id)
        if link_id in links:
            fail(f"画布连线 ID 重复: {link_id}")
        links[link_id] = {
            "origin_id": str(raw_origin),
            "origin_slot": raw_slot,
        }
    return links


def resolve_link(link_id, context):
    links = context["links"]
    nodes_by_id = context["nodes_by_id"]
    visited_reroutes = set()
    current_link = str(link_id)
    while True:
        link = links.get(current_link)
        if link is None:
            fail(f"连线 {current_link} 不存在，无法可靠映射")
        origin_id = link["origin_id"]
        origin_slot = link["origin_slot"]
        origin_node = nodes_by_id.get(origin_id)
        if origin_node is None:
            fail(f"连线引用了不存在的节点 {origin_id}")
        if is_subgraph_node(origin_node, context["subgraph_ids"]):
            fail(f"节点 {origin_id}（{origin_node.get('type')}）是子图或组节点")
        if origin_node.get("mode")==4 and origin_node.get("type")=="LoraLoaderModelOnly" and origin_slot==0:
            if origin_id in visited_reroutes:
                fail("旁路连线循环")
            visited_reroutes.add(origin_id)
            links_in=input_link_ids(node_input_entries(origin_node),"model")
            if len(links_in)!=1:
                fail("旁路 LoRA 未连接上游模型")
            current_link=str(links_in[0])
            continue
        ensure_active_node(origin_id, origin_node)
        origin_type = origin_node.get("type")
        if not isinstance(origin_type, str) or not origin_type:
            fail(f"节点 {origin_id} 缺少有效类型")
        if origin_type in IGNORED_TYPES:
            fail(f"节点 {origin_id} 是注释，不能作为连线来源")
        if origin_type == "Reroute":
            if origin_id in visited_reroutes:
                fail(f"Reroute 节点 {origin_id} 存在循环连线")
            visited_reroutes.add(origin_id)
            raw_inputs = origin_node.get("inputs")
            if not isinstance(raw_inputs, list):
                fail(f"Reroute 节点 {origin_id} 缺少输入连线")
            next_link = None
            for entry in raw_inputs:
                if not isinstance(entry, dict):
                    fail(f"Reroute 节点 {origin_id} 的输入格式无法识别")
                if entry.get("link") is not None:
                    if next_link is not None:
                        fail(f"Reroute 节点 {origin_id} 存在多条输入连线")
                    next_link = entry.get("link")
            if next_link is None:
                fail(f"Reroute 节点 {origin_id} 未连接上游")
            current_link = str(next_link)
            continue
        if origin_type == "PrimitiveNode":
            raw_values = origin_node.get("widgets_values")
            if not isinstance(raw_values, list) or not raw_values:
                fail(f"PrimitiveNode 节点 {origin_id} 缺少控件值")
            primitive_value = raw_values[0]
            if primitive_value is None:
                fail(f"PrimitiveNode 节点 {origin_id} 的控件值为空")
            return True, copy.deepcopy(primitive_value)
        process_node(origin_id, context)
        return False, [origin_id, origin_slot]


def process_node(node_id, context):
    output = context["output"]
    if node_id in output:
        return
    processing = context["processing"]
    if node_id in processing:
        fail(f"节点 {node_id} 存在循环依赖")
    node = context["nodes_by_id"].get(node_id)
    if node is None:
        fail(f"连线引用了不存在的节点 {node_id}")
    if is_subgraph_node(node, context["subgraph_ids"]):
        fail(f"节点 {node_id}（{node.get('type')}）是子图或组节点")
    ensure_active_node(node_id, node)
    node_type = node.get("type")
    if not isinstance(node_type, str) or not node_type:
        fail(f"节点 {node_id} 缺少有效类型")
    if node_type in IGNORED_TYPES:
        fail(f"节点 {node_id} 是注释，不能作为执行节点")
    if node_type in ("Reroute", "PrimitiveNode"):
        fail(f"节点 {node_id} 只能作为连线中转而不能直接执行")
    node_info = context["info"].get(node_type)
    if not isinstance(node_info, dict):
        fail(f"缺少节点 {node_type} 的规格信息，无法可靠映射")
    processing.add(node_id)
    try:
        inputs = convert_node_inputs(node_id, node, node_type, node_info, context)
    finally:
        processing.discard(node_id)
    if len(output) >= MAX_NODES:
        fail(f"工作流节点数量超过 {MAX_NODES} 个上限")
    output[node_id] = {"class_type": node_type, "inputs": inputs}


def ordered_input_specs(node_info):
    input_section = node_info.get("input")
    if input_section is None:
        return []
    if not isinstance(input_section, dict):
        fail("节点规格中的 input 必须是对象")
    order_section = node_info.get("input_order")
    if not isinstance(order_section, dict):
        order_section = {}
    ordered = []
    for group in ("required", "optional"):
        group_specs = input_section.get(group)
        if group_specs is None:
            group_specs = {}
        if not isinstance(group_specs, dict):
            fail("节点规格中的输入分组必须是对象")
        group_order = order_section.get(group)
        ordered_names = []
        if isinstance(group_order, list):
            for name in group_order:
                if (
                    isinstance(name, str)
                    and name in group_specs
                    and name not in ordered_names
                ):
                    ordered_names.append(name)
            for name in group_specs:
                if name not in ordered_names:
                    ordered_names.append(name)
        else:
            ordered_names = list(group_specs.keys())
        for name in ordered_names:
            ordered.append(
                {
                    "name": name,
                    "required": group == "required",
                    "spec": group_specs[name],
                }
            )
    return ordered


def classify_spec(spec):
    if not isinstance(spec, (list, tuple)) or not spec:
        fail("节点输入规格格式无法识别")
    type_part = spec[0]
    options = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    if isinstance(type_part, str):
        if not type_part:
            fail("节点输入规格缺少类型")
        is_widget = type_part in BASE_WIDGET_TYPES
    elif isinstance(type_part, list):
        is_widget = True
    else:
        fail("节点输入规格格式无法识别")
    if is_widget and options.get("forceInput"):
        is_widget = False
    return is_widget, options


def is_seed_widget(name, options):
    if options.get("control_after_generate"):
        return True
    return name.lower().endswith("seed")


def is_control_value(value):
    return isinstance(value, str) and value.lower() in CONTROL_VALUES


def node_input_entries(node):
    raw_inputs = node.get("inputs", [])
    if raw_inputs is None:
        return []
    if not isinstance(raw_inputs, list):
        fail("节点 inputs 必须是数组")
    entries = []
    for entry in raw_inputs:
        if not isinstance(entry, dict):
            fail("节点 inputs 元素必须是对象")
        entry_name = entry.get("name")
        widget = entry.get("widget")
        widget_name = widget.get("name") if isinstance(widget, dict) else None
        if not isinstance(entry_name, str) and not isinstance(widget_name, str):
            fail("节点输入缺少名称")
        entries.append(
            {
                "name": entry_name,
                "widget_name": widget_name,
                "link": entry.get("link"),
            }
        )
    return entries


def input_link_ids(entries, input_name):
    link_ids = []
    for entry in entries:
        if entry["name"] == input_name or entry["widget_name"] == input_name:
            link = entry["link"]
            if link is not None:
                link_key = str(link)
                if link_key not in link_ids:
                    link_ids.append(link_key)
    return link_ids


def ensure_known_links(entries, spec_names, node_id, node_type):
    for entry in entries:
        if entry["link"] is None:
            continue
        entry_name = (
            entry["name"] if isinstance(entry["name"], str) else entry["widget_name"]
        )
        if entry["name"] not in spec_names and entry["widget_name"] not in spec_names:
            fail(
                f"节点 {node_id}（{node_type}）的连线输入 {entry_name} 不在节点规格中"
            )


def convert_node_inputs(node_id, node, node_type, node_info, context):
    entries = node_input_entries(node)
    specs = ordered_input_specs(node_info)
    if node_type=="TextEncodeMOSSImageEdit" and any(
            entry["name"]=="images" and entry["spec"][0]=="COMFY_AUTOGROW_V3" for entry in specs):
        specs=[entry for entry in specs if entry["name"]!="images"]
        for entry in entries:
            name=entry["name"] or ""
            if name.startswith("images.image_") and name[13:].isdigit():
                specs.append({"name":name,"required":False,"spec":["IMAGE"]})
    spec_names = {entry["name"] for entry in specs}
    ensure_known_links(entries, spec_names, node_id, node_type)
    raw_values = node.get("widgets_values", [])
    if raw_values is None:
        raw_values = []
    if not isinstance(raw_values, list):
        fail(f"节点 {node_id}（{node_type}）的 widgets_values 必须是数组")
    if node_type=="LoadImageMask" and len(raw_values)==3 and raw_values[1]=="image":
        raw_values=[raw_values[0],raw_values[2]]
    if node_type in ("LoadImage","LoadImageMask") and raw_values and raw_values[-1] in ("image","upload","image_upload"):
        raw_values=raw_values[:-1]
    if node_type=="CreateBoundingBoxes" and len(raw_values)==4 and isinstance(raw_values[2],list):
        editor_state={"__value__":copy.deepcopy(raw_values[2])}
        raw_values=raw_values[:2]
        specs=[entry for entry in specs if entry["name"]!="editor_state"]
    else:
        editor_state=None
    widget_count = sum(
        1 for entry in specs if classify_spec(entry["spec"])[0]
    )
    omit_linked_placeholders = len(raw_values) < widget_count
    cursor = 0
    inputs = {"editor_state":editor_state} if editor_state is not None else {}
    for entry in specs:
        name = entry["name"]
        is_widget, options = classify_spec(entry["spec"])
        link_ids = input_link_ids(entries, name)
        if not is_widget:
            if not link_ids:
                if entry["required"]:
                    fail(
                        f"节点 {node_id}（{node_type}）缺少必填输入 {name} 的连线"
                    )
                continue
            if len(link_ids) > 1:
                fail(f"节点 {node_id}（{node_type}）的输入 {name} 存在多条连线")
            is_direct, resolved = resolve_link(link_ids[0], context)
            if is_direct:
                fail(
                    f"节点 {node_id}（{node_type}）的输入 {name} 不能直接使用 PrimitiveNode 的值"
                )
            inputs[name] = resolved
            continue
        if len(link_ids) > 1:
            fail(f"节点 {node_id}（{node_type}）的输入 {name} 存在多条连线")
        if link_ids:
            is_direct, resolved = resolve_link(link_ids[0], context)
            inputs[name] = resolved
            if omit_linked_placeholders:
                if cursor < len(raw_values) and raw_values[cursor] is None:
                    cursor += 1
            elif cursor < len(raw_values):
                cursor += 1
        else:
            if cursor >= len(raw_values):
                if not entry["required"]:
                    continue
                fail(f"节点 {node_id}（{node_type}）缺少控件 {name} 的值")
            widget_value = raw_values[cursor]
            cursor += 1
            if widget_value is None:
                fail(
                    f"节点 {node_id}（{node_type}）的控件 {name} 只有占位值，未找到对应连线"
                )
            inputs[name] = copy.deepcopy(widget_value)
        if is_seed_widget(name, options):
            if cursor < len(raw_values) and is_control_value(raw_values[cursor]):
                cursor += 1
    if cursor != len(raw_values):
        fail(
            f"节点 {node_id}（{node_type}）的 widgets_values 与输入规格无法可靠对齐"
        )
    return inputs
