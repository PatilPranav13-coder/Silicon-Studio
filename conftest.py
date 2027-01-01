"""Use fresh account stores, real cookies and CSRF for all API tests."""

from fastapi.testclient import TestClient
import pytest
import api

URL = "http://127.0.0.1:8010"


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "root", tmp_path)
    monkeypatch.setenv("STUDIO_SIGNUP", "1")
    with TestClient(api.app, base_url=URL) as client:
        yield client


def register(client, name):
    response = client.post(
        "/api/auth/register",
        json={"username": name, "password": "test-only-strong-password"},
    )
    assert response.status_code == 200, response.text
    client.headers["X-Studio-CSRF"] = response.json()["csrf"]
    return response.json()


@pytest.fixture
def c(service):
    identity = register(service, "test_user")
    with api.app.state.workspace.accounts.connection(write=True) as db:
        db.execute("UPDATE users SET admin=1 WHERE id=?", (identity["id"],))
    return service
