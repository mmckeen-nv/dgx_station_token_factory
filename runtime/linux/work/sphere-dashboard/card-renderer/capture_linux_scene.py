"""Capture the Linux Robotics thumbnail on a private software-rendered display."""
import sys

from playwright.sync_api import sync_playwright

import capture


with sync_playwright() as playwright:
    browser = playwright.firefox.launch(
        headless=False,
        firefox_user_prefs={'webgl.force-enabled': True, 'webgl.allow-software': True},
    )
    try:
        sys.stdout.buffer.write(capture.capture(browser, '/vm-visualizer/04/'))
    finally:
        browser.close()
