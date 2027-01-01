import pytest
from fastapi.testclient import TestClient

import api
from demo import demo

client = TestClient(api.app, base_url="http://127.0.0.1:8010")


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "foreign.example:8010", "x-forwarded-host": "localhost:8010"},
        {"host": "localhost.example:8010"},
        {"host": "127.0.0.1:3000"},
        {"origin": "https://foreign.example"},
        {"origin": "http://localhost:3000.example"},
        {"origin": "http://127.0.0.1:5000"},
        {"origin": "http://localhost:3000/path"},
        {"origin": "null"},
        {"origin": ""},
        {"sec-fetch-site": "cross-site"},
        [("host", "localhost:8010"), ("host", "foreign.example")],
        [("origin", "http://localhost:3000"), ("origin", "https://foreign.example")],
    ],
)
def test_reject_before_read_or_mutation(headers, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "root", tmp_path)
    monkeypatch.setattr(api.pdks, "activate", lambda *_: pytest.fail("PDK modified"))
    project = api.write("new", api.Project(**demo))
    assert client.get(f"/api/{project}", headers=headers).status_code == 403
    assert client.put("/api/new", json=demo, headers=headers).status_code == 403
    assert (
        client.post("/api/technology/sky130hd/disable", headers=headers).status_code
        == 403
    )
    assert client.options("/api", headers=headers).status_code == 403
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_direct_and_proxied_requests(host, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "root", tmp_path)
    for origin in [None, f"http://{host}:8010", f"http://{host}:3000"]:
        headers = {"host": f"{host}:8010"}
        if origin:
            headers.update({"origin": origin, "sec-fetch-site": "same-origin"})
        created = client.put("/api/new", json=demo, headers=headers)
        assert created.status_code == 200
        assert client.get("/api/" + created.json(), headers=headers).status_code == 200
