from browser_login import sign_in
from playwright.sync_api import sync_playwright

with sync_playwright() as s:
    b = s.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
    p = b.new_page(viewport={"width": 1440, "height": 900})
    p.on("pageerror", lambda e: print(e))
    p.goto("http://localhost:3000", timeout=90000)
    sign_in(p)
    p.wait_for_timeout(4000)
    print(p.locator("body").inner_text()[:650], flush=True)
    p.screenshot(path="/tmp/ui.png")
    p.wait_for_selector(".monaco-editor")
    p.get_by_text("Netlist", exact=True).click()
    assert "module counter" in p.locator("pre").inner_text()
    p.get_by_text("Verify", exact=True).click()
    p.wait_for_function(
        "document.querySelectorAll('aside button small')[0].textContent==='Passed' && !document.body.innerText.includes('Processing')"
    )
    p.reload()
    p.get_by_text("count[3:0]", exact=False).first.wait_for()
