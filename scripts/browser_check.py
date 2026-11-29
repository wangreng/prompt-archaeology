"""Capture the real local page in headed system Chrome."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=False, args=['--no-sandbox'])
    page = browser.new_page(viewport={'width':1360,'height':960}, device_scale_factor=1)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:8000', wait_until='networkidle')
    page.screenshot(path=str(out), full_page=True)
    assert page.title() == 'Prompt Archaeology'
    assert not errors, errors
    print('headed Chrome: page loaded; no JavaScript errors; screenshot:', out)
    browser.close()
