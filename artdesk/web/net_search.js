"use strict";
const netSearch = (() => {
  const AUTO_STORE = "artdesk.autoTriggerSearch.v1";
  const TRIGGERED_STORE = "artdesk.triggeredMissing.v1";
  const DISMISS_MISS_STORE = "artdesk.dismissedMissing.v1";
  const DISMISS_ERR_STORE = "artdesk.dismissedErrors.v1";
  const DISCLAIMER =
    "⚠️ 质量风险提醒：由 AI 自动搭建的工作流质量无法保障——即便节点连接通过校验、能够正常运行，其采样器、调度器、Shift、CFG、编码器搭配或提示词格式也未必契合该底模的最佳配方，出图质量可能无法保障。建议仅作基础连通测试，优先使用模型作者发布的官方工作流。";
  const KIND_META = {
    loras: {
      label: "LoRA 权重",
      folder: "loras/characters|styles",
      queryPh: "输入人物名或关键词（如 芙宁娜 / furina），或填完整模型文件名",
      filterLabel: "适配底模 / 完整模型名（精确锁定）",
      filterPh: "例如 Illustrious / Anima 2.9B / SDXL 1.0",
    },
    diffusion_models: {
      label: "扩散模型",
      folder: "diffusion_models",
      queryPh: "输入底模名或文件名（如 anima / moss / krea）",
      filterLabel: "详细版本号 / 量化规格",
      filterPh: "例如 2.9b / 3.8b / int8 / fp8",
    },
    checkpoints: {
      label: "整合大模型",
      folder: "checkpoints",
      queryPh: "输入整合模型名（如 animagine / novaAnime）",
      filterLabel: "详细版本号 / 底模分支",
      filterPh: "例如 4.0 / v190 / xl",
    },
    text_encoders: {
      label: "文本编码器",
      folder: "text_encoders",
      queryPh: "输入“千问”或 qwen 查看多版本，输 qwen_3_06b_base 精确锁定",
      filterLabel: "详细版本号 / 量化规格",
      filterPh: "例如 3_06b / 3.5_9b / 3vl_4b / w4a8",
    },
    vae: {
      label: "VAE",
      folder: "vae",
      queryPh: "输入 VAE 文件名或系列名（如 qwen_image_vae / flux2-vae）",
      filterLabel: "详细版本号 / 规格",
      filterPh: "例如 small / fp16",
    },
    controlnet: {
      label: "ControlNet",
      folder: "controlnet",
      queryPh: "输入 ControlNet 类型或文件名（如 openpose / union）",
      filterLabel: "适配底模 / 版本",
      filterPh: "例如 sdxl / flux / union",
    },
    model_patches: {
      label: "模型补丁",
      folder: "model_patches",
      queryPh: "输入补丁或 LLLite 名称（如 lllite / pose）",
      filterLabel: "版本号 / 规格",
      filterPh: "例如 anima / pose",
    },
    upscale_models: {
      label: "超分模型",
      folder: "upscale_models",
      queryPh: "输入超分模型名（如 AnimeSharp / RealESRGAN）",
      filterLabel: "倍率 / 版本",
      filterPh: "例如 2x / 4x / anime",
    },
    clip_vision: {
      label: "视觉编码器",
      folder: "clip_vision",
      queryPh: "输入视觉编码器名（如 sigclip / clip_vision）",
      filterLabel: "规格 / 版本",
      filterPh: "例如 384 / h",
    },
    custom_nodes: {
      label: "缺失节点插件",
      folder: "custom_nodes",
      queryPh: "输入缺失节点类名或插件名（如 UnetLoaderGGUF / FaceDetailer）",
      filterLabel: "仓库关键字（可选）",
      filterPh: "例如 GGUF / Impact",
    },
    workflows: {
      label: "开源工作流",
      folder: "我的工作流",
      queryPh: "输入底模或玩法名查找开源工作流（如 anima / img2img / flux）",
      filterLabel: "适配底模（可选）",
      filterPh: "例如 Anima 2.9B / Illustrious / SDXL 1.0",
    },
  };

  let searchMode = "fuzzy";
  let searching = false;
  let missingQueue = [];
  let missingBySource = { personal: [], built: [] };
  function loadTriggeredSet() {
    try {
      const raw = JSON.parse(sessionStorage.getItem(TRIGGERED_STORE) || "[]");
      return new Set(Array.isArray(raw) ? raw.filter((v) => typeof v === "string") : []);
    } catch {
      return new Set();
    }
  }
  function saveTriggeredSet() {
    try {
      sessionStorage.setItem(TRIGGERED_STORE, JSON.stringify([...triggeredKeys].slice(-80)));
    } catch {}
  }
  function readSessionStr(k) {
    try {
      return sessionStorage.getItem(k) || "";
    } catch {
      return "";
    }
  }
  function writeSessionStr(k, v) {
    try {
      if (v) sessionStorage.setItem(k, v);
      else sessionStorage.removeItem(k);
    } catch {}
  }

  let triggeredKeys = loadTriggeredSet();
  let missingDismissedSig = readSessionStr(DISMISS_MISS_STORE);
  let errorsDismissedSig = readSessionStr(DISMISS_ERR_STORE);
  let lastJobErr = "";
  let lastResults = [];
  let aiPromptCache = null;

  function autoEnabled() {
    try {
      return localStorage.getItem(AUTO_STORE) !== "0";
    } catch {
      return true;
    }
  }
  function syncAutoToggles(val) {
    for (const id of ["autoTriggerSearchToggle", "queueAutoTriggerToggle"]) {
      const el = $(id);
      if (el) el.checked = !!val;
    }
  }
  function setAutoEnabled(val) {
    const on = !!val;
    try {
      localStorage.setItem(AUTO_STORE, on ? "1" : "0");
    } catch {}
    syncAutoToggles(on);
  }

  function activeMissing() {
    const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
    return isPersonal ? missingBySource.personal : missingBySource.built;
  }

  function currentComfyErrors() {
    const list = [];
    if (lastJobErr) list.push({ id: "本次提交", message: lastJobErr });
    if (typeof snapshot !== "undefined" && snapshot?.state?.errors) {
      for (const e of snapshot.state.errors) {
        if (e?.message) list.push({ id: "ComfyUI #" + (e.id || "?"), message: e.message });
      }
    }
    if (typeof snapshot !== "undefined" && Array.isArray(snapshot?.errors)) {
      for (const line of snapshot.errors) {
        if (line) list.push({ id: "本机日志", message: line });
      }
    }
    const seen = new Set();
    return list.filter((item) => {
      const k = item.message;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  }

  function renderStudioDiag() {
    const panel = $("studioDiagPanel");
    if (!panel) return;
    const miss = activeMissing();
    const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
    const missSig = miss.length ? `${isPersonal ? "p" : "b"}:${miss.map((i) => i.exact_name || i.query).join(",")}` : "";
    const errs = currentComfyErrors();
    const errSig = errs.map((e) => e.id + ":" + e.message).join("|");
    const showErrs = errs.length > 0 && errSig !== errorsDismissedSig;
    const showMiss = miss.length > 0 && missSig !== missingDismissedSig;

    panel.hidden = !showMiss && !showErrs;
    $("diagMissingWrap").hidden = !showMiss;
    $("diagErrorsWrap").hidden = !showErrs;

    if (showMiss) {
      const wrap = $("diagMissingList");
      wrap.replaceChildren();
      for (const item of miss) {
        const chip = document.createElement("div");
        chip.className = "diagItem";
        const text = document.createElement("span");
        text.className = "diagText";
        text.textContent = item.label || item.exact_name || item.query;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "plain miniBtn";
        btn.textContent = item.item_type === "node" ? "检索节点 →" : "检索下载 →";
        btn.onclick = () => jumpToItem(item, miss);
        chip.append(text, btn);
        wrap.append(chip);
      }
    }
    if (showErrs) {
      const wrap = $("diagErrorsList");
      wrap.replaceChildren();
      for (const err of errs.slice(0, 6)) {
        const row = document.createElement("div");
        row.className = "diagErrRow";
        const tag = document.createElement("b");
        tag.textContent = err.id;
        const msg = document.createElement("span");
        msg.textContent = err.message;
        row.append(tag, msg);
        wrap.append(row);
      }
    }
  }

  function setLastJobError(msg) {
    lastJobErr = String(msg || "").trim();
    errorsDismissedSig = "";
    writeSessionStr(DISMISS_ERR_STORE, "");
    renderStudioDiag();
  }

  function clearLastJobError() {
    lastJobErr = "";
    renderStudioDiag();
  }

  function setMissing(source, flowId, revision, items, opts = {}) {
    const clean = Array.isArray(items) ? items : [];
    missingBySource[source] = clean;
    renderStudioDiag();
    if (opts.autoTrigger && clean.length > 0 && autoEnabled()) {
      const key = `${source}:${flowId}:${revision}:${clean.map((i) => i.exact_name).join(",")}`;
      if (!triggeredKeys.has(key)) {
        triggeredKeys.add(key);
        saveTriggeredSet();
        note(`检出 ${clean.length} 项缺失节点或权重，已自动打开网络检索方便补齐。`);
        jumpToItem(clean[0], clean, { auto: true });
      }
    }
    if (source === "personal" && missingQueue.length && !clean.length) {
      missingQueue = [];
      renderMissingQueue();
    }
  }

  function renderMissingQueue() {
    const bar = $("missingQueueBar");
    if (!bar) return;
    if (!missingQueue.length) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    $("missingQueueTitle").textContent = `当前工作流待补齐清单（共 ${missingQueue.length} 项）`;
    const list = $("missingQueueItems");
    list.replaceChildren();
    for (const item of missingQueue) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "queueChip" + (item.item_type === "node" ? " node" : "");
      btn.textContent = (item.item_type === "node" ? "节点 · " : "权重 · ") + (item.exact_name || item.query);
      btn.title = item.label || "";
      btn.onclick = () => {
        fillSearch(item.search_kind, item.query, item.item_type === "node" ? "fuzzy" : "exact", "");
        runSearch();
      };
      list.append(btn);
    }
  }

  function jumpToItem(item, queue = null) {
    if (Array.isArray(queue) && queue.length) {
      missingQueue = queue.slice();
      renderMissingQueue();
    }
    view("downloads");
    const mode = item.item_type === "node" ? "fuzzy" : "exact";
    fillSearch(item.search_kind || "loras", item.query || item.exact_name || "", mode, "");
    runSearch();
  }

  function openWorkflowFinder(defaultQuery = "") {
    view("downloads");
    let guess = defaultQuery;
    if (!guess && Array.isArray(inventory)) {
      const dm = inventory.find((r) => r.kind === "diffusion_models" || r.kind === "checkpoints");
      if (dm?.file) guess = dm.file.split("/").pop().replace(/\.(safetensors|gguf|ckpt)$/i, "").split(/[_-]/)[0];
    }
    fillSearch("workflows", guess || "anima", "fuzzy", "");
    refreshAiHelper(false);
    if (guess) runSearch();
  }

  function syncKindUi() {
    const kind = $("searchKind").value || "loras";
    const meta = KIND_META[kind] || KIND_META.loras;
    $("searchLoraRoleWrap").hidden = kind !== "loras";
    $("searchQuery").placeholder = meta.queryPh;
    $("searchFilterLabel").textContent = meta.filterLabel;
    $("searchFilter").placeholder = meta.filterPh;
    $("searchModeFuzzy").setAttribute("aria-pressed", String(searchMode === "fuzzy"));
    $("searchModeExact").setAttribute("aria-pressed", String(searchMode === "exact"));
    $("wfAiBuilderPanel").hidden = kind !== "workflows";
    if (kind === "workflows") {
      populateLocalModels();
      refreshAiHelper(false);
    }
  }

  function setMode(next) {
    searchMode = next === "exact" ? "exact" : "fuzzy";
    $("searchModeFuzzy").setAttribute("aria-pressed", String(searchMode === "fuzzy"));
    $("searchModeExact").setAttribute("aria-pressed", String(searchMode === "exact"));
  }

  function fillSearch(kind, query, mode = "fuzzy", filterText = "") {
    if (KIND_META[kind]) $("searchKind").value = kind;
    $("searchQuery").value = query;
    $("searchFilter").value = filterText;
    setMode(mode);
    syncKindUi();
  }

  function populateLocalModels() {
    const dl = $("localModelHints");
    if (!dl) return;
    dl.replaceChildren();
    const seen = new Set();
    for (const row of inventory || []) {
      if (!["diffusion_models", "checkpoints"].includes(row.kind)) continue;
      const fn = String(row.file || "").split("/").pop();
      if (!fn || seen.has(fn)) continue;
      seen.add(fn);
      const opt = document.createElement("option");
      opt.value = fn;
      dl.append(opt);
    }
  }

  function formatBytes(n) {
    if (!n || n <= 0) return "";
    if (n >= 1073741824) return (n / 1073741824).toFixed(2) + " GiB";
    if (n >= 1048576) return (n / 1048576).toFixed(1) + " MiB";
    return Math.max(1, Math.round(n / 1024)) + " KiB";
  }

  async function runSearch() {
    if (searching) return;
    const kind = $("searchKind").value || "loras";
    const query = $("searchQuery").value.trim();
    const filter_text = $("searchFilter").value.trim();
    const prefer = $("netSourcePref").value || "auto";
    if (!query) {
      $("searchStatus").className = "hint bad";
      $("searchStatus").textContent = "请输入文件名或关键词（如“千问”、人物名或节点名）。";
      $("searchQuery").focus();
      return;
    }
    searching = true;
    $("searchSubmit").disabled = true;
    $("searchStatus").className = "hint";
    $("searchStatus").textContent = `正在检索「${KIND_META[kind]?.label || kind}」…`;
    $("searchRefineBanner").hidden = true;
    try {
      const res = await api("net_search", { kind, query, mode: searchMode, filter_text, prefer });
      lastResults = res.items || [];
      renderResults(res);
    } catch (err) {
      $("searchStatus").className = "hint bad";
      $("searchStatus").textContent = err.message || "检索失败，请检查网络或代理设置。";
    } finally {
      searching = false;
      $("searchSubmit").disabled = false;
    }
  }

  function renderResults(res) {
    const srcText = res.sources_used?.length ? `已连接：${res.sources_used.join("、")}` : "当前仅展示内置核验清单（可点击「检测原站与镜像」或检查代理）";
    const expandedNote = res.expanded_query && res.expanded_query.toLowerCase() !== res.query.toLowerCase() ? ` · 已扩展词：${res.expanded_query}` : "";
    $("searchStatus").className = "hint";
    $("searchStatus").textContent = `模式：${res.mode === "exact" ? "精确搜索" : "模糊搜索"} · 共 ${res.total} 条 · ${srcText}${expandedNote}`;

    const banner = $("searchRefineBanner");
    if (res.refine_hint || res.quick_filters?.length) {
      banner.hidden = false;
      banner.classList.toggle("warn", !!res.needs_refine);
      $("searchRefineText").textContent = res.refine_hint || "可点击下方版本/底模标签精确锁定：";
      const qf = $("searchQuickFilters");
      qf.replaceChildren();
      for (const tok of res.quick_filters || []) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "plain miniBtn refineChip";
        chip.textContent = tok;
        chip.onclick = () => {
          $("searchFilter").value = tok;
          setMode("exact");
          runSearch();
        };
        qf.append(chip);
      }
    } else {
      banner.hidden = true;
    }

    const box = $("searchResults");
    box.replaceChildren();
    if (!res.items.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      if (res.needs_refine) {
        empty.textContent = "精确搜索需要更详细的版本号、完整文件名或适配底模名；请点击上方标签，或切回「模糊搜索」先查看所有候选版本。";
      } else if (res.kind === "workflows") {
        empty.textContent = "暂未搜到匹配的开源工作流项目；已为你展开下方「AI 辅助搭建工作流」后备区（请注意质量风险提醒）。";
      } else {
        empty.textContent = res.mode === "exact" ? "精确搜索未命中。可核对版本号/完整底模名，或切换「模糊搜索」查看更多版本。" : "未找到匹配资源。可尝试英文原名、缩短关键词或切换镜像/原站重试。";
      }
      box.append(empty);
    } else {
      for (const entry of res.items) {
        box.append(buildResultRow(entry, res.kind));
      }
    }

    if (res.kind === "workflows") {
      const wfPanel = $("wfAiBuilderPanel");
      wfPanel.hidden = false;
      wfPanel.open = true;
      wfPanel.classList.toggle("highlighted", res.total === 0);
      if (!$("wfModelInput").value.trim() && res.query) {
        $("wfModelInput").value = res.query;
      }
      refreshAiHelper(false);
    }
  }

  function buildResultRow(entry, kind) {
    const row = document.createElement("div");
    row.className = "searchRow";
    const main = document.createElement("div");
    main.className = "grow searchMain";

    const head = document.createElement("div");
    head.className = "searchHead";
    const title = document.createElement("strong");
    title.textContent = entry.name || entry.filename || entry.repo;
    head.append(title);
    if (entry.verified) {
      const b = document.createElement("span");
      b.className = "badge";
      b.textContent = "核验";
      head.append(b);
    }
    if (entry.installed) {
      const b = document.createElement("span");
      b.className = "badge";
      b.textContent = "已在磁盘";
      head.append(b);
    }
    if (entry.base_model) {
      const b = document.createElement("span");
      b.className = "badge gray";
      b.textContent = entry.base_model;
      head.append(b);
    }
    for (const tag of (entry.version_tags || []).slice(0, 4)) {
      if (tag === entry.base_model) continue;
      const b = document.createElement("span");
      b.className = "badge verTag";
      b.textContent = tag;
      head.append(b);
    }
    main.append(head);

    const meta = document.createElement("div");
    meta.className = "hint searchMeta";
    const bits = [entry.source_label];
    if (entry.filename && entry.filename !== entry.name) bits.push(entry.filename);
    if (entry.size > 0) bits.push(formatBytes(entry.size));
    if (kind !== "custom_nodes" && kind !== "workflows") {
      const dir = kind === "loras" ? "models/loras/" + ($("searchLoraRole").value === "style" ? "styles" : "characters") : "models/" + kind;
      bits.push(dir);
    }
    if (entry.note) bits.push(entry.note);
    meta.textContent = bits.filter(Boolean).join(" · ");
    main.append(meta);

    const ops = document.createElement("div");
    ops.className = "actions wrap searchOps";

    if (kind === "custom_nodes") {
      if (entry.clone_cmd) {
        const cp = document.createElement("button");
        cp.type = "button";
        cp.className = "plain miniBtn";
        cp.textContent = "复制安装命令";
        cp.onclick = async () => {
          await copy(entry.clone_cmd);
          note("已复制命令，请在 ComfyUI/custom_nodes 目录下执行并重启 ComfyUI");
        };
        ops.append(cp);
      }
      if (entry.url) {
        const a = document.createElement("a");
        a.href = entry.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.className = "plain miniBtn";
        a.textContent = "打开仓库 ↗";
        ops.append(a);
      }
    } else if (kind === "workflows") {
      if (entry.safe_import && (entry.builtin_path || entry.url)) {
        const imp = document.createElement("button");
        imp.type = "button";
        imp.className = "primary miniBtn";
        imp.textContent = "导入我的工作流";
        imp.onclick = () => importWorkflowEntry(entry, imp);
        ops.append(imp);
      }
      const pref = $("netSourcePref").value;
      const viewUrl = pref === "mirror" && entry.mirror_page_url ? entry.mirror_page_url : (entry.page_url || entry.url || entry.mirror_page_url || "");
      if (viewUrl) {
        const a = document.createElement("a");
        a.href = viewUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.className = "plain miniBtn";
        a.textContent = "查看源工作流 ↗";
        ops.append(a);
      }
    } else {
      if (entry.safe_download && !entry.installed && (entry.target || entry.url)) {
        const dl = document.createElement("button");
        dl.type = "button";
        dl.className = "primary miniBtn";
        dl.textContent = "下载到本机";
        dl.onclick = () => downloadEntry(entry, kind, dl);
        ops.append(dl);
      }
      if (entry.site === "hf" || entry.site === "civitai") {
        const fillBtn = document.createElement("button");
        fillBtn.type = "button";
        fillBtn.className = "plain miniBtn";
        fillBtn.textContent = "填入链接/令牌下载";
        fillBtn.onclick = () => {
          const det = $("manualDlPanel");
          if (det) det.open = true;
          $("site").value = entry.site;
          $("dlCategory").value = kind === "loras" ? $("searchLoraRole").value : kind;
          $("target").value = entry.site === "civitai" ? (entry.target || entry.url) : entry.url;
          if (typeof renderSites === "function") renderSites();
          det?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        };
        ops.append(fillBtn);
      }
      const pref = $("netSourcePref").value;
      const openUrl = pref === "mirror" && entry.mirror_url ? entry.mirror_url : entry.url || entry.mirror_url;
      if (openUrl) {
        const a = document.createElement("a");
        a.href = openUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.className = "plain miniBtn";
        a.textContent = openUrl.includes("mirror") || openUrl.includes("civitai.red") ? "镜像页 ↗" : "源站页 ↗";
        ops.append(a);
      }
    }
    row.append(main, ops);
    return row;
  }

  async function downloadEntry(entry, kind, btn) {
    const dlKind = kind === "loras" ? $("searchLoraRole").value || "character" : kind;
    const progress = $("searchTransfer");
    progress.hidden = false;
    progress.className = "notice";
    progress.textContent = `准备下载：${entry.filename || entry.name}…`;
    btn.disabled = true;
    locked = true;
    try {
      const target = entry.site === "civitai" ? entry.target || entry.url : entry.url;
      const data = await task(
        "download_asset",
        {
          site: entry.site,
          kind: dlKind,
          target,
          filename: entry.filename || "",
          expected_sha256: entry.sha256 || "",
          prefer: $("netSourcePref").value || "auto",
        },
        (msg) => (progress.textContent = `${entry.filename || entry.name} · ${msg}`),
      );
      progress.textContent = `下载完成：${data.file} · 来源 ${data.source} · SHA-256 ${data.sha256.slice(0, 12)}…`;
      note(`已下载到 ${data.file}`);
      if (missingQueue.length) {
        missingQueue = missingQueue.filter((m) => (m.exact_name || "").toLowerCase() !== (data.filename || "").toLowerCase());
        renderMissingQueue();
      }
      await inspect(true);
      if (kind === "loras") {
        const row = inventory?.find((r) => r.role === "unknown" && r.file.split("/").pop() === data.filename);
        if (row && typeof mapping === "function") {
          mapping(row);
          if ($("regRole")) {
            $("regRole").value = dlKind;
            $("regRole").onchange();
          }
        }
      }
      entry.installed = true;
      btn.textContent = "已在磁盘";
    } catch (err) {
      progress.className = "notice bad";
      progress.textContent = err.message || "下载失败";
      btn.disabled = false;
    } finally {
      locked = false;
      if (typeof renderSites === "function") renderSites();
    }
  }

  async function importWorkflowEntry(entry, btn) {
    btn.disabled = true;
    try {
      const prefer = $("netSourcePref").value || "auto";
      const url = prefer === "mirror" && entry.mirror_url ? entry.mirror_url : entry.url || entry.mirror_url;
      const res = await api("import_remote_flow", {
        builtin_path: entry.builtin_path || "",
        url: entry.builtin_path ? "" : url,
        filename: entry.filename || "workflow.json",
        repo: entry.repo || entry.author_repo || "",
        page_url: entry.page_url || entry.url || "",
        mirror_page_url: entry.mirror_page_url || "",
      });
      note(`已导入工作流：${res.name}，正在打开工作台核验依赖…`);
      view("studio");
      studioTools.switchSource(true);
      await studioTools.loadById(res.id, true);
    } catch (err) {
      failed(err);
    } finally {
      btn.disabled = false;
    }
  }

  async function refreshAiHelper(forceToast = false) {
    const model_file = $("wfModelInput").value.trim();
    const model_kind = $("wfModelKind").value || "diffusion_models";
    $("wfAiDisclaimer").textContent = DISCLAIMER;
    const summary = typeof director !== "undefined" ? director.statusSummary() : { harness: false, api: false };
    const aiReady = !!(summary.harness || summary.api);
    $("wfAiGenBtn").hidden = !aiReady;
    $("wfAiCfgBtn").hidden = aiReady;
    try {
      aiPromptCache = await api("workflow_ai_helper", { op: "prompt", model_file, model_kind });
      $("wfWebPromptText").value = aiPromptCache.web_prompt;
      if (forceToast) note("已按当前目标模型与本机编码器/VAE 更新提示词");
    } catch (err) {
      if (forceToast) failed(err);
    }
  }

  async function generateWithConnectedAi() {
    const summary = typeof director !== "undefined" ? director.statusSummary() : { harness: false, api: false };
    if (!summary.harness && !summary.api) {
      director.open("configure");
      return;
    }
    const statusEl = $("wfAiGenStatus");
    statusEl.hidden = false;
    statusEl.className = "notice";
    statusEl.textContent = "正在请求已连接 AI 搭建基础工作流…";
    $("wfAiGenBtn").disabled = true;
    try {
      await refreshAiHelper(false);
      const raw = await director.askText(aiPromptCache.api_prompt);
      const res = await api("workflow_ai_helper", {
        op: "import_json",
        model_file: $("wfModelInput").value.trim(),
        content: raw,
      });
      statusEl.textContent = `已导入「${res.name}」。${DISCLAIMER}`;
      note(`AI 工作流已导入：${res.name}（质量无法保障，建议仅作连通测试）`);
      view("studio");
      studioTools.switchSource(true);
      await studioTools.loadById(res.id, true);
    } catch (err) {
      statusEl.className = "notice bad";
      statusEl.textContent = err.message || "AI 生成或 JSON 校验失败，可改用下方网页 AI 提示词手动导入。";
    } finally {
      $("wfAiGenBtn").disabled = false;
    }
  }

  async function importPastedAiJson() {
    const content = $("wfPasteJson").value.trim();
    if (!content) throw Error("请先粘贴 AI 返回的工作流 JSON。");
    const res = await api("workflow_ai_helper", {
      op: "import_json",
      model_file: $("wfModelInput").value.trim(),
      content,
    });
    $("wfPasteJson").value = "";
    note(`已导入「${res.name}」（提醒：AI 搭建工作流质量无法保障，仅作连通测试）`);
    view("studio");
    studioTools.switchSource(true);
    await studioTools.loadById(res.id, true);
  }

  function init() {
    const initAuto = autoEnabled();
    syncAutoToggles(initAuto);
    for (const id of ["autoTriggerSearchToggle", "queueAutoTriggerToggle"]) {
      const el = $(id);
      if (el) el.onchange = () => setAutoEnabled(el.checked);
    }
    bind("diagSearchAllBtn", () => {
      const miss = activeMissing();
      if (miss.length) jumpToItem(miss[0], miss);
    });
    bind("diagMissingDismissBtn", () => {
      const miss = activeMissing();
      const isPersonal = typeof studioTools !== "undefined" && studioTools.personal();
      missingDismissedSig = miss.length ? `${isPersonal ? "p" : "b"}:${miss.map((i) => i.exact_name || i.query).join(",")}` : "";
      writeSessionStr(DISMISS_MISS_STORE, missingDismissedSig);
      renderStudioDiag();
    });
    bind("missingQueueClose", () => {
      missingQueue = [];
      renderMissingQueue();
    });
    for (const id of ["reloadFlows", "rescan"]) {
      const el = $(id);
      if (el) {
        el.addEventListener("click", () => {
          missingDismissedSig = "";
          writeSessionStr(DISMISS_MISS_STORE, "");
        });
      }
    }
    bind("diagRefreshBtn", async () => {
      errorsDismissedSig = "";
      missingDismissedSig = "";
      writeSessionStr(DISMISS_ERR_STORE, "");
      writeSessionStr(DISMISS_MISS_STORE, "");
      lastJobErr = "";
      await inspect(true);
      note("已同步 ComfyUI 最新状态与日志");
    });
    bind("diagDismissBtn", () => {
      const errs = currentComfyErrors();
      errorsDismissedSig = errs.map((e) => e.id + ":" + e.message).join("|");
      writeSessionStr(DISMISS_ERR_STORE, errorsDismissedSig);
      renderStudioDiag();
    });
    bind("missingBackStudio", async () => {
      view("studio");
      await inspect(true);
      if (typeof studioTools !== "undefined" && studioTools.personal()) {
        studioTools.reload();
      }
    });
    bind("openWorkflowFinder", () => openWorkflowFinder(""));
    $("searchKind").onchange = syncKindUi;
    bind("searchModeFuzzy", () => setMode("fuzzy"));
    bind("searchModeExact", () => setMode("exact"));
    bind("searchSubmit", runSearch);
    $("searchQuery").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runSearch();
      }
    };
    $("searchFilter").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runSearch();
      }
    };
    $("wfModelInput").onchange = () => refreshAiHelper(false);
    $("wfModelKind").onchange = () => refreshAiHelper(false);
    bind("wfAiGenBtn", generateWithConnectedAi);
    bind("wfAiCfgBtn", () => director.open("configure"));
    bind("wfCopyWebPrompt", async () => {
      await refreshAiHelper(false);
      await copy($("wfWebPromptText").value);
      note("已复制提示词！提醒：AI 搭建的工作流质量无法保障，仅作连通测试。");
    });
    bind("wfImportPasteBtn", importPastedAiJson);
    $("wfAiDisclaimer").textContent = DISCLAIMER;
    syncKindUi();
    renderStudioDiag();
  }

  return {
    init,
    setMissing,
    setLastJobError,
    clearLastJobError,
    renderStudioDiag,
    jumpToItem,
    openWorkflowFinder,
    syncKindUi,
  };
})();
