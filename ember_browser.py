from pathlib import Path
from browser_login import sign_in
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as s:
    browser = s.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 1600, "height": 1000})
    page.on("pageerror", lambda e: print("JS error", e))
    page.goto("http://localhost:3000")
    sign_in(page)

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    def edit(f, broken=False):
        page.locator(".tabs .active").filter(has_text=f).wait_for()
        page.locator(".monaco-editor .view-line").first.wait_for()
        text = Path("examples/ember", f).read_text()
        if broken:
            text = text.replace("a + b", "a + ;")
        page.evaluate("text=>window.monaco.editor.getModels()[0].setValue(text)", text)

    def job(name, passed=True):
        rows = page.locator("aside button small")
        n = rows.count()
        click(name)
        expect(rows).to_have_count(n + 1, timeout=125000)
        print(name, rows.first.inner_text())
        if passed and rows.first.inner_text() != "Passed":
            click("Console")
            raise AssertionError(page.locator("pre").inner_text()[-1000:])

    click("New")
    page.get_by_placeholder("Project name").fill("Ember-8")
    page.locator("select").select_option(label="Blank")
    click("Create project")
    page.locator(".tabs").get_by_text("design.v").wait_for()
    page.once("dialog", lambda d: d.accept("ember.v"))
    click("Rename")
    edit("ember.v")
    page.get_by_label("Top module").fill("ember")
    for f in ["alu.v", "bank.v", "tb.sv"]:
        page.once("dialog", lambda d: d.accept(f))
        page.locator("button[title='Add file']").nth(int(f == "tb.sv")).click()
        edit(f, f == "alu.v")
    job("Verify", False)
    print(page.locator(".bottom").inner_text()[:350])
    page.locator(".issue").first.click()
    page.wait_for_function(
        "()=>window.monaco.editor.getEditors()[0]?.getPosition().lineNumber===6"
    )
    page.screenshot(path="/tmp/diagnostics.png")
    edit("alu.v")
    job("Verify")
    job("Synthesize")
    click("Circuit")
    page.wait_for_timeout(2500)
    print(page.locator(".circuit").inner_text()[:450])
    page.locator(".plot svg g").first.wait_for()
    assert "396" in page.locator(".report").inner_text()
    page.screenshot(path="/tmp/ember.png")
    click("execute · alu →")
    click("Gates")
    page.locator(".plot svg g").first.wait_for()
    page.locator(".plot svg g").first.click(force=True)
    page.screenshot(path="/tmp/gates.png")
    page.locator(".tabs").get_by_text("ember.v").click()
    job("Analyze")
    page.locator(".metrics").wait_for()
    print(page.locator(".metrics").inner_text())
    page.screenshot(path="/tmp/metrics.png")
    job("Run")
    click("Console")
    assert "PASS Ember" in page.locator("pre").inner_text()
    page.reload()
    page.locator(".names").get_by_text("pc[7:0]", exact=False).first.wait_for()
    click("Circuit")
    page.locator(".plot svg g").first.wait_for()
    page.screenshot(path="/tmp/ember-final.png")
    print("Ember workflow passed")
