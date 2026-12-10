from __future__ import annotations

import tempfile
from pathlib import Path

from astrbot_plugin_identity_deduction.identity import IdentityStore
from astrbot_plugin_identity_deduction.global_stream import GlobalStream
from astrbot_plugin_identity_deduction.memory_store import MemoryStore
from astrbot_plugin_identity_deduction.obsidian_sync import ensure_vault, render_home


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "ChangXiOBS"
        ensure_vault(vault)
        identity = IdentityStore(vault)
        stream = GlobalStream(vault)
        memory = MemoryStore(vault)

        assert "常欷" in identity.constitution()
        assert stream.append(
            umo="ChangXiABN:FriendMessage:1",
            platform="ChangXiABN",
            msg_type="FriendMessage",
            sender_id="1",
            role="user",
            text="我喜欢黑色。",
            event_id="e1",
        )
        assert not stream.append(
            umo="ChangXiABN:FriendMessage:1",
            platform="ChangXiABN",
            msg_type="FriendMessage",
            sender_id="1",
            role="user",
            text="我喜欢黑色。",
            event_id="e2",
        )
        assert stream.recent(limit=5, max_chars=1000)[0]["text"] == "我喜欢黑色。"

        path = memory.write_fact(
            "何怨泽喜欢黑色",
            "用户明确说过喜欢黑色。",
            scope="global",
            tags=["偏好"],
            source_umo="ChangXiABN:FriendMessage:1",
        )
        assert path.exists()
        assert memory.search("黑色")
        render_home(
            vault / "00-概览" / "首页.md",
            constitution=identity.constitution(),
            state=identity.state(),
            counts=memory.counts(),
            recent=memory.recent(),
            open_loops=memory.open_loops(),
        )
        print("OK", path)
        print((vault / "00-概览" / "首页.md").read_text(encoding="utf-8")[:500])


if __name__ == "__main__":
    main()
