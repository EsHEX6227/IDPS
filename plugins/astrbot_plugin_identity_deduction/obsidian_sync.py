from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def ensure_vault(vault: Path) -> None:
    dirs = [
        ".obsidian",
        "00-概览",
        "10-自我",
        "20-记忆/事实",
        "20-记忆/情节",
        "20-记忆/承诺",
        "30-关系",
        "40-时间线",
        "90-归档",
        "_data/turns",
        "_assets",
    ]
    for rel in dirs:
        (vault / rel).mkdir(parents=True, exist_ok=True)
    for name, content in (
        ("app.json", "{}"),
        ("appearance.json", "{}"),
        ("core-plugins.json", "{}"),
    ):
        path = vault / ".obsidian" / name
        if not path.exists():
            atomic_write(path, content)
    readme = vault / "README.md"
    if not readme.exists():
        atomic_write(
            readme,
            "# IDPS Obsidian Vault\n\n"
            "Identity Deduction 的长期记忆库。\n\n"
            "- `00-概览/`：首页与统计\n"
            "- `10-自我/`：宪法与状态\n"
            "- `20-记忆/`：事实、情节、承诺\n"
            "- `30-关系/`：人物/群关系\n"
            "- `40-时间线/`：按月时间线\n"
            "- `_data/`：turns 与 memory-index\n",
        )


def render_home(
    path: Path,
    *,
    constitution: str,
    state: str,
    counts: dict[str, int],
    recent: list[dict[str, Any]],
    open_loops: list[dict[str, Any]],
) -> None:
    lines = [
        "---",
        "type: dashboard",
        "title: 首页",
        "---",
        "",
        "# IDPS · 记忆概览",
        "",
        "## 自我",
        "",
        "### 宪法",
        "",
        constitution.strip() or "（空）",
        "",
        "### 当前状态",
        "",
        state.strip() or "（空）",
        "",
        "## 统计",
        "",
        f"- 事实：{counts.get('fact', 0)}",
        f"- 情节：{counts.get('episode', 0)}",
        f"- 承诺：{counts.get('commitment', 0)}",
        f"- 关系：{counts.get('relation', 0)}",
        "",
        "## 最近记忆",
        "",
    ]
    if recent:
        for item in recent:
            title = str(item.get("title") or item.get("summary") or item.get("id"))
            link = str(item.get("path") or "").replace("\\", "/").removesuffix(".md")
            lines.append(f"- [[{link}|{title}]]")
    else:
        lines.append("- 暂无")
    lines.extend(["", "## 未闭环", ""])
    if open_loops:
        for item in open_loops:
            lines.append(f"- {item.get('summary') or item.get('title')}")
    else:
        lines.append("- 暂无")
    lines.append("")
    atomic_write(path, "\n".join(lines))


def render_memory_overview(path: Path, records: list[dict[str, Any]]) -> None:
    lines = [
        "---",
        "type: dashboard",
        "title: 记忆概览",
        "---",
        "",
        "# 记忆概览",
        "",
        "| 类型 | 数量 |",
        "|---|---:|",
    ]
    counts: dict[str, int] = {}
    for record in records:
        kind = str(record.get("type") or "fact")
        counts[kind] = counts.get(kind, 0) + 1
    for kind, count in sorted(counts.items()):
        lines.append(f"| {kind} | {count} |")
    lines.extend(["", "## 全部记忆", ""])
    for record in records:
        title = str(record.get("title") or record.get("summary") or record.get("id"))
        link = str(record.get("path") or "").replace("\\", "/").removesuffix(".md")
        lines.append(f"- [[{link}|{title}]] · `{record.get('scope', 'global')}`")
    lines.append("")
    atomic_write(path, "\n".join(lines))
