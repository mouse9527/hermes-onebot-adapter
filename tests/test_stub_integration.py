"""test_stub_integration.py — 真实 OneBot v11 桩（mouse9527/onebot-stub，vendor 在 tests/_vendor）对真实 adapter。

链路：桩作**反向 WS 客户端**拨入 adapter 的真实 server（Bearer token、``X-Self-ID``、
连上后 adapter 主动 ``get_login_info`` 由桩应答）→ 回放 ``tests/scenarios/hermes-bridge.yaml``
→ adapter 把事件交给「网关」→ 回复经 ``send_msg`` 回到桩并被录制 → 用桩的报告打分。

「网关」是这里的 :func:`simulated_gateway`：Hermes 的真实 runner 起不来（要完整的 gateway
进程、模型、会话库），所以只替换 ``adapter.handle_message`` 这一层，但**沉默判定用 Hermes
自己的函数**（``gateway.response_filters.is_intentional_silence_response`` /
``silence_allowed`` / ``display_kind_for_event``）——未 @ 消息 ``reply_expected=False`` 时
模型回裸 ``[SILENT]`` 不发言，这条语义由 Hermes 代码决定，不是测试自己假设的。

「模型」是确定性的 :func:`fake_model`：期待回复就答；不期待回复时只在被点名（「大肥鱼」）
时开口，否则回 ``[SILENT]``；``[撤回]`` 通知一律沉默。

同一份场景并行回放给两个 adapter：``group_mode=all``（全量送入）与 ``mention``（上游默认），
报告写到 ``$ONEBOT_REPORT_DIR``（CI 上传为 artifact 并贴进 Step Summary）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from conftest import free_port

VENDOR = Path(__file__).resolve().parent / "_vendor"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from onebot_stub.config import parse_target  # noqa: E402
from onebot_stub.report import FALSE_REPLY, HIT, MISSED, SILENT_OK, analyze, render_markdown  # noqa: E402
from onebot_stub.runner import ReplayRunner  # noqa: E402
from onebot_stub.scenario import load_scenario  # noqa: E402

SCENARIO = Path(__file__).resolve().parent / "scenarios" / "hermes-bridge.yaml"
TOKEN = "stub-integration-token"
STUB_SELF_ID = "10000"
GROUP = "30003"
WINDOW_S = 1.0


def fake_model(event) -> str:
    text = event.text or ""
    body = text.split("：\n", 1)[-1]
    if text.startswith("[撤回]"):
        return "[SILENT]"
    if event.reply_expected is False:
        return "我在，我觉得可以～" if "大肥鱼" in body else "[SILENT]"
    if text.startswith("[戳一戳]"):
        return "别戳啦"
    return f"收到：{body}"


def simulated_gateway(adapter, seen: list, sent: list):
    from gateway.response_filters import (
        display_kind_for_event,
        is_intentional_silence_response,
        silence_allowed,
    )

    async def handle(event) -> None:
        seen.append(event)
        reply = fake_model(event)
        if is_intentional_silence_response(reply):
            try:
                kind = display_kind_for_event(event)
            except Exception:  # pragma: no cover - 防御：显示类型推断依赖可选字段
                kind = None
            if silence_allowed(kind, event.reply_expected):
                return
            reply = "（她想沉默，但这条消息需要回应）"  # Hermes 的「意外沉默」可见兜底
        result = await adapter.send(event.source.chat_id, reply, reply_to=event.message_id)
        sent.append((event, reply, result))

    return handle


def stub_target(name: str, port: int) -> dict:
    return {
        "name": name,
        "role": "reverse",
        "url": f"ws://127.0.0.1:{port}/onebot/ws",
        "token": TOKEN,
        "reconnect": {"initial": "0.2s", "max": "1s"},
        "notes": f"hermes-onebot-adapter group_mode={name.split('-')[-1]}",
    }


def by_id(report) -> dict:
    return {e.id: e for e in report.events}


@pytest.mark.asyncio
async def test_stub_replay_group_modes(tmp_path, monkeypatch):
    from conftest import AdapterHarness

    gate = {"token": TOKEN, "allowed_users": "20001", "allowed_groups": GROUP}
    harness_all = AdapterHarness(**gate, group_mode="all")
    harness_mention = AdapterHarness(**gate)
    adapter_all = await harness_all.start()
    adapter_mention = await harness_mention.start()
    seen_all: list = []
    sent_all: list = []
    seen_mention: list = []
    sent_mention: list = []
    monkeypatch.setattr(adapter_all, "handle_message", simulated_gateway(adapter_all, seen_all, sent_all))
    monkeypatch.setattr(adapter_mention, "handle_message",
                        simulated_gateway(adapter_mention, seen_mention, sent_mention))

    targets = [parse_target(stub_target("hermes-all", harness_all.port), 0),
               parse_target(stub_target("hermes-mention", harness_mention.port), 1)]
    runner = ReplayRunner(load_scenario(SCENARIO), targets, out_dir=tmp_path / "recordings",
                          time_scale=1.0, repeat=1, wait_ready=15.0, linger=2.0)
    try:
        records = await runner.run()
    finally:
        await harness_all.stop()
        await harness_mention.stop()

    reports = {name: analyze(recs, window=WINDOW_S) for name, recs in records.items()}
    markdown = render_markdown(list(reports.values()), window=WINDOW_S)
    out_dir = os.environ.get("ONEBOT_REPORT_DIR")
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        Path(out_dir, "report.md").write_text(markdown, encoding="utf-8")
        for name in records:
            src = tmp_path / "recordings" / f"{name}.jsonl"
            if src.exists():
                Path(out_dir, f"{name}.jsonl").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    print(markdown)

    # ── 握手：桩带 token 与 X-Self-ID 拨入，adapter 主动 get_login_info 拿到桩的 self_id ──
    for name, recs in records.items():
        kinds = [r.get("type") for r in recs]
        assert "connect" in kinds, f"{name}: stub never connected ({kinds[:10]})"
        assert "auth_failed" not in kinds, name
        actions = [r.get("action") for r in recs if r.get("type") == "action"]
        assert "get_login_info" in actions, f"{name}: adapter did not confirm identity"
    assert adapter_all.self_id is None or adapter_all.self_id == STUB_SELF_ID  # stop() 后可能已清

    # ── 全量模式：私聊 / @ / 点名 / 戳自己 开口；闲聊 / 戳别人 / 撤回后的闲聊 沉默 ──
    rep_all = by_id(reports["hermes-all"])
    assert rep_all["dm"].verdict == HIT
    assert rep_all["group-at"].verdict == HIT
    assert rep_all["group-chat"].verdict == SILENT_OK
    assert rep_all["group-name"].verdict == HIT
    assert rep_all["poke-me"].verdict == HIT
    assert rep_all["poke-other"].verdict == SILENT_OK
    assert rep_all["group-after"].verdict == SILENT_OK
    summary_all = reports["hermes-all"].summary()
    assert summary_all["false_reply"] == 0 and summary_all["missed"] == 0, summary_all
    assert summary_all["ambiguous_sends"] == 0, summary_all

    texts_all = [e.text for e in seen_all]
    # 未 @ 的群消息确实送进了「模型」，且标记为不期待回复
    chat = next(e for e in seen_all if e.text.endswith("今天天气不错，下午去公园吗"))
    assert chat.reply_expected is False and chat.channel_prompt
    # 撤回：模型收到了 [撤回] 通知（reply_expected=False），自己选择沉默，桩上没有对应发送
    recall = [e for e in seen_all if e.text.startswith("[撤回]")]
    assert len(recall) == 1 and recall[0].reply_expected is False, texts_all
    assert "大肥鱼你觉得呢" in recall[0].text
    assert all(not reply.startswith("[SILENT]") for _, reply, _ in sent_all)
    # 戳一戳：只有戳自己的那次送进来
    assert sum(1 for t in texts_all if t.startswith("[戳一戳]")) == 1
    # 回复都成功投递
    assert all(result.success for _, _, result in sent_all), [r for *_, r in sent_all]

    # ── mention 模式（上游默认）：未 @ 的消息根本送不进来，点名那条因此漏回 ──
    rep_mention = by_id(reports["hermes-mention"])
    assert rep_mention["dm"].verdict == HIT
    assert rep_mention["group-at"].verdict == HIT
    assert rep_mention["group-chat"].verdict == SILENT_OK
    assert rep_mention["group-name"].verdict == MISSED
    assert rep_mention["poke-me"].verdict == HIT
    assert rep_mention["group-after"].verdict == SILENT_OK
    assert not any(e.text.endswith("今天天气不错，下午去公园吗") for e in seen_mention)
    assert not any(e.text.startswith("[撤回]") for e in seen_mention)  # 没看过的消息被撤回：不打扰
    assert reports["hermes-mention"].summary()["false_reply"] == 0
    assert FALSE_REPLY not in {e.verdict for e in reports["hermes-mention"].events}
