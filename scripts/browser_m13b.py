"""Synthetic-only acceptance for M13b polish."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8137')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base,wait_until='networkidle')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    assert page.locator('#graph-scope').input_value()=='task'
    assert page.evaluate('formatGap(178549.467)')=='124 days'
    assert page.evaluate('formatGap(35)')=='35 min'
    assert page.evaluate('formatGap(null)')=='Unavailable'
    assert page.evaluate('countLabel(-1,"user turn",true)')=='-1 user turn'
    assert page.evaluate('countLabel(2,"correction",true)')=='+2 corrections'
    assert page.evaluate("""() => {const el=document.createElement('p');const text='İ <img src=x> API';highlightTerms(el,text,'i API');return el.textContent===text && !el.querySelector('img');}""")
    page.locator('#archive-search-input').fill('checkout API errors')
    page.locator('#archive-search-form button').click()
    expect(page.locator('#search-results li').first).to_be_visible(timeout=60000)
    assert page.locator('#search-results mark').count()>0
    first=page.locator('#search-results li').first.inner_text()
    assert 'RRF score' in first and 'correction' in first and 'turn' in first and 'Matched' in first
    page.locator('.archive-search').scroll_into_view_if_needed()
    page.locator('.archive-search').screenshot(path='/tmp/m13b-search.png')
    page.locator('.edge-target').first.focus();page.keyboard.press('Enter')
    expect(page.locator('#edge-inspector')).to_be_visible()
    values=page.locator('#edge-properties dd').all_text_contents()
    assert any('user turn' in value for value in values)
    assert len(values[-1].split('.')[-1])==2
    page.locator('#relationship-graph').screenshot(path='/tmp/m13b-graph.png')
    page.locator('#graph-scope').select_option('all')
    expect(page.locator('.community-summary')).to_have_count(9)
    assert page.locator('.conversation-node').count()==0
    assert page.locator('#community-overview').bounding_box()['height']<700
    page.locator('#relationship-graph').screenshot(path='/tmp/m13b-communities.png')
    page.locator('.community-summary button').first.click()
    expect(page.locator('.conversation-node')).to_have_count(8)
    page.locator('#graph-end').evaluate('(el)=>{el.value="0";el.dispatchEvent(new Event("input"));}')
    assert page.locator('.conversation-node').count()<8
    page.locator('#graph-reset').click()
    expect(page.locator('.conversation-node')).to_have_count(8)
    page.set_viewport_size({'width':390,'height':844})
    page.locator('#graph-scope').select_option('all')
    expect(page.locator('.community-summary')).to_have_count(9)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.locator('#relationship-graph').scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m13b-mobile.png')
    assert not errors,errors
    print('PASS: readable units; pluralization; scored highlighted recall; task default; compact community drilldown/date filtering; mobile bounds')
    browser.close()
