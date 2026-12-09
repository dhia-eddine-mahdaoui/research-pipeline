"""Command line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cache import Cache
from .exa import ExaClient, ExaError
from .pipeline import Pipeline, parse_targets, to_csv, to_json, to_rows
from .summarize import get_summarizer


def build_pipeline(mock: bool, use_cache: bool, summarizer: str, workers: int = 4) -> Pipeline:
    cache = Cache() if use_cache else None
    client = ExaClient.from_env(mock=mock, cache=cache)
    return Pipeline(client, get_summarizer(summarizer), workers=workers)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="research-pipeline", description="Company / market research on the Exa API")
    p.add_argument("--mock", action="store_true", help="use bundled fixtures; no API key or network needed")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--summarizer", choices=["auto", "extractive", "llm"], default="auto")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("companies", help="research companies from a CSV file or inline names")
    c.add_argument("input", help="CSV path (header: company[,url]) or comma-separated names")
    c.add_argument("-o", "--out", default="out/results", help="output path prefix (writes .csv and .json)")
    c.add_argument("--workers", type=int, default=4)

    q = sub.add_parser("question", help="answer a research question with cited sources")
    q.add_argument("text")
    q.add_argument("-o", "--out", help="optional JSON output path")

    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)

    a = p.parse_args(argv)
    try:
        if a.cmd == "serve":
            import os
            import uvicorn
            os.environ["RP_MOCK"] = "1" if a.mock else os.environ.get("RP_MOCK", "")
            os.environ["RP_SUMMARIZER"] = a.summarizer
            uvicorn.run("research_pipeline.web:app", host=a.host, port=a.port)
            return 0
        pipe = build_pipeline(a.mock, not a.no_cache, a.summarizer, getattr(a, "workers", 4))
        if a.cmd == "companies":
            path = Path(a.input)
            text = path.read_text(encoding="utf-8") if path.exists() else a.input.replace(",", "\n")
            targets = parse_targets(text)
            if not targets:
                print("no companies found in input", file=sys.stderr)
                return 2
            results = pipe.run_companies(targets)
            rows = to_rows(results)
            out = Path(a.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.with_suffix(".csv").write_text(to_csv(rows), encoding="utf-8", newline="")
            out.with_suffix(".json").write_text(to_json(results, pipe.client.usage.as_dict()), encoding="utf-8")
            for r in rows:
                print(f"{r['company']:<22} {r['status']:<16} {r['funding_amount']:<8} {r['funding_stage']:<9} hiring={r['hiring_signal']}")
            print(f"\nwrote {out.with_suffix('.csv')} and {out.with_suffix('.json')}")
        else:
            res = pipe.research_question(a.text)
            for i, s_ in enumerate(res["sources"], 1):
                print(f"[{i}] ({s_['found_by']}) {s_['title']}\n    {s_['url']}  {s_['date']}")
            if a.out:
                Path(a.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
        print("usage:", pipe.client.usage.summary())
        return 0
    except (ExaError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
