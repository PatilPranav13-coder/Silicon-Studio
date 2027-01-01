"""Probe both HTTP boundaries using a disposable store and no real PDKs."""

import json
import os
from pathlib import Path
import signal
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection

BASE = Path(__file__).resolve().parents[1]


def request(
    port, path, *, method="GET", headers=None, data=None, status=200, session=None
):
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
            list(headers or {}),
            response.status,
        )
        if session is not None:
            session.update(
                {
                    "Cookie": response.getheader("set-cookie").split(";")[0],
                    "X-Studio-CSRF": json.loads(body)["csrf"],
                }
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
        yield proc
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(20)


def check():
    request(3000, "/")
    for site in ("same-site", "cross-site"):
        link = {
            "Sec-Fetch-Site": site,
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Dest": "document",
        }
        request(3000, "/?from=link", headers=link)
        for port in (3000, 8010):
            request(port, "/api", headers=link, status=403)
            request(port, "/api/auth/session", headers=link, status=403)
            request(port, "/", method="POST", headers=link, status=403)
        for invalid in (
            {"Sec-Fetch-Dest": "iframe"},
            {"Sec-Fetch-Mode": "cors"},
            {"Origin": "https://foreign.invalid"},
            {"Host": "foreign.invalid"},
        ):
            request(3000, "/", headers={**link, **invalid}, status=403)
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
        request(port, "/api", status=401)
        session = {}
        request(
            port,
            "/api/auth/register",
            method="POST",
            data=dict(username="probe" + str(port), password=secrets.token_urlsafe(20)),
            session=session,
        )
        index = json.loads(request(port, "/api", headers=session))
        assert not index["trustedLocal"]
        project = index["examples"]["Ember-8"]
        assert project["top"] == "ember" and project["tests"] == ["tb.sv"]
        for host in ("localhost", "127.0.0.1"):
            headers = {
                **session,
                "Host": f"{host}:{port}",
                "Origin": f"http://{host}:{port}",
                "Sec-Fetch-Site": "same-origin",
            }
            key = json.loads(
                request(port, "/api/new", method="PUT", headers=headers, data=project)
            )
            saved = json.loads(request(port, "/api/" + key, headers=headers))
            assert saved["project"]["files"] == project["files"]
        request(port, "/api/auth/logout", method="POST", headers=session)
        request(port, "/api", headers=session, status=401)
    print("Both servers rejected foreign requests and saved local Ember-8 projects.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as store:
        env = dict(os.environ, STORE=store, STUDIO_SIGNUP="1", STUDIO_MAX_PROJECTS="2")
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
            if "--accounts" in sys.argv:
                subprocess.run(
                    [sys.executable, "accounts_browser.py"],
                    cwd=BASE,
                    env=env,
                    check=True,
                )
