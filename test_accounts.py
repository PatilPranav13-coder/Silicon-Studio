"""Permission, quota and recovery checks using separate cookie jars."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time
import uuid

import pytest
from fastapi.testclient import TestClient
import api
from accounts import COOKIE, exclusive_store
from conftest import URL, register
from demo import demo
from workspace import save

PASSWORD = "test-only-strong-password"


def login(client, username):
    response = client.post(
        "/api/auth/login", json=dict(username=username, password=PASSWORD)
    )
    assert response.status_code == 200
    client.headers["X-Studio-CSRF"] = response.json()["csrf"]
    return response.json()


def project(client, name="my project"):
    result = client.put("/api/new", json=dict(demo, name=name))
    assert result.status_code == 200, result.text
    return result.json()


def finish(client, key, job):
    until = time.monotonic() + 15
    while time.monotonic() < until:
        run = json.loads(client.get(f"/api/{key}/{job}/run.json").json())
        if run["status"] not in ("Running", "Queued"):
            return run
        time.sleep(0.03)
    pytest.fail("worker did not finish")


def test_authentication_and_session_lifetime(service):
    for path in (
        "/api",
        "/api/account/quota",
        "/api/auth/session",
        "/api/a/b/log",
        "/api/download/key/id/final.gds",
    ):
        assert service.get(path).status_code == 401
    assert service.put("/api/new", json=demo).status_code == 401
    assert service.post("/api/technology/nangate45/disable").status_code == 401
    assert (
        service.post(
            "/api/auth/register", json=dict(username="alice", password="short")
        ).status_code
        == 400
    )
    details = dict(username="Alice", password=PASSWORD)
    r = service.post("/api/auth/register", json=details)
    assert r.status_code == 200 and not r.json()["admin"]
    assert (
        "HttpOnly" in r.headers["set-cookie"]
        and "samesite=strict" in r.headers["set-cookie"].lower()
    )
    cookie = service.cookies[COOKIE]
    token = r.json()["csrf"]
    accounts = api.app.state.workspace.accounts
    with accounts.connection() as db:
        encoded = db.execute("SELECT password FROM users").fetchone()[0]
        assert encoded.startswith("$argon2id$") and PASSWORD not in encoded
        assert (
            db.execute("SELECT digest FROM sessions").fetchone()[0] != cookie.encode()
        )
    assert service.put("/api/new", json=demo).status_code == 403
    assert service.post("/api/auth/register", json=details).status_code == 409
    assert (
        service.post(
            "/api/auth/login", json={**details, "password": "incorrect-password"}
        ).status_code
        == 401
    )
    assert (
        service.post("/api/auth/logout", headers={"X-Studio-CSRF": token}).status_code
        == 200
    )
    assert (
        service.get("/api", headers={"cookie": f"{COOKIE}={cookie}"}).status_code == 401
    )
    assert login(service, "ALICE")["csrf"] != token
    assert (
        service.put("/api/new", json=demo, headers={"X-Studio-CSRF": token}).status_code
        == 403
    )
    with accounts.connection(write=True) as db:
        db.execute("UPDATE sessions SET expires=0")
    assert service.get("/api/auth/session").status_code == 401


def test_registration_policy_and_signin_throttle(service):
    store = api.app.state.workspace
    store.accounts.signup = False
    identity = dict(username="member", password=PASSWORD)
    assert service.post("/api/auth/register", json=identity).status_code == 403
    store.accounts.signup = True
    store.accounts.max_users = 1
    register(service, "member")
    assert (
        service.post(
            "/api/auth/register", json=dict(identity, username="other")
        ).status_code
        == 429
    )
    with store.accounts.connection(write=True) as db:
        db.executemany(
            "INSERT INTO attempts VALUES (?,?)", [("member", time.time())] * 8
        )
    assert service.post("/api/auth/login", json=identity).status_code == 429


def test_no_cross_account_access_even_for_admin(service, tmp_path, monkeypatch):
    store = api.app.state.workspace
    monkeypatch.setattr(api.isolated, "image_id", lambda _: "")
    monkeypatch.setattr(api.pdks, "activate", lambda *_: pytest.fail("kit changed"))
    legacy = tmp_path / uuid.uuid4().hex
    legacy.mkdir()
    save(legacy / "project.json", demo)
    alice = register(service, "alice")
    key = project(service, "confidential")
    assert service.get("/api/" + legacy.name).status_code == 404
    assert service.post("/api/technology/sky130hd/disable").status_code == 403
    assert service.post("/api/technology/sky130hd/install").status_code == 403
    job = service.post("/api/" + key + "/Sandbox", json=demo).json()["id"]
    assert finish(service, key, job)["status"] == "Failed"
    assert service.get(f"/api/download/{key}/{job}/source.json").status_code == 200
    bob = TestClient(api.app, base_url=URL)
    owner = register(bob, "bob")
    other = project(bob, "my design")
    with store.accounts.connection(write=True) as db:
        db.execute("UPDATE users SET admin=1 WHERE username='bob'")
    assert bob.get("/api").json()["projects"] == {other: "my design"}
    assert service.get("/api").json()["projects"] == {key: demo["name"]}
    assert (tmp_path / "users" / alice["id"] / key / "project.json").exists()
    assert not (tmp_path / "users" / owner["id"] / key).exists()
    for path in (
        key,
        f"{key}/{job}/source.json",
        f"{key}/{job}/tail",
        f"{key}/{job}/log",
        f"{key}/{job}/run.json",
        f"download/{key}/{job}/source.json",
        f"download/{key}/{job}/final.gds",
    ):
        assert bob.get("/api/" + path).status_code == 404
    assert bob.put("/api/" + key, json=demo).status_code == 404
    assert bob.post(f"/api/{key}/Run", json=demo).status_code == 404
    assert bob.post(f"/api/{other}/Sandbox?layout={job}", json=demo).status_code == 404
    assert bob.post(f"/api/jobs/{key}/{job}/retry").status_code == 404
    assert bob.delete(f"/api/{key}/{job}").status_code == 404
    assert bob.delete(f"/api/{key}").status_code == 404
    assert service.get(f"/api/{key}").status_code == 200
    assert bob.get("/api/" + legacy.name).status_code == 404
    assert bob.delete("/api/" + other).status_code == 200
    assert bob.get("/api/" + other).status_code == 404


def test_racing_project_and_storage_quota(service):
    store = api.app.state.workspace
    register(service, "alice")
    store.limits.update(projects=1, bytes=16384)
    with ThreadPoolExecutor(4) as executor:
        results = list(
            executor.map(lambda _: service.put("/api/new", json=demo), range(4))
        )
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]
    key = next(r.json() for r in results if r.status_code == 200)
    assert (
        service.put("/api/" + key, json=dict(demo, sandbox="x" * 16000)).status_code
        == 413
    )
    assert service.get("/api/" + key).json()["project"]["sandbox"] == ""
    assert service.post(f"/api/{key}/Run", json=demo).status_code == 413
    assert service.get("/api/account/quota").json()["usage"]["hourly"] == 0
    other = TestClient(api.app, base_url=URL)
    register(other, "bob")
    assert project(other) != key


def test_output_quota_and_rolling_limit(service):
    store = api.app.state.workspace
    register(service, "alice")
    key = project(service)
    store.limits.update(bytes=26000, hourly=1)

    def large(path, data, record):
        (path / "trace.vcd").write_bytes(b"x" * 27000)
        record["status"] = "Passed"

    store.execute = large
    job = service.post(f"/api/{key}/Run", json=demo).json()["id"]
    assert finish(service, key, job)["status"] == "Failed"
    assert "quota" in service.get(f"/api/{key}/{job}/log").json()
    assert service.get(f"/api/download/{key}/{job}/trace.vcd").status_code == 404
    assert service.delete(f"/api/{key}/{job}").status_code == 200
    assert service.post(f"/api/{key}/Run", json=demo).status_code == 429
    usage = service.get("/api/account/quota").json()["usage"]
    assert usage["active"] == 0 and usage["hourly"] == 1 and usage["bytes"] < 26000


def test_user_fairness_and_release_on_failure(service):
    store = api.app.state.workspace
    register(service, "alice")
    b = TestClient(api.app, base_url=URL)
    register(b, "bob")
    key = project(service)
    other = project(b)
    started, release = Event(), Event()

    def wait(path, data, record):
        if data["name"] == "first":
            started.set()
            assert release.wait(12)
        record["status"] = "Failed"

    store.execute = wait
    try:
        first = service.post(f"/api/{key}/Verify", json=dict(demo, name="first")).json()
        assert started.wait(5)
        second = service.post(f"/api/{key}/Verify", json=demo).json()
        assert second["status"] == "Queued"
        assert service.delete("/api/" + key).status_code == 409
        assert (
            service.post(f"/api/{key}/Run", json=dict(demo, name="denied")).status_code
            == 429
        )
        assert service.get("/api/" + key).json()["project"]["name"] == demo["name"]
        job = b.post(f"/api/{other}/Verify", json=demo).json()["id"]
        assert finish(b, other, job)["status"] == "Failed"
        assert service.get("/api/account/quota").json()["usage"]["active"] == 2
    finally:
        release.set()
    for item in (first, second):
        assert finish(service, key, item["id"])["status"] == "Failed"
    assert service.get("/api/account/quota").json()["usage"]["active"] == 0


def test_restart_recovers_queue_and_retries_original_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "root", tmp_path)
    monkeypatch.setattr(api.isolated, "stop_orphan", lambda _: None)
    calls = []

    def execute(path, data, record):
        calls.append(data["name"])
        (path / "log").write_text("finished")
        record.update(status="Passed")

    monkeypatch.setattr(api, "work", execute)
    with TestClient(api.app, base_url=URL) as client:
        uid = register(client, "alice")["id"]
        key = project(client, "current edits")
        directory = tmp_path / "users" / uid / key
        with pytest.raises(RuntimeError, match="already open"):
            with exclusive_store(tmp_path):
                pass
    damaged = directory / uuid.uuid4().hex
    damaged.mkdir()
    (damaged / "run.json").write_text("{")
    missing = directory / uuid.uuid4().hex
    missing.mkdir()
    save(missing / "run.json", dict(action="Run", id=missing.name, status="Queued"))
    ids = {}
    for status in ["Running", "Queued", "Passed"]:
        j = directory / uuid.uuid4().hex
        j.mkdir()
        ids[status] = j.name
        save(j / "run.json", dict(action="Verify", id=j.name, status=status))
        save(j / "source.json", dict(demo, name=status + " snapshot"))
    with TestClient(api.app, base_url=URL) as client:
        login(client, "alice")
        assert finish(client, key, ids["Queued"])["status"] == "Passed"
        assert finish(client, key, ids["Running"])["status"] == "Interrupted"
        for run in (damaged, missing):
            assert finish(client, key, run.name)["status"] == "Failed"
            assert client.post(f"/api/jobs/{key}/{run.name}/retry").status_code == 409
        assert client.post(f"/api/jobs/{key}/{ids['Passed']}/retry").status_code == 409
        retry = client.post(f"/api/jobs/{key}/{ids['Running']}/retry").json()
        assert retry["retryOf"] == ids["Running"]
        assert finish(client, key, retry["id"])["status"] == "Passed"
        assert client.get("/api/" + key).json()["project"]["name"] == "current edits"
    with TestClient(api.app, base_url=URL) as client:
        login(client, "alice")
        assert client.get("/api/account/quota").json()["usage"]["active"] == 0
    assert calls == ["Queued snapshot", "Running snapshot"]


def test_limit_input_before_validation(service):
    data = {"username": "testuser", "password": "private-test-data" * 500}
    result = service.post("/api/auth/register", json=data)
    assert result.status_code == 413 and "private-test-data" not in result.text
    register(service, "testuser")
    result = service.put(
        "/api/new",
        content=iter([b"x" * (1024**2), b"y" * (1024**2 + 1)]),
        headers={"Content-Type": "application/json"},
    )
    assert result.status_code == 413
    assert service.get("/api/account/quota").json()["usage"]["projects"] == 0


def test_offline_adoption_and_admin(tmp_path, monkeypatch):
    import accounts
    import sys

    monkeypatch.setattr(api, "root", tmp_path)
    monkeypatch.setattr(accounts, "STORE", tmp_path)
    monkeypatch.setattr(accounts.getpass, "getpass", lambda _: PASSWORD)
    monkeypatch.setenv("STUDIO_SIGNUP", "0")
    legacy = tmp_path / uuid.uuid4().hex
    legacy.mkdir()
    save(legacy / "project.json", demo)

    def command(*args):
        monkeypatch.setattr(sys, "argv", ["accounts.py", *args])
        accounts.administer()

    command("create", "alice")
    command("create", "bob")
    with TestClient(api.app, base_url=URL) as client:
        assert not login(client, "alice")["admin"]
        cookie = client.cookies[COOKIE]
        assert client.get("/api/" + legacy.name).status_code == 404
    command("admin", "alice")
    command("adopt", "alice", legacy.name)
    with pytest.raises(SystemExit):
        command("adopt", "bob", legacy.name)
    with TestClient(api.app, base_url=URL) as client:
        assert (
            client.get(
                "/api/auth/session", headers={"cookie": f"{COOKIE}={cookie}"}
            ).status_code
            == 401
        )
        assert login(client, "alice")["admin"]
        assert client.get("/api/" + legacy.name).json()["project"] == demo
        login(client, "bob")
        assert client.get("/api/" + legacy.name).status_code == 404


def test_unsafe_native_execution_refused(service, monkeypatch):
    register(service, "member")
    key = project(service)
    monkeypatch.setattr(api.native_worker, "mode", "trusted")
    assert service.post(f"/api/{key}/Run", json=demo).status_code == 503
    assert service.get("/api/account/quota").json()["usage"]["hourly"] == 0
