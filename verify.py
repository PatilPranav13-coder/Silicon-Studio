"""Populate a disposable test account for smoke.py against the running API."""

import json
import os
import time

import httpx2

credentials = dict(
    username=os.environ["STUDIO_TEST_USER"], password=os.environ["STUDIO_TEST_PASSWORD"]
)
with httpx2.Client(
    base_url="http://127.0.0.1:8010", trust_env=False, timeout=60
) as client:

    def request(method, path="", **kwargs):
        response = client.request(method, "/api" + path, **kwargs)
        response.raise_for_status()
        return response.json()

    session = request("POST", "/auth/login", json=credentials)
    client.headers["X-Studio-CSRF"] = session["csrf"]
    data = request("GET")
    if data["projects"]:
        raise SystemExit("Use an empty disposable account for this check.")
    demo = data["demo"]
    key = request("PUT", "/new", json=demo)
    for action in ["Verify", "Synthesize", "Run"]:
        job = request("POST", f"/{key}/{action}", json=demo)
        prefix = f"/{key}/{job['id']}/"
        until = time.monotonic() + 240
        while job["status"] in ("Queued", "Running"):
            if time.monotonic() > until:
                raise TimeoutError(action)
            time.sleep(0.5)
            job = json.loads(request("GET", prefix + "run.json"))
        print(action, job["status"], flush=True)
        if job["status"] != "Passed":
            raise SystemExit(request("GET", prefix + "tail"))
    request("POST", "/auth/logout")
