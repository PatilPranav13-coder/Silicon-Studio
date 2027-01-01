from pathlib import Path
from browser_login import sign_in
from playwright.sync_api import sync_playwright

with sync_playwright() as s:
    browser = s.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 1440, "height": 960})
    page.on("pageerror", lambda e: print(e))
    page.goto("http://localhost:3000")
    sign_in(page)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def edit(filename):
        page.locator(".view-line").first.click()
        page.keyboard.press("Control+a")
        page.keyboard.insert_text(Path("examples/pwm", filename).read_text())

    def job(name):
        click(name)
        page.wait_for_function(
            "name => document.querySelector('aside button small')?.parentElement.textContent.startsWith(name) && !document.body.innerText.includes('Processing')",
            arg=name,
            timeout=120000,
        )
        print(page.locator("aside button small").first.locator("..").inner_text())
        if page.locator("aside button small").first.inner_text() != "Passed":
            print(page.locator("pre").inner_text()[-700:])
            raise AssertionError(name)

    click("New")
    page.get_by_placeholder("Project name").fill("PWM controller")
    page.locator("select").select_option(label="Blank")
    click("Create project")
    page.locator(".tabs").get_by_text("design.v").wait_for()
    page.once("dialog", lambda d: d.accept("pwm.v"))
    click("Rename")
    page.locator(".tabs").get_by_text("pwm.v").wait_for()
    edit("pwm.v")
    page.get_by_label("Top module").fill("pwm")
    job("Verify")
    page.once("dialog", lambda d: d.accept("check_pwm.sv"))
    page.locator("button[title='Add file']").last.click()
    page.locator(".tabs").get_by_text("check_pwm.sv").wait_for()
    print("generated testbench", page.locator(".view-lines").inner_text()[:200])
    assert "pwm dut" in page.locator(".view-lines").inner_text().replace("\xa0", " ")
    edit("check_pwm.sv")
    job("Run")
    click("Console")
    assert "PASS 256 cycles" in page.locator("pre").inner_text()
    job("Synthesize")
    assert "module pwm" in page.locator("pre").inner_text()
    page.reload()
    page.locator(".names").get_by_text("pulse", exact=False).first.wait_for()
    page.screenshot(path="/tmp/pwm.png")

    with page.expect_download() as export:
        click("Download VCD")
    assert "pulse" in export.value.path().read_text()
    page.get_by_label("Top module").fill("different")
    page.get_by_text("Earlier result", exact=False).wait_for()
    click("Netlist")
    page.get_by_text("Earlier result", exact=False).wait_for()
    page.get_by_label("Top module").fill("pwm")
    click("Save")
    page.wait_for_function("document.querySelector('nav').innerText.includes('Saved')")
    print("Download and stale results passed")
