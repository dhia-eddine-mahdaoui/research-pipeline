"""Orchestrates search -> extract -> summarise for companies or a free question."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import extract as ex
from .exa import ExaClient, ExaError
from .summarize import ExtractiveSummarizer, Summarizer

COLUMNS = ["company", "domain", "product", "funding_amount", "funding_stage", "lead_investor",
           "hiring_signal", "open_roles_hint", "recent_news", "similar_companies", "summary", "sources", "status"]


@dataclass
class Target:
    name: str
    url: str | None = None


def parse_targets(text: str) -> list[Target]:
    """Accepts CSV with a `company` header (+ optional `url`), or one company per line."""
    text = text.strip()
    if not text:
        return []
    first = text.splitlines()[0].lower()
    if "company" in first.split(","):
        rows = csv.DictReader(io.StringIO(text))
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in rows]
        return [Target(r["company"], r.get("url") or None) for r in rows if r.get("company")]
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            name, _, url = line.partition(",")
            out.append(Target(name.strip(), url.strip() or None))
    return out


@dataclass
class Pipeline:
    client: ExaClient
    summarizer: Summarizer = field(default_factory=ExtractiveSummarizer)
    workers: int = 4
    news_window_days: int = 180

    def research_company(self, t: Target) -> dict:
        n = t.name
        since = (dt.date.today() - dt.timedelta(days=self.news_window_days)).isoformat() + "T00:00:00.000Z"
        try:
            product = self.client.search(f"{n} company: what do they build and who is it for", "neural", 5)
            funding = self.client.search(f'"{n}" funding round raised', "keyword", 5)
            hiring = self.client.search(f'"{n}" careers hiring open roles', "keyword", 6)
            news = self.client.search(f"{n} latest news and announcements", "neural", 6,
                                      category="news", start_published_date=since)
            f_product = ex.extract_product(product, n, ex.domain_of(t.url) if t.url else None)
            domain = f_product["domain"]
            sim_url = t.url or (f"https://{domain}" if domain else None)
            similar = self.client.find_similar(sim_url, 6, [domain] if domain else None) if sim_url else []
            fields = {"product": f_product, "funding": ex.extract_funding(funding, n),
                      "hiring": ex.extract_hiring(hiring, n), "news": ex.extract_news(news, n),
                      "similar": ex.extract_similar(similar, domain)}
        except ExaError as e:
            return {"company": n, "status": f"error: {e}", "fields": {}, "summary": "", "domain": None}
        values = {k: v["value"] for k, v in fields.items()}
        status = "ok" if any(values.values()) else "no sources found"
        summary = self.summarizer.summarize(n, values) if status == "ok" else f"No usable sources found for {n}."
        return {"company": n, "domain": domain, "status": status, "fields": fields, "summary": summary}

    def run_companies(self, targets: list[Target]) -> list[dict]:
        with ThreadPoolExecutor(max_workers=max(1, self.workers)) as pool:
            return list(pool.map(self.research_company, targets))

    def research_question(self, question: str, num_results: int = 8) -> dict:
        """Hybrid retrieval: neural + keyword, merged and de-duplicated by URL."""
        merged, seen = [], set()
        for typ in ("neural", "keyword"):
            for r in self.client.search(question, typ, num_results):
                if r.get("url") not in seen:
                    seen.add(r.get("url"))
                    merged.append({"title": r.get("title", ""), "url": r.get("url", ""),
                                   "date": (r.get("publishedDate") or "")[:10], "found_by": typ,
                                   "highlights": r.get("highlights") or ex._sentences(r.get("text", ""))[:2]})
        return {"question": question, "sources": merged,
                "summary": " ".join(h for s in merged[:3] for h in s["highlights"][:1])}


def to_rows(results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        f = r.get("fields", {})
        fund = (f.get("funding") or {}).get("value") or {}
        hire = (f.get("hiring") or {}).get("value") or {}
        news = (f.get("news") or {}).get("value") or []
        sim = (f.get("similar") or {}).get("value") or []
        urls = []
        for fv in f.values():
            for c in fv.get("citations", []):
                if c["url"] and c["url"] not in urls:
                    urls.append(c["url"])
        rows.append({"company": r["company"], "domain": r.get("domain") or "",
                     "product": (f.get("product") or {}).get("value") or "",
                     "funding_amount": fund.get("amount_text", ""), "funding_stage": fund.get("stage") or "",
                     "lead_investor": fund.get("lead_investor") or "",
                     "hiring_signal": hire.get("signal", "none found" if r["status"] == "ok" else ""),
                     "open_roles_hint": hire.get("open_roles_hint") or "",
                     "recent_news": " | ".join(f"{n['date']} {n['title']}" for n in news),
                     "similar_companies": ", ".join(s["name"] for s in sim),
                     "summary": r.get("summary", ""), "sources": " ".join(urls), "status": r["status"]})
    return rows


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def to_json(results: list[dict], usage: dict) -> str:
    return json.dumps({"usage": usage, "results": results}, indent=2, ensure_ascii=False)
