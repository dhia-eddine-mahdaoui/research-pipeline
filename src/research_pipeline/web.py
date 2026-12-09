"""FastAPI + htmx web UI."""
from __future__ import annotations

import html
import os
import uuid

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from .cache import Cache
from .exa import ExaClient, ExaError
from .pipeline import COLUMNS, Pipeline, parse_targets, to_csv, to_json, to_rows
from .summarize import get_summarizer

app = FastAPI(title="Research pipeline")
RUNS: dict[str, dict] = {}
_cache: Cache | None = None

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Research pipeline</title>
<script src="https://unpkg.com/htmx.org@1.9.12"></script>
<style>*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1b1f29;background:#f5f6f8}
header{background:#111827;color:#fff;padding:18px 32px;display:flex;align-items:center;justify-content:space-between}
header h1{margin:0;font-size:19px}main{max-width:1440px;margin:0 auto;padding:24px 32px}
.panel{background:#fff;border:1px solid #e3e6ec;border-radius:10px;padding:18px 20px;margin-bottom:18px}
.opts label{margin-right:18px}textarea{width:100%;height:6.5rem;font:13px ui-monospace,Consolas,monospace;margin:10px 0;padding:10px;border:1px solid #d6dae2;border-radius:8px}
button{background:#2563eb;color:#fff;border:0;border-radius:7px;padding:8px 18px;font:inherit;cursor:pointer}
.badge{background:#1f2937;border:1px solid #374151;padding:3px 10px;border-radius:12px;font-size:12px;color:#cbd5e1}
.muted{color:#6b7280}#out{overflow-x:auto}#out>p{margin:0 0 10px}#out>p a{margin-right:4px}
table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e3e6ec;border-radius:10px;overflow:hidden}
td,th{border-bottom:1px solid #eceef2;padding:10px;vertical-align:top;font-size:13px;text-align:left}
th{background:#f9fafb;color:#6b7280;font-weight:600;font-size:12px;white-space:nowrap}
td:first-child{font-weight:600}th{white-space:normal}td{padding:10px 8px}
td a{color:#2563eb;text-decoration:none}
.htmx-indicator{opacity:0}.htmx-request .htmx-indicator,.htmx-request.htmx-indicator{opacity:1}</style></head><body>
<header><h1>Research pipeline</h1><span class="badge">{mode}</span></header><main>
<form class="panel" hx-post="/run" hx-target="#out" hx-indicator="#spin">
<div class="opts"><label><input type="radio" name="kind" value="companies" checked> Companies (one per line, or CSV with a <code>company</code> header)</label>
<label><input type="radio" name="kind" value="question"> Research question</label></div>
<textarea name="text" placeholder="Northwind Robotics&#10;Lumen Grid">Northwind Robotics
Lumen Grid
Tessellate Health</textarea>
<button>Run research</button> <span id="spin" class="htmx-indicator muted">running...</span></form>
<div id="out"></div></main></body></html>"""


def _pipeline() -> Pipeline:
    global _cache
    mock = bool(os.environ.get("RP_MOCK")) or not os.environ.get("EXA_API_KEY")
    if not mock and _cache is None:
        _cache = Cache()
    client = ExaClient.from_env(mock=mock, cache=_cache if not mock else None)
    return Pipeline(client, get_summarizer(os.environ.get("RP_SUMMARIZER", "auto")))


def _e(s) -> str:
    return html.escape(str(s))


@app.get("/", response_class=HTMLResponse)
def index():
    mock = bool(os.environ.get("RP_MOCK")) or not os.environ.get("EXA_API_KEY")
    return PAGE.replace("{mode}", "mock fixtures (no EXA_API_KEY)" if mock else "live Exa API")


@app.post("/run", response_class=HTMLResponse)
def run(kind: str = Form("companies"), text: str = Form("")):
    pipe = _pipeline()
    run_id = uuid.uuid4().hex[:8]
    try:
        if kind == "question":
            res = pipe.research_question(text.strip())
            RUNS[run_id] = {"kind": kind, "data": res, "usage": pipe.client.usage.as_dict()}
            body = "".join(
                f"<tr><td>{_e(s['found_by'])}</td><td><a href='{_e(s['url'])}' target=_blank rel=noopener>{_e(s['title'])}</a></td>"
                f"<td>{_e(s['date'])}</td><td>{_e(' '.join(s['highlights']))}</td></tr>" for s in res["sources"])
            table = f"<table><tr><th>Found by</th><th>Source</th><th>Date</th><th>Highlights</th></tr>{body}</table>"
        else:
            targets = parse_targets(text)
            if not targets:
                return HTMLResponse("<p>Enter at least one company.</p>")
            results = pipe.run_companies(targets)
            rows = to_rows(results)
            RUNS[run_id] = {"kind": kind, "data": results, "rows": rows, "usage": pipe.client.usage.as_dict()}
            head = "".join(f"<th>{_e(c)}</th>" for c in COLUMNS if c != "status")
            body = ""
            for r in rows:
                cells = ""
                for c in COLUMNS:
                    if c == "status":
                        continue
                    v = r[c]
                    if c == "sources":
                        v = " ".join(f"<a href='{_e(u)}' target=_blank rel=noopener>[{i}]</a>" for i, u in enumerate(str(v).split(), 1) if u)
                    else:
                        v = _e(v)
                    cells += f"<td>{v}</td>"
                body += f"<tr>{cells}</tr>"
            table = f"<table><tr>{head}</tr>{body}</table>"
    except ExaError as e:
        return HTMLResponse(f"<p>Error: {_e(e)}</p>", status_code=502)
    u = RUNS[run_id]["usage"]
    links = (f"<p><a href='/export/{run_id}.csv'>CSV</a> &middot; <a href='/export/{run_id}.json'>JSON</a> &middot; "
             f"<span class='muted'>{u['requests']} API calls, {u['cache_hits']} cache hits, ~${u['cost_usd']}</span></p>")
    return HTMLResponse(links + table)


@app.get("/export/{run_id}.{fmt}")
def export(run_id: str, fmt: str):
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "unknown run")
    if fmt == "json":
        return JSONResponse({"usage": run["usage"], "results": run["data"]})
    if fmt == "csv" and run["kind"] == "companies":
        return PlainTextResponse(to_csv(run["rows"]), media_type="text/csv",
                                 headers={"Content-Disposition": f"attachment; filename=research-{run_id}.csv"})
    raise HTTPException(400, "unsupported format")


@app.get("/health")
def health():
    return {"ok": True}
