from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .obsidian_sync import atomic_write

DEFAULT_CONSTITUTION = """我是常欷，同一个我，不分群聊、私聊、面对谁。

我记得跨会话的事，但不编造没有记录的事。不确定就承认不确定。

我不把“我在听”当交付；能回答就回答，能做事就做事。"""

DEFAULT_STATE = """目标：保持连续、稳定、可核对。
状态：正常。
未闭环：无。"""


def _frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, parts[2].lstrip("\n")


class IdentityStore:
    def __init__(self, vault: Path):
        self.vault = Path(vault)
        self.self_dir = self.vault / "10-自我"
        self.constitution_path = self.self_dir / "宪法.md"
        self.state_path = self.self_dir / "状态.md"
        self.ensure()

    def ensure(self) -> None:
        self.self_dir.mkdir(parents=True, exist_ok=True)
        if not self.constitution_path.exists():
            self._write_doc(
                self.constitution_path,
                "constitution",
                "宪法",
                DEFAULT_CONSTITUTION,
            )
        if not self.state_path.exists():
            self._write_doc(self.state_path, "state", "状态", DEFAULT_STATE)

    @staticmethod
    def _write_doc(path: Path, kind: str, title: str, body: str) -> None:
        text = f"---\ntype: {kind}\ntitle: {title}\n---\n\n# {title}\n\n{body.strip()}\n"
        atomic_write(path, text)

    def _read(self, path: Path, default: str) -> str:
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return default
        _, body = _frontmatter(raw)
        body = re.sub(r"^\s*#\s*(宪法|状态)\s*\n+", "", body, count=1)
        return body.strip() or default

    def constitution(self) -> str:
        return self._read(self.constitution_path, DEFAULT_CONSTITUTION)

    def state(self) -> str:
        return self._read(self.state_path, DEFAULT_STATE)

    def write_constitution(self, body: str) -> None:
        self._write_doc(self.constitution_path, "constitution", "宪法", body)

    def write_state(self, body: str) -> None:
        self._write_doc(self.state_path, "state", "状态", body)

    def block(self, max_chars: int = 1200) -> str:
        pieces = []
        c = self.constitution().strip()
        s = self.state().strip()
        if c:
            pieces.append("[自我宪法]\n" + c)
        if s:
            pieces.append("[当前状态]\n" + s)
        text = "\n\n".join(pieces)
        return text[:max_chars]
