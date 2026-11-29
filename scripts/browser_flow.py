from pathlib import Path
from playwright.sync_api import sync_playwright, expect

out=Path('.artideck');out.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=False,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1360,'height':1000})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8000',wait_until='networkidle')
    assert page.locator('.conversation').count()==2
    page.screenshot(path=str(out/'m3-desktop.png'),full_page=True)
    links=page.locator('.taskrow')
    if links.count()>1:
        label=links.nth(1).inner_text().split('\n')[0]
        links.nth(1).click()
        assert page.locator('.taskheading h2').inner_text()==label
    page.locator('#filter').fill('nothing-matches-this')
    assert page.locator('.taskrow:visible').count()==0
    page.locator('#filter').fill('')
    for detail in page.locator('details.query').all():
        detail.locator('summary').click()
        detail.locator('button').click()
        expect(detail.locator('button')).to_be_enabled()
        assert 'failed' not in detail.locator('.query-result').inner_text().lower()
        assert detail.locator('.query-result').inner_text()
        detail.locator('summary').click()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.set_viewport_size({'width':390,'height':844})
    page.screenshot(path=str(out/'m3-mobile.png'),full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    print('PASS: task selection, search, all three query controls, desktop/mobile widths, no JS errors; headed Chrome screenshots saved.')
    browser.close()
