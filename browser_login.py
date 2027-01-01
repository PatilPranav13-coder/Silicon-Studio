"""Sign into a disposable test workspace. Never write credentials to disk."""

import os
import secrets


def sign_in(page, name=None, password=None, *, create=None):
    name = name or os.getenv("STUDIO_TEST_USER")
    if create is None:
        create = name is None
    if create:
        page.get_by_role("button", name="Create account", exact=True).click()
        name = name or "test_" + secrets.token_hex(6)
        password = password or secrets.token_urlsafe(24)
    elif password is None:
        password = os.environ["STUDIO_TEST_PASSWORD"]
    page.get_by_label("Username", exact=True).fill(name)
    page.get_by_label("Password", exact=True).fill(password)
    page.locator("form button.primary").click()
    page.get_by_role("button", name="Account for " + name.lower()).wait_for(
        timeout=60000
    )
    return name
