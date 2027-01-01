import pytest

import api
from demo import demo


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
def test_reject_before_read_or_mutation(c, headers, monkeypatch, tmp_path):
    monkeypatch.setattr(api.pdks, "activate", lambda *_: pytest.fail("PDK modified"))
    project = c.put("/api/new", json=demo).json()
    assert c.get(f"/api/{project}", headers=headers).status_code == 403
    assert c.put("/api/new", json=demo, headers=headers).status_code == 403
    assert (
        c.post("/api/technology/sky130hd/disable", headers=headers).status_code == 403
    )
    assert c.options("/api", headers=headers).status_code == 403
    assert len(list(tmp_path.glob("users/*/*/project.json"))) == 1


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_direct_and_proxied_requests(c, host, monkeypatch, tmp_path):
    for origin in [None, f"http://{host}:8010", f"http://{host}:3000"]:
        headers = {
            "host": f"{host}:8010",
            "cookie": "studio_session=" + c.cookies["studio_session"],
        }
        if origin:
            headers.update({"origin": origin, "sec-fetch-site": "same-origin"})
        created = c.put("/api/new", json=demo, headers=headers)
        assert created.status_code == 200
        assert c.get("/api/" + created.json(), headers=headers).status_code == 200
