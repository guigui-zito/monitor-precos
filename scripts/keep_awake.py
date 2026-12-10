"""Opens the public dashboard in a headless browser so Streamlit Community Cloud doesn't put it to sleep.

Community Cloud sleeps apps after 12 hours without traffic, and only a real browser session counts:
a plain HTTP request doesn't open the app's websocket. A sleeping app shows a wake-up button
instead of the app, so the script clicks it when present and then waits for the dashboard to render.
"""

from __future__ import annotations

import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

URL = "https://monitor-precos-jogos.streamlit.app/?lang=en"
WAKE_BUTTON = "button:has-text('get this app back up')"
RENDERED = "text=Game price monitor"


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        try:
            page.locator(WAKE_BUTTON).click(timeout=15_000)
            print("App was asleep: wake-up requested.")
        except PlaywrightTimeout:
            print("App was awake.")
        # The app renders inside an iframe; waking it up can take a few minutes.
        for _ in range(36):
            if any(frame.locator(RENDERED).count() for frame in page.frames):
                print("Dashboard rendered.")
                browser.close()
                return 0
            page.wait_for_timeout(5_000)
        page.screenshot(path="keep-awake-failure.png", full_page=True)
        browser.close()
    print("Dashboard did not render within 3 minutes.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
