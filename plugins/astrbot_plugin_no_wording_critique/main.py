from __future__ import annotations

import re

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Plain
from astrbot.api.star import Context, Star, register


PATTERNS = [
    re.compile(
        r"(?:这|这个|那个)?(?:词|词儿|用词|措辞|说法|句式|句子|表达)"
        r".{0,12}(?:用|说|写|使).{0,10}(?:不|挺|太|有点|很|怪|别扭|生硬|不顺)"
    ),
    re.compile(
        r"(?:你|您).{0,8}(?:用词|措辞|说法|表达|句子|句式)"
        r".{0,10}(?:不|挺|太|有点|很|怪|别扭|生硬|不顺)"
    ),
    re.compile(r"(?:你|您).{0,6}(?:这|那)(?:句|词|话).{0,8}(?:说|用|写).{0,8}(?:不|挺|太|有点|很|怪|别扭|生硬|不顺)"),
    re.compile(r"(?:错别字|语病|病句|措辞不当|用词不当)"),
    # 重点：把对方刚说的话拎出来点评——“这句/这词听着像人话”
    re.compile(
        r"(?:这句|这词|这句话|这个词|这话)"
        r".{0,12}(?:听着|看着|说得|用得|措辞|语气|像人话|像话|顺|不顺|别扭|生硬|怪)"
    ),
    re.compile(r"(?:这句|这词|这句话|这个词|这话).{0,8}(?:像人话|不像人话)"),
]


def _is_critique(sentence: str) -> bool:
    text = re.sub(r"\s+", "", sentence)
    return any(p.search(text) for p in PATTERNS)


def _strip_critique(text: str) -> tuple[str, bool]:
    parts = re.split(r"(?<=[。！？!?；;\n])", text)
    kept: list[str] = []
    removed = False
    for part in parts:
        if part and _is_critique(part):
            removed = True
            continue
        kept.append(part)
    return "".join(kept).strip(), removed


@register(
    "no_wording_critique",
    "EsHEX6227",
    "发送前移除评价对方用词/句式的句子",
    "0.1.0",
)
class NoWordingCritiquePlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.config = config or {}

    def _allowed(self, event: AstrMessageEvent) -> bool:
        platform = str(event.unified_msg_origin).split(":", 1)[0]
        allowed = self.config.get("platforms", []) or []
        if isinstance(allowed, str):
            allowed = [x.strip() for x in allowed.split(",") if x.strip()]
        return not allowed or platform in [str(x).strip() for x in allowed]

    @filter.on_decorating_result(priority=-10000)
    async def strip_before_send(self, event: AstrMessageEvent) -> None:
        if not self.config.get("enabled", True) or not self._allowed(event):
            return
        result = event.get_result()
        chain = list(getattr(result, "chain", []) or []) if result is not None else []
        if not chain:
            return

        removed = False
        remaining_media = False
        for component in chain:
            if isinstance(component, Plain):
                new_text, changed = _strip_critique(str(component.text or ""))
                if changed:
                    component.text = new_text
                    removed = True
            else:
                remaining_media = True

        if not removed:
            return

        has_text = any(
            isinstance(component, Plain) and str(component.text or "").strip()
            for component in chain
        )
        if not has_text and not remaining_media:
            result.chain = []
            event.stop_event()
            logger.info("[no_wording_critique] 整条回复只有用词点评，已抑制")
            return
        result.chain = [c for c in chain if not (isinstance(c, Plain) and not str(c.text or "").strip())]
        logger.info("[no_wording_critique] 已移除用词点评句")

    async def terminate(self) -> None:
        return
