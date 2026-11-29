"""Synthetic local browser acceptance; never connect this script to a private store."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8133')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    search_requests=[]
    page.on('request',lambda request:search_requests.append((request.method,request.url)) if '/api/search' in request.url else None)
    page.goto(base,wait_until='networkidle')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    page.locator('#archive-search-input').fill('checkout API errors')
    page.locator('#archive-search-form button').click()
    expect(page.locator('#search-results li').first).to_be_visible(timeout=60000)
    assert search_requests==[('POST',base+'/api/search')]
    assert 'checkout' in page.locator('#search-results li').first.inner_text().lower()
    page.locator('.archive-search').scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m13-search.png')
    links=page.locator('#search-results a').evaluate_all('(els)=>els.map(e=>e.href)')
    assert len(links)==len(set(links))
    page.locator('#search-results a').first.click()
    expect(page.locator('#matched-turn')).to_be_visible()
    assert 'Search match' in page.locator('#matched-turn').inner_text()
    page.screenshot(path='/tmp/m13-conversation.png')
    page.locator('.taskheading a').first.click()
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    count=page.locator('.conversation-node').count()
    page.locator('#graph-end').evaluate('(el)=>{el.value="0";el.dispatchEvent(new Event("input",{bubbles:true}));}')
    assert 0<page.locator('.conversation-node').count()<count
    assert page.locator('.history-edge').count()<=1
    page.locator('#graph-reset').click()
    assert page.locator('.conversation-node').count()==count
    hit=page.locator('.edge-target').first
    hit.focus();page.keyboard.press('Enter')
    expect(page.locator('#edge-inspector')).to_be_visible()
    assert page.locator('#edge-properties dd').count()==4
    assert 'Unavailable' not in page.locator('#edge-properties').inner_text()
    selected=page.locator('.history-edge.is-selected');assert selected.count()==1
    page.locator('#graph-scope').select_option('all')
    expect(page.locator('.conversation-node')).to_have_count(72)
    assert page.locator('#community-legend span').count()>1
    assert len(set(page.locator('.conversation-node').evaluate_all('(els)=>els.map(e=>e.dataset.community)')))>1
    page.locator('.edge-target').first.focus();page.keyboard.press('Enter')
    page.locator('#relationship-graph').scroll_into_view_if_needed()
    page.locator('#relationship-graph').screenshot(path='/tmp/m13-graph.png')
    page.set_viewport_size({'width':390,'height':844})
    page.locator('#graph-scope').select_option('task')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    page.locator('.edge-target').first.focus();page.keyboard.press('Enter')
    page.locator('#edge-inspector').scroll_into_view_if_needed()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.screenshot(path='/tmp/m13-mobile.png')
    assert not errors,errors
    print('PASS: real local hybrid search; task navigation; date filtering/reset; keyboard edge inspector with exact metrics; multiple community colors; mobile bounds. Screenshots /tmp/m13-{search,graph,mobile}.png')
    browser.close()
