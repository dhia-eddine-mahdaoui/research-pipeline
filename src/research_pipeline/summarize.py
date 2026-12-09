"""Pluggable summarisers. The extractive fallback needs no key or network."""
from __future__ import annotations

import os
from typing import Callable, Protocol

import requests


class Summarizer(Protocol):
    name: str

    def summarize(self, company: str, fields: dict) -> str: ...


def _facts_lines(company: str, f: dict) -> list[str]:
    lines = []
    if f.get("product"):
        lines.append(f.get("product"))
    fund = f.get("funding")
    if fund:
        bits = [fund["amount_text"], fund.get("stage"), f"led by {fund['lead_investor']}" if fund.get("lead_investor") else None]
        lines.append(f"Funding: {' '.join(b for b in bits if b)}.")
    h = f.get("hiring")
    if h:
        lines.append(f"Hiring: {h['signal']} signal" + (f", ~{h['open_roles_hint']} open roles" if h.get("open_roles_hint") else "") + ".")
    n = f.get("news")
    if n:
        lines.append(f"Latest news: {n[0]['title']} ({n[0]['date'] or 'undated'}).")
    return lines


class ExtractiveSummarizer:
    """Deterministic: stitches the extracted facts together. Always available."""
    name = "extractive"

    def summarize(self, company: str, fields: dict) -> str:
        lines = _facts_lines(company, fields)
        return " ".join(lines) if lines else f"No usable sources found for {company}."


class LLMSummarizer:
    """Wraps any `complete(prompt) -> str` callable. The prompt contains only the
    already-extracted, cited facts, so the model cannot invent unsourced claims."""
    name = "llm"

    def __init__(self, complete: Callable[[str], str]):
        self.complete = complete

    def summarize(self, company: str, fields: dict) -> str:
        facts = "\n".join(f"- {l}" for l in _facts_lines(company, fields))
        if not facts:
            return f"No usable sources found for {company}."
        prompt = (f"Write a 2-sentence company brief about {company}. "
                  f"Use ONLY these facts; do not add anything else.\n{facts}")
        try:
            return self.complete(prompt).strip()
        except Exception:  # never fail the run because the optional step failed
            return ExtractiveSummarizer().summarize(company, fields)


def openai_compatible(api_key: str, model: str, base_url: str = "https://api.openai.com/v1") -> Callable[[str], str]:
    def complete(prompt: str) -> str:
        r = requests.post(f"{base_url}/chat/completions", timeout=60,
                          headers={"Authorization": f"Bearer {api_key}"},
                          json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    return complete


def get_summarizer(kind: str = "auto") -> Summarizer:
    """auto: LLM if OPENAI_API_KEY (+ LLM_MODEL) is set, else extractive."""
    key, model = os.environ.get("OPENAI_API_KEY"), os.environ.get("LLM_MODEL")
    if kind == "extractive" or (kind == "auto" and not (key and model)):
        return ExtractiveSummarizer()
    if not (key and model):
        raise RuntimeError("LLM summariser needs OPENAI_API_KEY and LLM_MODEL (optionally OPENAI_BASE_URL)")
    return LLMSummarizer(openai_compatible(key, model, os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")))
