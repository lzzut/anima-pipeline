"""Safe, sandboxed workbench customization modules with versioned backups and rollback."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape as html_escape
from html.parser import HTMLParser
import json
import re
import threading
from pathlib import Path

from . import authoring, engine

VALID_SLOTS = ("ext_shelf", "prompt_assist", "canvas_foot", "quick_modal")
DEFAULT_SLOT = "ext_shelf"
VALID_WORKSPACES = ("all", "built", "personal")
MAX_MODULES = 16
MAX_HISTORY = 60
MAX_TITLE = 28
MAX_SUMMARY = 90
MAX_HTML = 16_000
MAX_CSS = 12_000
MAX_JS = 28_000

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_STRICT_PATH_RE = re.compile(
    r"(?i)(?:\bfile://|(?<![A-Za-z0-9])[A-Za-z]:[\\/]|\\\\[^\s]+|/(?:Users|home|etc|var|private|root)[\\/])"
)
_SLOT_HINTS = (
    ("quick_modal", re.compile(r"顶栏|顶部|工具栏|弹窗|对话框|模态框|右上")),
    ("canvas_foot", re.compile(r"画布下|成图下|图片下|右栏|右侧|画布底")),
    ("prompt_assist", re.compile(r"提示词下|提示词旁|输入框下|写稿区|选词下")),
    ("ext_shelf", re.compile(r"左栏|左侧|参数区|出图按钮上|拓展区")),
)

_FORBIDDEN_TAGS = {
    "script", "style", "iframe", "frame", "frameset", "object", "embed",
    "applet", "form", "link", "meta", "base", "noscript", "template", "portal",
}
_VOID_TAGS = {"br", "hr", "img", "input", "circle", "rect", "line", "path", "polyline", "polygon"}
_ALLOWED_TAGS = {
    "div", "span", "p", "strong", "b", "em", "small", "code", "pre", "h4", "h5",
    "label", "input", "select", "option", "textarea", "button", "output", "canvas",
    "svg", "path", "circle", "rect", "line", "polyline", "polygon", "g", "img",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "details",
    "summary", "hr", "br",
}
_SAFE_IMG_SRC_RE = re.compile(
    r"^(?:data:image/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+|/images/[0-9a-f]{32}/(?:base|final)\.png|/pose-(?:wave|duo|pat|group)\.png)$",
    re.I,
)
_ATTR_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_.:-]*$")

_FORBIDDEN_JS_IDENTS = {
    "window", "document", "globalThis", "self", "top", "parent", "frames",
    "opener", "fetch", "XMLHttpRequest", "WebSocket", "EventSource", "Worker",
    "SharedWorker", "ServiceWorker", "importScripts", "eval", "Function",
    "localStorage", "sessionStorage", "indexedDB", "cookieStore", "navigator",
    "location", "history",
}

_LOCK = threading.RLock()


def _now_iso():
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _paths(state_dir):
    root = Path(state_dir) / "customizations"
    return root, root / "history", root / "state.json"


def _snap_path(history_dir, rev):
    return history_dir / f"rev_{int(rev):04d}.json"


def _check_strings_safe(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            if authoring._contains_credential(item):
                raise ValueError("内容疑似包含密钥或令牌，已拦截")
            if _STRICT_PATH_RE.search(item):
                raise ValueError("内容不能包含本机绝对路径或 file:// 地址")


def parse_ai_reply(text):
    """Parse AI reply JSON; relax path heuristic only for customize payloads."""
    if isinstance(text, str):
        cleaned = re.sub(
            r"^" + chr(96) * 3 + r"(?:json)?\s*|\s*" + chr(96) * 3 + r"$",
            "",
            text.strip(),
            flags=re.I,
        )
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError as error:
            raise ValueError(f"请返回完整 JSON，第 {error.lineno} 行第 {error.colno} 列无法读取") from None
    else:
        obj = text
    if not isinstance(obj, dict):
        raise ValueError("需要 JSON 对象，不能粘贴整段对话或任意文本")
    is_customize = (
        obj.get("intent") == "customize"
        or any(key in obj for key in ("extensions", "remove_extensions", "rollback", "rollback_rev"))
    )
    if is_customize:
        _check_strings_safe(obj)
        return obj
    return engine.parse_reply(text)


def resolve_slot(requested_slot, user_query="", existing_slot=None):
    """Deterministic placement guard preventing AI from scattering modules."""
    query = str(user_query or "")
    matched_slots = [slot for slot, pattern in _SLOT_HINTS if pattern.search(query)]
    req = str(requested_slot or "").strip()
    if req and req not in VALID_SLOTS:
        req = ""
    if not matched_slots:
        if existing_slot in VALID_SLOTS:
            return existing_slot
        return DEFAULT_SLOT
    if req and req in matched_slots:
        return req
    return matched_slots[0]


class _SafeHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _FORBIDDEN_TAGS:
            raise ValueError("拓展 HTML 包含不允许的标签，请将样式和逻辑分别放入 css 与 js 字段")
        if tag not in _ALLOWED_TAGS:
            return
        cleaned = []
        has_type = False
        for key, value in attrs:
            name = (key or "").lower()
            if not _ATTR_NAME_RE.fullmatch(name):
                continue
            if name.startswith("on") or name == "style" or name == "srcdoc" or name == "formaction":
                continue
            val = "" if value is None else str(value)
            if name in ("href", "xlink:href"):
                lowered = val.strip().lower()
                if lowered.startswith(("javascript:", "vbscript:", "http://", "https://", "//")):
                    continue
                if val.strip() and not val.strip().startswith("#"):
                    continue
            if name == "src":
                if tag != "img" or not _SAFE_IMG_SRC_RE.fullmatch(val.strip()):
                    continue
            if name == "type":
                has_type = True
            cleaned.append(f'{name}="{html_escape(val, quote=True)}"')
        if tag == "button" and not has_type:
            cleaned.append('type="button"')
        attr_str = (" " + " ".join(cleaned)) if cleaned else ""
        if tag in _VOID_TAGS:
            self.parts.append(f"<{tag}{attr_str}>")
        else:
            self.parts.append(f"<{tag}{attr_str}>")
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in _FORBIDDEN_TAGS:
            raise ValueError("拓展 HTML 包含不允许的标签，请将样式和逻辑分别放入 css 与 js 字段")
        if tag not in _ALLOWED_TAGS:
            return
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS and self.stack and self.stack[-1] == tag:
            self.stack.pop()
            self.parts.append(f"</{tag}>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _FORBIDDEN_TAGS:
            raise ValueError("拓展 HTML 包含不允许的标签，请将样式和逻辑分别放入 css 与 js 字段")
        if tag in _VOID_TAGS or tag not in _ALLOWED_TAGS:
            return
        if tag in self.stack:
            while self.stack:
                top = self.stack.pop()
                self.parts.append(f"</{top}>")
                if top == tag:
                    break

    def handle_data(self, data):
        self.parts.append(html_escape(data, quote=False))

    def result(self):
        while self.stack:
            self.parts.append(f"</{self.stack.pop()}>")
        return "".join(self.parts)


def clean_html(raw_html):
    """Sanitize and tag-balance extension HTML against strict CSP rules."""
    if raw_html is None:
        return ""
    if not isinstance(raw_html, str) or len(raw_html) > MAX_HTML:
        raise ValueError(f"拓展 HTML 长度需在 {MAX_HTML} 字符以内")
    _check_strings_safe(raw_html)
    parser = _SafeHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    return parser.result()


def _strip_css_comments(css):
    return re.sub(r"/\*[\s\S]*?\*/", "", css)


def _scope_selectors(selectors, scope):
    scoped = []
    for raw in selectors.split(","):
        sel = raw.strip()
        if not sel:
            continue
        if sel in (":root", ":host", ".extBody", "html", "body"):
            scoped.append(scope)
        elif sel.startswith(".extBody "):
            scoped.append(f"{scope} {sel[9:].strip()}")
        else:
            scoped.append(f"{scope} {sel}")
    return ", ".join(scoped)


def _scope_css_block(text, scope):
    out = []
    idx = 0
    length = len(text)
    while idx < length:
        while idx < length and text[idx].isspace():
            idx += 1
        if idx >= length:
            break
        brace = text.find("{", idx)
        if brace == -1:
            break
        header = text[idx:brace].strip()
        depth = 1
        pos = brace + 1
        while pos < length and depth > 0:
            ch = text[pos]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            pos += 1
        if depth != 0:
            raise ValueError("拓展 CSS 花括号未闭合，请检查样式")
        body = text[brace + 1:pos - 1].strip()
        idx = pos
        if not header or not body:
            continue
        if header.startswith("@"):
            lowered = header.lower()
            if lowered.startswith(("@media", "@supports", "@container")):
                inner = _scope_css_block(body, scope)
                if inner:
                    out.append(f"{header} {{\n{inner}\n}}")
            elif lowered.startswith("@keyframes"):
                out.append(f"{header} {{\n{body}\n}}")
            else:
                raise ValueError("拓展 CSS 不允许使用该 @ 规则")
        else:
            scoped_header = _scope_selectors(header, scope)
            if scoped_header:
                out.append(f"{scoped_header} {{ {body} }}")
    return "\n".join(out)


def clean_css(ext_id, raw_css):
    """Validate and scope CSS rules inside [data-ext-id="<id>"] .extBody."""
    if not _ID_RE.fullmatch(ext_id or ""):
        raise ValueError("拓展模块 ID 格式无效")
    if raw_css is None or raw_css == "":
        return ""
    if not isinstance(raw_css, str) or len(raw_css) > MAX_CSS:
        raise ValueError(f"拓展 CSS 长度需在 {MAX_CSS} 字符以内")
    _check_strings_safe(raw_css)
    css = _strip_css_comments(raw_css)
    if re.search(r"(?i)@import\b|expression\s*\(|url\s*\(", css):
        raise ValueError("拓展 CSS 禁止 @import、expression() 或外部 url() 资源")
    if re.search(r"(?i)position\s*:\s*(?:fixed|sticky)\b", css):
        raise ValueError("拓展 CSS 禁止 position: fixed / sticky，以免遮挡工作台")
    if re.search(r"(?i)\b100(?:vw|vh|dvh|svh|lvh)\b", css):
        raise ValueError("拓展 CSS 禁止 100vw / 100vh 等全屏尺寸")
    css = re.sub(r"(?i)!\s*important\b", "", css)
    scope = f'[data-ext-id="{ext_id}"] .extBody'
    return _scope_css_block(css, scope)


def _scan_js(source):
    """Lexically check delimiter balance and forbidden standalone globals."""
    stack = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    closers = set(pairs.values())
    code_tokens = []
    i = 0
    n = len(source)
    prev_char = ""
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            end = source.find("\n", i + 2)
            i = n if end == -1 else end + 1
            continue
        if ch == "/" and nxt == "*":
            end = source.find("*/", i + 2)
            if end == -1:
                raise ValueError("拓展 JS 块注释未闭合")
            i = end + 2
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            closed = False
            while i < n:
                c = source[i]
                if c == "\\":
                    i += 2
                    continue
                if c == quote:
                    closed = True
                    i += 1
                    break
                if c == "\n":
                    break
                i += 1
            if not closed:
                raise ValueError("拓展 JS 字符串未闭合")
            code_tokens.append(("str", '""'))
            prev_char = quote
            continue
        if ch == "`":
            i += 1
            closed = False
            expr_depth = 0
            while i < n:
                c = source[i]
                if c == "\\":
                    i += 2
                    continue
                if expr_depth == 0 and c == "`":
                    closed = True
                    i += 1
                    break
                if c == "$" and i + 1 < n and source[i + 1] == "{":
                    expr_depth += 1
                    stack.append("{")
                    i += 2
                    continue
                if expr_depth > 0 and c == "{":
                    stack.append("{")
                elif expr_depth > 0 and c == "}":
                    if not stack or stack[-1] != "{":
                        raise ValueError("拓展 JS 模板字符串花括号不匹配")
                    stack.pop()
                    expr_depth -= 1
                i += 1
            if not closed:
                raise ValueError("拓展 JS 模板字符串未闭合")
            code_tokens.append(("str", "``"))
            prev_char = "`"
            continue
        if ch == "/" and (not prev_char or prev_char in "=(,[!&|?:;{}\n~+-*%^<>"):
            i += 1
            in_class = False
            closed = False
            while i < n:
                c = source[i]
                if c == "\\":
                    i += 2
                    continue
                if c == "[":
                    in_class = True
                elif c == "]":
                    in_class = False
                elif c == "/" and not in_class:
                    closed = True
                    i += 1
                    break
                elif c == "\n":
                    break
                i += 1
            if closed:
                while i < n and source[i].isalpha():
                    i += 1
                code_tokens.append(("re", "//"))
                prev_char = "/"
                continue
            else:
                raise ValueError("拓展 JS 正则或除号语法异常")
        if ch in pairs:
            stack.append(ch)
            code_tokens.append(("sym", ch))
            prev_char = ch
            i += 1
            continue
        if ch in closers:
            if not stack or pairs[stack[-1]] != ch:
                raise ValueError("拓展 JS 括号不匹配，请检查代码完整性")
            stack.pop()
            code_tokens.append(("sym", ch))
            prev_char = ch
            i += 1
            continue
        if ch.isalpha() or ch in ("_", "$"):
            start = i
            i += 1
            while i < n and (source[i].isalnum() or source[i] in ("_", "$")):
                i += 1
            ident = source[start:i]
            code_tokens.append(("ident", ident))
            prev_char = "a"
            continue
        if not ch.isspace():
            code_tokens.append(("sym", ch))
            prev_char = ch
        i += 1
    if stack:
        raise ValueError("拓展 JS 括号未闭合，可能是回复被截断")

    for idx, (kind, value) in enumerate(code_tokens):
        if kind != "ident" or value not in _FORBIDDEN_JS_IDENTS:
            continue
        prev = code_tokens[idx - 1] if idx > 0 else None
        nxt = code_tokens[idx + 1] if idx + 1 < len(code_tokens) else None
        if prev and prev[1] == ".":
            continue
        if prev and prev[1] in ("{", ",") and nxt and nxt[1] == ":":
            continue
        raise ValueError(f"拓展 JS 禁止直接访问 {value}，请改用传入的 root 与 sdk 接口")


def clean_js(raw_js):
    """Validate extension JS source for safety and delimiter integrity."""
    if raw_js is None or raw_js == "":
        return ""
    if not isinstance(raw_js, str) or len(raw_js) > MAX_JS:
        raise ValueError(f"拓展 JS 长度需在 {MAX_JS} 字符以内")
    _check_strings_safe(raw_js)
    _scan_js(raw_js)
    return raw_js


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _ensure_baseline(state_dir):
    root, history_dir, _ = _paths(state_dir)
    baseline = _snap_path(history_dir, 0)
    if not baseline.exists():
        _atomic_write(
            baseline,
            {
                "rev": 0,
                "parent_rev": None,
                "created_at": _now_iso(),
                "source": "系统基线",
                "summary": "初始纯净工作台（无自定义拓展）",
                "modules": [],
            },
        )
    return root, history_dir


def _list_snapshots(history_dir):
    if not history_dir.is_dir():
        return []
    items = []
    for entry in sorted(history_dir.glob("rev_*.json"), reverse=True):
        try:
            snap = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(snap, dict) or type(snap.get("rev")) is not int:
            continue
        mods = snap.get("modules") if isinstance(snap.get("modules"), list) else []
        items.append(
            {
                "rev": snap["rev"],
                "parent_rev": snap.get("parent_rev"),
                "created_at": str(snap.get("created_at") or ""),
                "source": str(snap.get("source") or ""),
                "summary": str(snap.get("summary") or ""),
                "module_count": len(mods),
                "titles": [str(m.get("title") or m.get("id") or "") for m in mods if isinstance(m, dict)][:8],
            }
        )
    items.sort(key=lambda row: row["rev"], reverse=True)
    return items


def load_state(state_dir):
    """Load current customization state, falling back cleanly if missing or corrupt."""
    _, _, state_file = _paths(state_dir)
    if state_file.exists():
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("modules"), list):
                return {
                    "cursor_rev": int(data.get("cursor_rev", 0)),
                    "parent_rev": data.get("parent_rev"),
                    "bundle_ver": int(data.get("bundle_ver", 0)),
                    "modules": data["modules"],
                }
        except (OSError, ValueError, TypeError):
            pass
    return {"cursor_rev": 0, "parent_rev": None, "bundle_ver": 0, "modules": []}


def _public_module(mod):
    return {
        "id": mod["id"],
        "title": mod["title"],
        "summary": mod.get("summary", ""),
        "slot": mod["slot"],
        "workspace": mod.get("workspace", "all"),
        "enabled": bool(mod.get("enabled", True)),
        "html": mod.get("html", ""),
        "has_css": bool(mod.get("css")),
        "has_js": bool(mod.get("js")),
        "updated_rev": mod.get("updated_rev", 0),
    }


def public_summary(state_dir):
    with _LOCK:
        _, history_dir, _ = _paths(state_dir)
        state = load_state(state_dir)
        history = _list_snapshots(history_dir)
        cursor = state["cursor_rev"]
        parent = state["parent_rev"]
        can_rollback = False
        if parent is not None and _snap_path(history_dir, parent).is_file():
            can_rollback = True
        elif cursor > 0 and _snap_path(history_dir, 0).is_file():
            can_rollback = True
        return {
            "cursor_rev": cursor,
            "parent_rev": parent,
            "can_rollback": can_rollback,
            "bundle_ver": state["bundle_ver"],
            "modules": [_public_module(mod) for mod in state["modules"]],
            "history": history,
        }


def module_detail(state_dir, module_id):
    if not _ID_RE.fullmatch(str(module_id or "")):
        raise ValueError("拓展模块 ID 无效")
    with _LOCK:
        state = load_state(state_dir)
        for mod in state["modules"]:
            if mod.get("id") == module_id:
                return dict(mod)
    raise ValueError("未找到该拓展模块")


def _commit_snapshot(state_dir, modules, *, source, summary, parent_rev, touched_ids=()):
    _, history_dir = _ensure_baseline(state_dir)
    _, _, state_file = _paths(state_dir)
    state = load_state(state_dir)
    existing_revs = []
    for entry in history_dir.glob("rev_*.json"):
        m = re.fullmatch(r"rev_(\d{4,})\.json", entry.name)
        if m:
            existing_revs.append(int(m.group(1)))
    new_rev = (max(existing_revs) if existing_revs else 0) + 1
    if touched_ids:
        touched = set(touched_ids)
        for mod in modules:
            if mod.get("id") in touched:
                mod["updated_rev"] = new_rev
    snapshot = {
        "rev": new_rev,
        "parent_rev": parent_rev,
        "created_at": _now_iso(),
        "source": str(source or "手动操作")[:40],
        "summary": str(summary or "更新拓展模块")[:120],
        "modules": modules,
    }
    _atomic_write(_snap_path(history_dir, new_rev), snapshot)
    # Trim oldest non-baseline snapshots beyond MAX_HISTORY.
    revs_sorted = sorted(r for r in existing_revs if r > 0) + [new_rev]
    while len(revs_sorted) > MAX_HISTORY - 1:
        oldest = revs_sorted.pop(0)
        old_file = _snap_path(history_dir, oldest)
        if old_file.exists() and oldest != parent_rev:
            try:
                old_file.unlink()
            except OSError:
                break
    new_state = {
        "cursor_rev": new_rev,
        "parent_rev": parent_rev,
        "bundle_ver": state["bundle_ver"] + 1,
        "modules": modules,
    }
    _atomic_write(state_file, new_state)
    return new_rev


def apply_changes(state_dir, payload):
    """Apply AI or user extension upsert/remove operations with automatic backup."""
    if not isinstance(payload, dict):
        raise ValueError("拓展变更参数无效")
    user_query = str(payload.get("user_query") or "")
    source = str(payload.get("source") or "AI 助手")[:40]
    upserts = payload.get("extensions") or []
    removes = payload.get("remove_extensions") or []
    if not isinstance(upserts, list) or not isinstance(removes, list):
        raise ValueError("extensions / remove_extensions 必须是列表")
    if len(upserts) > 8 or len(removes) > 16:
        raise ValueError("单次最多新增或修改 8 个模块")

    with _LOCK:
        _ensure_baseline(state_dir)
        state = load_state(state_dir)
        prev_rev = state["cursor_rev"]
        modules = [dict(mod) for mod in state["modules"]]
        by_id = {mod["id"]: idx for idx, mod in enumerate(modules)}
        changes = []

        if removes:
            rem_set = {str(item).strip() for item in removes if str(item).strip()}
            kept = []
            for mod in modules:
                if mod["id"] in rem_set or mod["title"] in rem_set:
                    changes.append("移除 " + mod["title"])
                else:
                    kept.append(mod)
            modules = kept
            by_id = {mod["id"]: idx for idx, mod in enumerate(modules)}

        for raw in upserts:
            if not isinstance(raw, dict):
                raise ValueError("拓展模块定义必须是 JSON 对象")
            mod_id = str(raw.get("id") or "").strip().lower()
            if not _ID_RE.fullmatch(mod_id):
                raise ValueError("拓展模块 id 需为小写字母开头的 2–48 位字母/数字/下划线")
            title = str(raw.get("title") or "").strip()
            if not 1 <= len(title) <= MAX_TITLE:
                raise ValueError(f"拓展模块标题需为 1–{MAX_TITLE} 个字符")
            _check_strings_safe(title)
            summary_text = str(raw.get("summary") or "").strip()[:MAX_SUMMARY]
            _check_strings_safe(summary_text)
            workspace = str(raw.get("workspace") or "all").strip()
            if workspace not in VALID_WORKSPACES:
                workspace = "all"
            existing = modules[by_id[mod_id]] if mod_id in by_id else None
            slot = resolve_slot(raw.get("slot"), user_query, existing["slot"] if existing else None)
            html_out = clean_html(raw.get("html", ""))
            css_out = clean_css(mod_id, raw.get("css", ""))
            js_out = clean_js(raw.get("js", ""))
            enabled = bool(raw.get("enabled", True))
            record = {
                "id": mod_id,
                "title": title,
                "summary": summary_text,
                "slot": slot,
                "workspace": workspace,
                "enabled": enabled,
                "html": html_out,
                "css": css_out,
                "js": js_out,
                "updated_rev": 0,
            }
            if existing is not None:
                modules[by_id[mod_id]] = record
                changes.append("更新 " + title)
            else:
                if len(modules) >= MAX_MODULES:
                    raise ValueError(f"最多同时保留 {MAX_MODULES} 个拓展模块，请先移除不用的模块")
                modules.append(record)
                by_id[mod_id] = len(modules) - 1
                changes.append("新增 " + title)

        if not changes:
            raise ValueError("未检测到有效的拓展变更")
        summary = str(payload.get("summary") or "；".join(changes))[:120]
        touched_ids = [str(raw.get("id") or "").strip().lower() for raw in upserts]
        _commit_snapshot(state_dir, modules, source=source, summary=summary, parent_rev=prev_rev, touched_ids=touched_ids)
        result = public_summary(state_dir)
        result["prev_rev"] = prev_rev
        return result


def manage_module(state_dir, op, data):
    """Toggle, move slot, or delete a module with full backup before change."""
    mod_id = str(data.get("id") or "").strip()
    if not _ID_RE.fullmatch(mod_id):
        raise ValueError("拓展模块 ID 无效")
    with _LOCK:
        _ensure_baseline(state_dir)
        state = load_state(state_dir)
        prev_rev = state["cursor_rev"]
        modules = [dict(mod) for mod in state["modules"]]
        target_idx = next((i for i, m in enumerate(modules) if m["id"] == mod_id), None)
        if target_idx is None:
            raise ValueError("未找到该拓展模块")
        mod = modules[target_idx]
        if op == "toggle":
            mod["enabled"] = bool(data.get("enabled", not mod.get("enabled", True)))
            summary = ("启用 " if mod["enabled"] else "暂停 ") + mod["title"]
        elif op == "move":
            slot = str(data.get("slot") or "").strip()
            if slot not in VALID_SLOTS:
                raise ValueError("目标槽位无效")
            mod["slot"] = slot
            summary = f"移动 {mod['title']} → {slot}"
        elif op == "delete":
            removed = modules.pop(target_idx)
            summary = "移除 " + removed["title"]
        else:
            raise ValueError("不支持的拓展管理操作")
        _commit_snapshot(state_dir, modules, source="手动管理", summary=summary, parent_rev=prev_rev, touched_ids=() if op == "delete" else (mod_id,))
        result = public_summary(state_dir)
        result["prev_rev"] = prev_rev
        return result


def rollback(state_dir, target_rev=None):
    """Restore any saved snapshot by moving cursor_rev without destroying newer snapshots."""
    with _LOCK:
        _, history_dir = _ensure_baseline(state_dir)
        _, _, state_file = _paths(state_dir)
        state = load_state(state_dir)
        current = state["cursor_rev"]
        if target_rev is None:
            if state["parent_rev"] is not None and _snap_path(history_dir, state["parent_rev"]).is_file():
                chosen = int(state["parent_rev"])
            elif current > 0 and _snap_path(history_dir, 0).is_file():
                chosen = 0
            else:
                raise ValueError("当前已是初始纯净版本，没有更早的备份可回滚")
        else:
            if isinstance(target_rev, bool) or not isinstance(target_rev, int) or target_rev < 0:
                raise ValueError("请指定有效的备份版本号（非负整数）")
            chosen = target_rev
        snap_file = _snap_path(history_dir, chosen)
        if not snap_file.is_file():
            raise ValueError(f"未找到备份版本 v{chosen}")
        try:
            snap = json.loads(snap_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError(f"备份版本 v{chosen} 无法读取") from None
        modules = snap.get("modules")
        if not isinstance(modules, list):
            raise ValueError(f"备份版本 v{chosen} 结构无效")
        _atomic_write(
            state_file,
            {
                "cursor_rev": chosen,
                "parent_rev": snap.get("parent_rev"),
                "bundle_ver": state["bundle_ver"] + 1,
                "modules": modules,
            },
        )
        result = public_summary(state_dir)
        result["restored_from"] = current
        result["restored_to"] = chosen
        return result


def compiled_css(state_dir):
    with _LOCK:
        state = load_state(state_dir)
        chunks = []
        for mod in state["modules"]:
            if not mod.get("enabled", True) or not mod.get("css"):
                continue
            chunks.append(f"/* ext:{mod['id']} */\n{mod['css']}")
        return "\n\n".join(chunks)


def compiled_module_js(state_dir, module_id):
    if not _ID_RE.fullmatch(str(module_id or "")):
        raise ValueError("拓展模块 ID 无效")
    with _LOCK:
        state = load_state(state_dir)
        mod = next((m for m in state["modules"] if m.get("id") == module_id), None)
    if mod is None or not mod.get("enabled", True):
        raise ValueError("拓展模块不存在或已暂停")
    body = mod.get("js") or ""
    id_json = json.dumps(module_id)
    shadow = (
        "const window=undefined,document=undefined,globalThis=undefined,self=undefined,"
        "top=undefined,parent=undefined,frames=undefined,opener=undefined,fetch=undefined,"
        "XMLHttpRequest=undefined,WebSocket=undefined,EventSource=undefined,Worker=undefined,"
        "SharedWorker=undefined,ServiceWorker=undefined,importScripts=undefined,"
        "Function=undefined,localStorage=undefined,sessionStorage=undefined,indexedDB=undefined,"
        "cookieStore=undefined,navigator=undefined,location=undefined,history=undefined;"
    )
    return (
        '"use strict";\n'
        f"window.__artdeskRegisterExt({id_json}, function(root, sdk) {{\n"
        f"{shadow}\n"
        f"{body}\n"
        "});\n"
    )
