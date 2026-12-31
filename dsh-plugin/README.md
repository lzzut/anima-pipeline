# dsh-plugin-artdesk

Local loopback plugin for **DeepSeek Harness (DSH)** that connects to a locally running **ArtDesk (画笺)** ComfyUI studio console.

> **Security boundary**: Strictly loopback-only (`127.0.0.1` or `localhost`). Non-loopback hosts and HTTP redirects are rejected. The plugin never reads browser cookies, never stores API keys, and respects ArtDesk's own `allowQueue` render permission switch.

## Tools Provided

| Tool | Purpose | ArtDesk Endpoints Used |
|---|---|---|
| `artdesk_status` | Read ArtDesk edition, route count, loopback ComfyUI URL, and live workspace / 3D skeleton / node state (or bridge status if disconnected). | `GET /api/options`, `POST /api/link` (`{ op: "state" }`) |
| `artdesk_send_plan` | Validate and queue a `v: 1` ArtDesk plan (`actions`, whitelisted `edits`, `draft`, `tools`, optional `render`) to the connected browser tab. Only invoke on `/draw`/`/artdesk` or clear drawing intent. | `GET /api/options`, `POST /api/link` (`{ op: "send", plan }`) |
| `artdesk_draw` | High-level direct draw tool with selectable prompt `framework` (`artdesk` default, `search` web-grounded, or `custom`). Only invoke on `/draw`/`/artdesk` or clear drawing intent; never for ordinary web search or Q&A. | `GET /api/options`, `POST /api/link` (`{ op: "send", plan }`) |

## Requirements

- DeepSeek Harness `>= 0.2.0-rc.1`
- Node.js `>= 20`
- Local ArtDesk running (`python -m artdesk`, default port `8766` for the public portable edition or `8765` for a local checkout)
- In the ArtDesk browser tab, open **AI 助手 → Harness → 打开指令桥** (or **连接 Harness**) before calling `artdesk_send_plan`.

## Install Directly from GitHub

No npm publish is required — install directly with `dsh plugin`:

```bash
# Recommended: prebuilt GitHub Release tarball (~7 KB, no full-repo clone)
dsh plugin --profile web add -w "https://github.com/lzzut/anima-pipeline/releases/download/v0.1.0/dsh-plugin-artdesk-0.1.0.tgz"

# Or directly from the GitHub subdirectory
dsh plugin --profile web add "github:lzzut/anima-pipeline#path:/dsh-plugin"
```

## Configuration (`cordis.patch.yml`)

```yaml
- insert:
    - id: artdesk-bridge
      name: dsh-plugin-artdesk
      config:
        host: 127.0.0.1
        port: 8766        # Use 8765 for local ArtDesk checkout
        timeoutMs: 8000   # Allowed range: 500..60000 ms
```

All three tools also accept optional per-call `port` and `host` overrides (still enforced to `127.0.0.1` or `localhost`).

## Local Syntax Check

```bash
cd dsh-plugin
node --check lib/index.js
```

## Example Tool Calls

1. Inspect workspace state:
   ```json
   { "port": 8766 }
   ```
2. Queue a two-person high-five pose (without auto-rendering):
   ```json
   {
     "port": 8766,
     "plan": {
       "v": 1,
       "people": 2,
       "actions": [{ "op": "highfive", "a": "A", "b": "B" }]
     }
   }
   ```
3. Poll `artdesk_status` afterward and verify `last.id === queued`.
