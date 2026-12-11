"""共享自我：跨会话共享身份/状态/可编辑记忆，但不合并原始聊天记录。

设计：
- 原始对话仍由 AstrBot 按 umo 隔离；
- 每轮请求尾部注入 constitution + state + 共享记忆；
- 记忆直接存在插件配置的 memory_text 里，设置页可改；
- LLM 工具可追加/删除记忆（仅 owner/admin）。

范围语法（memory_text 每行）：
    all|内容
    owner|内容
    group|内容
    private|内容
    group:123456|内容
    user:1747842973|内容
不写 `范围|` 时默认 all。
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path

from .archive import run_archive

PLUGIN_ID = "astrbot_plugin_shared_self"


@register(
    "shared_self",
    "EsHEX6227",
    "跨会话共享自我：身份/状态/记忆注入，不合并原始会话",
    "1.0.0",
)
class SharedSelfPlugin(Star):
    _INSTANCES: list = []

    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        for old in list(SharedSelfPlugin._INSTANCES):
            try:
                old._stopping = True
                task = getattr(old, "_archive_task", None)
                if task is not None:
                    task.cancel()
                task = getattr(old, "_daily_task", None)
                if task is not None:
                    task.cancel()
            except Exception:  # noqa: BLE001
                pass
        SharedSelfPlugin._INSTANCES.append(self)
        self.config = config or {}
        self._stopping = False
        self._archive_task: asyncio.Task | None = None
        self._daily_task: asyncio.Task | None = None
        self._state_path = Path(get_astrbot_plugin_data_path()) / PLUGIN_ID / "archive_state.json"
        self._daily_state_path = self._state_path.parent / "daily_reset_state.json"
        self._memory_file = self._state_path.parent / "memory.md"
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._archive_task = asyncio.get_running_loop().create_task(
                self._archive_loop(), name="shared-self-archive"
            )
            self._daily_task = asyncio.get_running_loop().create_task(
                self._daily_loop(), name="shared-self-daily-reset"
            )
        except RuntimeError:
            pass

    # ---------------- config ----------------

    def _cfg(self, key: str, default):
        try:
            value = self.config.get(key, default)
        except Exception:  # noqa: BLE001
            return default
        if value is None:
            return default
        if isinstance(value, str) and not value.strip():
            return default
        return value

    def _cfg_list(self, key: str, default: list[str]) -> list[str]:
        value = self._cfg(key, default)
        if isinstance(value, (list, tuple)):
            return [str(x).strip() for x in value if str(x).strip()]
        if isinstance(value, str):
            return [x.strip() for x in value.replace("，", ",").split(",") if x.strip()]
        return list(default)

    def _save(self) -> None:
        try:
            self.config.save_config()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[shared_self] 配置保存失败: {exc}")

    def _owner_ids(self) -> set[str]:
        owners = set(self._cfg_list("owner_ids", []))
        if owners:
            return owners
        try:
            return {str(x) for x in (self.context.get_config().get("admins_id") or [])}
        except Exception:  # noqa: BLE001
            return set()

    def _is_owner(self, event: AstrMessageEvent) -> bool:
        return str(event.get_sender_id() or "") in self._owner_ids()

    def _umo(self, event: AstrMessageEvent) -> str:
        return str(getattr(event, "unified_msg_origin", "") or "")

    def _platform_allowed(self, event: AstrMessageEvent) -> bool:
        umo = self._umo(event)
        if not umo:
            return False
        platform = umo.split(":", 1)[0]
        if platform == "cron":
            return False
        allowed = self._cfg_list("platforms", [])
        return not allowed or platform in allowed

    # ---------------- daily archive ----------------

    def _read_archive_state(self) -> dict:
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_archive_state(self, data: dict) -> None:
        try:
            self._state_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            logger.warning(f"[shared_self] 归档状态写入失败: {exc}")

    def _archive_due(self) -> bool:
        if not self._cfg("archive_enabled", True):
            return False
        hour = int(self._cfg("archive_hour", 3))
        now = datetime.now()
        if now.hour < hour:
            return False
        return self._read_archive_state().get("last_date") != now.strftime("%Y-%m-%d")

    async def _archive_loop(self) -> None:
        await asyncio.sleep(20)
        while not self._stopping:
            try:
                if self._archive_due():
                    db = Path.home() / ".astrbot" / "data" / "data_v4.db"
                    raw_archive = str(self._cfg("archive_dir", "") or "").strip()
                    if raw_archive:
                        out = Path(raw_archive).expanduser()
                    else:
                        out = (
                            Path(get_astrbot_plugin_data_path())
                            / PLUGIN_ID
                            / "archive"
                            / "conversations"
                        )
                    manifest = await asyncio.to_thread(
                        run_archive,
                        db,
                        out,
                        active_days=int(self._cfg("archive_active_days", 1)),
                        keep_days=int(self._cfg("archive_keep_days", 7)),
                    )
                    self._write_archive_state(
                        {"last_date": datetime.now().strftime("%Y-%m-%d"), "manifest": manifest}
                    )
                    logger.info(f"[shared_self] 每日归档完成: {manifest}")
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[shared_self] 每日归档失败: {exc}")
            await asyncio.sleep(300)

    # ---------------- memory ----------------

    def _config_lines(self, key: str) -> list[str]:
        raw = str(self._cfg(key, "") or "")
        return [line.strip() for line in raw.splitlines() if line.strip()]

    def _memory_lines(self) -> list[str]:
        lines: list[str] = []
        for key in ("memory_text", "auto_memory_text"):
            lines.extend(self._config_lines(key))
        return lines

    @staticmethod
    def _split_entry(line: str) -> tuple[str, str]:
        known = ("all", "owner", "group", "private")
        if "|" in line:
            scope, text = line.split("|", 1)
            scope = scope.strip()
            text = text.strip()
            if text and (scope in known or scope.startswith("group:") or scope.startswith("user:")):
                return scope, text
        return "all", line.strip()

    def _visible(self, scope: str, event: AstrMessageEvent) -> bool:
        if self._is_owner(event):
            return True
        gid = str(event.get_group_id() or "")
        uid = str(event.get_sender_id() or "")
        if scope in ("all", ""):
            return True
        if scope == "owner":
            return False
        if scope == "group":
            return bool(gid)
        if scope == "private":
            return not gid
        if scope.startswith("group:"):
            return bool(gid) and gid == scope.split(":", 1)[1]
        if scope.startswith("user:"):
            return uid == scope.split(":", 1)[1]
        return False

    def _visible_memories(self, event: AstrMessageEvent) -> list[str]:
        limit = max(1, int(self._cfg("memory_limit", 10)))
        out: list[str] = []
        for line in self._memory_lines():
            scope, text = self._split_entry(line)
            if text and self._visible(scope, event):
                out.append(text)
            if len(out) >= limit:
                break
        return out

    # ---------------- daily memory reset (04:00) ----------------

    def _read_daily_state(self) -> dict:
        try:
            data = json.loads(self._daily_state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_daily_state(self, data: dict) -> None:
        try:
            self._daily_state_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            logger.warning(f"[shared_self] 每日状态写入失败: {exc}")

    def _daily_due(self) -> bool:
        if not self._cfg("daily_reset_enabled", True):
            return False
        if datetime.now().hour < int(self._cfg("daily_reset_hour", 4)):
            return False
        state = self._read_daily_state()
        today = datetime.now().strftime("%Y-%m-%d")
        if state.get("date") != today:
            return True
        return bool(state.get("pending"))

    @staticmethod
    def _extract_message_text(content) -> str:
        if isinstance(content, str):
            return content.strip()
        if not isinstance(content, list):
            return ""
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text = block.get("text") or ""
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts).strip()

    def _transcript(self, messages: list, max_chars: int) -> str:
        lines: list[str] = []
        for msg in messages:
            role = str(msg.get("role") or "")
            text = self._extract_message_text(msg.get("content"))
            if not text:
                continue
            text = re.sub(r"<system_reminder>.*?</system_reminder>", "", text, flags=re.S)
            text = re.sub(r"\[Image Attachment:[^\]]*\]", "", text)
            text = re.sub(r"\[图片\]", "", text).strip()
            if not text:
                continue
            label = "用户" if role == "user" else "常欷" if role == "assistant" else role
            lines.append(f"{label}：{text}")
        raw = "\n".join(lines)
        return raw[-max(200, max_chars) :]

    def _scope_for_umo(self, umo: str) -> str:
        parts = umo.split(":")
        if len(parts) >= 3 and parts[1] == "FriendMessage":
            return f"user:{parts[2]}"
        if len(parts) >= 3 and parts[1] == "GroupMessage":
            return f"group:{parts[2]}"
        return "all"

    async def _summarize(self, umo: str, transcript: str) -> str:
        try:
            provider = await self.context.get_using_provider_async(umo=umo)
            if provider is None:
                return ""
            existing = "\n".join(self._memory_lines())[-2000:]
            prompt = (
                "你是长期记忆整理器。把下面的对话整理成长期有用的事实，"
                "只保留：用户是谁、偏好、关系、承诺、未完成事项、重要经历。\n"
                "每条一行，最多 8 条；不要寒暄、不要复述原话、不要编造；"
                "不要重复已有记忆。\n\n"
                f"已有记忆：\n{existing or '（空）'}\n\n"
                f"对话：\n{transcript}"
            )
            resp = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, contexts=[]),
                timeout=90,
            )
            text = getattr(resp, "completion_text", "") or ""
            if not text and isinstance(resp, dict):
                text = str(resp.get("completion_text") or "")
            lines: list[str] = []
            for line in str(text).splitlines():
                line = re.sub(r"^\s*(?:[-*•]|\d+[.)、])\s*", "", line).strip()
                if not line or line in ("无", "（无）", "暂无"):
                    continue
                if len(line) > 160:
                    line = line[:160]
                if line not in lines:
                    lines.append(line)
            return "\n".join(lines[:8])
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[shared_self] 记忆整理失败 {umo}: {exc}")
            return ""

    def _append_auto_memory(self, scope: str, summary: str) -> int:
        current = str(self._cfg("auto_memory_text", "") or "").splitlines()
        lines = [line.strip() for line in current if line.strip()]
        added = 0
        for item in summary.splitlines():
            item = item.strip()
            if not item:
                continue
            line = item if scope == "all" else f"{scope}|{item}"
            if line not in lines:
                lines.append(line)
                added += 1
        limit = max(5, int(self._cfg("auto_memory_max_lines", 40)))
        self.config["auto_memory_text"] = "\n".join(lines[-limit:])
        self._save()
        return added

    def _append_memory_file(self, umo: str, summary: str) -> None:
        try:
            with self._memory_file.open("a", encoding="utf-8") as f:
                f.write(f"\n## {datetime.now():%Y-%m-%d %H:%M} · {umo}\n\n")
                f.write(summary.strip() + "\n")
        except OSError as exc:
            logger.warning(f"[shared_self] 记忆文件写入失败: {exc}")

    async def _daily_reset(self) -> None:
        today = datetime.now().strftime("%Y-%m-%d")
        state = self._read_daily_state()
        done = set(state.get("done") or []) if state.get("date") == today else set()
        db = Path.home() / ".astrbot" / "data" / "data_v4.db"
        if not db.exists():
            return
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "select conversation_id, user_id, content, updated_at from conversations "
                "where updated_at >= datetime('now', '-1 day')"
            ).fetchall()
        finally:
            con.close()

        # 每个 umo 只处理当前（最新）会话，避免每天把历史会话重复整理/重开。
        latest: dict[str, tuple] = {}
        for cid, umo, raw, updated in rows:
            prev = latest.get(str(umo))
            if prev is None or str(updated) > str(prev[3]):
                latest[str(umo)] = (cid, umo, raw, updated)

        allowed = set(self._cfg_list("platforms", []))
        max_chars = int(self._cfg("daily_reset_max_chars", 8000))
        pending = False
        for cid, umo, raw, _updated in latest.values():
            if cid in done:
                continue
            platform = str(umo).split(":", 1)[0]
            if allowed and platform not in allowed:
                continue
            try:
                messages = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                done.add(cid)
                continue
            transcript = self._transcript(messages, max_chars)
            if not transcript:
                done.add(cid)
                continue
            summary = await self._summarize(str(umo), transcript)
            if not summary:
                pending = True
                continue
            scope = self._scope_for_umo(str(umo))
            self._append_auto_memory(scope, summary)
            self._append_memory_file(str(umo), summary)
            try:
                await self.context.conversation_manager.new_conversation(
                    str(umo), title=f"记忆 {today}"
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[shared_self] 新会话创建失败 {umo}: {exc}")
                pending = True
                continue
            done.add(cid)
            logger.info(f"[shared_self] 04:00 记忆整理并新开会话: {umo} ({len(summary)}字)")
            self._write_daily_state({"date": today, "done": sorted(done), "pending": True})

        self._write_daily_state(
            {"date": today, "done": sorted(done), "pending": pending}
        )
        if not pending:
            logger.info(f"[shared_self] 每日记忆整理完成，共 {len(done)} 个会话")

    async def _daily_loop(self) -> None:
        await asyncio.sleep(45)
        while not self._stopping:
            try:
                if self._daily_due():
                    await self._daily_reset()
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"[shared_self] 每日记忆整理失败: {exc}")
            await asyncio.sleep(300)

    def _block(self, event: AstrMessageEvent) -> str:
        budget = max(200, int(self._cfg("inject_chars", 1200)))
        pieces: list[str] = []
        used = 0

        for label, value in (
            ("[自我宪法]", str(self._cfg("constitution", "") or "").strip()),
            ("[当前状态]", str(self._cfg("state_text", "") or "").strip()),
        ):
            if not value:
                continue
            text = f"{label}\n{value}"
            if used + len(text) > budget:
                text = text[: max(0, budget - used)]
            if text:
                pieces.append(text)
                used += len(text)

        memories = self._visible_memories(event)
        if memories and used < budget:
            lines = ["[共享记忆]"]
            for item in memories:
                line = f"- {item}"
                if used + len(line) > budget:
                    break
                lines.append(line)
                used += len(line)
            if len(lines) > 1:
                pieces.append("\n".join(lines))

        if not pieces:
            return ""
        return "\n".join(pieces) + (
            "\n[边界] 这些记忆是共享的；不要把一个人的私事说给另一个人，"
            "也不要声称记得没有记录的事。"
        )

    # ---------------- injection ----------------

    @filter.on_llm_request(priority=-200000)
    async def on_llm_request(self, event, req) -> None:
        if not self._cfg("enabled", True):
            return
        if not self._platform_allowed(event):
            return
        block = self._block(event)
        if not block:
            return
        try:
            parts = getattr(req, "extra_user_content_parts", None)
            if parts is None:
                req.system_prompt = (getattr(req, "system_prompt", "") or "") + "\n" + block
                return
            from astrbot.core.agent.message import TextPart

            try:
                parts.append(TextPart(text=block).mark_as_temp())
            except AttributeError:
                parts.append(TextPart(text=block))
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"[shared_self] 注入失败: {exc}")

    # ---------------- tools ----------------

    @filter.llm_tool(name="shared_self_status")
    async def shared_self_status(self, event: AstrMessageEvent) -> str:
        """查看当前共享自我配置（宪法/状态/记忆条数）。"""
        constitution = str(self._cfg("constitution", "") or "").strip()
        state = str(self._cfg("state_text", "") or "").strip()
        memories = self._memory_lines()
        return (
            f"宪法：{constitution[:200] or '（空）'}\n"
            f"状态：{state[:200] or '（空）'}\n"
            f"记忆：{len(memories)} 条"
        )

    @filter.llm_tool(name="shared_self_remember")
    async def shared_self_remember(
        self, event: AstrMessageEvent, text: str, scope: str = "all"
    ) -> str:
        """把一条事实写入共享记忆（仅 owner/admin）。

        Args:
            text(string): 要记住的内容。
            scope(string): all / owner / group / private / group:群号 / user:QQ号。
        """
        if not self._is_owner(event):
            return "没有权限写共享记忆。"
        text = (text or "").strip()
        if not text:
            return "内容为空。"
        scope = (scope or "all").strip()
        line = text if scope == "all" else f"{scope}|{text}"
        lines = self._config_lines("memory_text")
        if line not in lines:
            lines.append(line)
            self.config["memory_text"] = "\n".join(lines)
            self._save()
        return f"已记住（{scope}）：{text[:80]}"

    @filter.llm_tool(name="shared_self_forget")
    async def shared_self_forget(self, event: AstrMessageEvent, keyword: str) -> str:
        """删除包含关键词的共享记忆（仅 owner/admin）。

        Args:
            keyword(string): 关键词。
        """
        if not self._is_owner(event):
            return "没有权限删除共享记忆。"
        keyword = (keyword or "").strip()
        if not keyword:
            return "关键词为空。"
        removed = 0
        for key in ("memory_text", "auto_memory_text"):
            lines = self._config_lines(key)
            kept = [line for line in lines if keyword not in line]
            removed += len(lines) - len(kept)
            self.config[key] = "\n".join(kept)
        if removed:
            self._save()
        return f"删除了 {removed} 条包含「{keyword}」的记忆。"

    async def terminate(self):
        self._stopping = True
        try:
            if self in SharedSelfPlugin._INSTANCES:
                SharedSelfPlugin._INSTANCES.remove(self)
        except Exception:  # noqa: BLE001
            pass
        if self._archive_task is not None:
            self._archive_task.cancel()
            try:
                await self._archive_task
            except BaseException:  # noqa: BLE001
                pass
        if self._daily_task is not None:
            self._daily_task.cancel()
            try:
                await self._daily_task
            except BaseException:  # noqa: BLE001
                pass
