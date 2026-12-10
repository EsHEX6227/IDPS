"""Daily conversation archive used by the shared-self plugin scheduler."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import time
from pathlib import Path

MAX_BLOCK = 3000


def _safe_name(value: str) -> str:
    value = re.sub(r"[^\w\-.]+", "_", value, flags=re.UNICODE)
    return value[:120].strip("_") or "conversation"


def _text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
            continue
        if not isinstance(block, dict):
            continue
        if block.get("type") not in ("text", None):
            continue
        value = block.get("text") or block.get("content") or ""
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    return "\n".join(parts)


def _snapshot(db: Path, target: Path) -> None:
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _prune(out_root: Path, keep_days: int) -> int:
    if keep_days <= 0:
        return 0
    cutoff = time.time() - keep_days * 86400
    removed = 0
    for child in out_root.iterdir():
        if not child.is_dir():
            continue
        try:
            stamp = time.mktime(time.strptime(child.name, "%Y-%m-%d"))
        except ValueError:
            continue
        if stamp < cutoff:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed


def run_archive(
    db: Path,
    out_root: Path,
    *,
    active_days: int = 1,
    keep_days: int = 7,
) -> dict:
    if not db.exists():
        raise FileNotFoundError(db)
    stamp = time.strftime("%Y-%m-%d")
    day_dir = out_root / stamp
    day_dir.mkdir(parents=True, exist_ok=True)
    snapshot = day_dir / "data_v4.db"
    _snapshot(db, snapshot)

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute(
        "select conversation_id, user_id, content, updated_at from conversations "
        "where updated_at >= datetime('now', ?)",
        (f"-{max(1, active_days)} day",),
    ).fetchall()
    exported = 0
    messages = 0
    for cid, uid, raw, updated in rows:
        try:
            items = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        lines = [
            f"# {uid}",
            "",
            f"- conversation: `{cid}`",
            f"- updated: {updated}",
            f"- messages: {len(items)}",
            "",
            "---",
            "",
        ]
        for item in items:
            role = str(item.get("role") or "?")
            text = _text(item.get("content"))
            if not text:
                continue
            if len(text) > MAX_BLOCK:
                text = text[:MAX_BLOCK] + f"\n…（截断，原长 {len(text)}）"
            label = {"user": "用户", "assistant": "机器人", "tool": "工具"}.get(role, role)
            lines.append(f"**{label}**：{text}\n")
            messages += 1
        (day_dir / f"{_safe_name(uid)}__{cid[:8]}.md").write_text(
            "\n".join(lines), encoding="utf-8"
        )
        exported += 1
    con.close()

    manifest = {
        "archived_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "snapshot": str(snapshot),
        "snapshot_bytes": snapshot.stat().st_size,
        "active_days": active_days,
        "exported_conversations": exported,
        "exported_messages": messages,
        "pruned_dirs": _prune(out_root, keep_days),
    }
    (day_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
