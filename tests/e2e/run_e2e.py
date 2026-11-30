"""Replay tests/scenarios/hermes-e2e.yaml with the vendored OneBot stub against a running Hermes gateway
(derived image, real gateway, fake model) and grade the stub's report. CI only — see image.yml.

Usage: python tests/e2e/run_e2e.py --url ws://127.0.0.1:8643/onebot/ws --token <t> --out <dir>
Exit code 0 when every labelled event got the expected open-mouth / silent verdict.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_vendor"))

from onebot_stub.config import parse_target  # noqa: E402
from onebot_stub.report import HIT, SILENT_OK, analyze, render_json, render_markdown  # noqa: E402
from onebot_stub.runner import ReplayRunner  # noqa: E402
from onebot_stub.scenario import load_scenario  # noqa: E402

SCENARIO = ROOT / "scenarios" / "hermes-e2e.yaml"
WINDOW_S = 8.0
EXPECTED = {
    "dm": HIT,
    "group-at": HIT,
    "group-chat": SILENT_OK,   # un-@ → reply_expected=False → model [SILENT] → gateway stays silent
    "group-name": HIT,         # un-@ but the model chose to speak (full-intake mode)
    "poke-me": HIT,
    "poke-other": SILENT_OK,
    "group-after": SILENT_OK,  # after a [撤回] notice the model stayed silent
}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = parse_target({
        "name": "hermes-gateway", "role": "reverse", "url": args.url, "token": args.token,
        "reconnect": {"initial": "1s", "max": "5s"},
        "notes": "Hermes v0.23.5 real gateway + hermes-onebot-adapter group_mode=all + fake model",
    })
    runner = ReplayRunner(load_scenario(SCENARIO), [target], out_dir=out, time_scale=1.0, repeat=1,
                          wait_ready=120.0, linger=20.0)
    records = await runner.run()
    report = analyze(records["hermes-gateway"], window=WINDOW_S)
    markdown = render_markdown([report], window=WINDOW_S)
    (out / "report.md").write_text(markdown, encoding="utf-8")
    (out / "report.json").write_text(json.dumps(render_json([report]), ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    print(markdown)

    verdicts = {e.id: e.verdict for e in report.events}
    wrong = {k: (verdicts.get(k), v) for k, v in EXPECTED.items() if verdicts.get(k) != v}
    actions = [r.get("action") for r in records["hermes-gateway"] if r.get("type") == "action"]
    if "get_login_info" not in actions:
        print("adapter never asked get_login_info", file=sys.stderr)
        return 1
    if wrong:
        print(f"unexpected verdicts (got, want): {wrong}", file=sys.stderr)
        return 1
    print("e2e OK:", json.dumps(report.summary(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
