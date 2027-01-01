import time
import pytest
from fastapi.testclient import TestClient
import api
from demo import demo

c = TestClient(api.app, base_url="http://127.0.0.1:8010")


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


def test_passing_console_only_run_is_isolated(tmp_path):
    # A unique file outside the job distinguishes host-data exposure from
    # Docker's own virtual /etc files. No host content goes into the log.
    private = tmp_path / "private.txt"
    private.write_text("private")
    if api.native_worker.mode == "trusted":
        pytest.fail("Run this suite with TRUSTED_LOCAL unset")
    bench = f"""module tb;
        integer fd;
        initial begin
            fd = $fopen("{private}", "r");
            if (fd != 0) $fatal(1, "Unexpected host file access");
            $display("PASS console only");
            $finish;
        end
    endmodule"""
    p = api.Project(**{**demo, "files": {**demo["files"], "tb.sv": bench}})
    result = {"action": "Run"}
    api.native(tmp_path, p, result)
    log = (tmp_path / "log").read_text()
    assert result["status"] == "Passed", log[-1500:]
    assert "PASS console only" in log and "No trace.vcd emitted" in log
    assert not (tmp_path / "trace.vcd").exists()


@pytest.mark.parametrize("behavior", ["error", "symlink", "missing_netlist"])
def test_missing_waveform_does_not_mask_other_failures(behavior, monkeypatch, tmp_path):
    def execute(work, commands, outputs, log):
        if behavior == "error":
            raise ValueError("Testbench exited 1")
        if behavior == "symlink":
            (work / "trace.vcd").symlink_to(tmp_path / "log")

    monkeypatch.setattr(api.native_worker, "execute", execute)
    result = {"action": "Synthesize" if behavior == "missing_netlist" else "Run"}
    api.native(tmp_path, api.Project(**demo), result)
    assert result["status"] == "Failed"


def test_no_implicit_unprotected_fallback(monkeypatch):
    worker = api.native_worker
    monkeypatch.delenv("TRUSTED_LOCAL", raising=False)
    monkeypatch.setattr(worker, "guard_works", lambda: False)
    monkeypatch.setattr(api.isolated, "image_id", lambda _: "")
    assert worker.select()[0] == "unavailable"
    monkeypatch.setattr(api.isolated, "image_id", lambda _: "test-image")
    assert worker.select()[:2] == ("docker", "test-image")


def test_trusted_local_warning_metadata(monkeypatch):
    monkeypatch.setattr(api.native_worker, "mode", "trusted")
    monkeypatch.setattr(api.isolated, "image_id", lambda _: "")
    assert c.get("/api").json()["trustedLocal"] is True
