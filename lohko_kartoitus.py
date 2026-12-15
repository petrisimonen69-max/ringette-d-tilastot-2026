#!/usr/bin/env python3
"""Ringette D: discover category/group IDs and observed API request patterns.
Read-only. No tokens, cookies, headers, player names or response bodies saved.
"""
import asyncio,json,re
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from playwright.async_api import async_playwright
OUT=Path('lohko_kartoitus_tulokset');OUT.mkdir(exist_ok=True)
BASE='https://tulospalvelu.ringette.fi'; API='ringette.api.torneopal.com'
CODES=['D_ES','D_LS']
SAFE_KEYS=re.compile(r'^(competition|category|group|season|id|page|limit|offset|round|year)(?:_?id|_?number)?$',re.I)

def describe(url):
 p=urlsplit(url)
 args={k:v for k,v in parse_qsl(p.query) if SAFE_KEYS.fullmatch(k) and re.fullmatch(r'[0-9]{1,12}',v)}
 return {'host':p.hostname,'path':p.path[:180],'numeric_parameters':args,'parameter_names':sorted(set(k for k,_ in parse_qsl(p.query)))}

def structure(x,depth=0):
 if depth>4:return {'type':'depth_limit'}
 if isinstance(x,dict):return {'type':'object','keys':sorted(x)[:90], 'fields':{k:structure(v,depth+1) for k,v in list(x.items())[:50]}}
 if isinstance(x,list):return {'type':'array','count':len(x),'first_shape':structure(x[0],depth+1) if x else None}
 return {'type':type(x).__name__}

async def main():
 report={'at_utc':datetime.now(timezone.utc).isoformat(),'pages':[],'api':[],'issues':[],
         'note':'Schemas and numeric request parameters only. No response values or credentials.'}
 tasks=[]
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI')
  async def read_response(res):
   entry={'request':describe(res.url),'status':res.status,'method':res.request.method}
   if res.status==200 and any(res.url.split('?',1)[0].endswith(x) for x in ('getCategories','getCategory','getGroup','getMatches')):
    try:entry['schema']=structure(await res.json())
    except Exception as e:entry['schema_error']=type(e).__name__
   report['api'].append(entry)
  def on_response(res):
   if urlsplit(res.url).hostname==API and len(tasks)<200:tasks.append(asyncio.create_task(read_response(res)))
  page.on('response',on_response)
  for url in [BASE+'/category']+[f'{BASE}/category/ringette2026/{code}/{view}' for code in CODES for view in ('groups','stars')]:
   try:
    r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(4000)
    report['pages'].append({'path':urlsplit(url).path,'status':r.status if r else None,
                            'table_count':await page.locator('table').count()})
    # Inspect links to individual groups; click at most two to discover real getGroup calls.
    if url.endswith('/groups'):
     links=page.locator('a[href]')
     hrefs=await links.evaluate_all('(els)=>els.map(e=>e.href)')
     group_paths=[]
     for href in hrefs:
      p=urlsplit(href)
      if p.hostname=='tulospalvelu.ringette.fi' and re.search(r'/group/|/groups/\d+',p.path):group_paths.append(href)
     for href in list(dict.fromkeys(group_paths))[:2]:
      try:
       await page.goto(href,wait_until='domcontentloaded',timeout=20000)
       await page.wait_for_timeout(3000)
      except Exception as e:report['issues'].append('group_navigation:'+type(e).__name__)
   except Exception as e:report['issues'].append('navigation:'+type(e).__name__)
  if tasks:await asyncio.gather(*tasks)
  await browser.close()
 (OUT/'lohkoraportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('API calls',len(report['api']),'getGroup',sum(x['request']['path'].endswith('getGroup') for x in report['api']))
 print('Issues',report['issues'])
if __name__=='__main__':asyncio.run(main())
