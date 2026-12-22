#!/usr/bin/env python3
"""Ringette D: preserve existing team/match data; add verified autumn player totals."""
import asyncio, collections, json, re
from pathlib import Path
from datetime import date,datetime,timezone
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
DATA=Path('data/tilastot.json'); AUDIT=Path('data/keruuraportti.json')
SITE='https://tulospalvelu.ringette.fi'; API='ringette.api.torneopal.com'
START=date(2026,8,1); END=date(2026,12,31)

def integer(x):
 try:return int(x)
 except (TypeError,ValueError):return None

def valid_match(m):
 if not isinstance(m,dict):return False
 if not re.fullmatch(r'D(?:[_-].+)',str(m.get('category_id') or '')):return False
 try:day=date.fromisoformat(str(m.get('date'))[:10])
 except ValueError:return False
 return START<=day<=END and str(m.get('status','')).lower() in ('played','finished','completed','final')

def parse_match(payload):
 m=payload.get('match') if isinstance(payload,dict) else None
 if not valid_match(m):return None,'invalid_period_category_or_status'
 mid=str(m.get('match_id') or '')
 if not mid:return None,'missing_match_id'
 lineups=m.get('lineups') or []
 if not isinstance(lineups,list) or not lineups:return None,'no_lineups'
 goals=m.get('goals') or []
 attributed=[x for x in goals if x.get('player_id')]
 if sum(integer(x.get('goals')) or 0 for x in lineups)!=len(attributed):return None,'goal_reconciliation_failed'
 result=[]
 penalties=collections.Counter()
 for e in m.get('events') or []:
  if e.get('code')=='2min' and e.get('player_id') and e.get('team_id'):
   penalties[(str(e['player_id']),str(e['team_id']))]+=2
 for x in lineups:
  pid=x.get('player_id');tid=x.get('team_id')
  if not pid or not tid:continue
  g=integer(x.get('goals'));a=integer(x.get('assists'));p=integer(x.get('points'))
  if None in (g,a,p) or g+a!=p:return None,'points_reconciliation_failed'
  result.append({'player_id':str(pid),'team_id':str(tid),'pelaaja':x.get('player_name') or '',
   'O':1,'M':g,'S':a,'P':p,'R':penalties[(str(pid),str(tid))],
   'sarja':m['category_id'],'alue':str(m['category_id']).split('_')[-1], 'match_id':mid})
 if not result:return None,'no_player_rows'
 return result,None

def aggregate(parsed):
 result={}
 for match_rows in parsed:
  for x in match_rows:
   key=(x['player_id'],x['team_id'],x['sarja'])
   if key not in result:
    result[key]={k:x[k] for k in ('player_id','team_id','pelaaja','sarja','alue')}
    result[key].update(O=0,M=0,S=0,P=0,R=0)
   for k in ('O','M','S','P','R'):result[key][k]+=x[k]
 return sorted(result.values(),key=lambda x:(-x['P'],x['pelaaja']))


# Otteluiden löytäminen: hyväksytään vain eksplisiittiset match_id-rivit.
CATEGORIES=('D_ES','D_LS')
def discover(payload, category):
    found={}
    def walk(obj):
        if isinstance(obj,list):
            for item in obj: walk(item)
        elif isinstance(obj,dict):
            mid=obj.get('match_id')
            if mid is not None and str(mid).isdigit():
                c=str(obj.get('category_id') or category)
                day=str(obj.get('date') or obj.get('match_date') or '')[:10]
                if c==category and day:
                    try: valid=START<=date.fromisoformat(day)<=END
                    except ValueError: valid=False
                    if valid:
                        found[str(mid)]={'id':str(mid),'date':day,'sarja':c,
                                         'alue':c.split('_')[-1], 'status':str(obj.get('status') or 'unknown'), 'verified':False}
            for val in obj.values():
                if isinstance(val,(dict,list)): walk(val)
    walk(payload)
    return found

def merge_matches(previous, discovered):
    result={str(m['id']):dict(m) for m in previous if isinstance(m,dict) and m.get('id') is not None}
    for mid,m in discovered.items():
        result[mid]={**result.get(mid,{}),**m}
    return result

def publish(old, catalog, accepted, audit):
    # Ei koskaan julkaista osittaista, uudelleenlaskettua pistepörssiä.
    missing=sorted(set(catalog)-set(accepted))
    audit['missing_ids']=missing
    audit['accepted_count']=len(accepted)
    audit['catalog_count']=len(catalog)
    if missing or not accepted or not all(audit['discovery_ok'].values()):
        audit['published']=False
        return old
    result=dict(old)
    result['players']=aggregate(accepted.values())
    result['matches']=[catalog[mid] for mid in sorted(catalog)]
    result['updated']=audit['updated']
    result['coverage']={'accepted':len(accepted),'expected':len(catalog),'missing_ids':[]}
    result['period_verified']=True   # vain tunnetut ES/LS-ottelut
    result['state']='osittain'       # valtakunnallista kattavuutta ei todennettu
    result['warnings']=['D_ES- ja D_LS-ottelut käsitelty; muiden alueiden kattavuutta ei ole varmennettu.']
    for region in result.get('regions',{}):
        result['regions'][region]['players']=sum(x['alue']==region for x in result['players'])
    audit['published']=True
    return result

async def collect(page, url, endpoint):
    responses=[]
    pending=[]
    async def receive(response):
        try: responses.append(await response.json())
        except Exception: pass
    def listener(response):
        parts=urlsplit(response.url)
        if parts.hostname==API and parts.path.rstrip('/').endswith('/'+endpoint) and response.status==200:
            pending.append(asyncio.create_task(receive(response)))
    page.on('response',listener)
    try:
        await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        await page.wait_for_timeout(2800)
        if pending: await asyncio.gather(*pending)
        return responses
    finally:
        page.remove_listener('response',listener)

async def main():
    if not DATA.exists(): raise SystemExit('data/tilastot.json puuttuu')
    old=json.loads(DATA.read_text(encoding='utf-8'))
    audit={'updated':datetime.now(timezone.utc).isoformat(), 'discovery_ok':{},
           'discovered':{},'rejected':{},'published':False,'scope':list(CATEGORIES)}
    catalog=merge_matches(old.get('matches',[]),{})
    accepted={}
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        page=await browser.new_page(locale='fi-FI')
        try:
            for category in CATEGORIES:
                # Tulokset-näkymä: API:n getMatches-vastaukset poimitaan selaimen liikenteestä.
                url=f'{SITE}/category/ringette2026/{category}/matches'
                try:
                    answers=await collect(page,url,'getMatches')
                    found={}
                    for answer in answers: found.update(discover(answer,category))
                    audit['discovery_ok'][category]=bool(found)
                    audit['discovered'][category]=len(found)
                    catalog=merge_matches(list(catalog.values()),found)
                except Exception as exc:
                    audit['discovery_ok'][category]=False
                    audit['rejected']['discovery_'+category]=type(exc).__name__
            # Jokainen aiemmin tunnettu ottelu tarkistetaan uudelleen, myös fixture.
            ids=sorted(mid for mid,m in catalog.items() if m.get('sarja') in CATEGORIES and
                       START.isoformat()<=str(m.get('date',''))[:10]<=END.isoformat())
            for mid in ids:
                try:
                    answers=await collect(page,f'{SITE}/match/{mid}/match','getMatch')
                    reason='no_getMatch_response'
                    for payload in answers:
                        match=payload.get('match') if isinstance(payload,dict) else None
                        if not isinstance(match,dict) or str(match.get('match_id'))!=mid: continue
                        rows,why=parse_match(payload)
                        if rows:
                            accepted[mid]=rows
                            catalog[mid].update({'date':str(match['date'])[:10],
                                                 'sarja':match['category_id'],
                                                 'alue':match['category_id'].split('_')[-1],
                                                 'status':'played','verified':True})
                            reason=None; break
                        reason=why
                    if reason:audit['rejected'][mid]=reason
                except Exception as exc:audit['rejected'][mid]=type(exc).__name__
        finally: await browser.close()
    # Vanhat muut alueet eivät saa estää ES/LS päivitystä, eivätkä hävitä niitä.
    scoped={mid:m for mid,m in catalog.items() if m.get('sarja') in CATEGORIES and
            START.isoformat()<=str(m.get('date',''))[:10]<=END.isoformat()}
    new=publish(old,scoped,accepted,audit)
    if audit['published']:
        new['matches']=[catalog[mid] for mid in sorted(catalog)]
    AUDIT.parent.mkdir(parents=True,exist_ok=True)
    AUDIT.write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    if not audit['published']:
        raise SystemExit('Puutteellinen keruu: tilastot.json säilytettiin, katso keruuraportti.json')
    # Kirjoitetaan atomisesti; varmuuskopio aiempaan ajokertaan.
    import os
    import tempfile
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=DATA.parent,delete=False) as f:
        json.dump(new,f,ensure_ascii=False,indent=2)
        temp=f.name
    os.replace(temp,DATA)
    print('Hyväksyttyjä:',len(accepted),'Pelaajarivejä:',len(new['players']))

if __name__=='__main__': asyncio.run(main())
