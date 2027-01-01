"""Protection checks that also run on machines without cgroup delegation."""

import json
import subprocess
import pytest
from fastapi import Request

from deployment import Deployment
import local_access
import native_worker
import worker_limits


def config(**changes):
    return Deployment.read(
        dict(
            {
                "STUDIO_MODE": "production",
                "STUDIO_ORIGIN": "https://studio.test:8443",
                "STUDIO_SOCKET": "/run/api/studio.sock",
                "STORE": "/srv/studio",
            },
            **changes,
        )
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"STUDIO_MODE": "prod"},
        {"STUDIO_MODE": "local"},
        {"STORE": "."},
        {"STUDIO_ORIGIN": "http://studio.test"},
        {"STUDIO_ORIGIN": "https://studio.test/"},
        {"STUDIO_ORIGIN": "https://invalid@studio.test"},
        {"STUDIO_ORIGIN": "https://studio.test:443"},
        {"STUDIO_ORIGIN": "https://studio.test:0"},
        {"STUDIO_ORIGIN": "https://studio.test;"},
        {"STUDIO_SOCKET": "../a.sock"},
        {"STUDIO_SIGNUP": "1"},
        {"TRUSTED_LOCAL": "1"},
    ],
)
def test_reject_unsafe_production(bad):
    with pytest.raises(ValueError):
        config(**bad)


def test_public_boundary_requires_gateway_and_origin(monkeypatch):
    prod = config()
    monkeypatch.setattr(local_access, "production", prod)

    def allowed(
        method="POST",
        server=(prod.socket, None),
        origin=prod.origin,
        proto="https",
        host=prod.authority,
    ):
        headers = [(b"host", host.encode()), (b"x-forwarded-proto", proto.encode())]
        if origin:
            headers.append((b"origin", origin.encode()))
        return local_access.allowed(
            Request(dict(type="http", method=method, headers=headers, server=server))
        )

    assert allowed() and allowed(method="GET", origin=None)
    assert not allowed(origin=None)
    assert not allowed(origin="https://foreign.test")
    assert not allowed(server=("127.0.0.1", 8010))
    assert not allowed(server=("/run/other.sock", None))
    assert not allowed(proto="http")
    assert not allowed(host="localhost:8010")


def test_private_paths(tmp_path):
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    socket = tmp_path / "gateway"
    socket.mkdir(mode=0o750)
    prod = config(STUDIO_SOCKET=str(socket / "app.sock"), STORE=str(store))
    prod.check_paths(store)
    store.chmod(0o755)
    with pytest.raises(RuntimeError):
        prod.check_paths(store)
    store.chmod(0o700)
    socket.chmod(0o777)
    with pytest.raises(RuntimeError):
        prod.check_paths(store)


def test_no_production_fallback(monkeypatch):
    monkeypatch.setattr(native_worker, "production", config())
    monkeypatch.setattr(
        native_worker, "guard_works", lambda: pytest.fail("host compiler chosen")
    )
    monkeypatch.setattr(native_worker.isolated, "image_id", lambda name: "")
    assert native_worker.select()[0] == "unavailable"
    monkeypatch.setattr(native_worker, "mode", "landlock")
    with pytest.raises(RuntimeError):
        native_worker.preflight()


@pytest.mark.parametrize(
    "key",
    [
        "MemoryLimit",
        "SwapLimit",
        "CpuCfsQuota",
        "CpuCfsPeriod",
        "PidsLimit",
        "CgroupVersion",
        "CgroupDriver",
    ],
)
def test_missing_controller_fails_closed(key, monkeypatch):
    info = dict(
        CgroupVersion="2",
        CgroupDriver="systemd",
        MemoryLimit=True,
        SwapLimit=True,
        CpuCfsQuota=True,
        CpuCfsPeriod=True,
        PidsLimit=True,
    )
    monkeypatch.setattr(worker_limits, "production", config())
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: json.dumps(info))
    assert worker_limits.enabled.__wrapped__()
    info[key] = False if "Limit" in key or key.startswith("Cpu") else "none"
    with pytest.raises(RuntimeError):
        worker_limits.enabled.__wrapped__()


def test_runtime_verification(tmp_path):
    limits = worker_limits.profile(compiled=True)
    flags = limits.flags()
    assert flags[flags.index("--memory") + 1] == flags[flags.index("--memory-swap") + 1]
    assert "--cgroupns=private" in flags
    expected = {
        "cpu.max": f"{limits.cpus*100000} 100000",
        "memory.max": str(limits.memory_mb * 1024**2),
        "memory.swap.max": "0",
        "pids.max": str(limits.pids),
    }
    for name, value in expected.items():
        (tmp_path / name).write_text(value + "\n")
    script = limits.verify().replace("/sys/fs/cgroup", str(tmp_path)) + "echo started"

    def run():
        return subprocess.run(["/bin/sh", "-ec", script], capture_output=True)

    assert run().stdout == b"started\n"
    for name, value in expected.items():
        (tmp_path / name).write_text("max\n")
        result = run()
        assert result.returncode == 125 and result.stdout == b""
        (tmp_path / name).write_text(value + "\n")


def test_invalid_budget(monkeypatch):
    monkeypatch.setenv("STUDIO_WORKER_CPUS", "0")
    with pytest.raises(ValueError):
        worker_limits.profile()
