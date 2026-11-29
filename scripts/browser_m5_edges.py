"""Real temporary Relate fixture for long graphs and singleton-only search."""
import tempfile
from pathlib import Path
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
from pa.store import Store
from pa.web import create_app

with tempfile.TemporaryDirectory() as folder:
    store=Path(folder)/'graph'
    with Store(store) as db:
        for task in ('long','singleton'):
            db.execute('CREATE(t:TaskIntent {id:$id,label:$label,verified:false})',{'id':task,'label':'Long history' if task=='long' else 'Unique unmatched task'})
        for i in range(26):
            props={'id':str(i),'prompt':'Synthetic request','summary':'Synthetic request','created_at':f'2025-01-{i+1:02d}',
                   'model':'unknown','turns':1,'corrections':0,'patterns':[],'embedding':[1.,0.]}
            db.execute('CREATE(c:Conversation) SET c += $props',{'props':props})
            db.execute('MATCH(c:Conversation {id:$id}),(t:TaskIntent {id:$task}) CREATE(c)-[:ABOUT]->(t)',{'id':str(i),'task':'long' if i<25 else 'singleton'})
    server=make_server('127.0.0.1',0,create_app(store));thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':390,'height':844})
            page.goto(f'http://127.0.0.1:{server.server_port}',wait_until='networkidle')
            expect(page.locator('#task-graph')).to_have_attribute('data-loaded','true')
            assert page.locator('.conversation-node').count()==25
            assert page.locator('#task-graph').bounding_box()['width']>=2800
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.locator('#filter').fill('Unique unmatched')
            expect(page.locator('.unmatched .taskrow')).to_be_visible()
            page.locator('#filter').fill('')
            assert not page.locator('.unmatched').evaluate('(e)=>e.open')
            browser.close()
        print('PASS: 25-node mobile graph retains readable scale; singleton-only search reveals matches and restores collapsed default.')
    finally:
        server.shutdown();thread.join()
