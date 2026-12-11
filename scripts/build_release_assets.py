#!/usr/bin/env python3
"""Build one installable zip per plugin for a GitHub Release."""
from __future__ import annotations

import hashlib
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = ROOT / "plugins"
DIST = ROOT / "dist"
SKIP_DIRS = {"__pycache__", ".git", ".github", "dist", "node_modules"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def version_of(meta: Path) -> str:
    text = meta.read_text(encoding="utf-8-sig")
    match = re.search(r"(?m)^version:\s*[\"']?([^\"'\s]+)", text)
    return match.group(1).strip() if match else "0.0.0"


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)

    rows: list[tuple[str, str, str]] = []
    for plugin in sorted(p for p in PLUGINS.iterdir() if p.is_dir()):
        meta = plugin / "metadata.yaml"
        if not meta.exists():
            continue
        version = version_of(meta)
        asset = f"{plugin.name}-{version}.zip"
        target = DIST / asset
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(plugin.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(plugin)
                if any(part in SKIP_DIRS for part in rel.parts):
                    continue
                if path.suffix.lower() in SKIP_SUFFIXES:
                    continue
                zf.write(path, f"{plugin.name}/{rel.as_posix()}")
        rows.append((plugin.name, version, asset))

    lines = [
        f"# IDPS {__import__('os').environ.get('IDPS_TAG', '')}".strip(),
        "",
        "每个插件一个独立 zip。下载后解压到 AstrBot 的 `data/plugins/`，重启后端，然后在插件配置里填你自己的路径。",
        "",
        "| 插件 | 版本 | 下载 |",
        "|---|---|---|",
    ]
    for name, version, asset in rows:
        lines.append(f"| `{name}` | {version} | [{asset}]({asset}) |")
    lines += [
        "",
        "## 安装",
        "",
        "1. 下载需要的 zip",
        "2. 解压，得到 `astrbot_plugin_xxx/` 目录",
        "3. 放进 AstrBot 的 `data/plugins/`",
        "4. 重启后端",
        "5. 打开插件配置，填写你自己的路径：",
        "   - `astrbot_plugin_identity_deduction.vault_path`：你的 Obsidian 仓库",
        "   - `astrbot_plugin_shared_self.archive_dir`：你的归档目录",
        "",
        "路径不要填作者的本地路径；留空会使用插件数据目录下的临时目录。",
        "",
        "License: AGPL-3.0。每个 zip 内都带有 `LICENSE`。",
        "",
    ]
    (DIST / "RELEASE_NOTES.md").write_text("\n".join(lines), encoding="utf-8")

    checksums = []
    for asset in sorted(DIST.glob("*.zip")):
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        checksums.append(f"{digest}  {asset.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")

    print(f"built {len(rows)} assets in {DIST}")
    for name, version, asset in rows:
        print(f"  {name} {version} -> {asset}")


if __name__ == "__main__":
    main()
