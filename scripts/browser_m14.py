"""Synthetic-only Start here / topic investigation acceptance."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8137')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base,wait_until='networkidle')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    expect(page.locator('.start-here a').first).to_contain_text('19 → 1 turn')
    page.screenshot(path='/tmp/m14-top.png')
    page.locator('.start-here a').first.click()
    expect(page.locator('#retry-comparison')).to_be_in_viewport()
    assert '19' in page.locator('#retry-comparison .metrics').first.inner_text()
    page.locator('.start-here a').nth(1).click()
    expect(page.locator('#revisit-comparison')).to_be_in_viewport()
    page.locator('[data-start-search]').click()
    expect(page.locator('#search-results li').first).to_be_visible(timeout=60000)
    page.locator('.archive-search').screenshot(path='/tmp/m14-search.png')
    for selector in ['.topic-legend [data-investigate-topic]','.break-topics [data-investigate-topic]']:
        button=page.locator(selector).first
        topic=button.get_attribute('data-investigate-topic')
        with page.expect_response(lambda r:'/api/graph?topic=' in r.url) as response:
            button.click()
        expect(page.locator('#graph-scope')).to_have_value('topic')
        expected=[r['id'] for r in response.value.json()['rows'] if r['kind']=='conversation']
        expect(page.locator('.conversation-node')).to_have_count(len(expected))
        assert expected
        assert set(page.locator('.conversation-node').evaluate_all('(nodes)=>nodes.map(n=>n.dataset.conversation)'))==set(expected)
        expect(page.locator('#relationship-graph')).to_be_in_viewport()
    page.locator('#relationship-graph').screenshot(path='/tmp/m14-investigate.png')
    page.set_viewport_size({'width':390,'height':844});page.goto(base,wait_until='networkidle')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.screenshot(path='/tmp/m14-mobile.png')
    page.locator('.topic-legend [data-investigate-topic]').first.click()
    expect(page.locator('#graph-scope')).to_have_value('topic')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    print('PASS: starter comparisons/search; both topic actions; matching graph membership; mobile bounds; no console errors')
    browser.close()
