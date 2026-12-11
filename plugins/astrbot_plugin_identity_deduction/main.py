from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from .actions import ActionStore
from .global_stream import GlobalStream, clean_text, format_turns
from .identity import IdentityStore
from .memory_store import MemoryStore, parse_frontmatter
from .obsidian_sync import atomic_write, ensure_vault, render_home, render_memory_overview


PLUGIN_ID = "astrbot_plugin_identity_deduction"


@register(
    "identity_deduction",
    "EsHEX6227",
    "跨会话共享身份、全局近期对话与 Obsidian 长期记忆",
    "0.1.0",
)
class IdentityDeductionPlugin(Star):
    _INSTANCES: list = []

    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        for old in list(IdentityDeductionPlugin._INSTANCES):
            try:
                old._stopping = True
                for attr in ("_daily_task", "_backfill_task"):
                    task = getattr(old, attr, None)
                    if task is not None:
                        task.cancel()
            except Exception:  # noqa: BLE001
                pass
        IdentityDeductionPlugin._INSTANCES.append(self)
        self.config = config or {}
        self._stopping = False
        self._daily_task: asyncio.Task | None = None
        self._backfill_task: asyncio.Task | None = None

        raw_vault = str(self._cfg("vault_path", "") or "").strip()
        if raw_vault:
            vault = Path(raw_vault).expanduser()
        else:
            vault = Path(get_astrbot_plugin_data_path()) / PLUGIN_ID / "vault"
            logger.warning(
                "[identity_deduction] vault_path 未配置，使用插件数据目录下的临时 vault；"
                "请在插件配置里填写你自己的 Obsidian 仓库路径。"
            )
        ensure_vault(vault)
        self.vault = vault
        self.identity = IdentityStore(vault)
        self.stream = GlobalStream(vault)
        self.memory = MemoryStore(vault)
        self.actions = ActionStore(vault)
        self.memory.rebuild_index()

        state_dir = Path(get_astrbot_plugin_data_path()) / PLUGIN_ID
        state_dir.mkdir(parents=True, exist_ok=True)
        self._daily_state_path = state_dir / "daily_state.json"
        self._sync_home()

        try:
            loop = asyncio.get_running_loop()
            self._backfill_task = loop.create_task(
                self._backfill_async(), name="identity-deduction-backfill"
            )
            self._daily_task = loop.create_task(
                self._daily_loop(), name="identity-deduction-daily"
            )
        except RuntimeError:
            pass

    # ---------------- config/helpers ----------------

    def _cfg(self, key: str, default):
        try:
            value = self.config.get(key, default)
        except Exception:  # noqa: BLE001
            return default
        return default if value is None or (isinstance(value, str) and not value.strip()) else value

    def _list(self, key: str, default: list[str]) -> list[str]:
        value = self._cfg(key, default)
        if isinstance(value, (list, tuple)):
            return [str(x).strip() for x in value if str(x).strip()]
        if isinstance(value, str):
            return [x.strip() for x in value.replace("，", ",").split(",") if x.strip()]
        return list(default)

    def _umo(self, event: AstrMessageEvent) -> str:
        return str(getattr(event, "unified_msg_origin", "") or "")

    def _platform(self, event: AstrMessageEvent) -> str:
        return self._umo(event).split(":", 1)[0]

    def _platform_allowed(self, event: AstrMessageEvent) -> bool:
        platform = self._platform(event)
        if not platform or platform == "cron":
            return False
        allowed = self._list("platforms", [])
        return not allowed or platform in allowed

    def _msg_type(self, event: AstrMessageEvent) -> str:
        parts = self._umo(event).split(":")
        return parts[1] if len(parts) > 1 else ""

    def _event_id(self, event: AstrMessageEvent) -> str:
        obj = getattr(event, "message_obj", None)
        for attr in ("message_id", "id"):
            value = getattr(obj, attr, None)
            if value:
                return str(value)
        return ""

    def _sync_home(self) -> None:
        try:
            records = self.memory.rebuild_index()
            render_home(
                self.vault / "00-概览" / "首页.md",
                constitution=self.identity.constitution(),
                state=self.identity.state(),
                counts=self.memory.counts(),
                recent=self.memory.recent(10),
                open_loops=self.memory.open_loops(),
            )
            render_memory_overview(self.vault / "00-概览" / "记忆概览.md", records)
            manifest = {
                "schema_version": 1,
                "synced_at": datetime.now().isoformat(timespec="seconds"),
                "counts": self.memory.counts(),
                "records": len(records),
                "turns": self.stream.count(),
            }
            atomic_write(
                self.vault / "_data" / "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[identity] Obsidian 概览生成失败: {exc}")

    # ---------------- recording ----------------

    @filter.event_message_type(filter.EventMessageType.ALL, priority=1000)
    async def record_user(self, event: AstrMessageEvent) -> None:
        if not self._cfg("enabled", True) or not self._platform_allowed(event):
            return
        text = clean_text(str(getattr(event, "message_str", "") or ""))
        if not text or text.startswith("/"):
            return
        if self._msg_type(event) != "FriendMessage" and not bool(
            getattr(event, "is_at_or_wake_command", False)
        ):
            return
        self.stream.append(
            umo=self._umo(event),
            platform=self._platform(event),
            msg_type=self._msg_type(event),
            sender_id=str(event.get_sender_id() or ""),
            sender_name=str(event.get_sender_name() or ""),
            role="user",
            text=text,
            event_id=self._event_id(event),
        )

    @filter.on_llm_response()
    async def record_assistant(self, event: AstrMessageEvent, resp) -> None:
        if not self._cfg("enabled", True) or not self._platform_allowed(event):
            return
        text = clean_text(str(getattr(resp, "completion_text", "") or ""))
        if not text:
            return
        self.stream.append(
            umo=self._umo(event),
            platform=self._platform(event),
            msg_type=self._msg_type(event),
            sender_id=str(event.get_sender_id() or ""),
            sender_name="常欷",
            role="assistant",
            text=text,
            event_id=self._event_id(event) + ":assistant",
        )

    # ---------------- injection ----------------

    @filter.on_llm_request(priority=-210000)
    async def inject_identity(self, event, req) -> None:
        if not self._cfg("enabled", True) or not self._platform_allowed(event):
            return
        if event.get_extra("_identity_deduction_injected"):
            return
        try:
            umo = self._umo(event)
            is_group = self._msg_type(event) == "GroupMessage"
            base = self.identity.block(1200)
            memory_text = self.memory.memory_block(
                str(getattr(event, "message_str", "") or ""),
                int(self._cfg("memory_inject_items", 8)),
                int(self._cfg("memory_inject_chars", 2000)),
            )
            turns_text = ""
            if self._cfg("global_stream_enabled", True):
                turns = self.stream.recent(
                    limit=int(self._cfg("global_stream_turns", 20)),
                    max_chars=int(self._cfg("global_stream_chars", 4000)),
                    exclude_event_id=self._event_id(event),
                    exclude_private=not bool(
                        self._cfg("global_include_private_in_group", True)
                    ),
                    current_is_group=is_group,
                )
                turns_text = format_turns(turns)

            pieces: list[str] = []
            if base:
                pieces.append(base)
            if turns_text:
                pieces.append("[全局近期对话]\n" + turns_text)
            if memory_text:
                pieces.append("[长期记忆]\n" + memory_text)
            actions = [
                action
                for action in self.actions.pending(limit=10)
                if str(action.get("umo") or "") == umo
            ][-3:]
            if actions:
                action_lines = []
                for action in actions:
                    title = str(action.get("title") or "").strip()
                    summary = str(action.get("summary") or "").strip()
                    tags = "、".join(str(t) for t in (action.get("tags") or []))
                    line = f"- 刚才你搬了一条史：{title or summary or '一条内容'}"
                    if title and summary and summary != title:
                        line += f"（{summary}）"
                    if tags:
                        line += f"；标签：{tags}"
                    action_lines.append(line)
                pieces.append(
                    "[我刚做过的动作]\n"
                    + "\n".join(action_lines)
                    + "\n这些是你自己刚做的事，不是用户说的话。"
                )
            if not pieces:
                return
            block = "\n\n".join(pieces)
            block += (
                "\n\n[边界] 这些内容来自同一实例的不同会话；"
                "不要声称记得没有记录的事。"
            )
            parts = getattr(req, "extra_user_content_parts", None)
            if parts is None:
                req.system_prompt = (getattr(req, "system_prompt", "") or "") + "\n" + block
            else:
                from astrbot.core.agent.message import TextPart

                try:
                    parts.append(TextPart(text=block).mark_as_temp())
                except AttributeError:
                    parts.append(TextPart(text=block))
            if actions:
                self.actions.consume([str(action.get("id") or "") for action in actions])
            event.set_extra("_identity_deduction_injected", True)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[identity] 注入失败: {exc}")

    # ---------------- daily memory ----------------

    def _daily_due(self) -> bool:
        if not self._cfg("auto_summary_enabled", True):
            return False
        if datetime.now().hour < int(self._cfg("daily_summary_hour", 4)):
            return False
        try:
            state = json.loads(self._daily_state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            state = {}
        return state.get("date") != datetime.now().strftime("%Y-%m-%d")

    async def _summarize_turns(self, turns: list[dict[str, Any]]) -> str:
        if not turns:
            return ""
        lines = [f"{item.get('role')}：{item.get('text')}" for item in turns]
        transcript = "\n".join(lines)[-8000:]
        fallback = transcript[-1500:]
        if str(self._cfg("summary_backend", "local")).lower() != "local":
            return fallback
        url = str(self._cfg("local_summary_url", "http://127.0.0.1:11434")).rstrip("/")
        model = str(self._cfg("local_summary_model", "qwen2.5:1.5b-instruct"))
        timeout = int(self._cfg("local_summary_timeout", 120))
        try:
            prompt = (
                "把下面的跨会话对话整理成当天情节摘要，保留用户事实、关系变化、"
                "承诺和未完成事项；不要寒暄，不要编造，300 字以内。\n\n"
                + transcript
            )
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    f"{url}/api/chat",
                    json={
                        "model": model,
                        "stream": False,
                        "messages": [
                            {
                                "role": "system",
                                "content": "你是本地长期记忆整理器，只输出摘要。",
                            },
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            text = str(data.get("message", {}).get("content") or "").strip()
            return text or fallback
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[identity] 本地摘要不可用，使用本地原文摘要: {exc}")
            return fallback

    async def _daily_sync(self) -> None:
        turns = self.stream.since(86400)
        if turns:
            summary = await self._summarize_turns(turns)
            if summary:
                day = datetime.now().strftime("%Y-%m-%d")
                existing = {
                    str(record.get("title")) for record in self.memory.records
                }
                title = f"情节 {day}"
                if title not in existing:
                    self.memory.write_episode(
                        day,
                        summary + "\n\n来源：全局近期对话",
                        source_umo=str(turns[0].get("umo") or ""),
                    )
        self.stream.prune(int(self._cfg("raw_turn_retention_days", 30)))
        self._sync_home()
        self._daily_state_path.write_text(
            json.dumps({"date": datetime.now().strftime("%Y-%m-%d")}, ensure_ascii=False),
            encoding="utf-8",
        )

    async def _daily_loop(self) -> None:
        await asyncio.sleep(45)
        while not self._stopping:
            try:
                if self._daily_due():
                    await self._daily_sync()
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[identity] 每日同步失败: {exc}")
            await asyncio.sleep(300)

    # ---------------- backfill ----------------

    async def _backfill_async(self) -> None:
        try:
            await asyncio.to_thread(self._backfill_from_astrbot)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[identity] 回填任务失败: {exc}")

    def _backfill_from_astrbot(self) -> None:
        if not self._cfg("backfill_on_start", True) or self.stream.count() > 0:
            return
        db = Path.home() / ".astrbot" / "data" / "data_v4.db"
        if not db.exists():
            return
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            refs = {
                int(row[0]): str(row[1])
                for row in con.execute(
                    "select id, umo from conversations_v3 where umo like 'ChangXiABN:%'"
                )
            }
            rows = con.execute(
                "select conversation_ref, payload, created_at from conversation_events "
                "where type = 'message.appended' order by rowid"
            ).fetchall()
            con.close()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[identity] 回填读取数据库失败: {exc}")
            return
        imported = 0
        for ref, payload, created in rows:
            umo = refs.get(int(ref))
            if not umo:
                continue
            try:
                data = json.loads(payload)
                message = data.get("message") or {}
                role = str(message.get("role") or "")
                content = message.get("content")
                text = ""
                if isinstance(content, list):
                    text = "".join(
                        str(block.get("text") or "")
                        for block in content
                        if isinstance(block, dict) and block.get("type") == "text"
                    )
                elif isinstance(content, str):
                    text = content
                if not text or role not in ("user", "assistant"):
                    continue
                ts = datetime.fromisoformat(str(created)).timestamp()
                self.stream.append(
                    umo=umo,
                    platform="ChangXiABN",
                    msg_type=umo.split(":")[1] if ":" in umo else "",
                    sender_id=umo.split(":")[-1],
                    sender_name="",
                    role=role,
                    text=text,
                    event_id=f"backfill:{ref}:{imported}",
                    ts=ts,
                )
                imported += 1
                if imported >= 5000:
                    break
            except Exception:
                continue
        logger.info(f"[identity] 回填 {imported} 条历史对话")

    # ---------------- commands ----------------

    @filter.command("identity_status")
    async def identity_status(self, event: AstrMessageEvent):
        """查看 Identity Deduction 状态。"""
        text = (
            f"最近 turns：{self.stream.count()}\n"
            f"记忆条数：{len(self.memory.records)}\n"
            f"类型：{self.memory.counts()}\n"
            f"Vault：{self.vault}"
        )
        yield event.plain_result(text)

    @filter.command("identity_sync")
    async def identity_sync(self, event: AstrMessageEvent):
        """重建 Obsidian 索引/首页。"""
        self._sync_home()
        yield event.plain_result(f"已重建：{len(self.memory.records)} 条记忆")

    async def terminate(self):
        self._stopping = True
        for attr in ("_daily_task", "_backfill_task"):
            task = getattr(self, attr, None)
            if task is not None:
                task.cancel()
                try:
                    await task
                except BaseException:  # noqa: BLE001
                    pass
