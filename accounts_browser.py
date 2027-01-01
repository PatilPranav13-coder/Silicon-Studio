"""Multi-user browser regression. Run only on a disposable STORE with two project slots."""

import secrets
import shutil
from playwright.sync_api import expect, sync_playwright
from browser_login import sign_in

URL = "http://127.0.0.1:3000"


def external_link(browser):
    # 127.0.0.1 and localhost are different sites even on the same machine.
    page = browser.new_page()
    source = URL + "/test-link"
    target = "http://localhost:3000/"
    page.route(
        source,
        lambda route: route.fulfill(
            content_type="text/html", body=f'<a href="{target}">Open Studio</a>'
        ),
    )
    page.goto(source)
    page.unroute(source)
    with page.expect_response(target) as response:
        page.get_by_role("link").click()
    assert response.value.status == 200
    assert response.value.request.all_headers()["sec-fetch-site"] == "cross-site"
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible(timeout=30000)
    page.close()


def narrow_toolbars(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def reachable(control):
        control.scroll_into_view_if_needed()
        expect(control).to_be_in_viewport(ratio=0.98)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    for width in (940, 720, 375):
        page.set_viewport_size({"width": width, "height": 760})
        reachable(button("Sandbox"))
        button("Sandbox").click()
        reachable(button("Run sandbox"))
        button("Physical").click()
        reachable(page.locator(".physical > .cbar .primary"))
        button("Logic").click()
        reachable(button("Create HDL"))
        button("Timing").click()
        reachable(button("Timing"))
        page.locator(".center > .tabs button").last.click()
    page.set_viewport_size({"width": 568, "height": 360})
    reachable(button("Sandbox"))
    assert page.locator("nav").evaluate("el => el.scrollLeft > 0")
    page.set_viewport_size({"width": 375, "height": 760})
    button("Explorer").click()
    expect(page.locator("article > aside").first).to_be_visible()
    page.locator("aside button.selected").first.click()
    expect(page.locator("article > aside").first).to_be_hidden()
    button("Properties").click()
    expect(page.locator("aside.right")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("aside.right")).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator("aside.right")).to_be_visible()


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=shutil.which("chromium") or shutil.which("google-chrome")
    )
    external_link(browser)
    errors = []
    password = secrets.token_urlsafe(24)
    parties = []
    for template in ("Ember-8", "PWM controller"):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(60000)
        page.goto(URL)
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible(timeout=30000)
        name = sign_in(page, password=password, create=True)
        page.get_by_role("button", name="New", exact=True).click()
        page.get_by_placeholder("Project name").fill(template)
        page.locator('select[name="template"]').select_option(label=template)
        page.get_by_role("button", name="Create project").click()
        expect(page.locator("header")).to_contain_text(template)
        projects = page.request.get(URL + "/api").json()["projects"]
        key = next(k for k, v in projects.items() if v == template)
        parties.append((page, name, key, template))
    narrow_toolbars(parties[0][0])
    for page, *_ in parties:
        page.get_by_role("button", name="Verify", exact=True).click()
    for (page, name, key, design), (_, _, other, foreign) in (parties, parties[::-1]):
        expect(page.locator("aside button small").first).to_have_text(
            "Passed", timeout=180000
        )
        job = page.request.get(URL + "/api/" + key).json()["runs"][0]["id"]
        other_page = next(p for p, _, k, _ in parties if k == other)
        download = URL + "/api/download/" + key + "/" + job + "/source.json"
        assert page.request.get(download).status == 200
        assert other_page.request.get(download).status == 404
        assert page.request.get(URL + "/api/" + other).status == 404
        assert page.request.get(URL + "/api/" + key).status == 200
        page.get_by_role("button", name="Open", exact=True).click()
        expect(page.get_by_role("dialog")).not_to_contain_text(foreign)
        page.keyboard.press("Escape")
        page.get_by_role("button", name="New", exact=True).click()
        page.get_by_placeholder("Project name").fill("Too many")
        page.get_by_role("button", name="Create project").click()
        expect(page.get_by_role("dialog")).to_contain_text(
            "Project quota reached", timeout=15000
        )
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Account for " + name).click()
        expect(page.get_by_role("dialog")).to_contain_text("2 / 2", timeout=15000)
        page.get_by_label("Run to delete").select_option(job)
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Delete selected run").click()
        expect(page.locator("aside button small")).to_have_count(0, timeout=15000)
        assert page.request.get(download).status == 404
        page.get_by_role("button", name="Account for " + name).click()
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible(timeout=15000)
        assert page.request.get(URL + "/api/" + key).status == 401
        sign_in(page, name, password, create=False)
        expect(page.locator("header")).to_contain_text(design, timeout=15000)
    assert not errors, errors
    print(
        "Separate Ember-8 and PWM accounts passed isolation, quota, logout and reload checks"
    )
    browser.close()
