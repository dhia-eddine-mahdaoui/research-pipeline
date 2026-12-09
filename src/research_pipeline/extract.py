"""Rule-based field extraction from search results. Every value carries citations."""
from __future__ import annotations

import re
from urllib.parse import urlparse

JOB_HOSTS = ("ashbyhq.com", "greenhouse.io", "lever.co", "workable.com", "workday", "smartrecruiters.com", "bamboohr.com")
MONEY_RE = re.compile(r"\$\s?(\d+(?:[.,]\d+)?)\s?(billion|million|bn|mn|[MBK])\b", re.I)
STAGE_RE = re.compile(r"\b(pre-seed|seed|series\s+[A-H]\b|growth round)", re.I)
LED_RE = re.compile(r"led by ([A-Z][\w&.\-]*(?: [A-Z][\w&.\-]*){0,3})")
FUNDING_WORDS = re.compile(r"\b(rais(?:ed|es|ing)|secur(?:ed|es)|clos(?:ed|es)|funding|round|investment|series\s+[A-H]|seed)\b", re.I)
ROLES_RE = re.compile(r"(\d+)\s+(?:open\s+)?(?:roles|positions|jobs|openings)", re.I)
HIRING_PHRASES = re.compile(r"(we(?:'|’)re hiring|we are hiring|join our team|open (?:roles|positions)|now hiring)", re.I)


def domain_of(url: str) -> str:
    host = urlparse(url if "//" in url else f"//{url}").netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text or "")) if s.strip()]


def _mentions(res: dict, name: str) -> bool:
    blob = f"{res.get('title','')} {res.get('text','')} {' '.join(res.get('highlights') or [])}".lower()
    return name.lower() in blob


def _cite(res: dict, quote: str = "") -> dict:
    return {"url": res.get("url", ""), "title": res.get("title", ""), "date": (res.get("publishedDate") or "")[:10],
            "quote": quote[:240]}


def _amount_usd(m: re.Match) -> float:
    n = float(m.group(1).replace(",", ""))
    unit = m.group(2).lower()
    return n * {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "k": 1e3}[unit]


def extract_funding(results: list[dict], name: str) -> dict:
    best = None
    for res in results:
        if not _mentions(res, name):
            continue
        for s in _sentences(res.get("text", "")) + [h for h in res.get("highlights") or []]:
            m = MONEY_RE.search(s)
            if m and FUNDING_WORDS.search(s):
                score = 1 + (name.lower() in s.lower()) + bool(STAGE_RE.search(s)) + bool(LED_RE.search(s))
                if not best or score > best[0]:
                    best = (score, s, m, res)
    if not best:
        return {"value": None, "citations": []}
    _, s, m, res = best
    stage = STAGE_RE.search(s)
    led = LED_RE.search(s)
    return {"value": {"amount_usd": _amount_usd(m), "amount_text": f"${m.group(1)} {m.group(2).lower() if len(m.group(2)) > 1 else m.group(2).upper()}",
                      "stage": stage.group(1).title() if stage else None,
                      "lead_investor": led.group(1).rstrip(".,") if led else None},
            "citations": [_cite(res, s)]}


def extract_hiring(results: list[dict], name: str) -> dict:
    roles, cites, count_hint, phrase = [], [], None, False
    for res in results:
        host = domain_of(res.get("url", ""))
        on_board = any(h in host for h in JOB_HOSTS) or "/careers" in res.get("url", "") or "/jobs" in res.get("url", "")
        if not (on_board or _mentions(res, name)):
            continue
        text = f"{res.get('title','')} {res.get('text','')}"
        m = ROLES_RE.search(text)
        if m:
            count_hint = max(count_hint or 0, int(m.group(1)))
        if HIRING_PHRASES.search(text):
            phrase = True
        if on_board:
            title = re.sub(r"\s+[-|@].*$", "", res.get("title", "")).strip()
            if title and title not in roles:
                roles.append(title)
        if on_board or m or HIRING_PHRASES.search(text):
            cites.append(_cite(res, (m.group(0) if m else res.get("title", ""))))
    if not cites:
        return {"value": None, "citations": []}
    strength = "strong" if (len(roles) >= 2 or (count_hint or 0) >= 5) else "some"
    return {"value": {"signal": strength, "open_roles_hint": count_hint or (len(roles) or None),
                      "roles": roles[:6], "careers_page_found": bool(roles) or phrase},
            "citations": cites[:4]}


def extract_news(results: list[dict], name: str, limit: int = 3) -> dict:
    items = [r for r in results if _mentions(r, name)]
    items.sort(key=lambda r: r.get("publishedDate") or "", reverse=True)
    items = items[:limit]
    return {"value": [{"title": r.get("title", ""), "date": (r.get("publishedDate") or "")[:10], "url": r.get("url", "")}
                      for r in items] or None,
            "citations": [_cite(r, (r.get("highlights") or [""])[0]) for r in items]}


def extract_product(results: list[dict], name: str, known_domain: str | None = None) -> dict:
    cands = [r for r in results if _mentions(r, name)]
    if not cands:
        return {"value": None, "citations": [], "domain": known_domain}
    cands.sort(key=lambda r: (domain_of(r.get("url", "")) != (known_domain or ""), 0))
    top = cands[0]
    sents = (top.get("highlights") or []) or _sentences(top.get("text", ""))[:2]
    desc = " ".join(s.strip() for s in sents[:2])
    return {"value": desc[:400] or None, "citations": [_cite(top, desc)], "domain": known_domain or domain_of(top.get("url", ""))}


def extract_similar(results: list[dict], own_domain: str | None, limit: int = 5) -> dict:
    out, seen = [], set()
    for r in results:
        d = domain_of(r.get("url", ""))
        if not d or d == own_domain or d in seen:
            continue
        seen.add(d)
        out.append({"name": (r.get("title") or d).split(" - ")[0].split(" | ")[0], "url": r.get("url", "")})
    return {"value": out[:limit] or None, "citations": [_cite(r) for r in results[:limit]]}
