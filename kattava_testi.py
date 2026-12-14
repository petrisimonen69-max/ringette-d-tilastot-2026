#!/usr/bin/env python3
"""One-pass public Ringette D data audit. No secrets or raw response bodies exported."""
import asyncio, json, re, collections
from pathlib import Path
from datetime import datetime, timezone, date
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi'; API='ringette.api.torneopal.com'
OUT=Path('kattava_testi_tulokset');OUT.mkdir(exist_ok=True)
START=date(2026,8,1); END=date(2026,12,31)
KNOWN={'D_ES':'ES','D_LS':'LS'}

def parse_date(s):
 m=re.search(r'(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d{2})(?!\d)',s)
 if m:
  try:return date(int(m[3]),int(m[2]),int(m[1]))
  except ValueError:pass
 return None

def path(u):
 p=urlsplit(u);return p.path[:180] if p.hostname in (API,'tulospalvelu.ringette.fi') else None

async def main():
 report={'generated_utc':datetime.now(timezone.utc).isoformat(),'period':'2026-08-01/2026-12-31',
         'series':{},'matches':{},'api':{},'checks':{},'warnings':[]}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
  api_counts=collections.Counter();failures=collections.Counter();matches=set();found=dict(KNOWN)
  def on_response(r):
   if urlsplit(r.url).hostname==API:api_counts[(path(r.url),r.status)]+=1
  def on_failed(r):
   if urlsplit(r.url).hostname==API:failures[path(r.url)]+=1
  page.on('response',on_response);page.on('requestfailed',on_failed)
  async def visit(u,ms=2500):
   r=await page.goto(u,wait_until='domcontentloaded',timeout=30000)
   await page.wait_for_timeout(ms)
   return r.status if r else None
  try:
   await visit(BASE+'/category',4500)
   anchors=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>({url:e.href,label:e.innerText}))')
   for a in anchors:
    if urlsplit(a['url']).hostname!='tulospalvelu.ringette.fi':continue
    m=re.search(r'/category/ringette2026/([^/?#]+)',a['url'],re.I)
    if m and re.match(r'^D(?:[_-]|$)',m[1],re.I):
     c=m[1];found[c]=next((x for x in ('ES','LS','IS') if re.search(r'(?:^|[_-])'+x+r'(?:[_-]|$)',c,re.I)),'TUNTEMATON')
  except Exception as e:report['warnings'].append('Category discovery: '+type(e).__name__)
  for code,area in sorted(found.items()):
   item={'region':area,'pages':{},'match_ids':[],'errors':[]}
   for view in ('groups','stars','matches'):
    try:
     status=await visit(f'{BASE}/category/ringette2026/{code}/{view}',4000)
     anchors=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
     ids=set()
     for u in anchors:
      p=path(u)
      if p:
       m=re.search(r'/match/(\d+)',p)
       if m:ids.add(int(m[1]))
     matches.update(ids);item['match_ids'].extend(ids)
     item['pages'][view]={'status':status,'table_rows':await page.locator('table tr').count(),'linked_matches':len(ids)}
    except Exception as e:item['errors'].append(view+': '+type(e).__name__)
   item['match_ids']=sorted(set(item['match_ids']))
   report['series'][code]=item
  # bounded sample, including known upcoming matches and other linked IDs
  matches.update([581075,581078,581079])
  tested=0;finished=0;stats_with_data=0
  for mid in sorted(matches)[:35]:
   rec={'id':mid,'tabs':{},'checks':[]}
   try:
    rec['http_status']=await visit(f'{BASE}/match/{mid}/match',2500)
    headings=await page.locator('h1,h2,h3').all_inner_texts()
    rec['is_D']=any(re.search(r'D-jun',h,re.I) for h in headings)
    if not rec['is_D']:
     rec['excluded']='not D';report['matches'][str(mid)]=rec;continue
    tested+=1
    body=await page.locator('body').inner_text()
    dt=parse_date(body);rec['date']=dt.isoformat() if dt else None
    rec['in_autumn']=bool(dt and START<=dt<=END)
    # A date before today alone is not proof that match is finished.
    rec['status_evidence']='unknown'
    for tabkey in ('KOKOONPANOT','TILASTOT'):
     info={'clicked':False}
     try:
      tab=page.locator('[role="tab"]').filter(has_text=re.compile(tabkey,re.I)).first
      await tab.click(timeout=5000);await page.wait_for_timeout(3500)
      info['clicked']=True;info['path']=path(page.url)
      info['table_count']=await page.locator('table').count()
      info['row_count']=await page.locator('table tr').count()
      info['table_shapes']=await page.locator('table').evaluate_all('''ts=>ts.map(t=>({rows:t.querySelectorAll('tr').length,first:[...t.querySelectorAll('tr')].slice(0,2).map(r=>[...r.querySelectorAll('th,td')].map(c=>c.innerText.trim().slice(0,25)))}))''')
      # Avoid player names in JSON: record column counts, not row values.
      info['column_counts']=[len(x['first'][0]) if x['first'] else 0 for x in info['table_shapes']]
      del info['table_shapes']
      if tabkey=='TILASTOT':
       info['numeric_nonzero_cells']=await page.locator('table td').evaluate_all('''cells=>cells.filter(c=>/^\\d+$/.test(c.innerText.trim())&&Number(c.innerText.trim())>0).length''')
       if info['row_count']>0:stats_with_data+=1
      if tested<=3:await page.screenshot(path=str(OUT/f'{mid}_{tabkey.lower()}.png'),full_page=True)
     except Exception as e:info['error_type']=type(e).__name__
     rec['tabs'][tabkey.lower()]=info
   except Exception as e:rec['error_type']=type(e).__name__
   report['matches'][str(mid)]=rec
  report['api']={'responses':[{'path':p,'status':s,'count':n} for (p,s),n in sorted(api_counts.items())],
                 'failures':[{'path':p,'count':n} for p,n in failures.items()]}
  report['checks']={'D_series_discovered':len(found),'match_candidates':len(matches),'D_matches_sampled':tested,
                    'stats_tabs_with_rows':stats_with_data,'autumn_date_confirmed':sum(x.get('in_autumn',False) for x in report['matches'].values()),
                    'completed_matches_verified':finished,'player_aggregation_ready':False}
  report['warnings'].append('No completed-match flag or match-event schema verified. Do not aggregate future fixtures or use roster zeroes as results.')
  await browser.close()
 (OUT/'kattava_raportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report['checks'],ensure_ascii=False))
 print('API errors:',sum(x['count'] for x in report['api']['failures']))

if __name__=='__main__':asyncio.run(main())
