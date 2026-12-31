/**
 * Cleanroom DeepSeek Harness (DSH) Cordis plugin for ArtDesk (画笺).
 *
 * Strictly loopback-only (`127.0.0.1` / `localhost`). Never reads browser
 * cookies, never touches remote hosts, and honors ArtDesk's built-in
 * `allowQueue` gate for render submissions.
 */

export const name = "artdesk-bridge";
export const inject = ["tools"];

export const DEFAULT_HOST = "127.0.0.1";
export const DEFAULT_PORT = 8766;
export const DEFAULT_TIMEOUT_MS = 8000;
export const MAX_PLAN_BYTES = 50000;

const ALLOWED_LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost"]);
const ALLOWED_FRAMEWORKS = new Set(["artdesk", "search", "custom"]);
const SECRET_PATTERN = /\b(?:sk-(?:ant-|sp-|ws-)?[A-Za-z0-9_-]{8,}|hf_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|npm_[A-Za-z0-9]{20,})\b/i;

let hostDefineTool = null;
try {
  const mod = await import("@deepseek-ai/dsh-tools");
  if (typeof mod?.defineTool === "function") {
    hostDefineTool = mod.defineTool;
  }
} catch {
  hostDefineTool = null;
}

function fallbackDefineTool(spec) {
  return spec;
}

/**
 * Reject anything other than literal loopback hosts to prevent SSRF.
 */
export function assertLoopbackHost(host) {
  if (typeof host !== "string") {
    throw new Error("ArtDesk host must be '127.0.0.1' or 'localhost'.");
  }
  const normalized = host.trim().toLowerCase();
  if (!ALLOWED_LOOPBACK_HOSTS.has(normalized)) {
    throw new Error(`Refused non-loopback host "${host}": only 127.0.0.1 or localhost is allowed.`);
  }
  return normalized;
}

export function normalizePort(port, fallback = DEFAULT_PORT) {
  const value = port === undefined || port === null ? fallback : port;
  if (!Number.isInteger(value) || value < 1 || value > 65535) {
    throw new Error(`Invalid ArtDesk port: ${String(value)} (expected integer 1..65535).`);
  }
  return value;
}

export function normalizeTimeout(timeoutMs, fallback = DEFAULT_TIMEOUT_MS) {
  const value = timeoutMs === undefined || timeoutMs === null ? fallback : timeoutMs;
  if (!Number.isInteger(value) || value < 500 || value > 60000) {
    throw new Error(`Invalid timeoutMs: ${String(value)} (expected integer 500..60000).`);
  }
  return value;
}

export function normalizeConfig(config = {}) {
  const host = assertLoopbackHost(config?.host ?? DEFAULT_HOST);
  const port = normalizePort(config?.port, DEFAULT_PORT);
  const timeoutMs = normalizeTimeout(config?.timeoutMs, DEFAULT_TIMEOUT_MS);
  return { host, port, timeoutMs, baseUrl: `http://${host}:${port}` };
}

/**
 * Validate a v1 ArtDesk instruction plan before sending it to `/api/link`.
 */
export function validatePlan(plan) {
  if (!plan || typeof plan !== "object" || Array.isArray(plan)) {
    throw new Error("ArtDesk plan must be a plain JSON object.");
  }
  if (plan.v !== 1) {
    throw new Error("ArtDesk plan must set integer v: 1.");
  }
  let serialized;
  try {
    serialized = JSON.stringify(plan);
  } catch {
    throw new Error("ArtDesk plan could not be serialized to JSON.");
  }
  const byteLength = Buffer.byteLength(serialized, "utf8");
  if (byteLength > MAX_PLAN_BYTES || serialized.length > MAX_PLAN_BYTES) {
    throw new Error(`ArtDesk plan exceeds ${MAX_PLAN_BYTES} bytes (${byteLength} bytes).`);
  }
  if (SECRET_PATTERN.test(serialized)) {
    throw new Error("ArtDesk plan contains a credential-like token and was rejected.");
  }
  return serialized;
}

async function fetchJson(fetchImpl, url, options, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchImpl(url, {
      ...options,
      redirect: "error",
      signal: controller.signal,
    });
    const text = await response.text();
    let json = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch {
      json = null;
    }
    return { ok: response.ok, status: response.status, json, text };
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error(`ArtDesk request timed out after ${timeoutMs} ms (${url}).`);
    }
    throw new Error(`Cannot reach local ArtDesk at ${url}: ${err?.message || "connection failed"}.`);
  } finally {
    clearTimeout(timer);
  }
}

function sanitizeComfyUrl(raw) {
  if (typeof raw !== "string" || !raw.trim()) return "";
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol === "http:" && ALLOWED_LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
      return `${parsed.protocol}//${parsed.hostname}:${parsed.port || "8188"}`;
    }
  } catch {
    return "";
  }
  return "";
}

/**
 * Create a loopback HTTP client targeting a local ArtDesk console.
 */
export function createArtDeskClient(baseConfig = {}, { fetchImpl = globalThis.fetch } = {}) {
  const defaults = normalizeConfig(baseConfig);
  if (typeof fetchImpl !== "function") {
    throw new Error("A fetch implementation is required.");
  }

  function resolveEndpoint(overrides = {}) {
    return normalizeConfig({
      host: overrides?.host ?? defaults.host,
      port: overrides?.port ?? defaults.port,
      timeoutMs: overrides?.timeoutMs ?? defaults.timeoutMs,
    });
  }

  async function fetchOptions(endpoint) {
    const res = await fetchJson(fetchImpl, `${endpoint.baseUrl}/api/options`, { method: "GET" }, endpoint.timeoutMs);
    if (!res.ok || !res.json || typeof res.json.nonce !== "string" || !res.json.nonce) {
      throw new Error(`ArtDesk /api/options returned HTTP ${res.status}; verify ArtDesk is running on ${endpoint.baseUrl}.`);
    }
    return res.json;
  }

  async function postLink(endpoint, nonce, payload) {
    return fetchJson(
      fetchImpl,
      `${endpoint.baseUrl}/api/link`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-ArtDesk": nonce,
        },
        body: JSON.stringify(payload),
      },
      endpoint.timeoutMs,
    );
  }

  async function readStatus(overrides = {}) {
    const endpoint = resolveEndpoint(overrides);
    const options = await fetchOptions(endpoint);
    const linkRes = await postLink(endpoint, options.nonce, { op: "state" });
    const summary = {
      ok: true,
      host: endpoint.host,
      port: endpoint.port,
      edition: String(options.edition || "unknown"),
      configured: Boolean(options.configured),
      comfyUrl: sanitizeComfyUrl(options.settings?.url),
      model: typeof options.settings?.model === "string" ? options.settings.model : "",
      routeCount: Array.isArray(options.routes) ? options.routes.length : 0,
      connected: false,
      pending: false,
      state: null,
      last: null,
      bridgeNotice: "",
    };
    if (!linkRes.ok) {
      summary.bridgeNotice =
        (linkRes.json && typeof linkRes.json.error === "string" && linkRes.json.error) ||
        `Bridge unavailable (HTTP ${linkRes.status}). Open AI 助手 -> Harness in ArtDesk first.`;
      return summary;
    }
    summary.connected = true;
    summary.pending = Boolean(linkRes.json?.pending);
    summary.state = linkRes.json?.state ?? null;
    summary.last = linkRes.json?.last ?? null;
    return summary;
  }

  async function sendPlan(plan, overrides = {}) {
    validatePlan(plan);
    const endpoint = resolveEndpoint(overrides);
    const options = await fetchOptions(endpoint);
    const linkRes = await postLink(endpoint, options.nonce, { op: "send", plan });
    if (!linkRes.ok) {
      const detail =
        (linkRes.json && typeof linkRes.json.error === "string" && linkRes.json.error) ||
        `HTTP ${linkRes.status}`;
      throw new Error(`ArtDesk rejected plan: ${detail}`);
    }
    return {
      ok: true,
      host: endpoint.host,
      port: endpoint.port,
      edition: String(options.edition || "unknown"),
      queued: String(linkRes.json?.queued || ""),
      renderRequested: plan.render === true,
      note:
        plan.render === true
          ? "Plan queued. Render execution still honors ArtDesk's allowQueue gate; check artdesk_status for completion."
          : "Plan queued. Call artdesk_status to confirm last.id matches queued.",
    };
  }

  async function draw(args = {}) {
    const framework = String(args?.framework || "artdesk").trim().toLowerCase();
    if (!ALLOWED_FRAMEWORKS.has(framework)) {
      throw new Error(`Invalid framework "${framework}": expected artdesk, search, or custom.`);
    }
    const ideaRaw = typeof args?.idea === "string" ? args.idea.trim() : "";
    const customFw = typeof args?.custom_framework === "string" ? args.custom_framework.trim() : "";
    if (!ideaRaw && !Array.isArray(args?.actions) && !Array.isArray(args?.edits)) {
      throw new Error("artdesk_draw requires a non-empty idea (or actions/edits).");
    }
    if (framework === "custom" && !customFw) {
      throw new Error("framework 'custom' requires non-empty custom_framework text.");
    }
    if (customFw.length > 4000) {
      throw new Error("custom_framework exceeds 4000 characters.");
    }
    if (SECRET_PATTERN.test(customFw)) {
      throw new Error("custom_framework contains a credential-like token and was rejected.");
    }
    const people = args?.people === undefined ? 1 : args.people;
    if (!Number.isInteger(people) || people < 1 || people > 6) {
      throw new Error("people must be an integer between 1 and 6.");
    }
    const plan = { v: 1, intent: "draw", people, render: args?.render !== false };
    if (ideaRaw) {
      const notePrefix =
        framework === "search"
          ? "[框架:联网检索] "
          : framework === "custom"
            ? `[框架:自定义] ${customFw.slice(0, 320)}\n`
            : "";
      plan.idea = (notePrefix + ideaRaw).slice(0, 990);
    }
    if (Array.isArray(args?.names) && args.names.length > 0) plan.names = args.names;
    if (Array.isArray(args?.actions) && args.actions.length > 0) plan.actions = args.actions;
    if (Array.isArray(args?.edits) && args.edits.length > 0) plan.edits = args.edits;
    if (Number.isInteger(args?.seed)) plan.seed = args.seed;
    const queued = await sendPlan(plan, { port: args?.port, host: args?.host });
    return { ...queued, framework };
  }

  return { config: defaults, readStatus, sendPlan, draw };
}

/**
 * Build the three DSH tools (`artdesk_status`, `artdesk_send_plan`, `artdesk_draw`).
 */
export function createArtDeskTools(config = {}, deps = {}) {
  const client = createArtDeskClient(config, deps);
  const define = typeof deps.defineTool === "function" ? deps.defineTool : (hostDefineTool || fallbackDefineTool);

  const statusTool = define({
    name: "artdesk_status",
    description:
      "Inspect a locally running ArtDesk (画笺) console via loopback HTTP: reads runtime metadata from /api/options and live workspace/skeleton/node state from /api/link.",
    parameters: {
      port: {
        type: "number",
        description: "Optional local ArtDesk port (default 8766 for portable public edition, 8765 for local checkout).",
      },
      host: {
        type: "string",
        description: "Optional loopback host ('127.0.0.1' or 'localhost'). Non-loopback hosts are rejected.",
      },
    },
    output: {
      schema: {
        type: "object",
        additionalProperties: true,
        properties: {
          ok: { type: "boolean" },
          host: { type: "string" },
          port: { type: "number" },
          edition: { type: "string" },
          configured: { type: "boolean" },
          comfyUrl: { type: "string" },
          model: { type: "string" },
          routeCount: { type: "number" },
          connected: { type: "boolean" },
          pending: { type: "boolean" },
          bridgeNotice: { type: "string" },
        },
      },
      render(_args, value) {
        const header = `ArtDesk (${value.edition}) at http://${value.host}:${value.port} — routes=${value.routeCount}, bridge=${value.connected ? "connected" : "disconnected"}`;
        const detail = value.connected
          ? JSON.stringify({ pending: value.pending, last: value.last, state: value.state }, null, 2)
          : value.bridgeNotice;
        return [{ type: "text", text: `${header}\n${detail}` }];
      },
    },
    async execute(args = {}) {
      return client.readStatus({ port: args?.port, host: args?.host });
    },
  });

  const sendPlanTool = define({
    name: "artdesk_send_plan",
    description:
      "Queue a validated v1 JSON plan (pose actions, whitelisted node edits, draft, or shortcut tools) to a locally connected ArtDesk (画笺) tab. ONLY call when the user invokes /draw or /artdesk OR clearly asks to generate/edit an image or adjust ArtDesk controls; NEVER call for general web search, factual lookup, or unrelated chat. Honors ArtDesk's allowQueue render gate.",
    parameters: {
      plan: {
        type: "object",
        description: "ArtDesk v1 instruction object (must include v: 1 and serialize to <= 50,000 bytes).",
      },
      port: {
        type: "number",
        description: "Optional local ArtDesk port (default 8766; 8765 for local checkout).",
      },
      host: {
        type: "string",
        description: "Optional loopback host ('127.0.0.1' or 'localhost'). Non-loopback hosts are rejected.",
      },
    },
    output: {
      schema: {
        type: "object",
        additionalProperties: false,
        properties: {
          ok: { type: "boolean" },
          host: { type: "string" },
          port: { type: "number" },
          edition: { type: "string" },
          queued: { type: "string" },
          renderRequested: { type: "boolean" },
          note: { type: "string" },
        },
      },
      render(_args, value) {
        return [
          {
            type: "text",
            text: `ArtDesk queued plan ${value.queued} on http://${value.host}:${value.port} (${value.edition}). ${value.note}`,
          },
        ];
      },
    },
    async execute(args = {}) {
      return client.sendPlan(args?.plan, { port: args?.port, host: args?.host });
    },
  });

  const drawTool = define({
    name: "artdesk_draw",
    description:
      "High-level ArtDesk (画笺) direct draw tool with selectable prompt framework ('artdesk' default, 'search' web-grounded, or 'custom'). ONLY call when the user uses /draw or /artdesk OR explicitly asks to generate/revise an image in ArtDesk; NEVER call for general search, factual questions, or unrelated conversation. Honors ArtDesk's allowQueue gate.",
    parameters: {
      idea: {
        type: "string",
        description: "Image description or tweak instructions.",
      },
      people: {
        type: "number",
        description: "Optional subject count (1..6, default 1).",
      },
      names: {
        type: "array",
        description: "Optional character names matching A..F order.",
      },
      framework: {
        type: "string",
        description: "Prompt framework: 'artdesk' (default), 'search' (allow web lookup), or 'custom'.",
      },
      custom_framework: {
        type: "string",
        description: "User-defined prompt framework instructions when framework is 'custom'.",
      },
      render: {
        type: "boolean",
        description: "Whether to request immediate rendering (default true; still gated by allowQueue).",
      },
      actions: {
        type: "array",
        description: "Optional v1 3D skeleton actions.",
      },
      edits: {
        type: "array",
        description: "Optional v1 whitelisted node edits.",
      },
      seed: {
        type: "number",
        description: "Optional integer seed (0..2147483646).",
      },
      port: {
        type: "number",
        description: "Optional local ArtDesk port (default 8766; 8765 for local checkout).",
      },
      host: {
        type: "string",
        description: "Optional loopback host ('127.0.0.1' or 'localhost'). Non-loopback hosts are rejected.",
      },
    },
    output: {
      schema: {
        type: "object",
        additionalProperties: false,
        properties: {
          ok: { type: "boolean" },
          host: { type: "string" },
          port: { type: "number" },
          edition: { type: "string" },
          queued: { type: "string" },
          framework: { type: "string" },
          renderRequested: { type: "boolean" },
          note: { type: "string" },
        },
      },
      render(_args, value) {
        return [
          {
            type: "text",
            text: `ArtDesk draw queued (${value.queued}, framework=${value.framework}) on http://${value.host}:${value.port}. ${value.note}`,
          },
        ];
      },
    },
    async execute(args = {}) {
      return client.draw(args);
    },
  });

  return [statusTool, sendPlanTool, drawTool];
}

function registerToolsOn(targetCtx, tools) {
  const disposers = [];
  for (const tool of tools) {
    const dispose = targetCtx.tools.register(tool);
    if (typeof dispose === "function") {
      disposers.push(dispose);
    }
  }
  const cleanup = () => {
    while (disposers.length > 0) {
      const fn = disposers.pop();
      try {
        fn();
      } catch {
        // ignore teardown errors
      }
    }
  };
  if (typeof targetCtx.effect === "function") {
    targetCtx.effect(() => cleanup);
  }
  return cleanup;
}

/**
 * Cordis plugin entrypoint for DeepSeek Harness.
 */
export function apply(ctx, config = {}) {
  const tools = createArtDeskTools(config);
  if (ctx?.tools && typeof ctx.tools.register === "function") {
    return registerToolsOn(ctx, tools);
  }
  if (typeof ctx?.inject === "function") {
    ctx.inject(["tools"], (sctx) => registerToolsOn(sctx, tools));
    return undefined;
  }
  throw new Error("DSH Cordis context does not expose ctx.tools.register.");
}

export default { name, inject, apply };
