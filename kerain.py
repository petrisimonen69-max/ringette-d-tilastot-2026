#!/usr/bin/env python3
"""Ringette D 2026: conservative browser collector + comprehensive validation.
No invented data. Future/unconfirmed games never count toward player totals.
"""
import asyncio, json, re, os, collections
from pathlib import Path
from datetime import datetime, date, timezone
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi'; API='ringette.api.torneopal.com'
OUT=Path('data/tilastot.json'); REPORT=Path('data/keruuraportti.json')
START=date(2026,8,1); END=date(2026,12,31)
MAX_MATCHES=int(os.getenv('MAX_MATCHES','500'))
REGIONS={'ES':'Etelä-Suomi','LS':'Länsi-Suomi','IS':'Itä-Suomi'}

def ddate(s):
 m=re.search(r'(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d{2})(?!\d)',s or '')
 if m:
  try:return date(int(m[3]),int(m[2]),int(m[1]))
  except ValueError:pass
 return None

def num(v):
 try:return int(str(v).strip())
 except (TypeError,ValueError):return None

def identify(headers):
 h={str(x).strip().lower() for x in headers}
 if len(h&{'v','t','h','mt','mp','me'})>=4:return 'team'
 return None

def standings(tables,code,region):
 out=[]
 for t in tables:
  rows=t.get('rows',[])
  if len(rows)<2 or identify(rows[0])!='team':continue
  h=rows[0]
  for row in rows[1:]:
   f={str(k or f'col{i}'):str(row[i]).strip() if i<len(row) else '' for i,k in enumerate(h)}
   name=f.get('col1') or f.get('Joukkue') or f.get('joukkue')
   if name and num(f.get('O')) is not None:
    out.append({'alue':region,'sarja':code,'joukkue':name,'O':num(f.get('O')),'V':num(f.get('V')),
                'T':num(f.get('T')),'H':num(f.get('H')),'MT':num(f.get('MT')),'MP':num(f.get('MP')),
                'ME':num(f.get('ME')),'P':num(f.get('P'))})
 return out

def extract_player_rows(tables):
 """Accept only clear name + M/S/P cells; reject header and summary tables."""
 result=[]
 for t in tables:
  for row in t.get('rows',[]):
   if len(row)<6:continue
   vals=[str(v).strip() for v in row]
   # Screen layout: jersey, name, goals, assists, points, penalties.
   if not vals[1] or vals[1].lower() in {'pelaaja','tehot','joukkue'}:continue
   if not (num(vals[2]) is not None and num(vals[3]) is not None and num(vals[4]) is not None):continue
   if num(vals[0]) is None:continue
   g,a,pts=map(num,vals[2:5]);pen=vals[5]
   if pts!=g+a:continue
   result.append({'numero':vals[0],'pelaaja':vals[1],'M':g,'S':a,'P':pts,'R':pen})
 return result

async def tables(page):
 return await page.locator('table').evaluate_all('''ts=>ts.map(t=>({rows:[...t.querySelectorAll('tr')].map(r=>[...r.querySelectorAll('th,td')].map(c=>c.innerText.trim()))}))''')

async def main():
 try:old=json.loads(OUT.read_text(encoding='utf-8'))
 except Exception:old={}
 now=datetime.now(timezone.utc); today=now.date()
 data={'updated':now.isoformat(),'state':'virhe','period':'2026-08-01/2026-12-31',
       'period_verified':False,'players':[],'teams':[],'matches':[],'regions':{},'series':[], 'warnings':[]}
 audit={'generated_utc':now.isoformat(),'series':{},'matches':{},'api':{},'issues':[], 'checks':{}}
 found={'D_ES':'ES','D_LS':'LS'}; candidates=set(); api_responses=collections.Counter()
 try:
  async with async_playwright() as pw:
   browser=await pw.chromium.launch(headless=True)
   page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
   def response(r):
    if urlsplit(r.url).hostname==API:api_responses[(urlsplit(r.url).path,r.status)]+=1
   page.on('response',response)
   async def visit(url,delay=1800):
    r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(delay)
    if r and r.status>=400:raise RuntimeError(f'HTTP {r.status}')
   try:
    await visit(BASE+'/category',3500)
    anchors=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>({href:e.href,text:e.innerText}))')
    for a in anchors:
     if urlsplit(a['href']).hostname!='tulospalvelu.ringette.fi':continue
     m=re.search(r'/category/ringette2026/([^/?#]+)',a['href'],re.I)
     if m and re.match(r'^D(?:[_-]|$)',m[1],re.I):
      c=m[1];found[c]=next((x for x in REGIONS if re.search(r'(?:^|[_-])'+x+r'(?:[_-]|$)',c,re.I)),'TUNTEMATON')
   except Exception as e:audit['issues'].append('Category discovery: '+type(e).__name__)
   for code,region in sorted(found.items()):
    audit['series'][code]={'region':region,'views':{},'match_ids':[]}
    for view in ('groups','stars','matches'):
     try:
      await visit(f'{BASE}/category/ringette2026/{code}/{view}',3000)
      if view=='groups':data['teams']+=standings(await tables(page),code,region)
      hrefs=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
      ids=set()
      for href in hrefs:
       if urlsplit(href).hostname!='tulospalvelu.ringette.fi':continue
       m=re.search(r'/match/(\d+)',urlsplit(href).path)
       if m:ids.add(int(m[1]))
      candidates.update(ids)
      audit['series'][code]['views'][view]={'ok':True,'table_rows':await page.locator('table tr').count(),'linked_match_count':len(ids)}
      audit['series'][code]['match_ids']+=sorted(ids)
     except Exception as e:
      audit['series'][code]['views'][view]={'ok':False,'error':type(e).__name__}
    audit['series'][code]['match_ids']=sorted(set(audit['series'][code]['match_ids']))
   # Only publicly discovered match links are used; never scan arbitrary IDs.
   player_acc={}; seen=set(); verified=0
   for mid in sorted(candidates)[:MAX_MATCHES]:
    item={'id':mid,'counted':False,'reasons':[]}
    try:
     await visit(f'{BASE}/match/{mid}/match',1800)
     headings=await page.locator('h1,h2,h3').all_inner_texts()
     if not any('D-jun' in x for x in headings):item['reasons'].append('not_D');audit['matches'][str(mid)]=item;continue
     body=await page.locator('body').inner_text()
     dt=ddate(body);item['date']=dt.isoformat() if dt else None
     if not dt or not START<=dt<=END:item['reasons'].append('outside_period_or_unknown')
     if dt and dt>today:item['reasons'].append('future_fixture')
     # The published page can display 0-0 before the match. Without an explicit
     # completion signal, do not count any player statistics as played.
     status_text=' '.join(headings)+' '+body[:2500]
     completed=bool(re.search(r'\b(päättynyt|lopputulos|final|finished)\b',status_text,re.I))
     item['completion_verified']=completed
     if not completed:item['reasons'].append('completion_unverified')
     await page.locator('[role="tab"]').filter(has_text=re.compile('TILASTOT',re.I)).first.click(timeout=6000)
     await page.wait_for_timeout(2500)
     tt=await tables(page); rows=extract_player_rows(tt)
     item['player_rows_detected']=len(rows)
     if not rows:item['reasons'].append('no_parseable_player_rows')
     # Never assign rows to a team by column position without checking table headings.
     item['team_attribution_verified']=False
     item['reasons'].append('team_attribution_unverified')
     if completed and dt and START<=dt<=END and rows and item['team_attribution_verified']:
      item['counted']=True;verified+=1
     data['matches'].append({'id':mid,'date':item['date'],'verified':item['counted']})
    except Exception as e:item['reasons'].append('error:'+type(e).__name__)
    audit['matches'][str(mid)]=item
   await browser.close()
 except Exception as e:audit['issues'].append('Fatal: '+type(e).__name__+': '+str(e)[:160])
 # Preserve only known-valid team standings; never reinstate falsely classified players.
 if not data['teams']:
  data['teams']=[x for x in old.get('teams',[]) if 'joukkue' in x and 'O' in x]
 for r in REGIONS:
  teams=sum(x.get('alue')==r for x in data['teams']);players=sum(x.get('alue')==r for x in data['players'])
  data['regions'][r]={'teams':teams,'players':players,'state':'osittain' if teams or players else 'puuttuu'}
 data['series']=[{'code':c,'region':r} for c,r in sorted(found.items())]
 data['state']='osittain' if data['teams'] or data['players'] else 'virhe'
 data['warnings']=['Pelaajatilastojen laskenta odottaa päättyneiden otteluiden ja joukkuejaon luotettavaa vahvistusta.',
                   'Kaikkien alueiden ja syksyn 2026 otteluiden kattavuutta ei ole vielä vahvistettu.']
 audit['api']=[{'path':p,'status':s,'count':n} for (p,s),n in sorted(api_responses.items())]
 audit['checks']={'series_found':len(found),'match_links_found':len(candidates),
                  'matches_inspected':len(audit['matches']),'completed_verified_and_attributed':verified,
                  'player_rows_published':len(data['players']),'team_rows_published':len(data['teams']),
                  'full_coverage_verified':False}
 OUT.parent.mkdir(parents=True,exist_ok=True)
 OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 REPORT.write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
 print('Tilastot:',data['state'],'joukkueet',len(data['teams']),'pelaajat',len(data['players']))
 print('Tarkistukset:',json.dumps(audit['checks'],ensure_ascii=False))

if __name__=='__main__':asyncio.run(main())
