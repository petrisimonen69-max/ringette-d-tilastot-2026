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

async def main():
 old=json.loads(DATA.read_text(encoding='utf-8'))
 ids=sorted({str(m['id']) for m in old.get('matches',[]) if m.get('verified') and m.get('id') is not None})
 audit={'updated':datetime.now(timezone.utc).isoformat(),'candidates':len(ids),'accepted':[], 'rejected':{},'errors':[]}
 accepted={}
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True)
  page=await browser.new_page(locale='fi-FI')
  for mid in ids:
   pending=[];payloads=[]
   async def capture(response):
    try:payloads.append(await response.json())
    except Exception as exc:audit['errors'].append(mid+':'+type(exc).__name__)
   def on_response(response):
    u=urlsplit(response.url)
    if u.hostname==API and u.path.endswith('/getMatch') and response.status==200:
     pending.append(asyncio.create_task(capture(response)))
   page.on('response',on_response)
   try:
    await page.goto(f'{SITE}/match/{mid}/match',wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(2200)
    if pending:await asyncio.gather(*pending)
    parsed=None;reason='no_getMatch_response'
    for payload in payloads:
     candidate,why=parse_match(payload)
     if candidate and candidate[0]['match_id']==mid:parsed=candidate;reason=None;break
     reason=why or 'match_id_mismatch'
    if parsed:accepted[mid]=parsed;audit['accepted'].append(mid)
    else:audit['rejected'][mid]=reason
   except Exception as exc:audit['rejected'][mid]='navigation_'+type(exc).__name__
   finally:page.remove_listener('response',on_response)
  await browser.close()
 audit['accepted_count']=len(accepted);audit['missing_count']=len(ids)-len(accepted)
 AUDIT.parent.mkdir(parents=True,exist_ok=True)
 AUDIT.write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
 # Never publish incomplete season totals as a complete player leaderboard.
 if not ids or not accepted:
  raise SystemExit('Yhtään hyväksyttyä ottelua ei saatu; vanha tilastot.json säilytettiin.')
 old['players']=aggregate(accepted.values());old['updated']=audit['updated'];old['coverage']={'accepted':len(accepted),'expected':len(ids),'missing_ids':sorted(audit['rejected'])}
 old['period_verified']=len(accepted)==len(ids) # Only enumerated matches; nationwide coverage unverified.
 old['state']='osittain' # Nationwide series coverage is still unverified.
 old['warnings']=[f'Pelaajatilastot kattavat {len(accepted)}/{len(ids)} tiedostossa lueteltua ottelua. Puuttuvat ottelut: '+', '.join(sorted(audit['rejected'])), 'Koko Suomen sarjakattavuus ei ole varmennettu. Osittaisia tilastoja ei saa tulkita täydelliseksi pistepörssiksi.']
 for region in old.get('regions',{}):
  old['regions'][region]['players']=sum(x['alue']==region for x in old['players'])
 DATA.write_text(json.dumps(old,ensure_ascii=False,indent=2),encoding='utf-8')
 print('Players:',len(old['players']),'Matches:',len(accepted))
if __name__=='__main__':asyncio.run(main())
