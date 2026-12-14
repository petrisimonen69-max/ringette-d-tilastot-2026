#!/usr/bin/env python3
"""V6: identify whether match tabs are disabled and discover completed matches.
No player records or API response bodies are exported.
"""
import asyncio, json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

OUT=Path('ottelut_diagnostiikka_tulokset');OUT.mkdir(exist_ok=True)
BASE='https://tulospalvelu.ringette.fi'
SERIES=['D_ES','D_LS']
FALLBACK=[581075,581078,581079]

def path(url):
 p=urlsplit(url)
 return p.path[:180] if p.hostname=='tulospalvelu.ringette.fi' else None

async def main():
 report={'created_utc':datetime.now(timezone.utc).isoformat(),'series':{},'matches':{},'note':'Read-only structure diagnostic; no player data saved.'}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
  ids=set(FALLBACK)
  for code in SERIES:
   result={'candidate_ids':[],'errors':[]}
   try:
    response=await page.goto(f'{BASE}/category/ringette2026/{code}/groups',wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(6000)
    links=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
    found=set()
    for link in links:
     p=path(link)
     if p:
      m=re.search(r'/match/(\d+)',p)
      if m:found.add(int(m.group(1)))
    result['candidate_ids']=sorted(found)[:80]
    result['http_status']=response.status if response else None
    ids.update(result['candidate_ids'][:12])
   except Exception as e:result['errors'].append(type(e).__name__)
   report['series'][code]=result
  for mid in sorted(ids)[:30]:
   item={'tabs':[],'errors':[]}
   try:
    response=await page.goto(f'{BASE}/match/{mid}/match',wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(4000)
    item['http_status']=response.status if response else None
    item['headings']=(await page.locator('h1,h2,h3').all_inner_texts())[:5]
    item['tab_buttons']=await page.locator('[role="tab"]').evaluate_all('''els=>els.map(e=>({
       label:(e.innerText||'').trim().slice(0,60),disabled:!!e.disabled,
       aria_disabled:e.getAttribute('aria-disabled'),tabindex:e.getAttribute('tabindex'),
       visible:!!(e.offsetWidth||e.offsetHeight||e.getClientRects().length)
    }))''')
    for key,label in [('kokoonpanot','KOKOONPANOT'),('tilastot','TILASTOT')]:
     tab=page.get_by_role('tab',name=label,exact=True)
     state={'name':key,'count':await tab.count()}
     if state['count']:
      state['enabled']=await tab.first.is_enabled()
      state['visible']=await tab.first.is_visible()
      if state['enabled'] and state['visible']:
       try:
        await tab.first.click(timeout=2500)
        await page.wait_for_timeout(2000)
        state['clicked']=True
        state['path']=path(page.url)
        state['tables']=await page.locator('table').count()
        state['rows']=await page.locator('table tr').count()
        await page.screenshot(path=str(OUT/f'{mid}_{key}.png'),full_page=True)
       except Exception as e:state['error_type']=type(e).__name__
     item['tabs'].append(state)
   except Exception as e:item['errors'].append(type(e).__name__)
   report['matches'][str(mid)]=item
  await browser.close()
 (OUT/'otteluraportti_v6.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 for mid,x in report['matches'].items():print(mid,[(t['name'],t.get('enabled'),t.get('clicked')) for t in x['tabs']])

if __name__=='__main__':asyncio.run(main())
