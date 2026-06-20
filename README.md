# Agent Tools Gateway

Local HTTP and MCP gateway for agent-callable tools. The current backends wrap
self-hosted ConvertX, Docling, Browserless-backed web capture, and SearXNG
search services without vendoring their upstream implementations.

Chinese guide: [README.zh-CN.md](README.zh-CN.md)

## Layout

```text
src/toolhub/
  api.py                  # FastAPI REST API
  mcp_server.py           # FastMCP tools
  config.py               # config.yaml + TOOLHUB_* env
  registry.py             # backend registry
  security.py             # path / URL policy and safe tar extraction
  tools/convertx/         # ConvertX backend package
  tools/docling/          # Docling backend package
  tools/searxng/          # SearXNG search backend package
  tools/webcapture/       # Browserless web capture backend package
tools/
  ConvertX/
    README.md             # integration home
    data/                 # runtime data, gitignored
    work/                 # input/output/tmp, gitignored
  Docling/
    README.md             # integration home
    work/                 # input/output/tmp, gitignored
  SearXNG/
    README.md             # integration home
    config/               # mounted SearXNG settings
    data/                 # runtime cache, gitignored
  WebCapture/
    README.md             # integration home
    work/                 # output/tmp, gitignored
```

## Local Setup

```bash
cd /home/shinku/data/service/tool/agent-tools-gateway
uv sync --extra dev
cp config.example.yaml config.yaml
```

Run ConvertX, Docling, SearXNG, and Browserless separately:

```bash
docker compose up -d convertx docling searxng browserless
```

Docling stays on the internal compose network by default. Raw host access to
`127.0.0.1:5001` is only enabled with the debug override file.

Run the REST API:

```bash
uv run toolhub-api
```

Run the MCP server over HTTP:

```bash
uv run toolhub-mcp-http
```

The defaults bind to localhost:

- REST: `http://127.0.0.1:8765`
- MCP: `http://127.0.0.1:8766/mcp`
- ConvertX: `http://127.0.0.1:3000`
- SearXNG: `http://127.0.0.1:8080`
- Browserless: `http://127.0.0.1:3001`

Docling is internal-only by default and is reached through the gateway via the
compose service name `docling:5001`.

## Docker Compose

To run ConvertX, Docling, SearXNG, Browserless, REST, and MCP together:

```bash
docker compose up -d --build
```

The compose setup keeps all public ports bound to `127.0.0.1`. ConvertX
v0.17.0 is patched at container startup to listen on `0.0.0.0` inside Docker,
so Docker port publishing and other compose services can reach it.

The compose file pins ConvertX to:

```text
ghcr.io/c4illin/convertx:v0.17.0
```

Docling Serve to:

```text
ghcr.io/docling-project/docling-serve-cpu:latest
```

Docling's upstream CPU base image currently publishes convenience tags such as
`latest` and `main` rather than a `1.16.1` image tag, so this compose stack
tracks the official `latest` CPU image instead of a nonexistent version tag.
The compose service also unsets `DOCLING_SERVE_API_KEY` when it is blank,
because Docling Serve treats an empty value as invalid at startup.
The base compose file does not publish raw Docling to the host; use
`docker-compose.debug.yml` only when you explicitly need direct debugging.

and Browserless to:

```text
ghcr.io/browserless/chromium:v2.38.2
```

and SearXNG to:

```text
docker.io/searxng/searxng:latest
```

ConvertX input and output files are restricted to:

```text
/home/shinku/data/service/tool/agent-tools-gateway/tools/ConvertX/work/input
/home/shinku/data/service/tool/agent-tools-gateway/tools/ConvertX/work/output
```

Docling input and output files are restricted to:

```text
/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/input
/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/output
```

Web capture outputs are restricted to:

```text
/home/shinku/data/service/tool/agent-tools-gateway/tools/WebCapture/work/output
```

WinDesktop screenshot outputs are restricted to:

```text
/home/shinku/data/service/tool/agent-tools-gateway/tools/WinDesktop/work/output
```

SearXNG runtime files live under:

```text
/home/shinku/data/service/tool/agent-tools-gateway/tools/SearXNG/config
/home/shinku/data/service/tool/agent-tools-gateway/tools/SearXNG/data
```

Optional shared Bearer token for both REST and MCP:

```bash
export TOOLHUB_AUTH_TOKEN="change-me-local-token"
```

Docker Compose passes this value into both `toolhub-api` and `toolhub-mcp`.

Browserless uses its own token:

```bash
export BROWSERLESS_TOKEN="change-me-browserless-token"
```

## WinDesktop VM Bridge

WinDesktop is an opt-in backend for the dedicated Windows 11 VMware guest. The
default surface includes read-only inspection plus explicit, user-approved input
primitives:

- `windesktop_health`
- `windesktop_list_windows`
- `windesktop_screenshot`
- `windesktop_focus_window`
- `windesktop_click`
- `windesktop_type`
- `windesktop_hotkey`

Only `health`, `list_windows`, and `screenshot` should be used without an
additional confirmation step. `focus_window`, `click`, `type`, and `hotkey`
change the VM desktop state and should be called only after the operator
confirms the exact action. This backend is for the dedicated VM only; it must not
be pointed at the host desktop, game automation, or anti-cheat-protected
applications.

Copy `tools/WinDesktop/bridge` into the VM through the shared folder and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass -Force
.\run.ps1
```

Then enable the ToolHub backend on the host:

```bash
export TOOLHUB_WINDESKTOP_ENABLED=true
export TOOLHUB_WINDESKTOP_BASE_URL="http://192.168.23.128:18787"
docker compose up -d --build toolhub-api toolhub-mcp
```

For daily local use, prefer the helper script. It probes the VM bridge, writes
the current host-only IP to the gitignored project `.env`, restarts only
`toolhub-api` and `toolhub-mcp`, and verifies `windesktop.reachable=true`:

```bash
/home/shinku/data/service/tool/agent-tools-gateway/scripts/start-windesktop-toolhub.sh
```

If DHCP changed and auto-detection misses the VM, pass the IP explicitly:

```bash
/home/shinku/data/service/tool/agent-tools-gateway/scripts/start-windesktop-toolhub.sh --ip 192.168.23.129
```

Window titles are included by default; pass `include_titles=false` to redact them.
Screenshots are first written by the VM to
`\\vmware-host\Shared Folders\HermesVMShare\WinDesktopOutput`; ToolHub reads
the corresponding host path
`/mnt/e/App/VMware/Directory/HermesVMShare/WinDesktopOutput` and writes the
final PNG under `tools/WinDesktop/work/output`.

### WinDesktop Screenshot Retention

WinDesktop screenshots are audit outputs, so the capture path does not delete
them automatically. Use the retention helper to clean both the VM shared output
root and the ToolHub output root with the same policy:

```bash
/home/shinku/data/service/tool/agent-tools-gateway/scripts/cleanup-windesktop-screenshots.sh --pretty
```

The helper defaults to a dry-run. It keeps screenshots modified within the last
14 days or the newest 200 PNG files in each root. Files whose names contain
`keep-` and any file inside an `archive/` directory are never deleted. To apply
the plan:

```bash
/home/shinku/data/service/tool/agent-tools-gateway/scripts/cleanup-windesktop-screenshots.sh --apply
```

To install the optional daily user timer:

```bash
/home/shinku/data/service/tool/agent-tools-gateway/scripts/install-windesktop-retention-timer.sh
```

Override the policy with `WINDESKTOP_RETENTION_DAYS` and
`WINDESKTOP_RETENTION_KEEP_COUNT`, or pass `--keep-days` / `--keep-count`.

## REST

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8080/healthz
curl "http://127.0.0.1:8080/search?q=example&format=json"
curl "http://127.0.0.1:8765/v1/convertx/targets?input_format=png"
curl -X POST http://127.0.0.1:8765/v1/webcapture/check \
  -H 'Content-Type: application/json' \
  -d '{
    "url": "https://example.com",
    "output_format": "pdf",
    "output_dir": "/home/shinku/data/service/tool/agent-tools-gateway/tools/WebCapture/work/output"
  }'
```

```bash
curl -X POST http://127.0.0.1:8765/v1/searxng/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "OpenAI GPT-5.5",
    "limit": 5,
    "language": "auto",
    "safe_search": "moderate"
  }'
```

```bash
curl -X POST http://127.0.0.1:8765/v1/docling/check \
  -H 'Content-Type: application/json' \
  -d '{
    "input_path": "/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/input/example.pdf",
    "output_format": "md",
    "output_dir": "/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/output",
    "overwrite": false
  }'
```

When `auth_token` is enabled:

```bash
curl -H "Authorization: Bearer $TOOLHUB_AUTH_TOKEN" http://127.0.0.1:8765/health
```

## Docling Debug Exposure

The normal stack does not publish raw Docling on the host. If you need direct
debug access to upstream Docling Serve, explicitly opt in:

```bash
export DOCLING_SERVE_API_KEY="change-me-docling-debug-key"
docker compose -f docker-compose.yml -f docker-compose.debug.yml up -d docling toolhub-api toolhub-mcp
```

With the debug override enabled:

```bash
curl http://127.0.0.1:5001/version
```

Raw Docling conversion endpoints require the same `X-Api-Key` value:

```bash
curl -X POST http://127.0.0.1:5001/v1/convert/file/async \
  -H "X-Api-Key: $DOCLING_SERVE_API_KEY" \
  -F files=@/path/to/example.pdf \
  -F to_formats=md
```

```bash
curl -X POST http://127.0.0.1:8765/v1/convertx/convert \
  -H 'Content-Type: application/json' \
  -d '{
    "input_path": "/home/shinku/data/service/tool/agent-tools-gateway/tools/ConvertX/work/input/example.png",
    "output_format": "jpg",
    "output_dir": "/home/shinku/data/service/tool/agent-tools-gateway/tools/ConvertX/work/output",
    "overwrite": false
  }'
```

```bash
curl -X POST http://127.0.0.1:8765/v1/webcapture/capture \
  -H 'Content-Type: application/json' \
  -d '{
    "url": "https://example.com",
    "output_format": "png",
    "output_dir": "/home/shinku/data/service/tool/agent-tools-gateway/tools/WebCapture/work/output",
    "filename_stem": "example-home",
    "overwrite": true
  }'
```

```bash
curl -X POST http://127.0.0.1:8765/v1/docling/convert \
  -H 'Content-Type: application/json' \
  -d '{
    "input_path": "/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/input/example.pdf",
    "output_format": "html",
    "output_dir": "/home/shinku/data/service/tool/agent-tools-gateway/tools/Docling/work/output",
    "filename_stem": "example-doc",
    "overwrite": true,
    "do_ocr": true
  }'
```

## MCP

Smoke test:

```bash
uv run fastmcp inspect mcp_server.py:mcp --format fastmcp
uv run fastmcp inspect mcp_server.py:mcp --format mcp
```

Hermes config:

```yaml
mcp_servers:
  toolhub:
    url: "http://127.0.0.1:8766/mcp"
    timeout: 600
    connect_timeout: 60
    tools:
      include:
        - toolhub_health
        - searxng_health
        - searxng_search
        - list_conversion_targets
        - convert_file
        - webcapture_check_url
        - webcapture_capture_url
        - windesktop_health
        - windesktop_list_windows
        - windesktop_screenshot
        - windesktop_focus_window
        - windesktop_click
        - windesktop_type
        - windesktop_hotkey
      resources: false
      prompts: false
```

When Bearer auth is enabled, add:

```yaml
headers:
  Authorization: "Bearer ${TOOLHUB_AUTH_TOKEN}"
```

Canonical namespaced MCP tools are also registered:

```text
toolhub_health
convertx_health
convertx_list_targets
convertx_convert_file
convertx_convert_batch
list_conversion_targets
convert_file
convert_batch
docling_health
docling_check_file
docling_convert_file
searxng_health
searxng_search
webcapture_health
webcapture_check_url
webcapture_capture_url
check_webpage_capture
capture_webpage
windesktop_health
windesktop_list_windows
windesktop_screenshot
windesktop_focus_window
windesktop_click
windesktop_type
windesktop_hotkey
```

Inside Hermes, these MCP tools are typically exposed with the server prefix as:

```text
mcp_toolhub_<tool_name>
```

For example, `searxng_search` becomes `mcp_toolhub_searxng_search`.

OpenClaw config:

```bash
openclaw mcp set toolhub '{"url":"http://127.0.0.1:8766/mcp","transport":"streamable-http","connectionTimeout":10000}'
```

With Bearer auth enabled:

```bash
openclaw mcp set toolhub "{\"url\":\"http://127.0.0.1:8766/mcp\",\"transport\":\"streamable-http\",\"connectionTimeout\":10000,\"headers\":{\"Authorization\":\"Bearer ${TOOLHUB_AUTH_TOKEN}\"}}"
```

If an OpenClaw runtime runs inside Docker, publish MCP beyond host localhost
first, for example by changing the compose port to `"8766:8766"`, then use:

```text
http://host.docker.internal:8766/mcp
```

## Safety

- Input files must resolve under `allowed_input_roots`.
- Output directories must resolve under `allowed_output_roots`.
- Symlink escapes and `..` escapes are rejected.
- ConvertX archives are extracted manually; absolute paths, parent traversal,
  duplicate archive members, and accidental overwrites are rejected.
- Web capture only allows `http` and `https` URLs by default and blocks
  `localhost`, loopback, private-network, link-local, multicast, and similar
  non-public targets.
- Keep the service bound to `127.0.0.1` unless you also add transport-level
  authentication and network controls.

## Tests

```bash
uv run pytest
```
