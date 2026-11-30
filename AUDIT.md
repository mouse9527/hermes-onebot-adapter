# Audit — rays1d/hermes-onebot-adapter @ `4f8e2cd` (M-362)

Line-by-line read of every shipped file of the upstream plugin before using it in the runtime PoC
(Hermes Agent v0.23.5, OneBot stub instead of a real QQ account). Line numbers refer to upstream
`4f8e2cdac0459381f5c5e2a4cabc47c0d56394a4`. Hermes references are `NousResearch/hermes-agent@v0.23.5`
(`a428f534`).

Files read: `__init__.py` (213), `adapter.py` (1378), `tools.py` (545), `segments.py` (309),
`formatting.py` (100), `outbound.py` (127), `standalone.py` (149), `plugin.yaml`, `skills/onebot/SKILL.md`,
`.github/workflows/tests.yml`, `tests/conftest.py`.

Verdict: **usable for the PoC.** No backdoor, no telemetry, no outbound connection except to the OneBot
implementation (reverse WS it accepts, its HTTP API for cron, and media URLs it returns). The token is
never logged. Zero third-party dependencies (aiohttp comes from the Hermes venv). Findings below; the
ones marked *fixed* are changed in this PR, the rest are mitigated by PoC configuration.

## Findings

| # | Severity | Where (upstream) | Finding | Handling |
|---|---|---|---|---|
| 1 | Medium (functional) | `__init__.py:182` + Hermes `gateway/authz_mixin.py` `_principal_authorized` | `allowed_users_env="ONEBOT_ALLOWED_USERS"` makes the **gateway** user gate apply the DM allowlist to every sender, group members included; with it empty the gateway default-denies group senders. README promises "allowed group, any member" (`ONEBOT_GROUP_ALLOWED_USERS` empty = whole group) — that never held unless `ONEBOT_ALLOW_ALL_USERS=true`, which also disables the adapter's own gates. | **Fixed**: adapter exports its group allowlist as `extra.group_allowed_chats` (`group:<gid>`), which the gateway's chat-scoped grant (`_chat_scoped_grant`) honours. Only under `group_policy=allowlist`; `open` still needs `ONEBOT_ALLOW_ALL_USERS` (stays fail-closed); an explicit `group_allowed_chats` is kept. |
| 2 | Medium (functional) | `tools.py:239` | `session.get(url, follow_redirects=True)` — aiohttp has no such argument (`allow_redirects`); every call raises `TypeError`, swallowed as "download failed". The URL fallback of `get_image`/`get_record`/`get_file` never worked. | **Fixed** (manual redirect handling, ≤3 hops). Test: `test_fetch_follows_redirect_and_reads_body`. |
| 3 | Medium (security) | `tools.py:233-252` | Media download fetches any URL found in the implementation's reply — no scheme/host restriction (SSRF into the cluster / cloud metadata if the implementation or a crafted message supplies a URL). | **Fixed**: http(s) only; every resolved address must be public unless `ONEBOT_MEDIA_ALLOW_PRIVATE=true`; checked on each redirect hop. Residual: DNS rebinding between check and connect. |
| 4 | Medium (security, by design) | `tools.py:60-75` | `onebot_call` default-allows `send_msg`/`send_private_msg`/`send_group_msg` to **any** target (bypasses the adapter's DM/group gates), `delete_msg` (recall others' messages where the account is admin), `download_file` (NapCat-side fetch of any URL), `get_group_msg_history`/`get_friend_msg_history` (read chats outside the allowlist). A prompt-injected model can use them. | **Not changed.** PoC: do **not** put the `onebot` toolset in `platform_toolsets` — the tool is then absent from every session's tool list (acceptance item (d)). Revisit before any real-account use. |
| 5 | Low (info leak) | `adapter.py:912-939` | Any `reply` segment makes the adapter `get_msg` the referenced id and inject its text as quoted context — a member of an allowed group can quote a message id from another chat. | Not changed (needs real-account message ids; stub cannot exercise it). Noted for the real-account step. |
| 6 | Low | `adapter.py:634-647` | Token compared with `==` (not constant-time); `?access_token=` accepted (query strings end up in proxy logs). | Not changed. PoC: NetworkPolicy limits the listener to the stub pod; stub sends `Authorization: Bearer`. |
| 7 | Low | `adapter.py:649-704` | Any client with the token replaces the current connection (by design: one account ↔ one endpoint); no rate limit on failed auth. | Not changed; same NetworkPolicy mitigation. |
| 8 | Low | `adapter.py:181-206`, `1211-1253` | `MEDIA:/path` lines from the model make the adapter read and upload local files. | Not changed. Hermes core already validates delivery paths against a credential/system denylist (`gateway/platforms/base.py` `_media_delivery_denied_paths`, `validate_media_delivery_path`). |
| 9 | Low | `tools.py:413-415` | Post-fetch localisation looked the media ref up again by `params["media_id"]`, which had just been stripped — always `None` (wrong file name / extension guess). | **Fixed**: reuses the bridged ref. |
| 10 | Low (robustness) | `adapter.py:1073-1074` | `reply_to` is put into a `reply` segment verbatim; synthetic events (new poke/recall notices) have no QQ message id. | **Fixed**: only numeric ids (NapCat ids may be negative) are quoted. |
| 11 | Info (gap) | `adapter.py:718-737` | `notice` frames are dropped: no poke, no recall. | **Added** (see below). |
| 12 | Info (gap) | `adapter.py:855-868` | Un-@ group messages are dropped before the gateway — no way to let the agent decide when to speak. | **Added** `ONEBOT_GROUP_MODE=all` (see below). |
| 13 | Info (maintenance) | whole plugin | Uses Hermes private APIs: `BasePlatformAdapter._set_fatal_error/_acquire_platform_lock/_mark_connected/_wire_plugin_handlers/_background_tasks/_event_session_key`, `gateway.platforms._shared.*`, `tools.clarify_gateway.get_pending_for_session`, `tools.send_message_senders._live_adapter`, `gateway.platforms.shared_ingress.listener_base_url`. Any Hermes upgrade can break it. | Pinned: CI runs the whole suite against `v0.23.5`; the image pins the same release by digest. Upgrades go through this CI first. |
| 14 | Info (tests vs v0.23.5) | `tests/test_register.py:132-139`, `tests/test_inbound.py:294-299` | Upstream tests were written against hermes `main` of 11-04: (a) v0.23.5 changed YAML→env precedence (config.yaml now replaces a plain process env value, #110295); (b) v0.23.5 no longer imports Hermes' `tools` package as a side effect, so `from tools import clarify_gateway` resolves to this repo's `tools.py`. Also bridge tests leak `ONEBOT_PORT=9001` into later tests. | Tests adapted (conftest preloads Hermes' `tools`, clears `ONEBOT_*` per test; precedence test rewritten to v0.23.5 semantics). Baseline run of the untouched upstream suite on v0.23.5 is linked in the PR. **Deploy note:** don't set the same key both as Pod env and in `config.yaml`. |

Checked and fine: echo/generation matching drops cross-connection replies (`adapter.py:745-763`);
timeouts and disconnects after submission become `UnknownOutcome` and are **not** retried (no duplicate
messages, `adapter.py:969-1020`); inbound frames over 4 MiB dropped, 50 MiB protocol cap
(`adapter.py:83-84`); dedup by `message_id` with TTL; self-echo filter; gating happens before any API
call (`adapter.py:823-825`); `standalone.py` validates `status`/`retcode` strictly and never logs the
token; `formatting.py`/`outbound.py`/`segments.py` are pure functions with bounded regexes (no
catastrophic backtracking patterns found); `onebot_call` admin tier is fail-closed outside QQ sessions.

## Additions in this fork

- **Group full intake** (`ONEBOT_GROUP_MODE=all`, default `mention` = upstream behaviour). Every message
  of an allowed group reaches the gateway. Un-@ messages carry `reply_expected=False`; @ / reply-to-bot
  carry `True`. Hermes semantics (verified in `gateway/platforms/event.py:126-131`,
  `gateway/response_filters.py:352-365`, `gateway/run_config_loaders.py:225-245`): with
  `reply_expected is False` a bare `[SILENT]` final reply is suppressed; otherwise the gateway sends a
  visible "unexpected silence" fallback. Hermes does not tell the model about `[SILENT]` by itself, so
  group events also carry a session-stable `channel_prompt` (override: `ONEBOT_GROUP_PROMPT`) explaining
  it. Needs `group_sessions_per_user: false` in `config.yaml` for one shared group transcript.
- **Poke** (`notice.notify.poke`, on by default, `ONEBOT_NOTICE_POKE=false` to disable): only pokes
  aimed at the bot become a turn (`[戳一戳] <name> 戳了戳你`, `reply_expected=True`,
  `allow_gateway_control=False`, no `message_id`). Pokes between other members are ignored.
- **Recall** (`group_recall` / `friend_recall`, `ONEBOT_RECALL_MODE=context|ignore`): trade-off — Hermes
  cannot remove a message from a stored transcript, so for a message the agent **already saw** (kept
  in a 200-entry ring) the adapter delivers a context notice `[撤回] <who> 撤回了一条消息：「<text>」`
  with `reply_expected=False`; the model may stay silent. Costs one model call per recall; recalls of
  messages the agent never saw (un-@ in mention mode, gated) are ignored; the bot's own recalls are
  ignored.
