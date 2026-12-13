# -*- coding: utf-8 -*-
"""
labs_integration.py — يربط «مختبر Scolary» بنموذجك بسطر واحد.

    from labs_integration import connect_llm
    connect_llm()            # يختار النموذج من متغيرات البيئة (الافتراضي: Ollama المحلي)

متغيرات البيئة (كلها اختيارية):
    SCOLARY_LLM     ollama | anthropic            (الافتراضي ollama)
    OLLAMA_URL      http://localhost:11434
    OLLAMA_MODEL    qwen3.5:4b
    ANTHROPIC_API_KEY ، ANTHROPIC_MODEL (الافتراضي claude-sonnet-5-5)
    LLM_TIMEOUT     300  (ثوانٍ؛ النماذج المحلية على المعالج تحتاج وقتاً)

أو مرّر دالتك مباشرة:   connect_llm(my_function)   حيث my_function(prompt, system="") -> str
"""
from __future__ import annotations

import os

import scolary_labs as labs

_anthropic_client = None


def _ollama(prompt: str, system: str = "") -> str:
    import requests

    url = os.getenv("OLLAMA_URL", "http://localhost:11434")
    r = requests.post(
        f"{url}/api/chat",
        json={
            "model": os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=int(os.getenv("LLM_TIMEOUT", "300")),
    )
    r.raise_for_status()
    return r.json()["message"]["content"]


def _anthropic(prompt: str, system: str = "") -> str:
    global _anthropic_client
    if _anthropic_client is None:
        import anthropic

        _anthropic_client = anthropic.Anthropic()  # يقرأ ANTHROPIC_API_KEY
    m = _anthropic_client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    return m.content[0].text


def connect_llm(fn=None) -> None:
    """يربط المختبر بالنموذج. إن لم تمرّر دالة يختار من SCOLARY_LLM."""
    if fn is not None:
        labs.ask_llm = fn
        return
    backend = os.getenv("SCOLARY_LLM", "ollama").lower()
    labs.ask_llm = _anthropic if backend == "anthropic" else _ollama