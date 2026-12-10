from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .obsidian_sync import atomic_write


class ActionStore:
    """Pending self-actions written by other plugins, consumed once by the next LLM turn."""

    def __init__(self, vault: Path):
        self.path = Path(vault) / "_data" / "actions.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    out.append(item)
        except OSError:
            return []
        return out

    def pending(self, *, limit: int = 3, max_age_sec: int = 7200) -> list[dict[str, Any]]:
        now = time.time()
        actions = [
            action
            for action in self._read()
            if now - float(action.get("ts") or 0) <= max_age_sec
        ]
        actions.sort(key=lambda action: float(action.get("ts") or 0))
        return actions[-max(1, limit) :]

    def consume(self, ids: list[str]) -> None:
        wanted = {str(item) for item in ids if item}
        if not wanted:
            return
        remaining = [action for action in self._read() if str(action.get("id")) not in wanted]
        lines = [json.dumps(action, ensure_ascii=False) for action in remaining]
        atomic_write(self.path, "\n".join(lines) + ("\n" if lines else ""))

    def append(
        self,
        *,
        umo: str,
        title: str,
        summary: str,
        tags: list[str] | None = None,
        url: str = "",
        trigger: str = "manual",
    ) -> str:
        ident = f"act_{int(time.time() * 1000)}_{abs(hash((umo, title, summary))) % 100000}"
        record = {
            "id": ident,
            "ts": time.time(),
            "kind": "banshi",
            "umo": umo,
            "title": title,
            "summary": summary,
            "tags": tags or [],
            "url": url,
            "trigger": trigger,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return ident
