"""Capture the portfolio screenshots in docs/.

Expects the app already running at BASE_URL (default http://127.0.0.1:8000)
with the sample inbox loaded. Install with: pip install -e ".[shots]"
then: python -m playwright install chromium
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
DOCS = Path(__file__).resolve().parents[1] / "docs"


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(
            viewport={"width": 1680, "height": 1080},
            device_scale_factor=2,
        )
        page.emulate_media(color_scheme="dark")
        page.add_init_script("localStorage.setItem('triage-theme', 'dark');")
        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_selector(".kpi-value")
        page.wait_for_function("document.fonts.status === 'loaded'")
        page.wait_for_timeout(400)
        page.screenshot(path=str(DOCS / "dashboard-overview.png"))
        page.click("button[data-view='review']")
        page.wait_for_selector(".review-card")
        page.wait_for_timeout(300)
        page.screenshot(path=str(DOCS / "review-queue.png"))
        browser.close()


if __name__ == "__main__":
    main()
