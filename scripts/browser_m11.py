"""Synthetic-only headless acceptance and screenshots for the retry-first page."""
import os
from playwright.sync_api import sync_playwright,expect
base=os.getenv('PA_TEST_URL','http://127.0.0.1:8000')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[]
    page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url))
    page.goto(base,wait_until='networkidle')
    expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
    assert page.locator('#your-profile .heatmap rect').count()==168
    assert page.locator('.mix-month').count()==33
    assert page.locator('.topic-legend>span').count()==9
    assert '72 chats' in page.locator('#your-profile').inner_text()
    assert page.locator('.habit-numbers>div').count()==4
    assert page.locator('h1').inner_text()=='Know your chats, know yourself.'
    assert page.locator('.intro .eyebrow').inner_text()=='Your AI chat history, as a graph you can query.'
    assert page.locator('.timeline-point').all_inner_texts()[:2]==['2024-03-20\n09:00','2024-03-20\n09:53']
    assert '2026-11-22' in page.locator('.timeline-point').last.inner_text()
    assert 'Strongest finding:' in page.locator('.taskheading').inner_text()
    assert 'More the graph can dig up' in page.locator('.revisit-panel').inner_text()
    assert 'Synthetic histories' in page.locator('.intro-note').inner_text()
    assert page.locator('[data-pair-kind="retry"] .conversation').count()==2
    assert '-18 user turns' in page.locator('.verdict').first.inner_text()
    assert '-6 corrections' in page.locator('.verdict').first.inner_text()
    assert '25 minutes' in page.locator('.verdict').first.inner_text()
    assert page.locator('.graph-edge.retry').count()==4 and page.locator('.graph-edge.revisit').count()==3
    assert page.locator('.era-node').count()>0
    assert page.locator('[data-pair-kind="revisit"]').count()==1
    page.screenshot(path='/tmp/m12-demo-top.png');page.screenshot(path='/tmp/m12-demo-full.png',full_page=True)
    page.locator('.graph-jump').click();page.locator('#relationship-graph').scroll_into_view_if_needed();page.screenshot(path='/tmp/m12-demo-graph.png')
    node=page.locator('.conversation-node').nth(1);identifier=node.get_attribute('data-conversation');node.click()
    assert page.locator('.timeline-point.is-selected').get_attribute('data-conversation')==identifier
    point=page.locator('.timeline-point').nth(3);identifier=point.get_attribute('data-conversation');point.click()
    assert page.locator('.conversation-node.is-selected').get_attribute('data-conversation')==identifier
    control=page.locator('.retry-options a').filter(has_text='+1 corrections').first
    control.click();expect(page.locator('.verdict h3').first).to_have_text('No reduction in back-and-forth')
    for detail in page.locator('details.query').all():
        detail.locator('summary').click();detail.locator('button').click();expect(detail.locator('button')).to_be_enabled()
        assert detail.locator('.query-result table').count()==1
        detail.locator('summary').click()
    page.locator('.taskrow').filter(has_text='create a math worksheet').click()
    labels=page.locator('.timeline-point span').all_text_contents()
    assert all(len(label)==10 for label in labels),labels
    page.locator('#filter').fill('nothing-matches');assert page.locator('#tasks .taskrow:visible').count()==0
    page.locator('#filter').fill('');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    assert all(url.startswith(base+'/') for url in requests)
    print('PASS: strongest retry, non-improving control, cross-time comparison, graph/timeline linkage, all multi-hop queries, responsive layout; synthetic screenshots saved.')
    browser.close()
