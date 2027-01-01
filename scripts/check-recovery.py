"""Kill only our temporary API after a real compiler starts. Requires the Docker runner."""

import json
import os
from pathlib import Path
import runpy
import secrets
import subprocess
import sys
import tempfile
import time

probe = runpy.run_path(str(Path(__file__).with_name("check-local-access.py")))
server, request = probe["server"], probe["request"]
backend = [
    sys.executable,
    "-m",
    "uvicorn",
    "api:app",
    "--port",
    "8010",
    "--no-proxy-headers",
    "--log-level",
    "warning",
]
headers = {}


def api(path="", data=None, method="GET"):
    return json.loads(
        request(8010, "/api" + path, method=method, headers=headers, data=data)
    )


def wait_for(fn, timeout=180):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        value = fn()
        if value:
            return value
        time.sleep(0.4)
    raise AssertionError("Timed out waiting for the recovery probe")


with tempfile.TemporaryDirectory() as store:
    env = dict(os.environ, STORE=store, STUDIO_SIGNUP="1")
    env.pop("TRUSTED_LOCAL", None)
    with server(8010, backend, env) as proc:
        request(
            8010,
            "/api/auth/register",
            method="POST",
            session=headers,
            data=dict(username="recovery", password=secrets.token_urlsafe(24)),
        )
        catalog = api()
        assert (
            catalog["execution"] == "docker"
        ), "Use the isolated Docker compiler for this check"
        demo = catalog["demo"]
        key = api("/new", demo, "PUT")
        first = api(f"/{key}/Run", demo, "POST")["id"]
        queued = api(f"/{key}/Verify", dict(demo, name="newer edit"), "POST")
        assert queued["status"] == "Queued"

        def running():
            return subprocess.check_output(
                ["docker", "ps", "-q", "--filter", "label=studio.job=" + first]
            ).strip()

        wait_for(running)
        proc.kill()
        proc.wait(10)
    with server(8010, backend, env):

        def status(job):
            return json.loads(api(f"/{key}/{job}/run.json"))["status"]

        assert status(first) == "Interrupted"
        assert not running()
        retry = api(f"/jobs/{key}/{first}/retry", method="POST")
        assert retry["retryOf"] == first
        for job in (queued, retry):
            wait_for(lambda: status(job["id"]) not in ("Running", "Queued"))
            assert status(job["id"]) == "Passed"
        assert api("/" + key)["project"]["name"] == "newer edit"
        assert api("/account/quota")["usage"]["active"] == 0
        print(
            "Recovered the queued Verify job, stopped the previous worker and retried Run without overwriting edits."
        )
