"""Synthetic wiki acceptance: provenance, history, conflicts and compiled recall."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8137')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base+'/wiki',wait_until='networkidle')
    expect(page.locator('h1')).to_contain_text('Your self-wiki')
    page.screenshot(path='/tmp/m15b-profile.png')
    page.get_by_role('link',name='Habits',exact=True).click()
    expect(page.locator('.wiki-conflict').first).to_be_visible()
    page.locator('.wiki-conflict').first.scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m15b-conflict.png')
    evidence=page.locator('.wiki-conflict .wiki-evidence').first
    evidence.locator('summary').click()
    expect(evidence.locator('a').first).to_be_visible()
    page.screenshot(path='/tmp/m15b-evidence.png')
    evidence.locator('a').first.click()
    expect(page.locator('.conversation-reading .prompt-text').first).to_be_visible()
    page.goto(base+'/wiki?page=habits',wait_until='networkidle')
    expect(page.locator('.wiki-superseded').first).to_be_visible()
    older=page.locator('.wiki-older').first
    older.locator('summary').first.click()
    expect(older.locator('.wiki-observation').first).to_be_visible()
    older.locator('summary').first.click()
    page.locator('.wiki-superseded').first.scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m15b-history.png')
    sources=page.locator('.wiki-by-source').first
    assert not sources.get_attribute('open')
    sources.locator('summary').first.click()
    expect(sources.locator('.wiki-observation').first).to_be_visible()
    page.screenshot(path='/tmp/m15b-sources.png')
    page.locator('#wiki-query').fill('peak hour');page.locator('.wiki-search button').click()
    expect(page.locator('.wiki-row').first).to_be_visible()
    assert 'Chats peaked at' in page.locator('.wiki-list').inner_text()
    page.screenshot(path='/tmp/m15b-search.png')
    page.set_viewport_size({'width':390,'height':844})
    page.goto(base+'/wiki?page=habits',wait_until='networkidle')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.locator('.wiki-conflict').first.scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m15b-mobile.png')
    assert not errors,errors
    browser.close()
    print('PASS: compiled pages/search, conflict pair, dated supersession, evidence links, mobile bounds')
