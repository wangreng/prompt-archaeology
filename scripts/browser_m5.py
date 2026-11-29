"""Headless acceptance flow; captures only synthetic demo data."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8000')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[];requests=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda r:requests.append(r.url))
    page.goto(base,wait_until='networkidle')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    assert page.locator('#tasks .taskrow').count()==9
    assert page.locator('.verdict h3').inner_text() in ('Model got better','You got better')
    assert '-7 user turns' in page.locator('.delta').inner_text()
    assert page.locator('.conversation-node').count()==8
    assert page.locator('.graph-edge.evolution').count()==7
    assert page.locator('.graph-edge.similarity').count()>0
    assert page.locator('.pattern-node').count()>0
    page.screenshot(path='/tmp/m5-default.png')
    page.locator('.graph-jump').click()
    page.locator('#relationship-graph').scroll_into_view_if_needed()
    page.screenshot(path='/tmp/m5-graph.png')
    page.locator('.conversation-node').first.click()
    assert 'user turns' in page.locator('.graph-status').inner_text()
    page.locator('.graph-query summary').click()
    assert 'EVOLVED_FROM' in page.locator('#graph-cypher').inner_text()
    page.locator('.graph-query summary').click()
    verdicts=set()
    links=page.locator('#tasks .taskrow').evaluate_all('(els)=>els.map(e=>e.href)')
    for link in links:
        page.goto(link,wait_until='networkidle')
        expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
        verdicts.add(page.locator('.verdict h3').inner_text())
        assert page.locator('.conversation-node').count()==8
    assert verdicts=={'Model got better','You got better','Inconclusive','Restarted chat'}
    for detail in page.locator('details.query').all():
        detail.locator('summary').click();detail.locator('button').click()
        expect(detail.locator('button')).to_be_enabled()
        assert detail.locator('.query-result table').count()==1
        detail.locator('summary').click()
    page.locator('#filter').fill('nothing-matches')
    assert page.locator('#tasks .taskrow:visible').count()==0
    page.locator('#filter').fill('')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    assert all(url.startswith(base+'/') for url in requests)
    print('PASS: nine chains, strongest default, four verdicts, Relate graph relationships, node selection, Cypher/query controls, filtering, responsive overflow; headless screenshots 1440x1000.')
    browser.close()
