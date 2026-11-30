# Deploying the PoC image (M-362 → M-349)

Image: `ghcr.io/mouse9527/hermes-onebot-adapter@sha256:<digest from the main-branch "image" run>`
= `docker.io/nousresearch/hermes-agent:v0.23.5@sha256:bc79a80fc9cb97521f4380c5d5b2ad88e2469e50fc1d5027339bbb42cc206854`
+ this plugin at `/opt/hermes/plugins/platforms/onebot/` (bundled platform, auto-loaded; not under the
`/opt/data` volume, so no initContainer copy and no `plugins.enabled` entry).

Verified in CI (`image.yml`): `hermes plugins list` shows `onebot-adapter … enabled … bundled`;
`gateway run` with only `ONEBOT_TOKEN` set serves `GET :8643/health` → `{"status":"ok","platform":"onebot"}`;
the e2e step replays the OneBot stub against the real gateway with the config below.

## Process / ports

- Command: `gateway run` (image entrypoint; s6 supervises the gateway, container starts as root and
  drops to UID 10000).
- State: `HERMES_HOME=/opt/data` (mount the local volume there; `config.yaml` lives in it).
- Port **8643/TCP**, path `/onebot/ws`: reverse WebSocket the stub dials into (`Authorization: Bearer`).
  `GET /health` on the same port is a usable readiness/liveness probe.
- Cron delivery uses the stub's OneBot HTTP API: set `ONEBOT_HTTP_URL=http://<stub-service>:3000`
  (the stub's `http_listen`).

## Environment (Secret → env)

| Variable | Value for the PoC |
|---|---|
| `ONEBOT_TOKEN` | shared secret, same as the stub target's `token_env` (required) |
| `ONEBOT_HOST` / `ONEBOT_PORT` / `ONEBOT_PATH` | defaults `0.0.0.0` / `8643` / `/onebot/ws` |
| `ONEBOT_GROUP_MODE` | `all` (full group intake; un-@ messages arrive with `reply_expected=False`) |
| `ONEBOT_ALLOWED_GROUPS` | stub group id(s), e.g. `30003` (also exported to the gateway user gate) |
| `ONEBOT_ALLOWED_USERS` | stub QQ ids allowed to DM, e.g. `20001` |
| `ONEBOT_HTTP_URL` | stub HTTP API for cron delivery |
| `ONEBOT_HOME_CHANNEL` | cron target, `group:30003` or a QQ id |
| `ONEBOT_RECALL_MODE` / `ONEBOT_NOTICE_POKE` | defaults `context` / `true` |

Hermes v0.23.5 lets an explicit `config.yaml` key **replace** a plain process env value for the same
setting (#110295) — set each key in one place only (env above, or `platforms.onebot.*` in YAML).

## `config.yaml` (minimum that the e2e run used; LiteLLM values are placeholders)

```yaml
model:
  default: <litellm model name>
  provider: custom
  base_url: http://<litellm-service>/v1
  key_env: LITELLM_POC_HERMES_KEY      # env var holding the poc-hermes key
  context_length: 128000               # Hermes refuses < 64k
group_sessions_per_user: false         # one shared transcript per group (needed for full intake)
```

Not part of this PR (M-349 decides and verifies): `platform_toolsets` / `agent.disabled_toolsets`
(the e2e run showed the default tool list is 19 tools, incl. `web_search` and the built-in `memory`
tool — the PoC must pin an explicit allowlist and **leave out the `onebot` toolset**, see AUDIT.md
finding 4), telemetry / update-check switches, `memory.memory_enabled: false`, MCP servers.
