import requests

from research_pipeline.cache import Cache
from research_pipeline.exa import ExaClient, ExaError, MockTransport
from research_pipeline.pipeline import Pipeline, Target, parse_targets, to_csv, to_json, to_rows
from research_pipeline.summarize import ExtractiveSummarizer, LLMSummarizer
from research_pipeline import extract as ex


def make_pipeline(cache=None):
    return Pipeline(ExaClient(MockTransport(), cache=cache, backoff_base=0), ExtractiveSummarizer())


def test_parse_targets_csv_and_lines():
    t = parse_targets("company,url\nAcme,https://acme.com\nBeta,")
    assert [(x.name, x.url) for x in t] == [("Acme", "https://acme.com"), ("Beta", None)]
    t = parse_targets("Acme\nBeta, https://beta.io\n")
    assert t[1].url == "https://beta.io"
    assert parse_targets("  ") == []


def test_pipeline_extracts_cited_fields():
    res = make_pipeline().research_company(Target("Northwind Robotics"))
    f = res["fields"]
    assert res["status"] == "ok"
    assert f["funding"]["value"]["stage"] == "Series B"
    assert f["funding"]["value"]["lead_investor"] == "Halden Ventures"
    assert f["funding"]["value"]["amount_usd"] == 42_000_000
    assert f["funding"]["citations"][0]["url"].startswith("https://news.example")
    assert f["hiring"]["value"]["signal"] == "strong"
    assert f["news"]["value"][0]["date"] >= f["news"]["value"][1]["date"]
    assert f["similar"]["value"]
    assert "Series B" in res["summary"]


def test_missing_fields_and_unknown_company():
    res = make_pipeline().research_company(Target("Tessellate Health"))
    assert res["fields"]["hiring"]["value"] is None
    assert res["fields"]["funding"]["value"]["amount_text"] == "$18 million"
    unknown = make_pipeline().research_company(Target("Unknown Widgets Ltd"))
    assert unknown["status"] == "no sources found"


def test_rows_csv_json_export():
    pipe = make_pipeline()
    results = pipe.run_companies([Target("Northwind Robotics"), Target("Lumen Grid")])
    rows = to_rows(results)
    csv_text = to_csv(rows)
    assert csv_text.splitlines()[0].startswith("company,domain,product")
    assert "Halden Ventures" in csv_text and "https://news.example/northwind-series-b" in csv_text
    assert '"requests"' in to_json(results, pipe.client.usage.as_dict())


def test_question_mode_merges_neural_and_keyword():
    out = make_pipeline().research_question("how do teams evaluate search APIs")
    urls = [s["url"] for s in out["sources"]]
    assert len(urls) == len(set(urls)) == 3
    assert {s["found_by"] for s in out["sources"]} == {"neural", "keyword"}


def test_cache_avoids_second_call_and_counts_usage():
    cache = Cache(":memory:")
    c = ExaClient(MockTransport(), cache=cache, backoff_base=0)
    c.search("Lumen Grid company")
    c.search("Lumen Grid company")
    assert c.usage.requests == 1 and c.usage.cache_hits == 1
    assert c.usage.cost_usd == 0.005


class Flaky:
    def __init__(self, statuses, headers=None):
        self.statuses, self.headers, self.calls = list(statuses), headers or {}, 0

    def post(self, endpoint, payload):
        self.calls += 1
        s = self.statuses.pop(0)

        class R:
            status_code, text = s, "x"
            headers = self_headers = {}

            def json(_):
                return {"results": []}
        R.headers = self.headers
        return R()


def test_backoff_retries_on_429_and_honours_retry_after():
    sleeps = []
    t = Flaky([429, 503, 200], headers={"Retry-After": "2"})
    c = ExaClient(t, sleep=sleeps.append)
    assert c.search("q") == []
    assert t.calls == 3 and c.usage.retries == 2 and sleeps == [2.0, 2.0]


def test_gives_up_after_max_retries_and_fails_fast_on_4xx():
    c = ExaClient(Flaky([429] * 3), max_retries=2, sleep=lambda s: None)
    try:
        c.search("q")
        assert False
    except ExaError:
        pass
    t = Flaky([401])
    try:
        ExaClient(t, sleep=lambda s: None).search("q")
        assert False
    except ExaError:
        assert t.calls == 1


def test_network_errors_are_retried():
    class Down:
        n = 0

        def post(self, e, p):
            Down.n += 1
            raise requests.ConnectionError("boom")
    try:
        ExaClient(Down(), max_retries=2, sleep=lambda s: None).search("q")
    except ExaError:
        assert Down.n == 3


def test_llm_summarizer_falls_back_on_failure():
    def boom(prompt):
        raise RuntimeError("no network")
    fields = {"product": "Makes robots.", "funding": None, "hiring": None, "news": None}
    assert LLMSummarizer(boom).summarize("X", fields) == "Makes robots."
    assert LLMSummarizer(lambda p: " brief ").summarize("X", fields) == "brief"


def test_extractors_ignore_unrelated_results():
    other = [{"title": "Other Co raises $5 million seed", "url": "https://x.com", "text": "Other Co raised $5 million seed."}]
    assert ex.extract_funding(other, "Acme")["value"] is None
