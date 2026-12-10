from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable


def clean_text(text: str) -> str:
    text = re.sub(r"<system_reminder>.*?</system_reminder>", "", text, flags=re.S)
    text = re.sub(r"\[Image Attachment:[^\]]*\]", "", text)
    text = re.sub(r"\[图片\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _hash(umo: str, role: str, text: str) -> str:
    raw = f"{umo}|{role}|{text}".encode("utf-8", "replace")
    return hashlib.sha1(raw).hexdigest()


class GlobalStream:
    def __init__(self, vault: Path):
        self.dir = Path(vault) / "_data" / "turns"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        self._load_seen()

    def _load_seen(self, months: int = 2) -> None:
        now = datetime.now()
        for i in range(months):
            month = (now.replace(day=1) - timedelta(days=31 * i)).strftime("%Y-%m")
            path = self.dir / f"{month}.jsonl"
            if not path.exists():
                continue
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    h = str(item.get("hash") or "")
                    if h:
                        self._seen.add(h)
            except OSError:
                continue

    def _path(self, when: datetime | None = None) -> Path:
        return self.dir / f"{(when or datetime.now()):%Y-%m}.jsonl"

    def append(
        self,
        *,
        umo: str,
        platform: str,
        msg_type: str,
        sender_id: str,
        sender_name: str = "",
        role: str,
        text: str,
        event_id: str = "",
        ts: float | None = None,
    ) -> bool:
        text = clean_text(text)
        if not text or role not in ("user", "assistant"):
            return False
        h = _hash(umo, role, text)
        with self._lock:
            if h in self._seen:
                return False
            record = {
                "ts": float(ts if ts is not None else time.time()),
                "umo": umo,
                "platform": platform,
                "msg_type": msg_type,
                "sender_id": sender_id,
                "sender_name": sender_name,
                "role": role,
                "text": text,
                "hash": h,
                "event_id": event_id,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
            path = self._path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            self._seen.add(h)
            return True

    def recent(
        self,
        *,
        limit: int = 20,
        max_chars: int = 4000,
        exclude_event_id: str = "",
        exclude_private: bool = False,
        current_is_group: bool = False,
    ) -> list[dict[str, Any]]:
        files = sorted(self.dir.glob("*.jsonl"))[-3:]
        items: list[dict[str, Any]] = []
        for path in files:
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if exclude_event_id and item.get("event_id") == exclude_event_id:
                        continue
                    if (
                        exclude_private
                        and current_is_group
                        and str(item.get("msg_type")) == "FriendMessage"
                    ):
                        continue
                    items.append(item)
            except OSError:
                continue
        items.sort(key=lambda item: float(item.get("ts") or 0))
        selected: list[dict[str, Any]] = []
        used = 0
        for item in reversed(items):
            text = str(item.get("text") or "")
            if not text:
                continue
            cost = len(text) + 60
            if selected and used + cost > max_chars:
                break
            selected.append(item)
            used += cost
            if len(selected) >= max(1, limit):
                break
        selected.reverse()
        return selected

    def since(self, seconds: int) -> list[dict[str, Any]]:
        cutoff = time.time() - seconds
        out: list[dict[str, Any]] = []
        for path in sorted(self.dir.glob("*.jsonl"))[-3:]:
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if float(item.get("ts") or 0) >= cutoff:
                        out.append(item)
            except OSError:
                continue
        out.sort(key=lambda item: float(item.get("ts") or 0))
        return out

    def count(self) -> int:
        n = 0
        for path in self.dir.glob("*.jsonl"):
            try:
                n += sum(1 for _ in path.open("r", encoding="utf-8"))
            except OSError:
                continue
        return n

    def prune(self, days: int) -> None:
        if days <= 0:
            return
        cutoff = datetime.now() - timedelta(days=days)
        for path in self.dir.glob("*.jsonl"):
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            kept = []
            for line in lines:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if datetime.fromtimestamp(float(item.get("ts") or 0)) >= cutoff:
                    kept.append(line)
            try:
                path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
            except OSError:
                continue


def format_turns(items: Iterable[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in items:
        umo = str(item.get("umo") or "")
        parts = umo.split(":")
        msg_type = str(item.get("msg_type") or (parts[1] if len(parts) > 1 else ""))
        session_id = parts[2] if len(parts) > 2 else ""
        if msg_type == "GroupMessage":
            scope = f"群聊 {session_id}"
        elif msg_type == "FriendMessage":
            scope = "私聊"
        else:
            scope = "会话"
        sender_id = str(item.get("sender_id") or "")
        sender_name = str(item.get("sender_name") or "").strip()
        if item.get("role") == "assistant":
            speaker = "常欷"
        else:
            name = sender_name or sender_id or "未知发送者"
            speaker = f"{name}(ID:{sender_id})" if sender_id and sender_id not in name else name
        lines.append(f"[{scope}] {speaker}：{item.get('text')}")
    return "\n".join(lines)
