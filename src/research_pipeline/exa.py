"""Thin Exa client: search (neural/keyword), findSimilar, contents.

Adds response caching, retry with exponential backoff on 429/5xx (honouring
Retry-After), and usage/cost accounting. A mock transport serves recorded-style
fixtures so everything runs without an API key.
"""
from __future__ import annotations

import json
import os
import random
import time
from importlib import resources

import requests

from .cache import Cache, make_key
from .usage import Usage

BASE_URL = "https://api.exa.ai"


class ExaError(RuntimeError):
    pass


class HttpTransport:
    def __init__(self, api_key: str, base_url: str = BASE_URL, timeout: float = 30):
        self.base_url, self.timeout = base_url, timeout
        self.session = requests.Session()
        self.session.headers.update({"x-api-key": api_key, "content-type": "application/json"})

    def post(self, endpoint: str, payload: dict) -> requests.Response:
        return self.session.post(f"{self.base_url}/{endpoint}", json=payload, timeout=self.timeout)


class _FakeResponse:
    def __init__(self, data: dict, status: int = 200):
        self._data, self.status_code, self.headers, self.text = data, status, {}, json.dumps(data)

    def json(self):
        return self._data


class MockTransport:
    """Serves fixtures from fixtures/*.json. Matches the company by name/domain
    appearing in the request, and the facet (funding/hiring/news/product) by the
    shape of the query, so the same pipeline code path runs as in live mode."""

    def __init__(self, fixtures: dict | None = None):
        if fixtures is None:
            root = resources.files("research_pipeline") / "fixtures"
            fixtures = {
                "companies": json.loads((root / "companies.json").read_text(encoding="utf-8")),
                "question": json.loads((root / "question.json").read_text(encoding="utf-8")),
            }
        self.companies = fixtures["companies"]
        self.question = fixtures["question"]

    @staticmethod
    def _facet(payload: dict) -> str:
        q = (payload.get("query") or "").lower()
        if payload.get("category") == "news":
            return "news"
        if "funding" in q or "raised" in q:
            return "funding"
        if "hiring" in q or "careers" in q:
            return "hiring"
        return "product"

    def post(self, endpoint: str, payload: dict) -> _FakeResponse:
        blob = json.dumps(payload).lower()
        for c in self.companies.values():
            if c["name"].lower() in blob or c["domain"].lower() in blob:
                if endpoint == "findSimilar":
                    return _FakeResponse(c.get("similar", {"results": []}))
                if endpoint == "search":
                    return _FakeResponse(c["facets"].get(self._facet(payload), {"results": []}))
                return _FakeResponse({"results": []})
        if endpoint == "search":
            key = "keyword" if payload.get("type") == "keyword" else "neural"
            return _FakeResponse(self.question[key])
        return _FakeResponse({"results": []})


class ExaClient:
    def __init__(self, transport, cache: Cache | None = None, usage: Usage | None = None,
                 max_retries: int = 5, backoff_base: float = 1.0, sleep=time.sleep):
        self.transport = transport
        self.cache = cache
        self.usage = usage or Usage()
        self.max_retries, self.backoff_base, self._sleep = max_retries, backoff_base, sleep

    @classmethod
    def from_env(cls, mock: bool = False, cache: Cache | None = None, **kw) -> "ExaClient":
        if mock:
            return cls(MockTransport(), cache=cache, backoff_base=0, **kw)
        key = os.environ.get("EXA_API_KEY")
        if not key:
            raise ExaError("EXA_API_KEY is not set (use --mock to run on fixtures)")
        return cls(HttpTransport(key), cache=cache, **kw)

    def _call(self, endpoint: str, payload: dict) -> dict:
        key = make_key(endpoint, payload)
        if self.cache:
            hit = self.cache.get(key)
            if hit is not None:
                self.usage.record_hit()
                return hit
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.transport.post(endpoint, payload)
            except requests.RequestException as e:
                if attempt == self.max_retries:
                    raise ExaError(f"network error: {e}") from e
                self._wait(attempt, None)
                continue
            if resp.status_code == 200:
                data = resp.json()
                self.usage.record_call(endpoint, data)
                if self.cache:
                    self.cache.set(key, data)
                return data
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                self._wait(attempt, resp.headers.get("Retry-After"))
                continue
            raise ExaError(f"{endpoint} failed: HTTP {resp.status_code} {resp.text[:200]}")
        raise ExaError(f"{endpoint}: retries exhausted")

    def _wait(self, attempt: int, retry_after) -> None:
        self.usage.record_retry()
        try:
            delay = float(retry_after)
        except (TypeError, ValueError):
            delay = self.backoff_base * (2 ** attempt) * (0.5 + random.random() / 2)
        self._sleep(min(delay, 60))

    # --- endpoints -------------------------------------------------------
    def search(self, query: str, type: str = "neural", num_results: int = 5,
               category: str | None = None, start_published_date: str | None = None,
               highlights: bool = True, text_chars: int = 1500) -> list[dict]:
        payload: dict = {"query": query, "type": type, "numResults": num_results,
                         "contents": {"text": {"maxCharacters": text_chars}}}
        if highlights:
            payload["contents"]["highlights"] = {"numSentences": 2, "highlightsPerUrl": 2, "query": query}
        if category:
            payload["category"] = category
        if start_published_date:
            payload["startPublishedDate"] = start_published_date
        return self._call("search", payload).get("results", [])

    def find_similar(self, url: str, num_results: int = 5, exclude_domains: list[str] | None = None) -> list[dict]:
        payload: dict = {"url": url, "numResults": num_results, "contents": {"text": {"maxCharacters": 400}}}
        if exclude_domains:
            payload["excludeDomains"] = exclude_domains
        return self._call("findSimilar", payload).get("results", [])

    def contents(self, urls: list[str], highlights_query: str | None = None) -> list[dict]:
        payload: dict = {"urls": urls, "text": {"maxCharacters": 3000}}
        if highlights_query:
            payload["highlights"] = {"query": highlights_query, "numSentences": 3}
        return self._call("contents", payload).get("results", [])
