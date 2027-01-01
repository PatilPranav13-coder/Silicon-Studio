import time
import pytest
from fastapi.testclient import TestClient
import api
from demo import demo

c = TestClient(api.app)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "root", tmp_path)
    return c.put("/api/new", json=demo).json()


def test_roundtrip(project):
    assert c.get("/api/" + project).json()["project"]["files"] == demo["files"]
    assert c.post("/api/" + project + "/shell", json=demo).status_code == 400
    for f in [{"../x.v": ""}, {"x.v": " " * 256001}]:
        assert c.put("/api/new", json=dict(demo, files=f, tests=[])).status_code == 422


@pytest.mark.parametrize(
    "action,invalid",
    [("Run", False), ("Verify", True), ("Synthesize", False), ("Synthesize", True)],
)
def test_flow(project, action, invalid):
    data = (
        demo
        if not invalid
        else dict(demo, files={**demo["files"], "counter.v": "module broken ("})
    )
    job = c.post("/api/" + project + "/" + action, json=data).json()["id"]
    for _ in range(500):
        run = c.get("/api/" + project).json()["runs"][0]
        if run["status"] != "Running":
            break
        time.sleep(0.25)
    path = f"/api/{project}/{job}/"
    assert run["status"] == ("Failed" if invalid else "Passed"), c.get(
        path + "log"
    ).json()[-500:]
    other = c.put("/api/new", json=demo).json()
    assert c.get(f"/api/{other}/{job}/log").status_code == 404
    if invalid:
        assert "error" in c.get(path + "log").json().lower()
    elif action == "Run":
        v = c.get(path + "trace.vcd").json()
        assert "count" in v and "b1000" in v and "b1111" in v
    else:
        assert "module counter" in c.get(path + "netlist.v").json()
        assert "counter" in c.get(path + "rtl.json").json()


def test_verify_checks_testbench(tmp_path):
    p = api.Project(**demo)
    commands = api.commands("Verify", p)
    assert "tb.sv" not in commands[0] and "tb.sv" in commands[1]
    p.tests = []
    with pytest.raises(ValueError, match="testbench"):
        api.commands("Run", p)


def test_clock_inputs():
    for config in [{"clock": "bad port"}, {"period": 0}, {"period": -1}]:
        assert c.put("/api/new", json={**demo, **config}).status_code == 422


def test_missing_library(tmp_path, monkeypatch):
    monkeypatch.setattr(api.technology, "LIBRARY", tmp_path / "missing.lib")
    assert "Missing" in api.technology.validate(api.env)
    api.technology.LIBRARY.write_text("invalid")
    assert "revision" in api.technology.validate(api.env)


def test_canvas_validation():
    pin = dict(id="in0", kind="Input", x=20, y=10, pins=[])
    out = dict(id="out0", kind="Output", x=160, y=10, pins=["in0"])
    assert len(api.Project(**demo, schematic=[pin, out]).schematic) == 2
    for nodes in [[pin, pin], [out], [dict(pin, pins=["in0"])]]:
        assert c.put("/api/new", json={**demo, "schematic": nodes}).status_code == 422


def test_incomplete_timing_report():
    with pytest.raises(ValueError):
        api.technology.metrics("No paths found", api.Project(**demo))
