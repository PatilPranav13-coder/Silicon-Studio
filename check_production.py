"""Run the released HTTPS site, concurrent jobs and real cgroups on a disposable store."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import ssl
import subprocess as sp
import sys
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright, expect

from accounts import Accounts, Credentials, exclusive_store
from browser_login import sign_in
from demo import demo
import isolated
import worker_limits

USERS = 8
BASE = Path(__file__).resolve().parent
NGINX = os.environ.get("NGINX_BIN", "nginx")


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def service(cmd, env, ready):
    process = sp.Popen(cmd, env=env, cwd=BASE)
    try:
        until = time.monotonic() + 90
        while process.poll() is None and time.monotonic() < until:
            if ready():
                yield
                return
            time.sleep(0.1)
        raise RuntimeError(f"Service did not start: {cmd[0]}")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(45)
            except sp.TimeoutExpired:
                process.kill()
                process.wait()


class Client:
    def __init__(self, tls, context):
        self.origin = f"https://127.0.0.1:{tls}"
        self.conn = http.client.HTTPSConnection(
            "127.0.0.1", tls, context=context, timeout=40
        )
        self.headers = {"Origin": self.origin, "Content-Type": "application/json"}
        self.count = 0
        self.retries = 0

    def request(self, method, path, body=None, status=200, headers=None):
        self.conn.request(
            method,
            path,
            json.dumps(body) if body is not None else None,
            {**self.headers, **(headers or {})},
        )
        response = self.conn.getresponse()
        data = response.read()
        self.count += 1
        assert response.status == status, (
            method,
            path,
            response.status,
            status,
            data[:120] if response.status >= 400 else "",
        )
        return data, response

    def api(self, method, path, body=None, status=200):
        data, r = self.request(method, "/api" + path, body, status)
        assert "no-store" in r.headers["cache-control"]
        return json.loads(data)

    def login(self, account):
        data, r = self.request("POST", "/api/auth/login", account)
        cookie = r.headers["set-cookie"]
        assert cookie.startswith("__Host-studio_session=")
        assert all(
            v in cookie.lower()
            for v in ("; secure", "httponly", "path=/;", "samesite=strict")
        )
        self.headers.update(
            Cookie=cookie.split(";")[0], **{"X-Studio-CSRF": json.loads(data)["csrf"]}
        )
        self.request("PUT", "/api/new", demo, 403, {"X-Studio-CSRF": "stale"})
        self.key = self.api("PUT", "/new", dict(demo, name=account["username"]))

    def submit(self):
        # Retry only an explicit queue rejection. Never replay an ambiguous POST.
        until = time.monotonic() + 180
        while time.monotonic() < until:
            self.conn.request(
                "POST", f"/api/{self.key}/Run", json.dumps(demo), self.headers
            )
            r = self.conn.getresponse()
            body = json.loads(r.read())
            self.count += 1
            if r.status == 200:
                return body["id"]
            assert r.status == 429 and "queue full" in body["detail"], (r.status, body)
            self.retries += 1
            time.sleep(0.45 + secrets.randbelow(250) / 1000)
        raise TimeoutError("Queue stayed full")


def boundary(client, plain):
    origin = client.origin
    conn = http.client.HTTPConnection("127.0.0.1", plain, timeout=5)
    conn.request("GET", "/")
    r = conn.getresponse()
    assert r.status == 308 and r.headers["location"] == origin + "/"
    r.read()
    conn.request("POST", "/api/auth/login", b"{}")
    assert conn.getresponse().status == 403
    conn.close()
    _, r = client.request("GET", "/")
    assert r.headers["strict-transport-security"] == "max-age=31536000"
    assert "sha256-" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    link = {
        "Sec-Fetch-Site": "cross-site",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "document",
    }
    client.request("GET", "/", headers=link)
    client.request("GET", "/api", status=403, headers=link)
    client.request("POST", "/", status=403, headers=link)
    client.request("GET", "/", status=403, headers={**link, "Sec-Fetch-Dest": "iframe"})
    for path in ("/", "/api"):
        client.request("GET", path, status=421, headers={"Host": "wrong.invalid"})
        client.request(
            "GET", path, status=403, headers={"Origin": "https://wrong.invalid"}
        )
    client.request(
        "GET",
        "/api",
        status=401,
        headers={"X-Forwarded-Host": "wrong.invalid", "X-Forwarded-Proto": "http"},
    )
    client.request(
        "POST",
        "/api/auth/register",
        {"username": "nobody", "password": secrets.token_urlsafe(20)},
        403,
    )
    # Verify nginx refuses the declared oversize body before accepting a payload.
    client.conn.putrequest("PUT", "/api/new")
    client.conn.putheader("Content-Length", str(2 * 1024**2 + 1))
    client.conn.putheader("Expect", "100-continue")
    client.conn.endheaders()
    oversized = client.conn.getresponse()
    assert oversized.status == 413 and "large" in json.loads(oversized.read())["detail"]
    client.conn.close()
    for path in ("/.env", "/accounts.sqlite3", "/nginx.conf", "/api.py"):
        client.request("GET", path, status=404)
    client.conn.close()


def browser_check(origin, account):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome")
        )
        # The independent HTTP clients verify the temporary certificate and SAN.
        page = browser.new_page(
            ignore_https_errors=True, viewport={"width": 1440, "height": 900}
        )
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on(
            "console",
            lambda msg: (
                errors.append(msg.text)
                if "Content Security Policy" in msg.text
                else None
            ),
        )
        page.goto(origin)
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
        expect(page.get_by_role("button", name="Create account")).to_have_count(0)
        sign_in(page, account["username"], account["password"], create=False)
        page.locator(".monaco-editor").first.wait_for()
        page.get_by_role("button", name="Account for " + account["username"]).click()
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
        assert not errors, errors
        browser.close()


def exercise(clients, accounts):
    started = time.monotonic()
    barrier = threading.Barrier(len(clients), timeout=40)

    def load(idx):
        client = clients[idx]
        client.login(accounts[idx])
        barrier.wait()
        other = clients[(idx + 1) % len(clients)]
        client.api("GET", "/" + other.key, status=404)
        client.api("PUT", "/" + other.key, demo, 404)
        client.api("POST", "/" + other.key + "/Run", demo, 404)
        client.api("DELETE", "/" + other.key, status=404)
        client.api("PUT", "/new", demo)
        client.api("PUT", "/new", demo, 409)
        for i in range(6):
            body = dict(demo, name=f"private-{idx}-{i}")
            client.api("PUT", "/" + client.key, body)
            assert (
                client.api("GET", "/" + client.key)["project"]["name"] == body["name"]
            )
        barrier.wait()
        job = client.submit()
        base = f"/{client.key}/{job}/"
        until = time.monotonic() + 180
        while time.monotonic() < until:
            record = json.loads(client.api("GET", base + "run.json"))
            if record["status"] not in ("Running", "Queued"):
                break
            time.sleep(0.5)
        assert record["status"] == "Passed", client.api("GET", base + "tail")
        assert "count" in client.api("GET", base + "trace.vcd")
        assert client.api("GET", "/account/quota")["usage"]["hourly"] == 1
        return "/api/download" + base + "source.json"

    with ThreadPoolExecutor(len(clients)) as pool:
        downloads = list(pool.map(load, range(len(clients))))
    for i, c in enumerate(clients):
        # Early finishers may wait longer than nginx's idle keep-alive while
        # other jobs drain. Reconnect and prove the cookie survives a new TLS connection.
        c.conn.close()
        c.request("GET", downloads[i])
        c.request("GET", downloads[i - 1], status=404)
        assert c.api("GET", "/account/quota")["usage"]["active"] == 0
        c.api("POST", "/auth/logout")
        c.api("GET", "/account/quota", status=401)
        c.conn.close()
    retries = sum(c.retries for c in clients)
    assert retries, "Expected the eight concurrent simulations to fill the queue"
    print(
        f"HTTPS load passed: {len(clients)} accounts, {len(downloads)} simulations, "
        f"{sum(c.count for c in clients)} requests, {retries} queue rejections retried, "
        f"{time.monotonic()-started:.1f} seconds.",
        flush=True,
    )


def check_controllers(root):
    assert worker_limits.enabled(), "Production tests require Docker with cgroup v2"
    image = isolated.image_id("silicon-native:1")
    assert image
    for label, settings in (
        ("HDL", dict(compiled=True)),
        ("Sandbox", {}),
        ("Physical", dict(physical=True)),
    ):
        target = root / "kernel-limits"
        with (root / "probe.log").open("wb") as log:
            isolated.job(
                image,
                {},
                "tar xf -; cd /sys/fs/cgroup; cat cpu.max memory.max memory.swap.max pids.max",
                [],
                log,
                target,
                60,
                **settings,
            )
        quota, period, memory, swap, pids = map(int, target.read_text().split())
        expected = worker_limits.profile(**settings)
        assert (quota / period, memory, swap, pids) == (
            expected.cpus,
            expected.memory_mb * 1024**2,
            0,
            expected.pids,
        )
        print(
            f"{label} kernel limits verified: {quota/period:g} CPU, {memory//1024**2} MiB, no swap, {pids} tasks.",
            flush=True,
        )


def main(root):
    tls, plain = port(), port()
    while plain == tls:
        plain = port()
    origin = f"https://127.0.0.1:{tls}"
    store = root / "store"
    sock = root / "api.sock"
    cert, key = root / "cert.pem", root / "key.pem"
    env = dict(
        os.environ,
        STUDIO_MODE="production",
        STUDIO_ORIGIN=origin,
        STORE=str(store),
        STUDIO_SOCKET=str(sock),
        STUDIO_SIGNUP="0",
        STUDIO_MAX_PROJECTS="2",
        STUDIO_MAX_USERS="16",
        STUDIO_JOBS_PER_HOUR="5",
    )
    accounts = [
        dict(username=f"member{i}", password=secrets.token_urlsafe(24))
        for i in range(USERS + 1)
    ]
    with exclusive_store(store):
        db = Accounts(store)
        for account in accounts:
            db.authenticate(Credentials(**account), True, offline=True)
    sp.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        stderr=sp.DEVNULL,
    )
    context = ssl.create_default_context(cafile=str(cert))
    release = root / "release"
    sp.run(
        [
            sys.executable,
            "release.py",
            release,
            "--certificate",
            cert,
            "--key",
            key,
            "--http-port",
            str(plain),
        ],
        check=True,
        env=env,
        cwd=BASE,
    )
    gateway = [
        NGINX,
        "-e",
        "stderr",
        "-p",
        str(root) + "/",
        "-c",
        str(release / "nginx.conf"),
    ]
    sp.run(gateway + ["-t"], check=True)
    backend = [
        sys.executable,
        "-m",
        "uvicorn",
        "api:app",
        "--uds",
        str(sock),
        "--no-proxy-headers",
        "--no-access-log",
        "--no-server-header",
        "--limit-concurrency",
        "48",
    ]

    def ready():
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", tls)) == 0

    with service(backend, env, sock.exists), service(
        gateway + ["-g", "daemon off;"], env, ready
    ):
        boundary(Client(tls, context), plain)
        browser_check(origin, accounts[-1])
        print(
            "TLS, browser, CSP, closed registration, request limits and origin checks passed.",
            flush=True,
        )
        exercise([Client(tls, context) for _ in range(USERS)], accounts)
        # Use closed registration to exercise the edge throttle without logging
        # failed credentials or locking an account.
        probe = Client(tls, context)
        for _ in range(40):
            probe.conn.request(
                "POST", "/api/auth/register", json.dumps(accounts[0]), probe.headers
            )
            response = probe.conn.getresponse()
            data = json.loads(response.read())
            if response.status == 429:
                assert "Too many requests" in data["detail"]
                break
            assert response.status == 403
        else:
            raise AssertionError("The gateway did not limit registration requests")
        probe.conn.close()
        print("HTTPS registration throttle verified.", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check_controllers(Path(tmp))
        main(Path(tmp))
