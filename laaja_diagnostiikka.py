#!/usr/bin/env python3
"""Ringette comprehensive, read-only discovery in one GitHub Actions run.
No credentials, response bodies, player names or cookies saved in JSON.
Screenshots can contain public names: review before sharing.
"""
import asyncio, json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

BASE='https://tulospalvelu.ringette.fi'
API='ringette.api.torneopal.com'
OUT=Path('laaja_diagnostiikka_tulokset'); OUT.mkdir(exist_ok=True)
SERIES={'D_ES':'ES','D_LS':'LS'}
KNOWN=[581075,581078,581079]

def path_only(url):
 p=urlsplit(url)
 return p.path[:180] if p.hostname in ('tulospalvelu.ringette.fi',API) else None

async def main():
 report={'time_utc':datetime.now(timezone.utc).isoformat(),'series':{},'matches':{},
         'limits':['This is structural inspection, not verified autumn 2026 statistics.',
                   'No response bodies or individual player records are exported.']}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
  match_ids=set(KNOWN)
  api_events=[]
  def on_response(res):
   p=urlsplit(res.url)
   if p.hostname==API and len(api_events)<250:
    api_events.append({'method':res.request.method,'status':res.status,'path':path_only(res.url),'resource':res.request.resource_type})
  page.on('response',on_response)
  for code,area in SERIES.items():
   info={'region':area,'pages':[],'candidate_ids':[],'errors':[]}
   for view in ('groups','stars','matches'):
    try:
     r=await page.goto(f'{BASE}/category/ringette2026/{code}/{view}',wait_until='domcontentloaded',timeout=30000)
     await page.wait_for_timeout(4000)
     links=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
     ids={int(m.group(1)) for u in links if (p:=path_only(u)) and (m:=re.search(r'/match/(\d+)',p))}
     match_ids.update(ids)
     info['candidate_ids'].extend(ids)
     info['pages'].append({'view':view,'status':r.status if r else None,'table_rows':await page.locator('table tr').count(),'links':len(ids)})
    except Exception as e:info['errors'].append(view+': '+type(e).__name__)
   info['candidate_ids']=sorted(set(info['candidate_ids']))
   report['series'][code]=info
  # Inspect a bounded sample of candidate matches, not every match in the season.
  for mid in sorted(match_ids)[:24]:
   item={'tabs':{},'errors':[]}
   try:
    r=await page.goto(f'{BASE}/match/{mid}/match',wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(3500)
    item['status']=r.status if r else None
    headings=await page.locator('h1,h2,h3').all_inner_texts()
    item['headings']=headings[:4]
    item['is_d']=any('D-jun' in x or 'D-juniori' in x for x in headings)
    if not item['is_d']:
     item['excluded']='not D series';report['matches'][str(mid)]=item;continue
    # V6 proved these are [role=tab] nodes; select by their actual DOM text.
    item['tab_labels']=await page.locator('[role="tab"]').all_inner_texts()
    for key in ('KOKOONPANOT','TILASTOT'):
     record={'count':0,'clicked':False}
     try:
      locator=page.locator('[role="tab"]').filter(has_text=re.compile(key,re.I))
      record['count']=await locator.count()
      if record['count']:
       record['enabled']=await locator.first.is_enabled()
       await locator.first.click(timeout=6000)
       await page.wait_for_timeout(4000)
       record['clicked']=True
       record['path']=path_only(page.url)
       record['tables']=await page.locator('table').count()
       record['rows']=await page.locator('table tr').count()
       record['headers']=await page.locator('table').evaluate_all('''ts=>ts.map(t=>[...t.querySelectorAll('tr')].slice(0,1).map(r=>[...r.querySelectorAll('th,td')].map(c=>c.innerText.trim().slice(0,55))))''')
       await page.screenshot(path=str(OUT/f'{mid}_{key.lower()}.png'),full_page=True)
     except Exception as e:record['error_type']=type(e).__name__
     item['tabs'][key.lower()]=record
   except Exception as e:item['errors'].append(type(e).__name__)
   report['matches'][str(mid)]=item
  await browser.close()
  report['api_requests']=api_events
 (OUT/'laaja_raportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('Series:',{k:len(v['candidate_ids']) for k,v in report['series'].items()})
 print('Matches inspected:',len(report['matches']))
 print('D matches:',sum(bool(x.get('is_d')) for x in report['matches'].values()))
 print('Tab clicks:',sum(int(t.get('clicked',False)) for x in report['matches'].values() for t in x.get('tabs',{}).values()))
 print('API responses:',len(api_events))

if __name__=='__main__':asyncio.run(main())
