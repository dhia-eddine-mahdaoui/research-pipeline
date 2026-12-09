"""Regenerates src/research_pipeline/fixtures/*.json.

The companies are fictional and the payloads are synthetic, shaped like Exa
/search and /findSimilar responses. To record real ones, run the pipeline with a
live key and copy responses into the same structure.
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "research_pipeline" / "fixtures"


def res(title, url, date, text, highlights=None):
    return {"title": title, "url": url, "publishedDate": date, "text": text, "highlights": highlights or [text.split(". ")[0] + "."]}


def company(name, domain, product, funding, jobs, news, similar):
    d = f"https://{domain}"
    return {
        "name": name, "domain": domain,
        "facets": {
            "product": {"results": [res(f"{name} | {product[0]}", d, "2026-03-01T00:00:00.000Z", product[1])],
                        "costDollars": {"total": 0.005}},
            "funding": {"results": [res(t, u, dt, tx) for t, u, dt, tx in funding], "costDollars": {"total": 0.005}},
            "hiring": {"results": [res(t, u, dt, tx) for t, u, dt, tx in jobs], "costDollars": {"total": 0.005}},
            "news": {"results": [res(t, u, dt, tx) for t, u, dt, tx in news], "costDollars": {"total": 0.005}},
        },
        "similar": {"results": [res(t, u, "2026-01-01T00:00:00.000Z", tx) for t, u, tx in similar], "costDollars": {"total": 0.005}},
    }


companies = {
    "northwind": company(
        "Northwind Robotics", "northwind-robotics.example",
        ("Autonomous pallet movers for warehouses",
         "Northwind Robotics builds autonomous pallet movers for mid-size warehouses. Its fleet software plans routes across mixed human and robot traffic."),
        [("Northwind Robotics raises $42 million Series B", "https://news.example/northwind-series-b", "2026-02-10T00:00:00.000Z",
          "Northwind Robotics raised $42 million in a Series B round led by Halden Ventures. The company will expand its fleet software team.")],
        [("Robotics Software Engineer - Northwind Robotics", "https://jobs.ashbyhq.com/northwind/1", "2026-04-02T00:00:00.000Z",
          "Northwind Robotics is hiring. We have 14 open roles across engineering and field deployment."),
         ("Field Deployment Engineer - Northwind Robotics", "https://jobs.ashbyhq.com/northwind/2", "2026-04-05T00:00:00.000Z",
          "Join our team deploying robot fleets at customer sites in the UK and Germany.")],
        [("Northwind Robotics opens UK depot", "https://news.example/northwind-uk", "2026-05-12T00:00:00.000Z",
          "Northwind Robotics opened a depot near Reading to support European customers."),
         ("Northwind Robotics partners with a major 3PL", "https://news.example/northwind-3pl", "2026-03-20T00:00:00.000Z",
          "Northwind Robotics signed a multi-site agreement with a third-party logistics provider.")],
        [("Dockline Automation - warehouse AMRs", "https://dockline.example", "Dockline sells autonomous mobile robots for docks."),
         ("Palletwise", "https://palletwise.example", "Palletwise offers robotic pallet handling.")]),
    "lumen": company(
        "Lumen Grid", "lumengrid.example",
        ("Forecasting software for distribution grids",
         "Lumen Grid provides forecasting and congestion software for electricity distribution network operators. It ingests smart-meter and weather data."),
        [("Lumen Grid closes seed round", "https://news.example/lumen-seed", "2025-11-18T00:00:00.000Z",
          "Lumen Grid secured $6.5 million in seed funding led by Fenwick Climate Capital to grow its utility pilots.")],
        [("Careers - Lumen Grid", "https://lumengrid.example/careers", "2026-04-01T00:00:00.000Z",
          "Lumen Grid is a small team. We're hiring a founding data engineer.")],
        [("Lumen Grid wins grid-flex pilot with regional operator", "https://news.example/lumen-pilot", "2026-04-22T00:00:00.000Z",
          "Lumen Grid will forecast feeder congestion for a regional distribution operator in a 12-month pilot.")],
        [("Voltmesh", "https://voltmesh.example", "Voltmesh does grid analytics.")]),
    "tessellate": company(
        "Tessellate Health", "tessellate-health.example",
        ("Clinical trial matching for hospitals",
         "Tessellate Health matches patients to clinical trials using structured record data. Hospitals integrate it with their existing EHR."),
        [("Tessellate Health announces $18 million Series A", "https://news.example/tessellate-a", "2026-01-27T00:00:00.000Z",
          "Tessellate Health announced an $18 million Series A led by Orchard Bio Partners.")],
        [], [],
        [("Trialmatch Labs", "https://trialmatch.example", "Trialmatch Labs automates trial enrolment.")]),
}

question = {
    "neural": {"results": [
        res("How AI teams evaluate retrieval quality", "https://blog.example/eval-retrieval", "2026-03-14T00:00:00.000Z",
            "Teams evaluate retrieval with labelled query sets and recall@k. Freshness and source diversity matter for agentic search."),
        res("Search APIs for agents: a buyer's guide", "https://guide.example/search-apis", "2026-02-02T00:00:00.000Z",
            "Agent builders compare latency, content extraction and freshness. Neural search handles vague intent better than keywords.")],
        "costDollars": {"total": 0.005}},
    "keyword": {"results": [
        res("Search APIs for agents: a buyer's guide", "https://guide.example/search-apis", "2026-02-02T00:00:00.000Z",
            "Agent builders compare latency, content extraction and freshness."),
        res("recall@k explained", "https://docs.example/recall-at-k", "2025-12-01T00:00:00.000Z",
            "Recall@k measures how many relevant documents appear in the top k results.")],
        "costDollars": {"total": 0.005}},
}

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "companies.json").write_text(json.dumps(companies, indent=1), encoding="utf-8")
(OUT / "question.json").write_text(json.dumps(question, indent=1), encoding="utf-8")
print("fixtures written to", OUT)
