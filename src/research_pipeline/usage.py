"""Usage and cost accounting for API calls."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

# Fallback estimates (USD) used only when the API response carries no cost
# field. Override via Usage(price_table=...) to match a customer's contract.
DEFAULT_PRICES = {"search": 0.005, "findSimilar": 0.005, "contents": 0.001}


@dataclass
class Usage:
    requests: int = 0
    cache_hits: int = 0
    retries: int = 0
    cost_usd: float = 0.0
    by_endpoint: dict = field(default_factory=dict)
    price_table: dict = field(default_factory=lambda: dict(DEFAULT_PRICES))
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def record_call(self, endpoint: str, response: dict | None) -> None:
        cost = None
        if isinstance(response, dict):
            cd = response.get("costDollars")
            if isinstance(cd, dict) and "total" in cd:
                cost = float(cd["total"])
        if cost is None:
            cost = self.price_table.get(endpoint, 0.0)
        with self._lock:
            self.requests += 1
            self.cost_usd += cost
            e = self.by_endpoint.setdefault(endpoint, {"requests": 0, "cost_usd": 0.0})
            e["requests"] += 1
            e["cost_usd"] += cost

    def record_hit(self) -> None:
        with self._lock:
            self.cache_hits += 1

    def record_retry(self) -> None:
        with self._lock:
            self.retries += 1

    def as_dict(self) -> dict:
        return {
            "requests": self.requests,
            "cache_hits": self.cache_hits,
            "retries": self.retries,
            "cost_usd": round(self.cost_usd, 4),
            "by_endpoint": {k: {**v, "cost_usd": round(v["cost_usd"], 4)} for k, v in self.by_endpoint.items()},
        }

    def summary(self) -> str:
        return (f"{self.requests} API calls, {self.cache_hits} cache hits, "
                f"{self.retries} retries, ~${self.cost_usd:.4f}")
