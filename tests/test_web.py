from fastapi.testclient import TestClient

from research_pipeline import web


def client(monkeypatch):
    monkeypatch.setenv("RP_MOCK", "1")
    return TestClient(web.app)


def test_index_and_health(monkeypatch):
    c = client(monkeypatch)
    assert "mock fixtures" in c.get("/").text
    assert c.get("/health").json() == {"ok": True}


def test_run_and_export(monkeypatch):
    c = client(monkeypatch)
    r = c.post("/run", data={"kind": "companies", "text": "Northwind Robotics\nLumen Grid"})
    assert r.status_code == 200 and "Halden Ventures" in r.text
    run_id = r.text.split("/export/")[1].split(".csv")[0]
    assert "Northwind Robotics" in c.get(f"/export/{run_id}.csv").text
    assert c.get(f"/export/{run_id}.json").json()["usage"]["requests"] > 0
    assert c.get("/export/nope.csv").status_code == 404


def test_question_mode(monkeypatch):
    r = client(monkeypatch).post("/run", data={"kind": "question", "text": "evaluate search APIs"})
    assert "buyer" in r.text


def test_html_is_escaped(monkeypatch):
    r = client(monkeypatch).post("/run", data={"kind": "companies", "text": "<script>alert(1)</script>"})
    assert "<script>alert" not in r.text
