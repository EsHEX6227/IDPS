"""Local HTML viewer for DSH sessions created through QQ (YujieABN).

Only sessions that the AstrBot plugin handed to DSH are shown: the plugin's
ledger / state mapping, or the task prompt marker as a fallback. Transcripts are
read from the zstd session logs via tools/zstd_frames.js (Node 22 has zstd).

    python tools/session_viewer.py
    python tools/session_viewer.py --limit-sessions 8 --out C:\\Users\\17478\\Desktop\\EsYJWork\\sessions.html
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import sys
import time
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_DIR))

from dsh_runner import workspace_dir_name  # noqa: E402

PLUGIN_ID = "astrbot_plugin_dsh_remote"
DEFAULT_DSH_HOME = Path.home() / ".dsh"
DEFAULT_ASTRBOT_DATA = Path.home() / ".astrbot" / "data"
NODE_SCRIPT = PLUGIN_DIR / "tools" / "zstd_frames.js"
PROMPT_MARKERS = ("[Remote task from a QQ chat]", "[origin: astrbot_plugin_dsh_remote]")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def plugin_context(astrobot_data: Path) -> tuple[str, set[str], set[str]]:
    config = _read_json(astrobot_data / "config" / f"{PLUGIN_ID}_config.json") or {}
    workspace = str(config.get("workspace") or "")
    state = _read_json(astrobot_data / "plugin_data" / PLUGIN_ID / "state.json") or {}
    state_ids = {
        str(entry.get("sessionId"))
        for entry in (state.get("sessions") or {}).values()
        if isinstance(entry, dict) and entry.get("sessionId")
    }
    ledger_ids: set[str] = set()
    ledger = astrobot_data / "plugin_data" / PLUGIN_ID / "sessions_ledger.jsonl"
    try:
        for line in ledger.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("sessionId"):
                ledger_ids.add(str(entry["sessionId"]))
    except OSError:
        pass
    return workspace, state_ids, ledger_ids


def load_session_index(dsh_home: Path) -> list[dict]:
    cache = dsh_home / "storages" / "session_projcache" / "sessions"
    if not cache.is_dir():
        return []
    sessions: list[dict] = []
    for path in cache.glob("session-*.json"):
        data = _read_json(path)
        if not data:
            continue
        record = data.get("record") or {}
        identity = record.get("identity") or {}
        rows = record.get("rows") or {}
        title_row = rows.get("title") or {}
        title = title_row.get("val") if isinstance(title_row, dict) else None
        cwd = identity.get("cwd")
        created = identity.get("createdAt")
        if not cwd or not created:
            continue
        session_id = path.stem
        folder = dsh_home / "sessions" / workspace_dir_name(cwd) / session_id
        sessions.append(
            {
                "id": session_id,
                "title": title or "（无标题）",
                "cwd": cwd,
                "created": created,
                "log": folder / "session.v4.jsonl.zstd",
                "folder": folder,
            }
        )
    sessions.sort(key=lambda item: item["created"], reverse=True)
    return sessions


def decompress_session(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        result = subprocess.run(
            ["node", str(NODE_SCRIPT), str(path)],
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.decode("utf-8", "replace")


def parse_events(text: str) -> list[dict]:
    events: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _blocks_text(blocks) -> list[str]:
    out: list[str] = []
    if not isinstance(blocks, list):
        return out
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") != "text":
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            out.append(text.strip())
    return out


def is_plugin_session(events: list[dict], session_id: str, ledger_ids: set[str], state_ids: set[str]) -> bool:
    if session_id in ledger_ids or session_id in state_ids:
        return True
    for event in events:
        if event.get("type") != "user/message":
            continue
        for text in _blocks_text((event.get("data") or {}).get("content")):
            if any(marker in text for marker in PROMPT_MARKERS):
                return True
    return False


def render_transcript(events: list[dict]) -> str:
    parts: list[str] = []
    for event in events:
        kind = event.get("type")
        data = event.get("data") or {}
        if kind == "user/message":
            text = "\n".join(_blocks_text(data.get("content")))
            if not text:
                continue
            text = text.split("<system_reminder>")[0].strip()
            if not text:
                continue
            if text.startswith(
                (
                    "Current runtime context",
                    "<system-reminder>",
                    "[SYSTEM NOTICE]",
                    "<system_reminder>",
                )
            ):
                continue
            parts.append(
                '<div class="msg user"><div class="role">派单</div>'
                f"{html.escape(text)}</div>"
            )
        elif kind == "assistant/message":
            message = data.get("message") or {}
            text = "\n".join(_blocks_text(message.get("content")))
            if text:
                parts.append(
                    '<div class="msg assistant"><div class="role">DSH</div>'
                    f"{html.escape(text)}</div>"
                )
        elif kind == "tool/call":
            name = str(data.get("name") or "tool")
            raw = data.get("arguments")
            if isinstance(raw, str):
                snippet = raw
            else:
                snippet = json.dumps(raw, ensure_ascii=False)
            if len(snippet) > 220:
                snippet = snippet[:220] + "…"
            parts.append(f'<div class="tool">🔧 <code>{html.escape(name)}</code> {html.escape(snippet)}</div>')
        elif kind == "tool/result":
            message = data.get("message") or {}
            text = "\n".join(_blocks_text(message.get("content")))
            if not text:
                continue
            if len(text) > 2500:
                text = text[:2500] + "\n…（截断）"
            label = "工具结果" + ("（错误）" if message.get("isError") else "")
            parts.append(
                f'<details class="result"><summary>{label}</summary>'
                f"<pre>{html.escape(text)}</pre></details>"
            )
        elif kind == "turn/end":
            reason = data.get("reason") or {}
            kind_text = reason.get("kind") if isinstance(reason, dict) else reason
            parts.append(f'<div class="turnend">⏹ 回合结束：{html.escape(str(kind_text or "?"))}</div>')
    return "\n".join(parts)


def build_html(sessions: list[dict], skipped: int) -> str:
    head = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>DSH 会话（郁洁派单）</title>
<style>
:root{color-scheme:light dark}
body{font:15px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;max-width:1000px;margin:32px auto;padding:0 18px;color:#1b1b1b;background:#fafafa}
h1{font-size:22px;margin:0 0 4px}
.meta{color:#777;font-size:13px;margin-bottom:18px}
details.session{background:#fff;border:1px solid #e6e6e6;border-radius:10px;padding:10px 14px;margin:12px 0}
details.session>summary{cursor:pointer;font-weight:600}
.sub{color:#888;font-size:12px;font-weight:400;margin-top:2px}
.msg{margin:8px 0;padding:9px 11px;border-radius:8px;white-space:pre-wrap;word-break:break-word}
.user{background:#e8f0fe}
.assistant{background:#f6f6f6}
.role{font-size:12px;color:#888;margin-bottom:2px}
.tool{font-size:12px;color:#555;margin:3px 0 3px 14px;word-break:break-all}
details.result{margin:4px 0 4px 14px;font-size:12px;color:#555}
details.result pre{white-space:pre-wrap;max-height:280px;overflow:auto;background:#f5f5f5;padding:8px;border-radius:6px}
.turnend{font-size:12px;color:#999;margin:6px 0}
.note{color:#777;font-size:13px}
</style></head><body>"""
    parts = [head, "<h1>DSH 会话（郁洁派单）</h1>"]
    parts.append(
        f'<div class="meta">只显示由 AstrBot 插件（YujieABN）交给 DSH 的会话：'
        f"{len(sessions)} 条；另有 {skipped} 条别的 DSH 会话未导出。</div>"
    )
    if not sessions:
        parts.append('<p class="note">没有找到郁洁派出的 DSH 会话。</p>')
    for index, session in enumerate(sessions):
        title = html.escape(str(session["title"]))
        created = time.strftime("%Y-%m-%d %H:%M", time.localtime(session["created"] / 1000))
        parts.append(
            f'<details class="session"{" open" if index == 0 else ""}>'
            f"<summary>{title}<div class=\"sub\">{created} · {html.escape(session['cwd'])} · "
            f"{html.escape(session['id'])}</div></summary>"
        )
        parts.append(render_transcript(session["events"]))
        parts.append("</details>")
    parts.append(
        '<p class="note">正文来自 ~/.dsh/sessions 下的 zstd 日志；工具结果默认折叠。'
        "这个页面是静态快照，重新生成即可刷新。</p>"
    )
    parts.append("</body></html>")
    return "\n".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(Path.home() / "Desktop" / "EsYJWork" / "sessions.html"))
    parser.add_argument("--dsh-home", default=str(DEFAULT_DSH_HOME))
    parser.add_argument("--astrbot-data", default=str(DEFAULT_ASTRBOT_DATA))
    parser.add_argument("--limit-sessions", type=int, default=10)
    parser.add_argument("--all", action="store_true", help="不按郁洁派单过滤，导出全部 DSH 会话")
    args = parser.parse_args()

    dsh_home = Path(args.dsh_home)
    workspace, state_ids, ledger_ids = plugin_context(Path(args.astrbot_data))
    index = load_session_index(dsh_home)

    selected: list[dict] = []
    skipped = 0
    known_ids = ledger_ids | state_ids
    workspace_low = workspace.lower()

    def is_candidate(item: dict) -> bool:
        if item["id"] in known_ids:
            return True
        if not workspace_low:
            return False
        cwd = item["cwd"].lower()
        return cwd == workspace_low or cwd.startswith(workspace_low + "\\") or cwd.startswith(workspace_low + "/")

    for item in index:
        if not args.all and not is_candidate(item):
            skipped += 1
            continue
        text = decompress_session(item["log"])
        events = parse_events(text)
        if not args.all and not is_plugin_session(events, item["id"], ledger_ids, state_ids):
            skipped += 1
            continue
        item["events"] = events
        selected.append(item)
        if len(selected) >= args.limit_sessions:
            break

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_html(selected, skipped), encoding="utf-8")
    print(f"wrote {out} ({len(selected)} YujieABN sessions, skipped {skipped})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
