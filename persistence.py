"""Browser regression for a fresh temporary project store."""
from browser_login import sign_in
from playwright.sync_api import sync_playwright

with sync_playwright() as s:
    browser = s.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page()
    page.goto("http://localhost:3000", timeout=90000)
    sign_in(page)
    def click(name):
        page.get_by_role("button", name=name, exact=True).click()
    click("New")
    page.get_by_placeholder("Project name").fill("Persistence test")
    click("Create project")
    page.locator("header").get_by_text("Persistence test").wait_for()
    page.locator(".monaco-editor .view-line").first.click()
    page.keyboard.press("Home")
    page.keyboard.insert_text("// saved-marker ")
    click("Save")
    page.wait_for_function("document.querySelector('nav').innerText.includes('Saved')")
    for name in ["4-bit Counter", "Persistence test"]:
        click("Open")
        page.get_by_role("dialog").get_by_text(name, exact=True).click()
        page.locator("header").get_by_text(name).wait_for()
    page.reload()
    page.locator(".view-line").filter(has_text="saved-marker").first.wait_for()
    print("Project persistence passed")
