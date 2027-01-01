"""Browser regression against a disposable store containing the signed Ember-8 example."""

import hashlib, json
from pathlib import Path
from browser_login import sign_in
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as s:
    browser = s.chromium.launch(executable_path="/usr/bin/chromium")
    p = browser.new_page(viewport={"width": 1560, "height": 1030})
    errors = []
    p.on("pageerror", lambda err: errors.append(str(err)))
    p.set_default_timeout(100000)
    p.goto("http://127.0.0.1:3000")
    sign_in(p)
    p.locator("header").get_by_text("Ember-8").wait_for()
    p.locator("nav").get_by_role("button", name="Physical", exact=True).click()

    def click(name):
        p.locator(".physical").get_by_role("button", name=name, exact=True).click()

    def download(name):
        with p.expect_download() as dl:
            p.get_by_role("link", name=name, exact=True).click()
        return Path(dl.value.path()).read_bytes()

    p.locator(".layoutView canvas").wait_for()
    p.wait_for_function("document.querySelector('.layoutView canvas').width>400")
    click("GDSII")
    click("Signoff")
    expect(p.get_by_text("Open PDK checks passed")).to_be_visible()
    print(p.locator(".sign").inner_text()[:780])
    p.screenshot(path="/tmp/ChipSignoff.png")
    report = json.loads(download("Report JSON"))
    assert len(download("Pinout CSV").splitlines()) == 39
    assert hashlib.sha256(download("Export GDSII")).hexdigest() == report["sha256"]
    p.locator("summary").filter(has_text="Pad map").first.click()
    expect(p.locator("table").last.locator("tbody tr")).to_have_count(38)
    click("Layout")
    p.wait_for_function("document.querySelector('.layoutView canvas').width>400")
    p.screenshot(path="/tmp/ChipLayout.png")
    click("Core")
    p.screenshot(path="/tmp/ChipCore.png")
    click("Setup")
    expect(
        p.get_by_role("checkbox", name="SKY130A pad frame and signoff checks")
    ).to_be_checked()
    expect(p.get_by_role("button", name="Build and verify")).to_be_enabled()
    p.screenshot(path="/tmp/ChipSetup.png")
    p.get_by_role("checkbox", name="SKY130A pad frame and signoff checks").uncheck()
    expect(p.get_by_role("button", name="Build layout")).to_be_enabled()
    p.get_by_role("checkbox", name="SKY130A pad frame and signoff checks").check()
    with p.expect_response(
        lambda r: r.request.method == "PUT" and r.url.split("/")[-2] == "api"
    ):
        p.locator("nav").get_by_role("button", name="Save", exact=True).click()
    # Check that large gate traces load progressively and can still scroll.
    p.locator(".names > section > div").first.wait_for()
    assert p.locator(".names > section > div").count() < 100
    p.locator(".bottom").evaluate("e => { e.scrollTop = e.scrollHeight; }")
    p.wait_for_function(
        "parseFloat(document.querySelector('.names > section').style.paddingTop)>0"
    )
    assert not errors, errors
    print("Signoff browser passed")
