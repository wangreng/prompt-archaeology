from pathlib import Path
import sys
import os
from playwright.sync_api import sync_playwright, expect

out=Path('.artideck');out.mkdir(exist_ok=True)
milestone=sys.argv[1] if len(sys.argv)>1 else 'm3'
base_url=os.getenv('PA_TEST_URL','http://127.0.0.1:8000')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=False,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1360,'height':1000})
    errors=[]
    requests=[]
    page.on('request',lambda r:requests.append(r.url))
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(base_url,wait_until='networkidle')
    assert page.locator('.conversation').count()==2
    links=page.locator('.taskrow')
    if links.count()>1:
        chosen=links.filter(has_text='debug sql queries')
        chosen=chosen.first if chosen.count() else links.nth(1)
        label=chosen.inner_text().split('\n')[0]
        chosen.click()
        assert page.locator('.taskheading h2').inner_text()==label
    page.screenshot(path=str(out/f'{milestone}-desktop.png'),full_page=True)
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
    page.screenshot(path=str(out/f'{milestone}-mobile.png'),full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    assert all(url.startswith(base_url+'/') for url in requests),requests
    print('PASS: task selection, search, all three query controls, desktop/mobile widths, no JS errors; headed Chrome screenshots saved.')
    browser.close()
