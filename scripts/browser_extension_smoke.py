"""Load the actual unpacked MV3 extension; only a routed synthetic ChatGPT page."""
import json
from pathlib import Path
import tempfile
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server
from pa.web import create_app
from pa.connectors import browser_extension as receiver
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    store=Path(directory)/'store';token=receiver.pairing_token(store)
    captures=[]
    def importer(raw,store):
        captures.append(raw)
        return {'processed':1}
    receiver.import_capture=importer
    server=make_server('127.0.0.1',8000,create_app(store));thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as p:
            extension=str(ROOT/'extension')
            context=p.chromium.launch_persistent_context(str(Path(directory)/'chrome'),channel='chromium',headless=True,
                args=['--no-sandbox','--disable-extensions-except='+extension,'--load-extension='+extension])
            worker=context.service_workers[0] if context.service_workers else context.wait_for_event('serviceworker')
            worker.evaluate('(token)=>chrome.storage.local.set({pairingToken:token})',token)
            fixture=json.loads((ROOT/'tests/fixtures/extension/chatgpt.json').read_text())
            def source(route):
                url=route.request.url
                if '/api/auth/session' in url:route.fulfill(json={'accessToken':'synthetic-session-only'})
                elif '/backend-api/conversation/' in url:route.fulfill(json=fixture)
                else:route.fulfill(content_type='text/html',body='<html><body><main>Synthetic local fixture</main></body></html>')
            context.route('https://chatgpt.com/**',source)
            page=context.new_page();page.goto('https://chatgpt.com/c/g1')
            page.wait_for_timeout(6500)
            assert len(captures)==1,captures
            assert captures[0]['model']=='gpt-test'
            assert 'synthetic-session-only' not in json.dumps(captures)
            page.evaluate("window.postMessage({type:'PA_SYNC_NOW'},location.origin)")
            page.wait_for_timeout(2000)
            assert len(captures)==1
            popup=context.new_page();popup.goto('chrome-extension://'+worker.url.split('/')[2]+'/popup.html')
            expect(popup.locator('#status')).to_contain_text('1 revisions imported')
            popup.screenshot(path='/tmp/c3-popup.png')
            context.close()
        print('PASS: unpacked MV3, same-origin mocked API, transient session auth, paired receiver, dedupe and popup status.')
    finally:server.shutdown();thread.join()
