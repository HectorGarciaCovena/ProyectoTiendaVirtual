# app_tienda/tests/e2e/test_checkout_flow.py
import pytest
from playwright.sync_api import sync_playwright

@pytest.mark.e2e
def test_full_checkout_flow(live_server):
    base = live_server.url
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        # 1) Login
        page.goto(base + "/login/")
        page.fill("input[name=email]", "test@example.com")
        page.fill("input[name=password]", "Passw0rd!")
        with page.expect_navigation():
            page.click("button[type=submit]")  # más robusto que text=Ingresar

        # …resto del flujo…
        browser.close()

