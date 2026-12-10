from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .obsidian_sync import atomic_write


def _parse_value(value: str) -> Any:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        return [
            item.strip().strip('"').strip("'")
            for item in value[1:-1].split(",")
            if item.strip()
        ]
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value.strip('"').strip("'")


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, Any] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = _parse_value(value)
    return meta, parts[2].lstrip("\n")


def _yaml_value(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(str(v) for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if re.search(r"[:#\[\]{}]", text):
        return json.dumps(text, ensure_ascii=False)
    return text


def safe_slug(text: str, limit: int = 40) -> str:
    text = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", text).strip("-")
    return (text or "memory")[:limit]


class MemoryStore:
    def __init__(self, vault: Path):
        self.vault = Path(vault)
        self.memory_dir = self.vault / "20-记忆"
        self.index_path = self.vault / "_data" / "memory-index.jsonl"
        self.records: list[dict[str, Any]] = []
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

    def paths(self) -> list[Path]:
        if not self.memory_dir.exists():
            return []
        return sorted(self.memory_dir.rglob("*.md"))

    def scan(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in self.paths():
            try:
                raw = path.read_text(encoding="utf-8")
            except OSError:
                continue
            meta, body = parse_frontmatter(raw)
            if not meta:
                continue
            rel = path.relative_to(self.vault).as_posix()
            title = str(meta.get("title") or "")
            if not title:
                m = re.search(r"^#\s+(.+)$", body, flags=re.M)
                title = m.group(1).strip() if m else path.stem
            summary = " ".join(
                line.strip("- ").strip()
                for line in body.splitlines()
                if line.strip() and not line.startswith("#")
            )[:400]
            records.append(
                {
                    "id": str(meta.get("id") or path.stem),
                    "type": str(meta.get("type") or "fact"),
                    "scope": str(meta.get("scope") or "global"),
                    "status": str(meta.get("status") or "active"),
                    "title": title,
                    "summary": summary,
                    "tags": meta.get("tags") or [],
                    "links": meta.get("links") or [],
                    "created_at": str(meta.get("created_at") or ""),
                    "updated_at": str(meta.get("updated_at") or ""),
                    "confidence": meta.get("confidence", 0.8),
                    "source_umo": str(meta.get("source_umo") or ""),
                    "path": rel,
                    "hash": hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest(),
                }
            )
        self.records = records
        return records

    def rebuild_index(self) -> list[dict[str, Any]]:
        records = self.scan()
        lines = [json.dumps(record, ensure_ascii=False) for record in records]
        atomic_write(self.index_path, "\n".join(lines) + ("\n" if lines else ""))
        return records

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in self.records:
            kind = str(record.get("type") or "fact")
            counts[kind] = counts.get(kind, 0) + 1
        return counts

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        active = [r for r in self.records if r.get("status", "active") == "active"]
        active.sort(key=lambda r: str(r.get("updated_at") or r.get("created_at") or ""), reverse=True)
        return active[:limit]

    def open_loops(self) -> list[dict[str, Any]]:
        return [
            r
            for r in self.records
            if str(r.get("type")) == "commitment"
            and str(r.get("status", "active")) == "active"
        ]

    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        q = re.sub(r"\s+", "", query or "").lower()
        if not q:
            return self.recent(limit)
        tokens = [q[i : i + 2] for i in range(0, max(1, len(q) - 1), 2)]
        scored: list[tuple[float, dict[str, Any]]] = []
        for record in self.records:
            if str(record.get("status", "active")) != "active":
                continue
            hay = (
                str(record.get("title") or "")
                + " "
                + str(record.get("summary") or "")
                + " "
                + " ".join(map(str, record.get("tags") or []))
                + " "
                + " ".join(map(str, record.get("links") or []))
            ).lower()
            score = 0.0
            for token in tokens:
                if token and token in hay:
                    score += 2.0
            if q in hay:
                score += 5.0
            if score:
                scored.append((score, record))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [record for _, record in scored[:limit]]

    def memory_block(self, query: str, limit: int, max_chars: int) -> str:
        records = self.search(query, limit)
        lines: list[str] = []
        used = 0
        for record in records:
            title = str(record.get("title") or "")
            summary = str(record.get("summary") or "")
            text = f"- {title}：{summary}".strip()
            if used + len(text) > max_chars:
                break
            lines.append(text)
            used += len(text)
        return "\n".join(lines)

    def _write_markdown(
        self,
        *,
        kind: str,
        title: str,
        body: str,
        scope: str,
        tags: list[str] | None = None,
        links: list[str] | None = None,
        source_umo: str = "",
        source_event: str = "",
        confidence: float = 0.8,
    ) -> Path:
        now = datetime.now().isoformat(timespec="seconds")
        ident = f"mem_{datetime.now():%Y%m%d_%H%M%S}_{hashlib.sha1((title + body).encode('utf-8')).hexdigest()[:6]}"
        folder = {
            "fact": "20-记忆/事实",
            "episode": "20-记忆/情节",
            "commitment": "20-记忆/承诺",
            "relation": "30-关系",
        }.get(kind, "20-记忆/事实")
        path = self.vault / folder / f"{safe_slug(title)}-{ident[-6:]}.md"
        meta = {
            "id": ident,
            "type": kind,
            "scope": scope,
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "source_umo": source_umo,
            "source_event": source_event,
            "confidence": confidence,
            "tags": tags or [],
            "links": links or [],
            "title": title,
        }
        front = "\n".join(f"{key}: {_yaml_value(value)}" for key, value in meta.items())
        content = f"---\n{front}\n---\n\n# {title}\n\n{body.strip()}\n"
        atomic_write(path, content)
        self.rebuild_index()
        return path

    def write_fact(
        self,
        title: str,
        body: str,
        *,
        scope: str = "global",
        tags: list[str] | None = None,
        source_umo: str = "",
        source_event: str = "",
    ) -> Path:
        return self._write_markdown(
            kind="fact",
            title=title,
            body=body,
            scope=scope,
            tags=tags,
            source_umo=source_umo,
            source_event=source_event,
        )

    def write_episode(
        self,
        day: str,
        body: str,
        *,
        scope: str = "global",
        source_umo: str = "",
    ) -> Path:
        return self._write_markdown(
            kind="episode",
            title=f"情节 {day}",
            body=body,
            scope=scope,
            tags=["情节", day],
            source_umo=source_umo,
        )
