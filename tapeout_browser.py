"""Exercise a local Studio with the completed active Ember project selected."""

from browser_login import sign_in
from playwright.sync_api import sync_playwright, expect
from pathlib import Path
import hashlib, json

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path="/usr/bin/chromium")
    p = browser.new_page(viewport={"width": 1660, "height": 1100})
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(110000)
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
    p.screenshot(path="/tmp/Ember-Active.png")
    click("Package")
    p.locator(".pinList button").first.wait_for()
    expect(p.locator(".pinList button")).to_have_count(48)
    p.get_by_label("Find pin or signal").fill("clk")
    expect(p.locator(".pinList button")).to_have_count(1)
    p.locator(".pinList button").first.click()
    expect(p.locator(".wireMap")).to_contain_text("clk")
    p.get_by_label("Find pin or signal").fill("")
    p.screenshot(path="/tmp/Ember-QFN.png")
    assert len(download("bonds.csv").splitlines()) == 49
    assert b'(pad "49"' in download("QFN48.kicad_mod")
    click("Signoff")
    expect(p.get_by_text("Review required", exact=True)).to_be_visible()
    expect(p.get_by_text("Power integrity · core supply")).to_be_visible()
    p.screenshot(path="/tmp/Ember-Integrity.png")
    p.get_by_text("Inspect 573 KLayout markers").click()
    expect(p.locator(".drcGroup")).to_have_count(6)
    p.get_by_text("Inspect 573 KLayout markers").click()
    report = json.loads(download("Report JSON"))
    assert (
        report["active"]["probes"] == 1341 and report["active"]["releaseReady"] is False
    )
    assert len(report["corners"]) == 9 and all(
        r["passed"] for r in report["corners"].values()
    )
    if "ioOrigin" in report:
        p.get_by_text("I/O comparison · 573 markers match isolated PDK cells").click()
        expect(p.locator(".io-origin tbody tr")).to_have_count(4)
        comparison = json.loads(download("Comparison JSON"))
        assert comparison["explained"] and comparison["same"] == 573
        assert not comparison["changedMasters"]
        assert (
            hashlib.sha256(download("Isolated cell report")).hexdigest()
            == comparison["sha256"]["io-library.lyrdb"]
        )
    assert hashlib.sha256(download("Export GDSII")).hexdigest() == report["sha256"]
    p.locator("summary").filter(has_text="Pad map").first.click()
    expect(p.locator("table").last.locator("tbody tr")).to_have_count(48)
    click("Setup")
    check = p.get_by_role("checkbox", name="Active GPIO, ESD clamps and QFN48")
    expect(check).to_be_checked()
    expect(p.get_by_role("button", name="Build and verify")).to_be_enabled()
    p.get_by_label("DC loss budget (%)").fill("16")
    expect(p.get_by_role("button", name="Build and verify")).to_be_disabled()
    p.get_by_label("DC loss budget (%)").fill("5")
    check.uncheck()
    expect(p.get_by_label("Assumed capacitance per pad (pF)")).to_be_visible()
    check.check()
    assert not errors, errors
    print("QFN pin lookup, package files, report, GDS digest and settings passed")
    browser.close()
