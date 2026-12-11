from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.core.agent.message import TextPart


PLUGIN_ID = "astrbot_plugin_teaching"
COMMANDS = ("教学", "总结", "录入")
SUMMARY_SYSTEM = (
    "你是教学整理器，只负责把用户教的内容整理成可录入条目。"
    "只输出 JSON，不要解释，不要 Markdown，不要编造对话里没有的内容。"
)
SUMMARY_PROMPT = """请把下面的教学对话整理成可录入条目。

只输出这个结构的 JSON：
{{
  "entries": [
    {{
      "kind": "jargon",
      "term": "词或短语",
      "meaning": "准确含义",
      "examples": ["对话中的原例"]
    }},
    {{
      "kind": "expression",
      "situation": "什么场景/对方说什么时",
      "expression": "应该怎么回/怎么说",
      "examples": ["对话中的原例"]
    }}
  ]
}}

规则：
- 黑话是词或短语 + 含义；句式是“场景 -> 说法”。
- 只提取用户明确教过、且能从对话中确认的内容。
- 最多 5 条；不确定就少给，不要凑数。
- examples 只放对话里出现过的原句，不要自己造。

教学对话：
{transcript}
"""


@register(
    PLUGIN_ID,
    "EsHEX6227",
    "用户教学：/教学 开始，/总结 生成实例总结，/录入 写入 Self Learning 和教学库",
    "0.1.0",
)
class TeachingPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}
        self.data_dir = Path(StarTools.get_data_dir(PLUGIN_ID))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store_path = self.data_dir / "teachings.json"
        self.entries: list[dict[str, Any]] = self._load_entries()
        self.sessions: dict[str, dict[str, Any]] = {}

    # ---------------- config / util ----------------

    def _cfg(self, key: str, default: Any) -> Any:
        value = self.config.get(key, default)
        return default if value is None else value

    def _allowed(self, event: AstrMessageEvent) -> bool:
        if not self._cfg("enabled", True):
            return False
        allowed = self._cfg("allowed_users", [])
        if isinstance(allowed, str):
            allowed = [x.strip() for x in allowed.split(",") if x.strip()]
        return not allowed or str(event.get_sender_id()) in {str(x) for x in allowed}

    @staticmethod
    def _scope(event: AstrMessageEvent) -> str:
        group_id = str(event.get_group_id() or "").strip()
        if group_id:
            return f"group:{group_id}"
        return f"private:{event.get_sender_id()}"

    def _session_key(self, event: AstrMessageEvent) -> str:
        return f"{event.unified_msg_origin}:{event.get_sender_id()}"

    def _session(self, event: AstrMessageEvent) -> dict[str, Any] | None:
        key = self._session_key(event)
        session = self.sessions.get(key)
        if not session:
            return None
        timeout = max(5, int(self._cfg("session_timeout_minutes", 120))) * 60
        if time.time() - session.get("updated_at", 0) > timeout:
            self.sessions.pop(key, None)
            return None
        return session

    @staticmethod
    def _arg(event: AstrMessageEvent, command: str) -> str:
        text = (event.message_str or "").strip()
        return re.sub(rf"^[/!#]?{re.escape(command)}\s*", "", text).strip()

    def _append_turn(self, session: dict[str, Any], role: str, text: str) -> None:
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return
        turns = session.setdefault("turns", [])
        turns.append({"role": role, "text": text, "time": time.time()})
        max_turns = max(10, int(self._cfg("max_turns", 60)))
        if len(turns) > max_turns:
            del turns[: len(turns) - max_turns]
        session["updated_at"] = time.time()

    # ---------------- storage ----------------

    def _load_entries(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            entries = data.get("entries", [])
            return [e for e in entries if isinstance(e, dict)]
        except Exception:
            return []

    def _save_entries(self) -> None:
        tmp = self.store_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"entries": self.entries}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.store_path)

    def _add_entry(self, entry: dict[str, Any]) -> bool:
        kind = str(entry.get("kind") or "")
        scope = str(entry.get("scope") or "global")
        identity = (
            (kind, scope, entry.get("term"))
            if kind == "jargon"
            else (kind, scope, entry.get("situation"), entry.get("expression"))
        )
        for old in self.entries:
            old_identity = (
                (old.get("kind"), old.get("scope"), old.get("term"))
                if old.get("kind") == "jargon"
                else (
                    old.get("kind"),
                    old.get("scope"),
                    old.get("situation"),
                    old.get("expression"),
                )
            )
            if old_identity == identity:
                old.update(entry)
                self._save_entries()
                return False
        self.entries.append(entry)
        self._save_entries()
        return True

    # ---------------- commands ----------------

    @filter.command("教学")
    async def teach_start(self, event: AstrMessageEvent):
        if not self._allowed(event):
            return
        topic = self._arg(event, "教学")
        key = self._session_key(event)
        self.sessions[key] = {
            "scope": self._scope(event),
            "topic": topic,
            "turns": [],
            "proposal": None,
            "started_at": time.time(),
            "updated_at": time.time(),
        }
        event.stop_event()
        tip = f"开始教学：{topic}\n" if topic else "开始教学。\n"
        yield event.plain_result(
            tip
            + "直接把黑话、句式或使用场景教给我；我会边听边问。\n"
            + "教完后发 /总结 生成实例总结，确认无误再 /录入。"
        )

    @filter.command("总结")
    async def teach_summary(self, event: AstrMessageEvent):
        if not self._allowed(event):
            return
        session = self._session(event)
        if not session or not session.get("turns"):
            event.stop_event()
            yield event.plain_result("现在没有教学记录。先发 /教学 开始。")
            return

        transcript = "\n".join(
            f"{'用户' if turn['role'] == 'user' else '常欷'}：{turn['text']}"
            for turn in session["turns"][-40:]
        )
        proposal = await self._build_proposal(event, transcript, session)
        session["proposal"] = proposal
        session["proposal_at"] = time.time()
        event.stop_event()
        yield event.plain_result(self._format_proposal(proposal))

    @filter.command("录入")
    async def teach_commit(self, event: AstrMessageEvent):
        if not self._allowed(event):
            return
        session = self._session(event)
        proposal = (session or {}).get("proposal")
        if not proposal or not proposal.get("entries"):
            event.stop_event()
            yield event.plain_result("还没有可录入的总结。先发 /总结。")
            return

        global_scope = "全局" in self._arg(event, "录入")
        base_scope = "global" if global_scope else session.get("scope", "global")
        chat_id = str(event.get_group_id() or event.get_sender_id() or "global")
        added_jargon = updated_jargon = added_expr = 0
        db_failed = 0

        for raw in proposal.get("entries", [])[:8]:
            if not isinstance(raw, dict):
                continue
            kind = str(raw.get("kind") or "").strip().lower()
            examples = raw.get("examples") or []
            if isinstance(examples, str):
                examples = [examples]
            examples = [str(x).strip() for x in examples if str(x).strip()][:6]

            if kind == "jargon":
                term = str(raw.get("term") or "").strip()
                meaning = str(raw.get("meaning") or "").strip()
                if not term:
                    continue
                entry = {
                    "kind": "jargon",
                    "scope": base_scope,
                    "term": term,
                    "meaning": meaning,
                    "examples": examples,
                    "created_at": time.time(),
                }
                is_new = self._add_entry(entry)
                added_jargon += 1 if is_new else 0
                updated_jargon += 0 if is_new else 1
                if await self._write_self_learning_jargon(
                    term, meaning, chat_id, global_scope
                ):
                    pass
                else:
                    db_failed += 1
            elif kind == "expression":
                situation = str(raw.get("situation") or "").strip()
                expression = str(raw.get("expression") or "").strip()
                if not expression:
                    continue
                entry = {
                    "kind": "expression",
                    "scope": base_scope,
                    "situation": situation,
                    "expression": expression,
                    "examples": examples,
                    "created_at": time.time(),
                }
                if self._add_entry(entry):
                    added_expr += 1

        # 录入成功后清掉本次总结，避免重复写入
        session["proposal"] = None
        session["turns"] = []
        event.stop_event()
        msg = (
            f"已录入。\n"
            f"黑话：新增 {added_jargon}，更新 {updated_jargon}\n"
            f"句式：新增 {added_expr}\n"
            f"范围：{'全局' if global_scope else base_scope}"
        )
        if db_failed:
            msg += f"\nSelf Learning 黑话库写入失败 {db_failed} 条；已保留在本地教学库。"
        yield event.plain_result(msg)

    @filter.command("取消教学")
    async def teach_cancel(self, event: AstrMessageEvent):
        if not self._allowed(event):
            return
        self.sessions.pop(self._session_key(event), None)
        event.stop_event()
        yield event.plain_result("教学已取消。")

    # ---------------- capture / summary ----------------

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100)
    async def capture_user(self, event: AstrMessageEvent) -> None:
        if not self._allowed(event):
            return
        session = self._session(event)
        if not session:
            return
        text = (event.message_str or "").strip()
        if not text or text.startswith(("/", "!", "#")):
            return
        self._append_turn(session, "user", text)

    @filter.on_llm_response()
    async def capture_bot(self, event: AstrMessageEvent, response=None) -> None:
        if not self._allowed(event):
            return
        session = self._session(event)
        if not session:
            return
        text = str(getattr(response, "completion_text", "") or "").strip()
        if text:
            self._append_turn(session, "assistant", text)

    async def _build_proposal(
        self, event: AstrMessageEvent, transcript: str, session: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            provider = self.context.get_using_provider(umo=event.unified_msg_origin)
            if provider:
                resp = await asyncio.wait_for(
                    provider.text_chat(
                        prompt=SUMMARY_PROMPT.format(transcript=transcript[-6000:]),
                        context=[],
                        system_prompt=SUMMARY_SYSTEM,
                    ),
                    timeout=45,
                )
                raw = str(getattr(resp, "completion_text", "") or "")
                data = self._parse_json(raw)
                if data.get("entries"):
                    return data
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[teaching] 总结失败，使用兜底: {exc}")
        return self._fallback_proposal(session)

    @staticmethod
    def _parse_json(raw: str) -> dict[str, Any]:
        text = raw.strip()
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return {"entries": []}
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict) and isinstance(data.get("entries"), list):
                return data
        except Exception:
            pass
        return {"entries": []}

    def _fallback_proposal(self, session: dict[str, Any]) -> dict[str, Any]:
        texts = [
            turn["text"]
            for turn in session.get("turns", [])
            if turn.get("role") == "user"
        ]
        if not texts:
            return {"entries": []}
        last = texts[-1]
        match = re.match(r"^(.{1,30}?)\s*(?:=|：|:)\s*(.+)$", last, re.S)
        if match:
            return {
                "entries": [
                    {
                        "kind": "jargon",
                        "term": match.group(1).strip(),
                        "meaning": match.group(2).strip(),
                        "examples": [last],
                    }
                ]
            }
        return {
            "entries": [
                {
                    "kind": "expression",
                    "situation": session.get("topic") or "用户教学场景",
                    "expression": last,
                    "examples": [last],
                }
            ]
        }

    @staticmethod
    def _format_proposal(data: dict[str, Any]) -> str:
        entries = data.get("entries", [])
        if not entries:
            return "没提炼出可录入内容。继续说清楚一点，再发 /总结。"
        lines = ["【教学实例总结】"]
        for i, item in enumerate(entries[:8], 1):
            kind = str(item.get("kind") or "")
            if kind == "jargon":
                lines.append(f"{i}. 黑话：{item.get('term', '')}")
                lines.append(f"   含义：{item.get('meaning', '')}")
            else:
                lines.append(f"{i}. 句式：{item.get('situation', '')}")
                lines.append(f"   说法：{item.get('expression', '')}")
            examples = item.get("examples") or []
            if examples:
                lines.append("   例：" + " / ".join(str(x) for x in examples[:3]))
        lines.append("")
        lines.append("确认无误：/录入；要全局生效：/录入 全局；继续改：直接说，再 /总结。")
        return "\n".join(lines)

    # ---------------- Self Learning / injection ----------------

    async def _write_self_learning_jargon(
        self, term: str, meaning: str, chat_id: str, is_global: bool
    ) -> bool:
        try:
            star = self.context.get_registered_star("astrbot_plugin_self_learning")
            instance = getattr(star, "star_cls", None) if star else None
            db = getattr(instance, "db_manager", None) if instance else None
            if not db:
                return False
            existing = await db.get_jargon(chat_id, term)
            if existing:
                return bool(
                    await db.update_jargon(
                        {
                            "id": existing.get("id"),
                            "meaning": meaning or existing.get("meaning"),
                            "is_jargon": True,
                            "is_complete": True,
                        }
                    )
                )
            new_id = await db.insert_jargon(
                {
                    "content": term,
                    "meaning": meaning or None,
                    "is_jargon": True,
                    "is_complete": True,
                    "count": 1,
                    "last_inference_count": 0,
                    "is_global": bool(is_global),
                    "chat_id": chat_id,
                    "raw_content": "[]",
                }
            )
            return bool(new_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[teaching] 写入 Self Learning 黑话失败: {exc}")
            return False

    @filter.on_llm_request(priority=-15000)
    async def inject_teaching(self, event: AstrMessageEvent, req) -> None:
        session = self._session(event)
        scope = self._scope(event)
        scopes = {"global", scope}
        selected = [
            e
            for e in self.entries
            if e.get("scope") in scopes
        ][:8]
        lines: list[str] = []
        if session:
            lines.append(
                "[教学进行中] 用户正在教你黑话/句式。先听、追问，不要急着总结；"
                "等用户发 /总结 再整理，确认后 /录入。"
            )
        if selected:
            lines.append("[用户教学库]")
            for entry in selected:
                if entry.get("kind") == "jargon":
                    lines.append(
                        f"- 黑话「{entry.get('term', '')}」：{entry.get('meaning', '')}"
                    )
                else:
                    lines.append(
                        f"- 场景「{entry.get('situation', '')}」→ 说「{entry.get('expression', '')}」"
                    )
        if not lines:
            return
        block = "\n".join(lines)
        parts = getattr(req, "extra_user_content_parts", None)
        if parts is None:
            req.system_prompt = (getattr(req, "system_prompt", "") or "") + "\n" + block
        else:
            parts.append(TextPart(text=block).mark_as_temp())

    async def terminate(self) -> None:
        self.sessions.clear()
