"""test_group_mode_notices.py — M-362 增补：群聊全量模式、戳一戳、撤回、网关群授权委托、出站引用护栏、SSRF 护栏。"""

from __future__ import annotations

import asyncio

import pytest

from conftest import (
    GROUP_ID,
    OTHER_USER,
    OTHER_USER2,
    SELF_ID,
    group_event,
    install_message_handler,
    make_adapter,
    private_event,
    running_adapter,
    settle,
    wait_until,
)

GATE_EXTRA = {
    "allowed_groups": GROUP_ID,
    "allowed_users": f"{OTHER_USER},{OTHER_USER2}",
}


def at_self(text: str) -> list[dict]:
    return [{"type": "at", "data": {"qq": SELF_ID}}, {"type": "text", "data": {"text": text}}]


def poke_event(*, user_id: str = OTHER_USER, target_id: str = SELF_ID, group_id: str | None = GROUP_ID,
               time: int = 1700000000) -> dict:
    frame = {
        "post_type": "notice", "notice_type": "notify", "sub_type": "poke", "time": time,
        "self_id": int(SELF_ID), "user_id": int(user_id), "target_id": int(target_id),
    }
    if group_id:
        frame["group_id"] = int(group_id)
    return frame


def group_recall_event(message_id: int, *, user_id: str = OTHER_USER, operator_id: str | None = None) -> dict:
    return {
        "post_type": "notice", "notice_type": "group_recall", "time": 1700000001,
        "self_id": int(SELF_ID), "group_id": int(GROUP_ID), "user_id": int(user_id),
        "operator_id": int(operator_id or user_id), "message_id": message_id,
    }


def friend_recall_event(message_id: int, *, user_id: str = OTHER_USER) -> dict:
    return {
        "post_type": "notice", "notice_type": "friend_recall", "time": 1700000002,
        "self_id": int(SELF_ID), "user_id": int(user_id), "message_id": message_id,
    }


# ---------------------------------------------------------------------------
# 群聊模式
# ---------------------------------------------------------------------------

class TestGroupMode:
    @pytest.mark.asyncio
    async def test_mention_mode_default_drops_unaddressed(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            assert adapter.group_mode == "mention"
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("随便聊聊", message_id=3001))
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_all_mode_delivers_unaddressed_with_reply_not_expected(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("随便聊聊", message_id=3002, card="阿明"))
            await wait_until(lambda: len(events) == 1)
            event = events[0]
            assert event.reply_expected is False
            assert event.text == "阿明：\n随便聊聊"
            assert event.source.chat_id == f"group:{GROUP_ID}"
            assert event.channel_prompt and "[SILENT]" in event.channel_prompt

    @pytest.mark.asyncio
    async def test_all_mode_addressed_message_expects_reply(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event(at_self(" 在吗"), message_id=3003))
            await wait_until(lambda: len(events) == 1)
            assert events[0].reply_expected is True
            assert events[0].text.endswith("在吗")

    @pytest.mark.asyncio
    async def test_all_mode_still_gated_by_group_allowlist(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("别的群", message_id=3004, group_id="999999"))
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_private_message_expects_reply_and_has_no_channel_prompt(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(private_event("你好", message_id=3005))
            await wait_until(lambda: len(events) == 1)
            assert events[0].reply_expected is True
            assert events[0].channel_prompt is None

    def test_invalid_group_mode_falls_back_to_mention(self):
        assert make_adapter(group_mode="everything").group_mode == "mention"

    def test_custom_group_prompt(self):
        adapter = make_adapter(group_mode="all", group_prompt="自定义说明")
        assert adapter._channel_prompt_for("group") == "自定义说明"
        assert adapter._channel_prompt_for("dm") is None


# ---------------------------------------------------------------------------
# 戳一戳
# ---------------------------------------------------------------------------

class TestPoke:
    @pytest.mark.asyncio
    async def test_group_poke_at_self_reaches_agent(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            # 先让 adapter 见过这个人的群名片
            adapter._remember_name(OTHER_USER, "阿明")
            await fake.push_event(poke_event())
            await wait_until(lambda: len(events) == 1)
            event = events[0]
            assert event.text == "[戳一戳] 阿明 戳了戳你"
            assert event.reply_expected is True
            assert event.allow_gateway_control is False
            assert event.message_id is None
            assert event.source.chat_id == f"group:{GROUP_ID}"
            assert event.source.chat_type == "group"

    @pytest.mark.asyncio
    async def test_private_poke_at_self_reaches_agent(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(poke_event(group_id=None))
            await wait_until(lambda: len(events) == 1)
            assert events[0].source.chat_type == "dm"
            assert events[0].text == f"[戳一戳] {OTHER_USER} 戳了戳你"

    @pytest.mark.asyncio
    async def test_poke_at_someone_else_ignored(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(poke_event(target_id=OTHER_USER2))
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_poke_from_unauthorized_group_ignored(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(poke_event(group_id="999999"))
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_poke_disabled(self, monkeypatch):
        async with running_adapter(notice_poke="false", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(poke_event())
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_duplicate_poke_frame_delivered_once(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(poke_event())
            await fake.push_event(poke_event())
            await wait_until(lambda: len(events) == 1)
            await settle()
            assert len(events) == 1


# ---------------------------------------------------------------------------
# 撤回
# ---------------------------------------------------------------------------

class TestRecall:
    @pytest.mark.asyncio
    async def test_recall_of_seen_group_message_delivers_context_notice(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("说错了", message_id=4001, card="阿明"))
            await wait_until(lambda: len(events) == 1)
            await fake.push_event(group_recall_event(4001))
            await wait_until(lambda: len(events) == 2)
            notice = events[1]
            assert notice.text == "[撤回] 阿明 撤回了一条消息：「说错了」"
            assert notice.reply_expected is False
            assert notice.allow_gateway_control is False
            assert notice.message_id is None
            assert notice.source.chat_id == f"group:{GROUP_ID}"

    @pytest.mark.asyncio
    async def test_recall_by_admin_names_operator(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("广告", message_id=4002, card="阿明"))
            await wait_until(lambda: len(events) == 1)
            adapter._remember_name(OTHER_USER2, "管理员小红")
            await fake.push_event(group_recall_event(4002, operator_id=OTHER_USER2))
            await wait_until(lambda: len(events) == 2)
            assert events[1].text == "[撤回] 管理员小红 撤回了 阿明 的一条消息：「广告」"

    @pytest.mark.asyncio
    async def test_recall_of_unseen_message_ignored(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):  # mention 模式
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("未 @ 的话", message_id=4003))
            await settle()
            await fake.push_event(group_recall_event(4003))
            await settle()
            assert events == []

    @pytest.mark.asyncio
    async def test_friend_recall(self, monkeypatch):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(private_event("发错人了", message_id=4004))
            await wait_until(lambda: len(events) == 1)
            await fake.push_event(friend_recall_event(4004))
            await wait_until(lambda: len(events) == 2)
            assert events[1].source.chat_type == "dm"
            assert events[1].text.startswith("[撤回] ")
            assert events[1].reply_expected is False

    @pytest.mark.asyncio
    async def test_recall_mode_ignore(self, monkeypatch):
        async with running_adapter(group_mode="all", recall_mode="ignore", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("说错了", message_id=4005))
            await wait_until(lambda: len(events) == 1)
            await fake.push_event(group_recall_event(4005))
            await settle()
            assert len(events) == 1

    @pytest.mark.asyncio
    async def test_self_recall_not_echoed(self, monkeypatch):
        async with running_adapter(group_mode="all", **GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            events = install_message_handler(adapter, monkeypatch)
            await fake.push_event(group_event("被管理员机器人撤回", message_id=4006))
            await wait_until(lambda: len(events) == 1)
            await fake.push_event(group_recall_event(4006, operator_id=SELF_ID))
            await settle()
            assert len(events) == 1

    def test_long_original_is_truncated(self):
        adapter = make_adapter(group_mode="all", **GATE_EXTRA)
        adapter._remember_text("5", f"group:{GROUP_ID}", "阿明", "长" * 500)
        events = []

        async def _record(event):
            events.append(event)

        adapter.handle_message = _record  # type: ignore[method-assign]
        adapter._self_id = SELF_ID
        asyncio.run(adapter._process_recall(group_recall_event(5), "group_recall"))
        assert len(events) == 1
        assert events[0].text.endswith("…」")
        assert len(events[0].text) < 260


# ---------------------------------------------------------------------------
# 网关群授权委托（extra.group_allowed_chats）
# ---------------------------------------------------------------------------

class TestGatewayGroupDelegation:
    def test_allowlist_groups_exported_as_chat_ids(self):
        adapter = make_adapter(allowed_groups="111,222")
        assert adapter.config.extra["group_allowed_chats"] == ["group:111", "group:222"]

    def test_wildcard_group_exported(self):
        adapter = make_adapter(allowed_groups="*")
        assert adapter.config.extra["group_allowed_chats"] == ["*"]

    def test_open_policy_not_exported(self):
        adapter = make_adapter(group_policy="open")
        assert "group_allowed_chats" not in adapter.config.extra

    def test_empty_allowlist_not_exported(self):
        adapter = make_adapter()
        assert "group_allowed_chats" not in adapter.config.extra

    def test_explicit_value_kept(self):
        adapter = make_adapter(allowed_groups="111", group_allowed_chats=["group:999"])
        assert adapter.config.extra["group_allowed_chats"] == ["group:999"]


# ---------------------------------------------------------------------------
# 出站：只给数字 message_id 挂引用
# ---------------------------------------------------------------------------

class TestReplyGuard:
    @pytest.mark.asyncio
    async def test_non_numeric_reply_to_not_quoted(self):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            result = await adapter.send(f"group:{GROUP_ID}", "你好", reply_to="poke:1:2:3")
            assert result.success
            frame = await fake.wait_action("send_msg")
            assert [s["type"] for s in frame["params"]["message"]] == ["text"]

    @pytest.mark.asyncio
    async def test_negative_numeric_reply_to_quoted(self):
        async with running_adapter(**GATE_EXTRA) as (adapter, harness):
            fake = await harness.dial_bot()
            result = await adapter.send(f"group:{GROUP_ID}", "你好", reply_to="-12345")
            assert result.success
            frame = await fake.wait_action("send_msg")
            assert frame["params"]["message"][0] == {"type": "reply", "data": {"id": "-12345"}}


# ---------------------------------------------------------------------------
# onebot_call 媒体下载 SSRF 护栏
# ---------------------------------------------------------------------------

class TestMediaFetchGuard:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("url", [
        "http://127.0.0.1/a.png",
        "http://10.0.0.5/a.png",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/a.png",
        "ftp://example.com/a.png",
        "file:///etc/passwd",
    ])
    async def test_blocked_urls(self, url):
        from onebot_plugin import tools
        ok, reason = await tools._url_is_fetchable(url, allow_private=False)
        assert ok is False and reason

    @pytest.mark.asyncio
    async def test_private_allowed_when_configured(self):
        from onebot_plugin import tools
        ok, _ = await tools._url_is_fetchable("http://127.0.0.1/a.png", allow_private=True)
        assert ok is True

    @pytest.mark.asyncio
    async def test_fetch_refuses_loopback_without_network(self):
        from types import SimpleNamespace

        from onebot_plugin import tools
        assert await tools._fetch_media_bytes(SimpleNamespace(), "http://127.0.0.1:9/a.png") is None

    @pytest.mark.asyncio
    async def test_fetch_follows_redirect_and_reads_body(self):
        """上游 follow_redirects= 参数在 aiohttp 上必抛 TypeError；这里用本地服务验证真实下载路径。"""
        from types import SimpleNamespace

        from aiohttp import web

        from conftest import free_port
        from onebot_plugin import tools

        async def redirect(request):
            raise web.HTTPFound("/img")

        async def img(request):
            return web.Response(body=b"\x89PNG\r\n\x1a\nDATA", content_type="image/png")

        app = web.Application()
        app.router.add_get("/start", redirect)
        app.router.add_get("/img", img)
        runner = web.AppRunner(app)
        await runner.setup()
        port = free_port()
        site = web.TCPSite(runner, "127.0.0.1", port)
        await site.start()
        try:
            adapter = SimpleNamespace(media_allow_private=True)
            data = await tools._fetch_media_bytes(adapter, f"http://127.0.0.1:{port}/start")
            assert data == b"\x89PNG\r\n\x1a\nDATA"
        finally:
            await runner.cleanup()
