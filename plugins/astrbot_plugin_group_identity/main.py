from __future__ import annotations

import asyncio
import time
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.agent.message import TextPart


PLUGIN_ID = "astrbot_plugin_group_identity"
ROLE_NAMES = {
    "owner": "群主",
    "admin": "管理员",
    "member": "普通成员",
    "unknown": "未知",
}


@register(
    "group_identity",
    "EsHEX6227",
    "向群聊 LLM 请求注入 bot 与当前发送者的群身份",
    "0.1.0",
)
class GroupIdentityPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}
        self._cache: dict[tuple[str, str], tuple[str, float]] = {}
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    def _cfg(self, key: str, default: Any) -> Any:
        try:
            value = self.config.get(key, default)
        except Exception:  # noqa: BLE001
            return default
        return default if value is None else value

    def _platform_allowed(self, event: AstrMessageEvent) -> bool:
        platform = str(event.unified_msg_origin).split(":", 1)[0]
        allowed = self._cfg("platforms", [])
        if isinstance(allowed, str):
            allowed = [x.strip() for x in allowed.split(",") if x.strip()]
        return not allowed or platform in [str(x).strip() for x in allowed]

    async def _role(self, bot: Any, group_id: str, user_id: str) -> str:
        key = (group_id, user_id)
        ttl = max(10, int(self._cfg("cache_ttl_seconds", 300)))
        cached = self._cache.get(key)
        if cached and time.time() - cached[1] < ttl:
            return cached[0]
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            cached = self._cache.get(key)
            if cached and time.time() - cached[1] < ttl:
                return cached[0]
            role = "unknown"
            try:
                result = await bot.call_action(
                    "get_group_member_info",
                    group_id=int(group_id),
                    user_id=int(user_id),
                    no_cache=True,
                )
                if isinstance(result, dict):
                    data = result.get("data") if isinstance(result.get("data"), dict) else result
                    role = str(data.get("role") or "unknown").lower()
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"[group_identity] 查询 {group_id}/{user_id} 身份失败: {exc}")
            self._cache[key] = (role, time.time())
            return role

    def _capabilities(self, role: str) -> str:
        if role == "owner":
            return "你是群主，可以设置管理员、禁言、撤回、踢人、改群资料、发公告、管理群文件。"
        if role == "admin":
            return "你是管理员，可以禁言、撤回、踢人、改群名片/头衔、发公告；不能设置管理员或改群主资料。"
        if role == "member":
            return "你是普通成员，不能执行群管理操作。"
        return "你的群身份暂时未知，不要假设自己能管理，也不要假设对方是群主。"

    @filter.on_llm_request(priority=-205000)
    async def inject_identity(self, event: AstrMessageEvent, req) -> None:
        if not self._cfg("enabled", True):
            return
        if not self._platform_allowed(event) or event.is_private_chat():
            return
        if event.get_extra("_group_identity_injected"):
            return

        group_id = str(event.get_group_id() or "").strip()
        bot_id = str(event.get_self_id() or "").strip()
        sender_id = str(event.get_sender_id() or "").strip()
        bot = getattr(event, "bot", None)
        if not group_id or not sender_id or bot is None:
            return

        try:
            roles = await asyncio.gather(
                self._role(bot, group_id, bot_id) if bot_id else asyncio.sleep(0, result="unknown"),
                self._role(bot, group_id, sender_id),
            )
            bot_role, sender_role = roles
            group_name = ""
            try:
                info = await bot.call_action(
                    "get_group_info", group_id=int(group_id), no_cache=True
                )
                data = info.get("data") if isinstance(info, dict) and isinstance(info.get("data"), dict) else info
                if isinstance(data, dict):
                    group_name = str(data.get("group_name") or "").strip()
            except Exception:
                pass

            lines = [
                "[群身份]",
                f"群：{group_name or group_id}（{group_id}）",
                f"你自己：{ROLE_NAMES.get(str(bot_role), '未知')}"
                + (f"（ID:{bot_id}）" if bot_id else ""),
                f"当前发言者：{event.get_sender_name() or '未知'}（ID:{sender_id}）"
                f"，身份：{ROLE_NAMES.get(str(sender_role), '未知')}",
            ]
            if self._cfg("inject_capabilities", True):
                lines.append(self._capabilities(str(bot_role)))
            lines.append("以上是当前群的真实身份，不要把自己或对方叫错。")
            block = "\n".join(lines)
            parts = getattr(req, "extra_user_content_parts", None)
            if parts is None:
                req.system_prompt = (getattr(req, "system_prompt", "") or "") + "\n" + block
            else:
                try:
                    parts.append(TextPart(text=block).mark_as_temp())
                except AttributeError:
                    parts.append(TextPart(text=block))
            event.set_extra("_group_identity_injected", True)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[group_identity] 注入失败: {exc}")

    async def terminate(self) -> None:
        self._cache.clear()
        self._locks.clear()
