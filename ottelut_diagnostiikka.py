#!/usr/bin/env python3
"""Read-only discovery of D-series match links and public match-stat structures."""
import asyncio,json,re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
OUT=Path('ottelut_diagnostiikka_tulokset');OUT.mkdir(exist_ok=True)
BASE='https://tulospalvelu.ringette.fi'
SERIES={'D_ES':'ES','D_LS':'LS'}
def safe(url):
 p=urlsplit(url)
 return p.path[:250] if p.hostname=='tulospalvelu.ringette.fi' else None
async def main():
 report={'time_utc':datetime.now(timezone.utc).isoformat(),'series':{},'notes':['Diagnostic only; no player data or response bodies collected.']}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI')
  for code,area in SERIES.items():
   info={'area':area,'pages':[],'match_links':[],'sample_match':None,'errors':[]}
   for view in ['groups','matches']:
    url=f'{BASE}/category/ringette2026/{code}/{view}'
    try:
     r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
     await page.wait_for_timeout(6000)
     links=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>({href:e.href,text:e.innerText.trim()}))')
     candidates=[]
     for link in links:
      path=safe(link['href'])
      if path and re.search(r'/(match|ottelu)/|/match/',path,re.I):candidates.append(path)
     info['match_links'].extend(candidates)
     info['pages'].append({'view':view,'status':r.status if r else None,'table_count':await page.locator('table').count(),'match_link_count':len(candidates)})
    except Exception as e:info['errors'].append(view+': '+type(e).__name__)
   info['match_links']=sorted(set(info['match_links']))[:150]
   if info['match_links']:
    try:
     r=await page.goto(BASE+info['match_links'][0],wait_until='domcontentloaded',timeout=30000)
     await page.wait_for_timeout(6000)
     headers=await page.locator('table').evaluate_all('(ts)=>ts.map(t=>[...t.querySelectorAll("tr")].slice(0,2).map(r=>[...r.querySelectorAll("th,td")].map(c=>c.innerText.trim().slice(0,50))))')
     # Do not include player names from the sample rows in the report.
     info['sample_match']={'status':r.status if r else None,'table_count':len(headers),'table_headers':[h[0] if h else [] for h in headers]}
    except Exception as e:info['errors'].append('sample: '+type(e).__name__)
   report['series'][code]=info
  await browser.close()
 (OUT/'otteluraportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 for code,x in report['series'].items():print(code,'match links',len(x['match_links']),'sample',bool(x['sample_match']),'errors',x['errors'])
if __name__=='__main__':asyncio.run(main())
