"""Probe both HTTP boundaries using a disposable store and no real PDKs."""

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection

BASE = Path(__file__).resolve().parents[1]


def request(port, path, *, method="GET", headers=None, data=None, status=200):
    connection = HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        connection.request(
            method,
            path,
            json.dumps(data) if data is not None else None,
            {"Content-Type": "application/json", **(headers or {})},
        )
        response = connection.getresponse()
        body = response.read()
        assert response.status == status, (
            method,
            path,
            port,
            headers,
            response.status,
            body[:140],
        )
        return body
    finally:
        connection.close()


@contextmanager
def server(port, command, env):
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("127.0.0.1", port))
    proc = subprocess.Popen(command, cwd=BASE, env=env, start_new_session=True)
    try:
        until = time.monotonic() + 60
        while proc.poll() is None and time.monotonic() < until:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError(f"Could not start test server on {port}")
        yield
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(20)


def check():
    request(3000, "/")
    for port in (3000, 8010):
        for headers in [
            {"Host": "foreign.invalid", "X-Forwarded-Host": f"localhost:{port}"},
            {"Origin": "https://foreign.invalid"},
            {"Origin": "http://localhost:3010"},
            {"Origin": "null"},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            request(port, "/", headers=headers, status=403)
            request(port, "/api", headers=headers, status=403)
            request(
                port, "/api/new", method="PUT", headers=headers, data={}, status=403
            )
            # Use an unknown kit so a regression can never disable a real one.
            request(
                port,
                "/api/technology/probe/disable",
                method="POST",
                headers=headers,
                status=403,
            )
        index = json.loads(request(port, "/api"))
        assert not index["trustedLocal"]
        project = index["examples"]["Ember-8"]
        assert project["top"] == "ember" and project["tests"] == ["tb.sv"]
        for host in ("localhost", "127.0.0.1"):
            headers = {
                "Host": f"{host}:{port}",
                "Origin": f"http://{host}:{port}",
                "Sec-Fetch-Site": "same-origin",
            }
            key = json.loads(
                request(port, "/api/new", method="PUT", headers=headers, data=project)
            )
            saved = json.loads(request(port, "/api/" + key, headers=headers))
            assert saved["project"]["files"] == project["files"]
    print("Both servers rejected foreign requests and saved local Ember-8 projects.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as store:
        env = dict(os.environ, STORE=store)
        env.pop("TRUSTED_LOCAL", None)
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
        frontend = ["npm", "run", "dev" if "--dev" in sys.argv else "start"]
        with server(8010, backend, env), server(3000, frontend, env):
            check()
