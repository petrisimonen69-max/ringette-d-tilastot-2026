#!/usr/bin/env python3
"""Read-only capture of four exceptional public Ringette match records."""
import asyncio,json,re
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
IDS=['581000','581012','581066','581067']
OUT=Path('poikkeamat_tulokset');OUT.mkdir(exist_ok=True)
SECRET=re.compile(r'password|secret|token|cookie|authorization|session|api.?key',re.I)
def redact(x):
 if isinstance(x,dict):return {k:'[REDACTED]' if SECRET.search(k) else redact(v) for k,v in x.items()}
 if isinstance(x,list):return [redact(v) for v in x]
 return x
async def main():
 report={'generated':datetime.now(timezone.utc).isoformat(),'matches':{}}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI')
  for mid in IDS:
   info={'responses':[],'errors':[]};pending=[]
   async def capture(response):
    try:
     body=await response.json()
     if not isinstance(body,dict) or not isinstance(body.get('match'),dict):return
     if str(body['match'].get('match_id'))!=mid:return
     name=f'getMatch_{mid}.json'
     (OUT/name).write_text(json.dumps(redact(body),ensure_ascii=False,indent=2),encoding='utf-8')
     info['responses'].append({'file':name,'status':response.status})
    except Exception as e:info['errors'].append('read:'+type(e).__name__)
   def on_response(response):
    u=urlsplit(response.url)
    if u.hostname=='ringette.api.torneopal.com' and u.path.endswith('/getMatch') and response.status==200:
     pending.append(asyncio.create_task(capture(response)))
   page.on('response',on_response)
   try:
    response=await page.goto(f'https://tulospalvelu.ringette.fi/match/{mid}/match',wait_until='domcontentloaded',timeout=30000)
    info['page_status']=response.status if response else None
    await page.wait_for_timeout(4000)
    for tab in ('KOKOONPANOT','TILASTOT'):
     try:
      locator=page.locator('[role="tab"]').filter(has_text=re.compile(tab,re.I))
      if await locator.count():await locator.first.click(timeout=6000);await page.wait_for_timeout(1500)
     except Exception as e:info['errors'].append('tab:'+type(e).__name__)
    if pending:await asyncio.gather(*pending)
   except Exception as e:info['errors'].append('navigation:'+type(e).__name__)
   finally:page.remove_listener('response',on_response)
   report['matches'][mid]=info
  await browser.close()
 (OUT/'yhteenveto.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print({k:len(v['responses']) for k,v in report['matches'].items()})
 if any(not x['responses'] for x in report['matches'].values()):raise SystemExit('Jokin neljasta vastauksesta puuttuu. Katso yhteenveto.json')
if __name__=='__main__':asyncio.run(main())
