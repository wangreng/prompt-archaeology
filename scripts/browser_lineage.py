"""Capture the actual local UI and glassbrain playback; media stays outside Git."""
import argparse
from pathlib import Path
import time
import subprocess
from playwright.sync_api import sync_playwright, expect

parser=argparse.ArgumentParser()
parser.add_argument('--base',default='http://127.0.0.1:8138')
parser.add_argument('--media',type=Path,default=Path.home()/'gb-media')
args=parser.parse_args();args.media.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':900});errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(args.base+'/lineage?dataset=demo',wait_until='networkidle')
    expect(page.locator('.lineage-node')).to_have_count(10)
    page.screenshot(path=str(args.media/'lineage-default.png'))
    current=page.locator('[data-id="fact:synthetic-checkout-current"]')
    current.click();expect(current).to_have_attribute('aria-pressed','true')
    assert page.locator('.lineage-edge.traced').count()>0
    assert page.locator('.lineage-edge.conflict.dimmed').count()>0
    page.screenshot(path=str(args.media/'lineage-highlighted.png'))
    page.get_by_role('button',name='Clear highlight').click()
    expect(page.locator('.lineage-node.selected')).to_have_count(0)
    current.focus();page.keyboard.press('Enter')
    expect(current).to_have_attribute('aria-pressed','true')
    page.locator('[data-id="source:synthetic-checkout-b"]').click()
    page.get_by_role('link',name='Read source conversation').click()
    expect(page.locator('body')).to_contain_text('Recover checkout')
    for route in ['/ontology?dataset=demo','/ontology/wiki?dataset=demo&page=checkout-lineage','/']:
        response=page.goto(args.base+route,wait_until='networkidle');assert response.status==200
    page.set_viewport_size({'width':390,'height':844})
    page.goto(args.base+'/lineage?dataset=demo',wait_until='networkidle')
    expect(page.locator('.lineage-node')).to_have_count(10)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(args.media/'lineage-mobile.png'))
    page.close()
    context=browser.new_context(viewport={'width':1440,'height':900},record_video_dir=str(args.media/'recording'),record_video_size={'width':1440,'height':900})
    page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
    started=time.monotonic()
    page.goto((args.media/'glassbrain.html').as_uri(),wait_until='load')
    expect(page.get_by_role('button',name='Previous version')).to_be_visible()
    page.wait_for_timeout(2000)
    expect(page.locator('body')).to_contain_text('33/33')
    capture=time.monotonic();offset=capture-started
    # Pace actual adjacent-version playback; quiet months intentionally stay unchanged.
    for target,at,name in [(33,0,'gb-33-2026-11.png'),(32,5,'gb-32-2026-10.png'),(31,10,'gb-31-2026-09.png')]:
        delay=at-(time.monotonic()-capture)
        if delay>0:page.wait_for_timeout(delay*1000)
        if target<33:page.get_by_role('button',name='Previous version').click()
        expect(page.locator('body')).to_contain_text(f'{target}/33')
        page.wait_for_timeout(1200)
        page.screenshot(path=str(args.media/name))
    delay=19-(time.monotonic()-capture)
    if delay>0:page.wait_for_timeout(delay*1000)
    video=page.video
    context.close()
    (args.media/'recording-offset.txt').write_text(str(offset))
    video.save_as(str(args.media/'glassbrain-playback.webm'))
    video.delete()
    subprocess.run(['ffmpeg','-y','-ss',str(offset),'-i',str(args.media/'glassbrain-playback.webm'),
        '-t','18','-vf','scale=1440:900','-c:v','libx264','-pix_fmt','yuv420p',
        '-movflags','+faststart',str(args.media/'glassbrain-playback.mp4')],check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    (args.media/'glassbrain-playback.webm').unlink()
    browser.close()
    assert not errors,errors
    print('Browser passed: click and keyboard ancestry, conflict exclusion, reset, source link, ontology/wiki/fieldbook neighbours, mobile containment; three glassbrain versions and playback captured; no page errors.')
