from browser_login import sign_in
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as s:
    browser = s.chromium.launch(executable_path="/usr/bin/chromium")
    page = browser.new_page(viewport={"width": 1540, "height": 960})
    page.on("pageerror", lambda e: print(e))
    page.goto("http://localhost:3000")
    sign_in(page)

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    click("New")
    page.get_by_placeholder("Project name").fill("Half adder")
    page.locator("select").select_option(label="Blank")
    click("Create project")
    page.locator(".tabs").get_by_text("design.v").wait_for()
    click("Logic")
    for gate in ["Input", "Input", "XOR", "AND", "Output", "Output"]:
        click("+ " + gate)

    def link(a, b, i):
        page.locator(f'[aria-label="{a} output"]').click()
        page.locator(f'[aria-label="{b} input {i}"]').click()

    for i in range(2):
        link("in0", "w" + str(i), 0)
        link("in1", "w" + str(i), 1)
        link("w" + str(i), "out" + str(i), 0)
    click("Save")
    page.wait_for_function("document.querySelector('nav').innerText.includes('Saved')")
    page.reload()
    click("Logic")
    expect(page.locator(".logic .plot path")).to_have_count(6)
    page.screenshot(path="/tmp/logic.png")
    page.once("dialog", lambda d: d.accept("half_adder"))
    click("Create HDL")
    page.locator(".tabs").get_by_text("half_adder.v").wait_for()
    page.get_by_label("Top module").fill("half_adder")
    click("Synthesize")
    expect(page.locator("aside button small").first).to_have_text("Passed")
    click("Circuit")
    expect(page.locator(".report")).to_contain_text("2 generic cells")
    print("Half adder passed")
