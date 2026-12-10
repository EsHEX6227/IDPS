from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Poke
from astrbot.api.star import Context, Star, register


PLUGIN_ID = "astrbot_plugin_poke_back"


@register(
    "poke_back",
    "EsHEX6227",
    "被拍一拍后等待 15 秒，沉默则回 hyw；拍人者先说话则取消",
    "0.1.0",
)
class PokeBackPlugin(Star):
    _INSTANCES: list = []

    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        for old in list(PokeBackPlugin._INSTANCES):
            old._stopping = True
            for task in list(getattr(old, "_pending", {}).values()):
                task.cancel()
        PokeBackPlugin._INSTANCES.append(self)
        self.config = config or {}
        self._stopping = False
        self._pending: dict[tuple[str, str], asyncio.Task] = {}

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

    def _is_poke_for_bot(self, event: AstrMessageEvent) -> bool:
        message = getattr(getattr(event, "message_obj", None), "message", None) or []
        self_id = str(getattr(event, "get_self_id", lambda: "")() or "")
        for component in message:
            if not isinstance(component, Poke):
                continue
            target = ""
            getter = getattr(component, "target_id", None)
            if callable(getter):
                target = str(getter() or "")
            if not target:
                target = str(getattr(component, "id", "") or getattr(component, "qq", "") or "")
            if self_id and target and target != self_id:
                return False
            return True
        return False

    def _allowed_chat(self, event: AstrMessageEvent) -> bool:
        is_private = bool(getattr(event, "is_private_chat", lambda: False)())
        if is_private:
            return bool(self._cfg("enable_private", True))
        group_id = str(getattr(event, "get_group_id", lambda: "")() or "")
        ignored = {str(x).strip() for x in (self._cfg("ignore_groups", []) or [])}
        if group_id and group_id in ignored:
            return False
        return bool(self._cfg("enable_group", True))

    def _cancel(self, key: tuple[str, str]) -> None:
        task = self._pending.pop(key, None)
        if task is not None and not task.done():
            task.cancel()

    async def _send_hyw(self, umo: str, key: tuple[str, str]) -> None:
        try:
            await asyncio.sleep(max(1, int(self._cfg("delay_seconds", 15))))
            if self._pending.get(key) is not asyncio.current_task():
                return
            self._pending.pop(key, None)
            text = str(self._cfg("reply_text", "hyw") or "hyw")
            await self.context.send_message(umo, MessageChain().message(text))
            logger.info(f"[poke_back] 已发送 {text} -> {umo}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[poke_back] 发送失败: {exc}")
        finally:
            if self._pending.get(key) is asyncio.current_task():
                self._pending.pop(key, None)

    @filter.event_message_type(filter.EventMessageType.ALL, priority=1000)
    async def on_event(self, event: AstrMessageEvent) -> None:
        if not self._cfg("enabled", True) or not self._platform_allowed(event):
            return
        if not self._allowed_chat(event):
            return

        umo = str(event.unified_msg_origin)
        sender = str(event.get_sender_id() or "")
        if sender and sender in {str(x) for x in (self._cfg("ignore_users", []) or [])}:
            return

        if self._is_poke_for_bot(event):
            key = (umo, sender)
            self._cancel(key)
            task = asyncio.create_task(self._send_hyw(umo, key))
            self._pending[key] = task
            event.stop_event()
            logger.info(f"[poke_back] 收到拍一拍，{self._cfg('delay_seconds', 15)}s 后回 hyw: {umo} / {sender}")
            return

        if self._cfg("cancel_on_user_message", True) and sender:
            self._cancel((umo, sender))

    async def terminate(self) -> None:
        self._stopping = True
        for task in list(self._pending.values()):
            task.cancel()
        self._pending.clear()
