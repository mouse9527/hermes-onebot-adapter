"""Deterministic OpenAI-compatible chat model for the real-gateway e2e run (CI only).

Speaks when the newest user message contains one of SPEAK_WORDS, otherwise answers exactly
``[SILENT]``; ``[撤回]`` notices are always silent. Every request is appended to ``--log`` (JSONL) so
the CI log shows what Hermes actually sent (the user text, whether tools were offered).

Usage: python tests/e2e/fake_openai.py --port 18080 --log model.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import time
import uuid

from aiohttp import web

MODEL_ID = "fake-model"
SPEAK_WORDS = ("你好呀", "早上好", "大肥鱼", "[戳一戳]")
# The adapter's group channel prompt mentions the notice markers; if Hermes folds it into the user
# message, drop that sentence before matching so it cannot decide every turn.
_PROMPT_NOTICE_RE = re.compile(r"Lines starting with \[戳一戳\] or \[撤回\] are QQ notices[^.]*\.")


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def decide(messages: list[dict]) -> str:
    users = [_text(m.get("content")) for m in messages if m.get("role") == "user"]
    last = _PROMPT_NOTICE_RE.sub("", users[-1] if users else "")
    if "[撤回]" in last:
        return "[SILENT]"
    if any(word in last for word in SPEAK_WORDS):
        return "收到～"
    return "[SILENT]"


def make_app(log_path: str) -> web.Application:
    async def models(_request: web.Request) -> web.Response:
        return web.json_response({"object": "list", "data": [{"id": MODEL_ID, "object": "model", "owned_by": "e2e"}]})

    async def chat(request: web.Request) -> web.StreamResponse:
        body = await request.json()
        messages = body.get("messages") or []
        reply = decide(messages)
        users = [_text(m.get("content")) for m in messages if m.get("role") == "user"]
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "t": time.time(), "stream": bool(body.get("stream")), "n_messages": len(messages),
                "tools": len(body.get("tools") or []), "last_user": users[-1][-400:] if users else "",
                "reply": reply,
            }, ensure_ascii=False) + "\n")
        cid = f"chatcmpl-{uuid.uuid4().hex[:12]}"
        created = int(time.time())
        usage = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
        if not body.get("stream"):
            return web.json_response({
                "id": cid, "object": "chat.completion", "created": created, "model": MODEL_ID,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": reply},
                             "finish_reason": "stop"}],
                "usage": usage,
            })
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await resp.prepare(request)

        async def send(obj) -> None:
            await resp.write(f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode())

        base = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": MODEL_ID}
        await send({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""},
                                         "finish_reason": None}]})
        await send({**base, "choices": [{"index": 0, "delta": {"content": reply}, "finish_reason": None}]})
        await send({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        if (body.get("stream_options") or {}).get("include_usage"):
            await send({**base, "choices": [], "usage": usage})
        await resp.write(b"data: [DONE]\n\n")
        await resp.write_eof()
        return resp

    app = web.Application()
    for prefix in ("", "/v1"):
        app.router.add_get(f"{prefix}/models", models)
        app.router.add_post(f"{prefix}/chat/completions", chat)
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--log", default="model-requests.jsonl")
    args = parser.parse_args()
    web.run_app(make_app(args.log), host=args.host, port=args.port, print=None)


if __name__ == "__main__":
    main()
