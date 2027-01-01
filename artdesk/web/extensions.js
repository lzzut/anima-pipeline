"use strict";
const extensions = (() => {
 const SLOT_LABELS = {
  ext_shelf: "左栏拓展区（默认）",
  prompt_assist: "提示词下方",
  canvas_foot: "画布下方",
  quick_modal: "顶栏弹窗",
 };
 const SAFE_EL_TAGS = new Set([
  "div","span","p","strong","b","em","small","code","pre","h4","h5",
  "label","input","select","option","textarea","button","output","canvas",
  "ul","ol","li","table","thead","tbody","tr","th","td","details","summary","hr","br","img",
 ]);
 const SAFE_MODES = { all: "双工作区", built: "画笺工作流", personal: "我的工作流" };
 let state = { cursor_rev: 0, parent_rev: null, can_rollback: false, bundle_ver: 0, modules: [], history: [] };
 let safeMode = false;
 let activeTab = "modules";
 const registries = new Map();
 const mounted = new Map();
 const stateListeners = new Set();
 const openedIds = new Set();
 let userToggled = false;
 let pendingLoads = new Map();

 window.__artdeskRegisterExt = (id, factory) => {
  registries.set(id, factory);
  const waiter = pendingLoads.get(id);
  if (waiter) {
   pendingLoads.delete(id);
   waiter.resolve(factory);
  }
 };

 function matchesWorkspace(mod) {
  const ws = mod.workspace || "all";
  if (ws === "all") return true;
  const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
  return ws === (isPersonal ? "personal" : "built");
 }

 function storageKey(id) {
  return "artdesk.ext." + id;
 }

 function readStore(id) {
  try {
   const raw = localStorage.getItem(storageKey(id));
   const parsed = raw ? JSON.parse(raw) : {};
   return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
   return {};
  }
 }

 function writeStore(id, obj) {
  const text = JSON.stringify(obj);
  if (text.length > 65536) throw Error("模块本地存储超过 64 KB 上限");
  localStorage.setItem(storageKey(id), text);
 }

 function currentSnapshot() {
  const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
  const base = {
   workspace: isPersonal ? "personal" : "built",
   has_result: !$("result").hidden,
   result_url: $("result").hidden ? "" : ($("result").getAttribute("src") || ""),
   busy: !!busy,
  };
  if (isPersonal) {
   const fields = all("[data-flow-text]");
   const firstPos = fields.find(el => {
    const label = el.closest("label")?.textContent || "";
    return !label.startsWith("反向");
   }) || fields[0];
   const sz = studioTools.currentSize();
   return {
    ...base,
    prompt: firstPos ? firstPos.value : "",
    size: sz ? sz.join("x") : "",
    seed: $("flowSeed") ? Number($("flowSeed").value || 0) : 0,
    denoise: $("flowDenoise") ? Number($("flowDenoise").value || 0.58) : 1,
   };
  }
  const f = stateForm();
  return {
   ...base,
   route: f.route || "",
   size: f.size || "768x1024",
   seed: Number(f.seed || 0),
   people: Number(f.people || 1),
   look: f.look || "off",
   group_detail: f.group_detail,
   writing: f.writing,
   prompt: isLocalMode() ? (f.notes || "") : (f.idea || ""),
   live_text: ($("liveText")?.textContent || "").slice(0, 4000),
   img2img: f.img2img || null,
  };
 }

 function renderCardError(card, mod, message) {
  const body = card.querySelector(".extBody");
  if (!body) return;
  let bar = body.querySelector(".extError");
  if (!bar) {
   bar = document.createElement("div");
   bar.className = "extError";
   body.prepend(bar);
  }
  bar.replaceChildren();
  const text = document.createElement("p");
  text.textContent = "模块运行异常：" + (message || "未知错误");
  const ops = document.createElement("div");
  ops.className = "ext-row";
  if (state.can_rollback) {
   const rb = document.createElement("button");
   rb.type = "button";
   rb.className = "plain miniBtn";
   rb.textContent = "↩ 一键回滚上一版";
   rb.onclick = () => rollback().catch(failed);
   ops.append(rb);
  }
  const pause = document.createElement("button");
  pause.type = "button";
  pause.className = "light miniBtn";
  pause.textContent = "暂停此模块";
  pause.onclick = () => manage("toggle", { id: mod.id, enabled: false }).catch(failed);
  ops.append(pause);
  bar.append(text, ops);
 }

 function buildSdk(mod, bodyEl, cardEl) {
  const id = mod.id;
  const runSafe = fn => (...args) => {
   try {
    const out = fn(...args);
    if (out && typeof out.then === "function") {
     out.catch(err => renderCardError(cardEl, mod, err?.message || String(err)));
    }
    return out;
   } catch (err) {
    renderCardError(cardEl, mod, err?.message || String(err));
   }
  };
  const sdk = {
   id,
   slot: mod.slot,
   $: sel => (typeof sel === "string" ? bodyEl.querySelector(sel) : null),
   $$: sel => (typeof sel === "string" ? Array.from(bodyEl.querySelectorAll(sel)) : []),
   el(tag, attrs = {}, ...children) {
    const name = String(tag || "").toLowerCase();
    if (!SAFE_EL_TAGS.has(name)) throw Error("不支持创建标签：" + name);
    const node = document.createElement(name);
    if (attrs && typeof attrs === "object") {
     for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (/^on[A-Z]/.test(k) && typeof v === "function") {
       node.addEventListener(k.slice(2).toLowerCase(), runSafe(v));
      } else if (k === "style" || /^on/i.test(k) || k === "srcdoc" || k === "formaction") {
       continue;
      } else if (k === "class" || k === "className") {
       node.className = String(v);
      } else if (k === "text" || k === "textContent") {
       node.textContent = String(v);
      } else if (k === "checked" || k === "disabled" || k === "selected" || k === "hidden") {
       node[k] = !!v;
      } else if (k === "value") {
       node.value = String(v);
      } else if (k === "src") {
       const s = String(v).trim();
       if (name === "img" && /^(?:data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+|\/images\/[0-9a-f]{32}\/(?:base|final)\.png|\/pose-(?:wave|duo|pat|group)\.png)$/i.test(s)) {
        node.setAttribute("src", s);
       }
      } else if (k === "href") {
       continue;
      } else if (/^[a-z][a-z0-9_-]*$/i.test(k)) {
       node.setAttribute(k, String(v));
      }
     }
    }
    if (name === "button" && !node.hasAttribute("type")) node.type = "button";
    for (const child of children.flat()) {
     if (child === null || child === undefined || child === false) continue;
     node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
   },
   store: {
    get(key, fallback = null) {
     const data = readStore(id);
     return Object.prototype.hasOwnProperty.call(data, key) ? data[key] : fallback;
    },
    set(key, value) {
     const data = readStore(id);
     data[String(key)] = value;
     writeStore(id, data);
    },
    remove(key) {
     const data = readStore(id);
     delete data[String(key)];
     writeStore(id, data);
    },
   },
   getState: currentSnapshot,
   onStateChange(cb) {
    if (typeof cb !== "function") return () => {};
    const wrapped = runSafe(cb);
    stateListeners.add(wrapped);
    return () => stateListeners.delete(wrapped);
   },
   setPrompt(text, opts = {}) {
    const val = String(text ?? "");
    const append = !!opts.append;
    if (typeof studioTools !== "undefined" && studioTools.personal()) {
     const fields = all("[data-flow-text]");
     const target = fields.find(el => {
      const label = el.closest("label")?.textContent || "";
      return opts.role === "negative" ? label.startsWith("反向") : !label.startsWith("反向");
     }) || fields[0];
     if (!target) throw Error("当前工作流没有可编辑的文本框");
     target.value = append && target.value.trim() ? target.value.trim() + ", " + val : val;
     target.dispatchEvent(new Event("input", { bubbles: true }));
     return target.value;
    }
    if (isLocalMode()) {
     const field = $("notes");
     field.value = append && field.value.trim() ? field.value.trim() + ", " + val : val;
     changeForm();
     return field.value;
    }
    const idea = $("idea");
    idea.value = append && idea.value.trim() ? idea.value.trim() + "\n" + val : val;
    changeForm();
    return idea.value;
   },
   setParams(patch = {}) {
    if (!patch || typeof patch !== "object") return;
    if (typeof studioTools !== "undefined" && studioTools.personal()) {
     if ("seed" in patch && $("flowSeed")) {
      $("flowSeedMode").value = "fixed";
      $("flowSeedFixed").hidden = false;
      $("flowSeed").value = String(Math.max(0, Math.min(2147483646, Math.round(Number(patch.seed) || 0))));
     }
     if ("denoise" in patch && $("flowDenoise")) {
      $("flowDenoiseMode").value = "override";
      $("flowDenoise").value = String(Math.max(0.05, Math.min(1.0, Number(patch.denoise) || 0.58)));
      $("flowDenoise").dispatchEvent(new Event("input", { bubbles: true }));
      $("flowDenoiseMode").dispatchEvent(new Event("change", { bubbles: true }));
     }
     if ("width" in patch && "height" in patch && $("flowSizeMode")) {
      $("flowSizeMode").value = "custom";
      $("flowWide").value = String(patch.width);
      $("flowHigh").value = String(patch.height);
      $("flowSizeMode").dispatchEvent(new Event("change", { bubbles: true }));
     } else if ("size" in patch && $("flowSizeMode")) {
      const target = String(patch.size);
      if ([...$("flowSizeMode").options].some(o => o.value === target)) {
       $("flowSizeMode").value = target;
       $("flowSizeMode").dispatchEvent(new Event("change", { bubbles: true }));
      }
     }
     return;
    }
    if ("route" in patch) {
     const r = String(patch.route);
     if ([...$("route").options].some(o => o.value === r && !o.disabled)) {
      forced = r;
      $("route").value = r;
     }
    }
    if ("people" in patch && [1, 2, 3, 4, 5, 6].includes(Number(patch.people))) {
     wordBank.setCount(String(patch.people));
    }
    if ("size" in patch) {
     const s = String(patch.size);
     if ([...$("size").options].some(o => o.value === s)) $("size").value = s;
     else if (/^\d+x\d+$/.test(s)) {
      const [w, h] = s.split("x");
      $("size").value = "custom";
      $("pixelsWide").value = w;
      $("pixelsHigh").value = h;
     }
    }
    if ("width" in patch && "height" in patch) {
     $("size").value = "custom";
     $("pixelsWide").value = String(patch.width);
     $("pixelsHigh").value = String(patch.height);
    }
    if ("seed" in patch) {
     $("seed").value = String(Math.max(0, Math.min(2147483646, Math.round(Number(patch.seed) || 0))));
    }
    if ("look" in patch && [...$("look").options].some(o => o.value === String(patch.look))) {
     $("look").value = String(patch.look);
     syncLookUI();
    }
    if ("groupDetail" in patch && [...$("groupDetail").options].some(o => o.value === String(patch.groupDetail))) {
     $("groupDetail").value = String(patch.groupDetail);
    }
    if ("denoise" in patch && typeof builtImg2Img !== "undefined") {
     $("img2imgDenoise").value = String(Math.max(0.10, Math.min(0.98, Number(patch.denoise) || 0.58)));
     builtImg2Img.syncUi();
    }
    if ("crop" in patch && ["center", "disabled"].includes(String(patch.crop))) {
     $("img2imgCrop").value = String(patch.crop);
     if (typeof builtImg2Img !== "undefined") builtImg2Img.syncUi();
    }
    changeForm();
   },
   async getHistory() {
    return api("history");
   },
   showOnCanvas(url) {
    const s = String(url || "");
    if (!/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(s)) throw Error("无效的图片地址");
    showImage({ image: s, folder: "最近出图" });
   },
   async readImageToCanvas(src) {
    const url = src || (!$("result").hidden ? $("result").getAttribute("src") : "");
    if (!url || !(/^(?:\/images\/[0-9a-f]{32}\/(?:base|final)\.png|data:image\/(?:png|jpeg|webp);base64,)/i.test(url))) {
     throw Error("请先生成图片或传入有效本机图片");
    }
    const img = new Image();
    await new Promise((resolve, reject) => {
     img.onload = resolve;
     img.onerror = () => reject(Error("读取图片失败"));
     img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    canvas.getContext("2d").drawImage(img, 0, 0);
    return canvas;
   },
   useImageAsBase(srcOrDataUrl, opts = {}) {
    const val = String(srcOrDataUrl || (!$("result").hidden ? $("result").getAttribute("src") : "") || "");
    const name = String(opts.name || "拓展处理图").slice(0, 40);
    if (typeof studioTools !== "undefined" && studioTools.personal()) {
     if (/^data:image\/(?:png|jpeg|webp);base64,/i.test(val)) {
      studioTools.loadBaseDataUrl(val, name);
     } else if (/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(val)) {
      studioTools.loadBaseUrl(val, name);
     } else {
      throw Error("仅支持当前成图或 PNG/JPEG/WebP DataURL");
     }
     return;
    }
    if (typeof builtImg2Img === "undefined") throw Error("图生图模块尚未就绪");
    if (/^data:image\/(?:png|jpeg|webp);base64,/i.test(val)) {
     builtImg2Img.loadDataUrl(val, name, opts);
    } else if (/^\/images\/[0-9a-f]{32}\/(base|final)\.png$/.test(val)) {
     builtImg2Img.loadJobUrl(val, name, opts);
    } else {
     throw Error("仅支持当前成图或 PNG/JPEG/WebP DataURL");
    }
   },
   downloadDataUrl(filename, dataUrl) {
    const s = String(dataUrl || "");
    if (!/^data:image\/(?:png|jpeg|webp);base64,/i.test(s)) throw Error("仅支持导出 PNG/JPEG/WebP 图片");
    const a = document.createElement("a");
    a.download = String(filename || "artdesk_ext.png").replace(/[\\/:*?"<>|]/g, "_").slice(0, 80);
    a.href = s;
    a.click();
   },
   downloadText(filename, text, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([String(text ?? "")], { type: mime });
    const a = document.createElement("a");
    a.download = String(filename || "artdesk_ext.txt").replace(/[\\/:*?"<>|]/g, "_").slice(0, 80);
    a.href = URL.createObjectURL(blob);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
   },
   copyText(text) {
    return copy(String(text ?? ""));
   },
   toast(msg, bad = false) {
    note("[" + mod.title + "] " + String(msg ?? ""), !!bad);
   },
   async generate() {
    if (busy) throw Error("当前已有出图任务运行中");
    if (typeof studioTools !== "undefined" && studioTools.personal()) {
     await studioTools.runCurrentFlow();
    } else {
     await inspect(false);
     if ($("make").disabled) throw Error($("precheck").textContent || "当前条件尚不可生成");
     await submit("render");
    }
    return currentSnapshot().result_url;
   },
   async reroll() {
    if (busy) throw Error("当前已有出图任务运行中");
    $("rerollArt").click();
    await new Promise(resolve => {
     const check = () => { if (!busy) resolve(); else setTimeout(check, 250); };
     setTimeout(check, 120);
    });
    return currentSnapshot().result_url;
   },
   async getComfyNodes(query = "") {
    const res = await api("ext_nodes", { query: String(query || "") });
    return res.nodes || [];
   },
   async askAI(promptText) {
    if (typeof director === "undefined" || !director.askText) throw Error("请先连接 Harness 或配置 API 对话");
    return director.askText(String(promptText || ""));
   },
  };
  return sdk;
 }

 function loadScript(mod) {
  if (!mod.has_js) return Promise.resolve(null);
  return new Promise((resolve, reject) => {
   const timer = setTimeout(() => {
    pendingLoads.delete(mod.id);
    reject(Error("加载脚本超时"));
   }, 8000);
   pendingLoads.set(mod.id, {
    resolve: fn => { clearTimeout(timer); resolve(fn); },
   });
   const script = document.createElement("script");
   script.src = "/api/ext/" + encodeURIComponent(mod.id) + ".js?v=" + state.bundle_ver + "&r=" + (mod.updated_rev || 0);
   script.async = true;
   script.onerror = () => {
    clearTimeout(timer);
    pendingLoads.delete(mod.id);
    reject(Error("脚本语法或网络异常，未能加载"));
   };
   script.onload = () => {
    if (registries.has(mod.id) && pendingLoads.has(mod.id)) {
     clearTimeout(timer);
     const waiter = pendingLoads.get(mod.id);
     pendingLoads.delete(mod.id);
     waiter.resolve(registries.get(mod.id));
    }
    script.remove();
   };
   document.head.append(script);
  });
 }

 function refreshStylesheet() {
  const linkEl = $("extStylesheet");
  if (!linkEl) return;
  linkEl.href = "/api/customizations.css?v=" + state.bundle_ver;
 }

 function syncDock() {
  const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
  const shelf = $("extShelfHost");
  const promptHost = $("extPromptHost");
  if (shelf) {
   if (isPersonal) {
    const anchor = $("flowStatus");
    if (anchor && anchor.parentElement && shelf.nextElementSibling !== anchor) {
     anchor.parentElement.insertBefore(shelf, anchor);
    }
   } else {
    const zone = document.querySelector("#builtEditor .actionzone");
    if (zone && shelf.parentElement !== zone) {
     zone.prepend(shelf);
    }
   }
  }
  if (promptHost) {
   if (isPersonal) {
    const fields = $("flowFields");
    if (fields && fields.parentElement && fields.nextElementSibling !== promptHost) {
     fields.after(promptHost);
    }
   } else {
    const writing = document.querySelector("#builtEditor .writing");
    if (writing && writing.parentElement && writing.nextElementSibling !== promptHost) {
     writing.after(promptHost);
    }
   }
  }
  for (const [, entry] of mounted) {
   entry.card.hidden = !matchesWorkspace(entry.mod);
  }
  updateHostVisibility();
 }

 function updateHostVisibility() {
  for (const id of ["extShelfHost", "extPromptHost", "extCanvasHost", "extModalHost"]) {
   const host = $(id);
   if (!host) continue;
   const hasVisible = Array.from(host.children).some(el => el.classList.contains("extCard") && !el.hidden);
   host.hidden = !hasVisible;
  }
 }

 function hostForSlot(slot) {
  return {
   ext_shelf: $("extShelfHost"),
   prompt_assist: $("extPromptHost"),
   canvas_foot: $("extCanvasHost"),
   quick_modal: $("extModalHost"),
  }[slot] || $("extShelfHost");
 }

 function mountAll() {
  for (const hostId of ["extShelfHost", "extPromptHost", "extCanvasHost", "extModalHost"]) {
   const host = $(hostId);
   if (host) host.replaceChildren();
  }
  mounted.clear();
  stateListeners.clear();
  const enabledMods = state.modules.filter(m => m.enabled);
  const badge = $("extCountBadge");
  if (badge) {
   badge.textContent = String(enabledMods.length);
   badge.hidden = !enabledMods.length;
  }
  const openBtn = $("extManagerOpen");
  if (openBtn) openBtn.setAttribute("aria-pressed", String(enabledMods.length > 0));
  if (safeMode || !enabledMods.length) {
   updateHostVisibility();
   return;
  }
  // Accordion default: only expand the most recently updated enabled module per inline slot.
  const latestBySlot = {};
  for (const mod of enabledMods) {
   if (mod.slot === "quick_modal") continue;
   const prev = latestBySlot[mod.slot];
   if (!prev || (mod.updated_rev || 0) >= (prev.updated_rev || 0)) latestBySlot[mod.slot] = mod;
  }
  for (const mod of enabledMods) {
   const host = hostForSlot(mod.slot);
   if (!host) continue;
   const card = document.createElement("details");
   card.className = "extCard";
   card.dataset.extId = mod.id;
   card.open = mod.slot === "quick_modal" || openedIds.has(mod.id) || (!userToggled && latestBySlot[mod.slot]?.id === mod.id);
   card.hidden = !matchesWorkspace(mod);

   const summary = document.createElement("summary");
   summary.className = "extCardHead";
   const title = document.createElement("strong");
   title.textContent = mod.title;
   const slotTag = document.createElement("span");
   slotTag.className = "badge gray extSlotTag";
   slotTag.textContent = SLOT_LABELS[mod.slot] || mod.slot;
   const manageBtn = document.createElement("button");
   manageBtn.type = "button";
   manageBtn.className = "link miniBtn extManageLink";
   manageBtn.textContent = "管理";
   manageBtn.onclick = ev => {
    ev.preventDefault();
    ev.stopPropagation();
    open("modules");
   };
   summary.append(title, slotTag, manageBtn);
   card.ontoggle = () => {
    if (card.open) openedIds.add(mod.id);
    else openedIds.delete(mod.id);
   };
   summary.onclick = () => { userToggled = true; };

   const body = document.createElement("div");
   body.className = "extBody";
   body.innerHTML = mod.html || "";
   card.append(summary, body);
   host.append(card);
   mounted.set(mod.id, { mod, card, body });

   if (mod.has_js) {
    loadScript(mod)
     .then(factory => {
      if (!factory || !mounted.has(mod.id) || mounted.get(mod.id).card !== card) return;
      try {
       const out = factory(body, buildSdk(mod, body, card));
       if (out && typeof out.then === "function") {
        out.catch(err => renderCardError(card, mod, err?.message || String(err)));
       }
      } catch (err) {
       renderCardError(card, mod, err?.message || String(err));
      }
     })
     .catch(err => renderCardError(card, mod, err?.message || String(err)));
   }
  }
  syncDock();
 }

 function applySummary(next) {
  if (!next || typeof next !== "object") return;
  state = next;
  refreshStylesheet();
  mountAll();
  if ($("extDialog")?.open) renderDialog();
 }

 function renderDialog() {
  $("extRevLabel").textContent = "当前版本 v" + state.cursor_rev;
  $("extRollbackBtn").disabled = !state.can_rollback;
  for (const btn of all("[data-ext-tab]")) {
   const on = btn.dataset.extTab === activeTab;
   btn.classList.toggle("active", on);
   $("extPane_" + btn.dataset.extTab).hidden = !on;
  }
  // Tab 1: Installed modules
  const modBox = $("extPane_modules");
  if (!state.modules.length) {
   modBox.innerHTML = '<div class="empty">还没有安装自定义拓展模块。<br><span class="hint">连接 API 或 Harness 后，在底栏输入 <code>/customize 帮我加一个…</code> 或直接提出需求，系统会自动备份并按规范槽位排版。</span></div>';
  } else {
   modBox.replaceChildren();
   for (const mod of state.modules) {
    const row = document.createElement("div");
    row.className = "extModRow";
    const info = document.createElement("div");
    info.className = "grow";
    const head = document.createElement("div");
    head.className = "ext-row";
    const name = document.createElement("strong");
    name.textContent = mod.title;
    const statusBadge = document.createElement("span");
    statusBadge.className = "badge" + (mod.enabled ? "" : " gray");
    statusBadge.textContent = mod.enabled ? "已启用" : "已暂停";
    const wsBadge = document.createElement("span");
    wsBadge.className = "badge gray";
    wsBadge.textContent = SAFE_MODES[mod.workspace] || "双工作区";
    head.append(name, statusBadge, wsBadge);
    const desc = document.createElement("p");
    desc.className = "hint";
    desc.textContent = (mod.summary || "无补充说明") + " · ID：" + mod.id + " · v" + (mod.updated_rev || 0);
    info.append(head, desc);

    const ops = document.createElement("div");
    ops.className = "extModOps";
    const slotSel = document.createElement("select");
    slotSel.className = "extSlotSel";
    slotSel.setAttribute("aria-label", mod.title + " 放置位置");
    for (const [key, label] of Object.entries(SLOT_LABELS)) {
     slotSel.add(new Option(label, key));
    }
    slotSel.value = mod.slot;
    slotSel.onchange = () => manage("move", { id: mod.id, slot: slotSel.value }).catch(failed);

    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "plain miniBtn";
    toggleBtn.textContent = mod.enabled ? "暂停" : "启用";
    toggleBtn.onclick = () => manage("toggle", { id: mod.id, enabled: !mod.enabled }).catch(failed);

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "plain danger miniBtn";
    delBtn.textContent = "移除";
    delBtn.onclick = () => manage("delete", { id: mod.id }).catch(failed);

    ops.append(slotSel, toggleBtn, delBtn);
    row.append(info, ops);
    modBox.append(row);
   }
  }

  // Tab 2: Backups & rollback timeline
  const histBox = $("extPane_history");
  if (!state.history.length) {
   histBox.innerHTML = '<div class="empty">暂无历史快照（首次通过 AI 或手动改动拓展模块时会自动建立 <code>v0 初始基线</code>）。</div>';
  } else {
   histBox.replaceChildren();
   for (const snap of state.history) {
    const isNow = snap.rev === state.cursor_rev;
    const row = document.createElement("div");
    row.className = "extHistRow" + (isNow ? " current" : "");
    const left = document.createElement("div");
    left.className = "grow";
    const head = document.createElement("div");
    head.className = "ext-row";
    const rev = document.createElement("strong");
    rev.textContent = "v" + snap.rev;
    const src = document.createElement("span");
    src.className = "badge gray";
    src.textContent = snap.source || "记录";
    head.append(rev, src);
    if (isNow) {
     const cur = document.createElement("span");
     cur.className = "badge";
     cur.textContent = "当前使用";
     head.append(cur);
    }
    const msg = document.createElement("p");
    msg.className = "hint";
    msg.textContent = (snap.summary || "") + " · " + snap.module_count + " 个模块" + (snap.titles.length ? "（" + snap.titles.join("、") + "）" : "") + (snap.created_at ? " · " + snap.created_at : "");
    left.append(head, msg);
    row.append(left);
    if (!isNow) {
     const restore = document.createElement("button");
     restore.type = "button";
     restore.className = "plain miniBtn";
     restore.textContent = "回滚到此版本";
     restore.onclick = () => rollback(snap.rev).catch(failed);
     row.append(restore);
    }
    histBox.append(row);
   }
  }

  // Tab 3: Modal tools hint if empty
  const modalMods = state.modules.filter(m => m.enabled && m.slot === "quick_modal");
  $("extModalEmpty").hidden = modalMods.length > 0;
  $("extModalHost").hidden = modalMods.length === 0;
 }

 function open(tab) {
  const hasModalTools = state.modules.some(m => m.enabled && m.slot === "quick_modal");
  activeTab = tab || (hasModalTools ? "modal" : "modules");
  renderDialog();
  if (!$("extDialog").open) $("extDialog").showModal();
 }

 async function applyChanges(payload) {
  const next = await api("customizations", { op: "apply", ...payload });
  userToggled = false;
  for (const raw of (payload.extensions || [])) {
   if (raw?.id) openedIds.add(String(raw.id).toLowerCase());
  }
  applySummary(next);
  return next;
 }

 async function manage(op, data) {
  const next = await api("customizations", { op, ...data });
  applySummary(next);
  note("已更新拓展并自动保存备份 v" + next.cursor_rev);
  return next;
 }

 async function rollback(rev = null) {
  const body = rev === null || rev === undefined ? { op: "rollback" } : { op: "rollback", rev: Number(rev) };
  const next = await api("customizations", body);
  applySummary(next);
  note("已无损回滚至版本 v" + next.restored_to);
  return next;
 }

 async function detail(id) {
  return api("customizations", { op: "detail", id });
 }

 function notifyState() {
  if (!stateListeners.size) return;
  const snap = currentSnapshot();
  for (const cb of stateListeners) cb(snap);
 }

 function contextSummary() {
  return {
   cursor_rev: state.cursor_rev,
   can_rollback: state.can_rollback,
   modules: state.modules.map(m => ({ id: m.id, title: m.title, slot: m.slot, workspace: m.workspace, enabled: m.enabled, summary: m.summary })),
  };
 }

 function init(initialSummary) {
  safeMode = new URLSearchParams(location.search).get("safe_ext") === "0";
  bind("extManagerOpen", () => open());
  bind("extClose", () => $("extDialog").close());
  bind("extRollbackBtn", () => rollback());
  for (const btn of all("[data-ext-tab]")) {
   btn.onclick = () => { activeTab = btn.dataset.extTab; renderDialog(); };
  }
  if (safeMode) {
   note("已开启拓展安全模式（?safe_ext=0）：自定义模块暂未加载，可在「拓展」中回滚。");
  }
  if (initialSummary) applySummary(initialSummary);
 }

 return {
  init,
  open,
  syncDock,
  notifyState,
  applyChanges,
  manage,
  rollback,
  detail,
  contextSummary,
  getState: () => state,
 };
})();
