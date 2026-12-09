# research-pipeline

Company and market research on the [Exa](https://exa.ai) search API. Give it a list of companies or a research question and get back a structured table where every value links to its source.

![Web UI](docs/ui.png)

## Features

- **Company research**: product, funding (amount, stage, lead investor), hiring signal, recent news and similar companies for each company in a list.
- **Research questions**: neural and keyword search merged and de-duplicated, with highlights per source.
- **Citations on every field**: values are extracted from retrieved pages and keep their URL, title, date and quote. Missing data stays empty instead of guessed.
- **Cost control**: SQLite cache (24h TTL), retries with exponential backoff, and a per-run counter of API calls, cache hits and estimated spend.
- **Exports** to CSV and JSON.
- **Optional LLM summary** through any OpenAI-compatible endpoint, fed only the extracted facts.
- Web UI (FastAPI + htmx) and CLI. A `--mock` mode runs fully offline on bundled sample data.

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/dhia-eddine-mahdaoui/research-pipeline.git
cd research-pipeline
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Usage

**Try it offline**

```bash
research-pipeline --mock companies examples/companies.csv -o out/demo
research-pipeline --mock question "how do teams evaluate search APIs for agents"
research-pipeline --mock serve      # web UI at http://127.0.0.1:8000
```

**With the Exa API**

```bash
export EXA_API_KEY=...              # PowerShell: $env:EXA_API_KEY="..."
research-pipeline companies examples/companies.csv -o out/run
research-pipeline serve
```

Input is a CSV with a `company` column and an optional `url` column, or plain company names one per line.

**Configuration**

| Variable | Purpose |
| --- | --- |
| `EXA_API_KEY` | Exa API key (live mode) |
| `RP_SUMMARIZER` | `auto` (default: LLM if configured, else extractive), `extractive` or `llm` |
| `OPENAI_API_KEY`, `LLM_MODEL`, `OPENAI_BASE_URL` | LLM summary endpoint |

## Tests

```bash
pytest
```

## Project layout

```
src/research_pipeline/
  exa.py        Exa client: search, findSimilar, contents, retry/backoff
  cache.py      SQLite response cache
  usage.py      call, cache-hit and cost accounting
  extract.py    field extractors with per-field citations
  summarize.py  extractive and LLM summarisers
  pipeline.py   concurrent per-company runs, CSV/JSON output
  cli.py        command line
  web.py        FastAPI + htmx UI
```
