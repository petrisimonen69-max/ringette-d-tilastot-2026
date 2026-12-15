#!/usr/bin/env python3
"""Ringette D: capture category and group API data, with transparent coverage audit.
Season statistics are never labelled verified autumn statistics.
"""
import asyncio, collections, json, re
from datetime import date
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi'
API='ringette.api.torneopal.com'
OUT=Path('data/tilastot.json'); AUDIT=Path('data/keruuraportti.json')
AREAS=('ES','LS','IS')

def area(code):
 return next((x for x in AREAS if re.search(r'(?:^|[_-])'+x+r'(?:[_-]|$)',str(code),re.I)),'TUNTEMATON')

def integer(x):
 try:return int(x) if x not in (None,'') else None
 except (ValueError,TypeError):return None

def groups_in_category(category):
 """Extract real group IDs from getCategory, no invented identifiers."""
 result=[]
 if not isinstance(category,dict):return result
 for g in category.get('groups') or []:
  if isinstance(g,dict) and g.get('group_id') is not None:
   result.append({'competition_id':str(category.get('competition_id') or ''),
                  'category_id':str(category.get('category_id') or ''),
                  'category_code':str(category.get('category_abbrevation') or ''),
                  'group_id':str(g['group_id']), 'group_name':str(g.get('group_name') or '')})
 return result

def normalize_players(rows,code,group=''):
 out=[]
 for p in rows or []:
  if not isinstance(p,dict):continue
  name=p.get('player_name') or ' '.join(filter(None,(p.get('first_name'),p.get('last_name'))))
  if not name:continue
  out.append({'alue':area(code),'sarja':code,'lohko':group,'pelaaja':name,
   'joukkue':p.get('team_name') or '', 'player_id':p.get('player_id'),'team_id':p.get('team_id'),
   'O':integer(p.get('matches_played') if p.get('matches_played') is not None else p.get('matches')),
   'M':integer(p.get('goals')),'S':integer(p.get('assists')),'P':integer(p.get('points')),
   'R':integer(p.get('penaltyminutes')),'data_period':'koko_kausi_ei_syksyrajattu'})
 return out

def normalize_teams(rows,code,group=''):
 out=[]
 for t in rows or []:
  if not isinstance(t,dict):continue
  name=t.get('team_name') or t.get('name')
  if not name:continue
  out.append({'alue':area(code),'sarja':code,'lohko':group,'joukkue':name,'team_id':t.get('team_id'),
   'O':integer(t.get('matches_played')),'V':integer(t.get('matches_won')),
   'T':integer(t.get('matches_tied')),'H':integer(t.get('matches_lost')),
   'MT':integer(t.get('goals_for')),'MP':integer(t.get('goals_against')),
   'ME':integer(t.get('goals_diff')),'P':integer(t.get('points'))})
 return out

def validate(players,teams):
 problems=collections.Counter()
 for p in players:
  if None not in (p['M'],p['S'],p['P']) and p['M']+p['S']!=p['P']:problems['player_points_mismatch']+=1
 for t in teams:
  if None not in (t['MT'],t['MP'],t['ME']) and t['MT']-t['MP']!=t['ME']:problems['team_goal_difference_mismatch']+=1
 return dict(problems)

def normalize_match(match):
    """Extract only explicit D-series, ISO-dated fixtures; never infer final status."""
    if not isinstance(match, dict):
        return None
    code = str(match.get('category_abbrevation') or match.get('category_id') or '')
    if not re.match(r'^D(?:[_-]|$)', code, re.I):
        return None
    raw = str(match.get('match_date') or match.get('date') or match.get('match_start') or '')
    iso = raw[:10]
    try:
        parsed = date.fromisoformat(iso)
    except ValueError:
        return None
    if not date(2026, 8, 1) <= parsed <= date(2026, 12, 31):
        return None
    mid = match.get('match_id')
    if mid is None:
        return None
    status = str(match.get('match_status') or match.get('status') or '').lower()
    finished = status in ('finished', 'final', 'played', 'completed', 'päättynyt')
    return {'id': mid, 'date': iso, 'sarja': code, 'alue': area(code),
            'status': status or 'tuntematon', 'verified': finished}


async def main():
 now=datetime.now(timezone.utc).isoformat()
 report={'updated':now,'endpoint_counts':{},'categories':[],'groups_expected':[],
         'groups_received':[],'rejections':[],'errors':[],'checks':{},'match_audit':{'candidate_count':0,'autumn_count':0,'completed_verified':0,'unresolved_status':0}}
 data={'updated':now,'state':'virhe','period':'2026-08-01/2026-12-31','period_verified':False,
       'players':[],'teams':[],'matches':[],'regions':{},'series':[], 'warnings':[]}
 captured=[];pending=[];counts=collections.Counter();codes={'D_ES','D_LS'}
 try:
  async with async_playwright() as pw:
   browser=await pw.chromium.launch(headless=True)
   page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
   async def read_response(r):
    endpoint=urlsplit(r.url).path.rsplit('/',1)[-1]
    try:
     payload=await r.json()
     if isinstance(payload,dict):captured.append((endpoint,payload))
    except Exception as e:report['errors'].append('response:'+endpoint+':'+type(e).__name__)
   def response(r):
    if urlsplit(r.url).hostname!=API:return
    endpoint=urlsplit(r.url).path.rsplit('/',1)[-1];counts[endpoint]+=1
    if r.status==200 and endpoint in ('getCategories','getCategory','getGroup','getMatches','getMatch'):
     pending.append(asyncio.create_task(read_response(r)))
   page.on('response',response)
   async def visit(url):
    r=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(4000)
    if r and r.status>=400:raise RuntimeError('HTTP '+str(r.status))
   await visit(BASE+'/category')
   for a in await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)'):
    if urlsplit(a).hostname!='tulospalvelu.ringette.fi':continue
    m=re.search(r'/category/ringette2026/([^/?#]+)',a,re.I)
    if m and re.match(r'^D(?:[_-]|$)',m[1],re.I):codes.add(m[1])
   for code in sorted(codes):
    try:
     await visit(f'{BASE}/category/ringette2026/{code}/groups')
     await visit(f'{BASE}/category/ringette2026/{code}/stars')
    except Exception as e:report['errors'].append(code+':'+type(e).__name__)
   for code in sorted(codes):
    try:
     await visit(f'{BASE}/category/ringette2026/{code}/groups')
     hrefs=await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
     for href in list(dict.fromkeys(hrefs)):
      parsed=urlsplit(href)
      if parsed.hostname=='tulospalvelu.ringette.fi' and re.search(r'/group/ringette2026/[^/]+/\d+',parsed.path):
       try:await visit(href)
       except Exception as exc:report['errors'].append('group_link:'+type(exc).__name__)
    except Exception as exc:report['errors'].append('group_list:'+type(exc).__name__)
   if pending:await asyncio.gather(*pending)
   await browser.close()
 except Exception as e:report['errors'].append('browser:'+type(e).__name__+':'+str(e)[:150])
 categories={};groups={};raw_matches={}
 for endpoint,payload in captured:
  if endpoint=='getMatches':
   for match in payload.get('matches') or []:
    if isinstance(match,dict) and match.get('match_id') is not None:
     raw_matches[str(match['match_id'])]=match
  if endpoint=='getCategories':
   for c in payload.get('categories') or []:
    if isinstance(c,dict) and re.match(r'^D(?:[_-]|$)',str(c.get('category_abbrevation') or ''),re.I):
     codes.add(str(c['category_abbrevation']))
  elif endpoint=='getCategory':
   c=payload.get('category')
   if not isinstance(c,dict):report['rejections'].append({'endpoint':endpoint,'reason':'category_missing'});continue
   code=str(c.get('category_abbrevation') or '')
   if re.match(r'^D(?:[_-]|$)',code,re.I):
    categories[(str(c.get('competition_id')),str(c.get('category_id')))] = c
  elif endpoint=='getGroup':
   g=payload.get('group')
   if isinstance(g,dict):groups[(str(g.get('competition_id')),str(g.get('category_id')),str(g.get('group_id')))] = g
 for c in categories.values():
  code=str(c['category_abbrevation']);expected=groups_in_category(c)
  report['categories'].append({'code':code,'category_id':c.get('category_id'),'group_count':len(expected),
                               'category_player_rows':len(c.get('player_statistics') or []),
                               'category_team_rows':len(c.get('teams') or [])})
  report['groups_expected']+=expected
  # Category-level player statistics are real API data even without getGroup.
  data['players']+=normalize_players(c.get('player_statistics'),code)
  # Category teams often lack standings: keep missing metrics as null, not zero.
  data['teams']+=normalize_teams(c.get('teams'),code)
 for g in groups.values():
  code=str(g.get('category_abbrevation') or '')
  if not re.match(r'^D(?:[_-]|$)',code,re.I):continue
  report['groups_received'].append({'code':code,'group_id':g.get('group_id')})
  # Prefer group-level standings if present, but never duplicate category totals.
  for t in normalize_teams(g.get('teams'),code,str(g.get('group_name') or '')):
   if any(t.get('team_id')==x.get('team_id') and t.get('sarja')==x.get('sarja') for x in data['teams']):
    data['teams']=[x for x in data['teams'] if not (x.get('team_id')==t.get('team_id') and x.get('sarja')==t.get('sarja'))]
   data['teams'].append(t)
 if not categories:report['rejections'].append({'endpoint':'getCategory','reason':'no_D_category_payloads'})
 # getMatches returns candidate fixtures, but an explicit completion flag is required.
 for match in raw_matches.values():
  record=normalize_match(match)
  if record:data['matches'].append(record)
 report['match_audit']={'candidate_count':len(raw_matches),'autumn_count':len(data['matches']),
                        'completed_verified':sum(bool(m['verified']) for m in data['matches']),
                        'unresolved_status':sum(not m['verified'] for m in data['matches'])}
 data['series']=[{'code':c,'region':area(c)} for c in sorted(codes)]
 for a in AREAS:
  pc=sum(p['alue']==a for p in data['players']);tc=sum(t['alue']==a for t in data['teams'])
  data['regions'][a]={'players':pc,'teams':tc,'state':'osittain' if pc or tc else 'puuttuu'}
 report['endpoint_counts']=dict(counts)
 report['checks']={'series_identified':len(codes),'categories_parsed':len(categories),
  'groups_expected':len(report['groups_expected']),'groups_received':len(report['groups_received']),
  'player_rows':len(data['players']),'team_rows':len(data['teams']),
  'validation_issues':validate(data['players'],data['teams']),
  'autumn_verified':False,'all_series_verified':False,'match_candidates':len(raw_matches),'autumn_match_rows':len(data['matches'])}
 data['state']='osittain' if data['players'] or data['teams'] else 'virhe'
 data['warnings']=['Tilastot ovat getCategory/getGroup-rajapintojen kausitietoja, eivät varmennettuja syksyn 2026 tilastoja.',
  'Ottelukohtainen pelaajatilastojen laskenta ja kaikkien D-sarjojen kattavuus ovat keskeneräisiä.']
 OUT.parent.mkdir(parents=True,exist_ok=True)
 AUDIT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 if categories and (data['players'] or data['teams']):
  OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
 else:raise SystemExit('API-keruu ei tuottanut hyväksyttävää D-sarjan aineistoa; vanha tilastotiedosto säilytetty.')
 print('Tarkistukset:',json.dumps(report['checks'],ensure_ascii=False))
 print('API-vastaukset:',report['endpoint_counts'])

if __name__=='__main__':asyncio.run(main())
