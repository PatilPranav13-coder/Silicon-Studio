"""Run against the saved Ember-8 store with completed routes. Set REBUILD=1 for a new physical job."""

from pathlib import Path
import os
from browser_login import sign_in
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as s:
    b = s.chromium.launch(executable_path="/usr/bin/chromium")
    p = b.new_page(viewport={"width": 1560, "height": 1000})
    p.set_default_timeout(90000)
    errors = []
    p.on("pageerror", lambda e: (errors.append(e), print("error", e)))
    p.goto("http://localhost:3000")
    sign_in(p)

    def click(v):
        p.get_by_role("button", name=v, exact=True).click()

    p.locator("header").get_by_text("Ember-8").wait_for()
    p.locator("nav").get_by_role("button", name="Physical", exact=True).click()
    p.locator(".physical").wait_for()
    if os.getenv("REBUILD"):
        n = p.locator("aside button small").count()
        click("Build layout")
        expect(p.locator("aside button small")).to_have_count(n + 1, timeout=650000)
        assert p.locator("aside button small").first.inner_text() == "Passed"
    p.locator(".layoutView canvas").wait_for(timeout=600000)
    p.wait_for_function("document.querySelector('.layoutView canvas').width>400")
    print(p.locator(".layoutPane").inner_text()[:380])
    p.screenshot(path="/tmp/Physical.png")
    with p.expect_download() as dl:
        p.get_by_text("Export GDSII", exact=True).click()
    dl.value.save_as("/tmp/browser.gds")
    click("Placement")
    p.screenshot(path="/tmp/Placement.png")
    click("Clock tree")
    click("Floorplan")
    click("Layers")
    click("Routing layers")
    p.locator(".rail input").first.click()
    p.get_by_title("Zoom in", exact=True).first.click()
    p.get_by_title("Fit chip").click()
    click("Cells")
    p.get_by_label("Instance or master").fill("DFF")
    p.locator(".rail button").nth(3).click()
    click("PDKs")
    p.get_by_role("button", name="Validate").first.click()
    p.get_by_text("Files verified", exact=False).wait_for()
    p.screenshot(path="/tmp/PDKs.png")
    click("Setup")
    p.screenshot(path="/tmp/Setup.png")
    click("Sandbox")
    n = p.locator("aside button small").count()
    click("Run sandbox")
    expect(p.locator("aside button small")).to_have_count(n + 1, timeout=50000)
    assert p.locator("aside button small").first.inner_text() == "Passed"
    p.locator(".names").get_by_text("pc[7:0]", exact=False).first.wait_for()
    p.screenshot(path="/tmp/Sandbox.png")
    click("Console")
    assert "PASS Ember" in p.locator("pre").inner_text()
    assert not errors
    print("Workflow passed")
    click("Test vectors")
    for field, value in [
        ("reset step 1", "1"),
        ("result step 1", "0"),
        ("reset step 2", "0"),
        ("step step 2", "1"),
        ("instr step 2", "002A"),
        ("result step 2", "2A"),
    ]:
        p.get_by_label(field, exact=True).fill(value)
    p.screenshot(path="/tmp/Vectors.png")
    click("Generate scratch bench")
    n = p.locator("aside button small").count()
    p.keyboard.press("Control+Enter")
    expect(p.locator("aside button small")).to_have_count(n + 1, timeout=55000)
    click("Console")
    print(p.locator("pre").inner_text()[-260:])
    assert p.locator("aside button small").first.inner_text() == "Passed"
    assert "Completed 2 steps with 2 checks" in p.locator("pre").inner_text()
    scratch = p.get_by_label("Scratch testbench", exact=True)
    scratch.fill(
        scratch.input_value().replace("2A", "2B").replace("16'h002B", "16'h002A")
    )
    click("Run sandbox")
    expect(p.locator("aside button small")).to_have_count(n + 2, timeout=55000)
    assert p.locator("aside button small").first.inner_text() == "Failed"
    click("Console")
    assert "expected result = 2B, got 2a" in p.locator("pre").inner_text()
    p.on("dialog", lambda dlg: dlg.accept())
    click("Project testbench")
    click("Save")
    click("Test routed gates")
    expect(p.locator("aside button small")).to_have_count(n + 3, timeout=140000)
    click("Console")
    assert "Gate simulation" in p.locator("pre").inner_text()
    assert "PASS Ember" in p.locator("pre").inner_text()
    p.screenshot(path="/tmp/Gates.png")
    assert not errors
    print("Vector checks passed")
