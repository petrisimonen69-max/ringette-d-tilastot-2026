#!/usr/bin/env python3
"""Read-only Ringette D group API collector; never mislabels season aggregates as autumn.
GitHub Actions + Playwright; JSON responses are observed from the public site.
"""
import asyncio,json,re,collections
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi';API='ringette.api.torneopal.com'
OUT=Path('data/tilastot.json');REPORT=Path('data/keruuraportti.json')
REGIONS={'ES':'Etelä-Suomi','LS':'Länsi-Suomi','IS':'Itä-Suomi'}

def integer(x):
 try:return int(x)
 except (TypeError,ValueError):return None

def region(code,category):
 for k,name in REGIONS.items():
  if re.search(r'(?:^|[_-])'+k+r'(?:[_-]|$)',str(code),re.I) or name.lower() in str(category.get('region_name','')).lower():return k
 return 'TUNTEMATON'

def normalize_group(g):
 if not isinstance(g,dict):return [],[]
 code=str(g.get('category_abbrevation') or g.get('category_id') or '')
 area=region(code,g);grp=str(g.get('group_name') or '')
 players=[];teams=[]
 for t in g.get('teams') or []:
  if not isinstance(t,dict):continue
  name=t.get('team_name') or t.get('name') or t.get('club_name')
  if not name:continue
  teams.append({'alue':area,'sarja':code,'lohko':grp,'joukkue':name,'team_id':t.get('team_id'),
   'O':integer(t.get('matches_played')),'V':integer(t.get('matches_won')),
   'T':integer(t.get('matches_tied')),'H':integer(t.get('matches_lost')),
   'MT':integer(t.get('goals_for')),'MP':integer(t.get('goals_against')),
   'ME':integer(t.get('goals_diff')),'P':integer(t.get('points'))})
 for p in g.get('player_statistics') or []:
  if not isinstance(p,dict):continue
  name=p.get('player_name') or ' '.join(filter(None,[p.get('first_name'),p.get('last_name')]))
  if not name:continue
  players.append({'alue':area,'sarja':code,'lohko':grp,'joukkue':p.get('team_name') or '',
   'player_id':p.get('player_id'),'team_id':p.get('team_id'),'pelaaja':name,
   'O':integer(p.get('matches_played') or p.get('matches')),
   'M':integer(p.get('goals')),'S':integer(p.get('assists')),
   'P':integer(p.get('points')),'R':integer(p.get('penaltyminutes')),
   'data_period':'kausi_2026_2027_ei_syksyrajattu'})
 return players,teams

async def main():
 try:old=json.loads(OUT.read_text(encoding='utf-8'))
 except Exception:old={}
 now=datetime.now(timezone.utc).isoformat()
 data={'updated':now,'state':'virhe','period':'2026-08-01/2026-12-31','period_verified':False,
       'players':[],'teams':[],'matches':[],'regions':{},'series':[], 'warnings':[]}
 report={'updated':now,'api_status':collections.Counter(),'groups':[],'errors':[],
         'checks':{'season_aggregates_are_not_autumn':True}}
 captured=[];pending=[];series={'D_ES','D_LS'}
 try:
  async with async_playwright() as pw:
   browser=await pw.chromium.launch(headless=True)
   page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
   def on_response(r):
    if urlsplit(r.url).hostname==API:
     report['api_status'][str(r.status)]+=1
     if urlsplit(r.url).path.endswith(('getGroup','getCategories')):
      async def read_now(response):
       try:
        payload=await response.json()
        captured.append((urlsplit(response.url).path,payload))
       except Exception as exc:
        report['errors'].append('response_read:'+type(exc).__name__+':'+str(exc)[:140])
      pending.append(asyncio.create_task(read_now(r)))
   page.on('response',on_response)
   async def visit(url):
    r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(4000)
    if r and r.status>=400:raise RuntimeError('HTTP '+str(r.status))
   try:
    await visit(BASE+'/category')
    for a in await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>({url:e.href,label:e.innerText}))'):
     if urlsplit(a['url']).hostname!='tulospalvelu.ringette.fi':continue
     m=re.search(r'/category/ringette2026/([^/?#]+)',a['url'],re.I)
     if m and re.match(r'^D(?:[_-]|$)',m[1],re.I):series.add(m[1])
   except Exception as e:report['errors'].append('category:'+type(e).__name__)
   for code in sorted(series):
    try:
     await visit(f'{BASE}/category/ringette2026/{code}/groups')
     await visit(f'{BASE}/category/ringette2026/{code}/stars')
    except Exception as e:report['errors'].append(code+':'+type(e).__name__)
   if pending:await asyncio.gather(*pending)
   # Consume all successful public group responses, dedupe by group ID.
   seen=set()
   for response_path,payload in captured:
    try:
     if not isinstance(payload,dict):continue
     if response_path.endswith('getCategories'):
      for c in payload.get('categories') or []:
       if isinstance(c,dict):
        code=str(c.get('category_abbrevation') or '')
        if re.match(r'^D(?:[_-]|$)',code,re.I):series.add(code)
      continue
     g=payload.get('group')
     if not isinstance(g,dict):continue
     code=str(g.get('category_abbrevation') or '')
     if not re.match(r'^D(?:[_-]|$)',code,re.I):continue
     key=(g.get('competition_id'),g.get('category_id'),g.get('group_id'))
     if key in seen:continue
     seen.add(key)
     pp,tt=normalize_group(g)
     data['players']+=pp;data['teams']+=tt
     report['groups'].append({'code':code,'group_id':g.get('group_id'),'players':len(pp),'teams':len(tt)})
    except Exception as e:report['errors'].append('group_parse:'+type(e).__name__+':'+str(e)[:140])
   await browser.close()
 except Exception as e:report['errors'].append('fatal:'+type(e).__name__)
 # Preserve previous verified team rows if the source is temporarily unavailable.
 if not data['teams']:
  data['teams']=[t for t in old.get('teams',[]) if t.get('joukkue')]
 # Existing old player rows were unverified, so never restore them.
 for code in sorted(series):data['series'].append({'code':code,'region':region(code,{})})
 for r in REGIONS:
  pp=sum(x.get('alue')==r for x in data['players']);tt=sum(x.get('alue')==r for x in data['teams'])
  data['regions'][r]={'players':pp,'teams':tt,'state':'osittain' if pp or tt else 'puuttuu'}
 data['state']='osittain' if data['players'] or data['teams'] else 'virhe'
 data['warnings']=['Pelaajatilastot ovat getGroup-rajapinnan koko kauden summia, eivät varmennettuja syksyn 2026 tilastoja.',
                   'Ottelukohtainen aikarajaus, otteluiden täydellisyys ja kaikkien alueiden kattavuus ovat vielä vahvistamatta.']
 report['checks'].update({'series_identified':len(series),'groups_parsed':len(report['groups']),
                          'player_rows':len(data['players']),'team_rows':len(data['teams']),
                          'autumn_verified':False})
 report['api_status']=dict(report['api_status'])
 OUT.parent.mkdir(parents=True,exist_ok=True)
 OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('API groups',report['checks'],'errors',report['errors'])

if __name__=='__main__':asyncio.run(main())
