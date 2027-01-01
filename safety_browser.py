"""Check example creation, no-trace UX and warning visibility on a disposable store."""

from browser_login import sign_in
from playwright.sync_api import expect, sync_playwright

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 1440, "height": 940})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(60000)
    page.goto("http://127.0.0.1:3000")
    sign_in(page)
    page.locator(".monaco-editor").first.wait_for()
    expect(page.locator(".safety-warning[role=alert]")).to_have_count(0)
    page.get_by_role("button", name="New", exact=True).click()
    page.get_by_placeholder("Project name").fill("Ember-8")
    page.locator('select[name="template"]').select_option(label="Ember-8")
    page.get_by_role("button", name="Create project").click()
    expect(page.get_by_label("Top module")).to_have_value("ember")
    page.locator(".tabs").get_by_text("tb.sv", exact=True).click()
    page.wait_for_function(
        "() => window.monaco.editor.getModels()[0]?.getValue().includes('PASS Ember')"
    )
    page.evaluate("""() => {
        const model = window.monaco.editor.getModels()[0]
        model.setValue(model.getValue().replace(/\\$dump(file|vars)\\([^;]*\\);/g, ""))
    }""")
    page.get_by_role("button", name="Run", exact=True).click()
    expect(page.locator("aside button small").first).to_have_text(
        "Passed", timeout=145000
    )
    expect(page.locator(".bottom pre")).to_contain_text("PASS Ember sum=55 final=18")
    expect(page.locator(".bottom pre")).to_contain_text("No trace.vcd emitted")
    page.get_by_role("button", name="Waveforms", exact=True).click()
    expect(page.get_by_text("Download VCD")).to_have_count(0)

    # Mock only the mode reported to the client. Keep file protection enabled.
    def warning(route):
        response = route.fetch()
        route.fulfill(
            response=response,
            json={**response.json(), "trustedLocal": True, "execution": "trusted"},
        )

    page.route("**/api", warning)
    page.reload()
    expect(page.locator(".safety-warning[role=alert]")).to_contain_text(
        "TRUSTED_LOCAL=1", timeout=30000
    )
    page.get_by_role("button", name="Physical", exact=True).click()
    expect(page.locator(".safety-warning[role=alert]")).to_be_visible()
    page.get_by_role("button", name="Sandbox", exact=True).click()
    expect(page.locator(".safety-warning[role=alert]")).to_be_visible()
    assert not errors, errors
    browser.close()
    print("Ember-8 template, console-only Run and file protection warning passed.")
