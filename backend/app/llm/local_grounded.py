"""Deterministic grounded provider for local development and tests.

This provider does not attempt to imitate a general-purpose LLM. It only
summarizes the first retrieved source blocks and emits explicit source markers,
which makes the complete RAG flow testable without an external API key.
"""

from __future__ import annotations

import re
from html import unescape

from app.llm.base import LLMCompletion, LLMIdentity, LLMMessage

_SOURCE_RE = re.compile(
    r'<source id="(?P<label>S\d+)"[^>]*>.*?<content>(?P<content>.*?)</content>.*?</source>',
    flags=re.DOTALL,
)
_WHITESPACE_RE = re.compile(r"\s+")


class LocalGroundedProvider:
    def __init__(self, model: str) -> None:
        self._identity = LLMIdentity(provider="local_grounded", model=model)

    @property
    def identity(self) -> LLMIdentity:
        return self._identity

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
        combined = "\n".join(message.content for message in messages if message.role == "user")
        sources = _SOURCE_RE.findall(combined)
        if not sources:
            return LLMCompletion(
                text=(
                    "Je ne dispose pas de preuves suffisantes dans les documents du projet "
                    "pour répondre de manière fiable."
                ),
                provider=self.identity.provider,
                model=self.identity.model,
            )

        bullets: list[str] = []
        for label, raw_content in sources[:3]:
            content = _WHITESPACE_RE.sub(" ", unescape(raw_content)).strip()
            if len(content) > 280:
                content = content[:277].rstrip() + "…"
            bullets.append(f"- {content} [{label}]")
        text = "D’après les documents du projet :\n" + "\n".join(bullets)
        return LLMCompletion(
            text=text,
            provider=self.identity.provider,
            model=self.identity.model,
        )
