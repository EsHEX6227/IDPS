"""Offline smoke test for astrbot_plugin_shared_self."""

from __future__ import annotations

import asyncio
import importlib
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
m = importlib.import_module("astrbot_plugin_shared_self.main")


class Cfg(dict):
    def save_config(self):
        self["saved"] = True


class Ctx:
    def get_config(self):
        return {"admins_id": ["1"]}


class Ev:
    def __init__(self, umo="ChangXiABN:FriendMessage:1", uid="1", gid=""):
        self.unified_msg_origin = umo
        self._uid = uid
        self._gid = gid

    def get_sender_id(self):
        return self._uid

    def get_group_id(self):
        return self._gid


async def main():
    cfg = Cfg(
        {
            "enabled": True,
            "platforms": ["ChangXiABN"],
            "owner_ids": ["1"],
            "constitution": "我是常欷",
            "state_text": "目标：测试",
            "memory_text": "all|公开事实\nowner|主人秘密\nprivate|私聊事实\ngroup|群事实",
            "memory_limit": 10,
            "inject_chars": 1200,
        }
    )
    plugin = m.SharedSelfPlugin(Ctx(), cfg)
    print("OWNER_BLOCK", "主人秘密" in plugin._block(Ev()))
    print("GROUP_BLOCK", "主人秘密" not in plugin._block(Ev("ChangXiABN:GroupMessage:9", uid="2", gid="9")))
    print("REMEMBER", await plugin.shared_self_remember(Ev(), "新事实", "all"))
    print("FORGET", await plugin.shared_self_forget(Ev(), "新事实"))
    print("SAVED", cfg.get("saved"))


asyncio.run(main())
