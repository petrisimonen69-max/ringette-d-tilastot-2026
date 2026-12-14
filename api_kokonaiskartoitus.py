#!/usr/bin/env python3
"""Comprehensive read-only API structure audit for Ringette D, without saving player records.
Collects bounded response schema, pagination clues, match status, identities and coverage.
"""
import asyncio, json, re, collections
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi'; API='ringette.api.torneopal.com'
OUT=Path('api_kokonaiskartoitus_tulokset');OUT.mkdir(exist_ok=True)
SERIES=['D_ES','D_LS']; KNOWN=[581075,581078,581079]
SENSITIVE=re.compile(r'(name|nimi|email|phone|address|token|cookie|secret|password|auth|key)',re.I)

def shape(value,depth=0):
 if depth>5:return {'type':'depth_limit'}
 if isinstance(value,dict):
  return {'type':'object','keys':sorted(value.keys())[:120], 'fields':{k:shape(v,depth+1) for k,v in list(value.items())[:70]}}
 if isinstance(value,list):
  return {'type':'array','length':len(value),'sample_shape':shape(value[0],depth+1) if value else None}
 if isinstance(value,bool):return {'type':'boolean'}
 if isinstance(value,(int,float)):return {'type':'number'}
 if isinstance(value,str):return {'type':'string','length':len(value)}
 return {'type':type(value).__name__}

def sanitized(url):
 p=urlsplit(url);return {'host':p.hostname,'path':p.path[:200],'query_keys':sorted({x.split('=',1)[0] for x in p.query.split('&') if x})[:40]}

async def main():
 report={'time_utc':datetime.now(timezone.utc).isoformat(),'series':{},'matches':{},'api_calls':[],
         'errors':[],'checks':{},'privacy':'Response values and player identities are not stored.'}
 responses=[];failed=[]
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
  def on_response(r):
   if urlsplit(r.url).hostname==API and len(responses)<400:responses.append(r)
  def on_failed(req):
   if urlsplit(req.url).hostname==API and len(failed)<100:failed.append({'request':sanitized(req.url),'error_type':str(req.failure or '').split(':',1)[0][:100]})
  page.on('response',on_response);page.on('requestfailed',on_failed)
  async def visit(url):
   r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
   await page.wait_for_timeout(3000)
   return r.status if r else None
  try:
   await visit(BASE+'/category')
   anchors=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>({url:e.href,text:e.innerText}))')
   for a in anchors:
    m=re.search(r'/category/ringette2026/([^/?#]+)',a['url'],re.I)
    if m and re.match(r'^D(?:[_-]|$)',m[1],re.I) and m[1] not in SERIES:SERIES.append(m[1])
  except Exception as e:report['errors'].append('discovery:'+type(e).__name__)
  ids=set(KNOWN)
  for code in SERIES:
   item={'views':{},'linked_match_ids':[]}
   for view in ('groups','stars','matches'):
    try:
     item['views'][view]={'status':await visit(f'{BASE}/category/ringette2026/{code}/{view}')}
     urls=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
     for u in urls:
      if urlsplit(u).hostname!='tulospalvelu.ringette.fi':continue
      m=re.search(r'/match/(\d+)',urlsplit(u).path)
      if m:ids.add(int(m[1]));item['linked_match_ids'].append(int(m[1]))
    except Exception as e:item['views'][view]={'error_type':type(e).__name__}
   item['linked_match_ids']=sorted(set(item['linked_match_ids']))
   report['series'][code]=item
  # Capture a sample of match API payload schemas for past and future fixture IDs.
  for mid in sorted(ids)[:20]:
   item={'id':mid,'tabs':{}}
   try:
    item['status']=await visit(f'{BASE}/match/{mid}/match')
    headings=await page.locator('h1,h2,h3').all_inner_texts()
    item['is_D']=any('D-jun' in h for h in headings)
    if item['is_D']:
     for tab in ('KOKOONPANOT','TILASTOT'):
      try:
       await page.locator('[role="tab"]').filter(has_text=re.compile(tab,re.I)).first.click(timeout=6000)
       await page.wait_for_timeout(2500)
       item['tabs'][tab]={'opened':True,'table_count':await page.locator('table').count(),
                          'row_count':await page.locator('table tr').count()}
      except Exception as e:item['tabs'][tab]={'opened':False,'error_type':type(e).__name__}
   except Exception as e:item['error_type']=type(e).__name__
   report['matches'][str(mid)]=item
  await page.wait_for_timeout(1000)
  for r in responses:
   record={'request':sanitized(r.url),'status':r.status,'method':r.request.method,
           'content_type':(r.headers.get('content-type') or '').split(';')[0]}
   if r.status==200 and 'json' in record['content_type']:
    try:
     payload=await r.json()
     record['schema']=shape(payload)
    except Exception as e:record['schema_error_type']=type(e).__name__
   report['api_calls'].append(record)
  await browser.close()
 report['failed_requests']=failed
 report['checks']={'series_count':len(SERIES),'match_ids_discovered':len(ids),'match_pages_sampled':len(report['matches']),
                   'api_responses':len(responses),'api_failures':len(failed),
                   'schema_endpoints':sorted(set(x['request']['path'] for x in report['api_calls'] if 'schema' in x))}
 (OUT/'api_kokonaisraportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report['checks'],ensure_ascii=False,indent=2))

if __name__=='__main__':asyncio.run(main())
