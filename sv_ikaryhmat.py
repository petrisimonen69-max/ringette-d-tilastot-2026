#!/usr/bin/env python3
"""Vain ryhmätilastot julkaistavaksi. Henkilötietoja käsitellään hetkellisesti muistissa."""
import argparse, asyncio, collections, json, re
from pathlib import Path
from urllib.parse import urlsplit

API='ringette.api.torneopal.com'
SITE='https://tulospalvelu.ringette.fi'
MIN_GROUP=15

def year(value):
    if isinstance(value,bool) or not re.fullmatch(r'20\d{2}',str(value)):
        return None
    n=int(value)
    return n if 2000 <= n <= 2026 else None

def extract(payload, mid):
    m=payload.get('match') if isinstance(payload,dict) else None
    if not isinstance(m,dict) or str(m.get('match_id'))!=str(mid):return None
    rows=m.get('lineups')
    return rows if isinstance(rows,list) and rows else None

def aggregate(stats, match_payloads, minimum=MIN_GROUP):
    """Palauttaa vain ryhmäkohtaiset, kynnysarvon ylittävät yhteenvetotiedot."""
    chosen={str(x['id']):x for x in stats.get('matches',[]) if x.get('verified') and re.fullmatch(r'\d+',str(x.get('id','')))}
    by_player=collections.defaultdict(set)
    found=set()
    for mid,payload in match_payloads.items():
        if str(mid) not in chosen:continue
        rows=extract(payload, mid)
        if not rows:continue
        found.add(str(mid))
        for x in rows:
            if not isinstance(x,dict):continue
            pid=x.get('player_id');tid=x.get('team_id')
            if pid and tid:
                by_player[(str(pid),str(tid))].add(year(x.get('birthyear')))
    groups=collections.defaultdict(list)
    unavailable=0
    for x in stats.get('players',[]):
        key=(str(x.get('player_id')),str(x.get('team_id')))
        years=by_player.get(key,set())
        if len(years)!=1 or None in years:
            unavailable+=1;continue
        y=next(iter(years))
        try:
            games=int(x['O']);goals=int(x['M']);assists=int(x['S']);points=int(x['P'])
            if min(games,goals,assists,points)<0 or goals+assists!=points:raise ValueError()
        except (ValueError,KeyError,TypeError):
            unavailable+=1;continue
        groups[('ika',y)].append((key,games,goals,assists,points))
        groups[('alue',str(x.get('alue','')),y)].append((key,games,goals,assists,points))
        groups[('joukkue',str(x.get('team_id','')),y)].append((key,games,goals,assists,points))
    team_labels={str(t.get('team_id')):str(t.get('joukkue','')) for t in stats.get('teams',[])}
    output=[]
    for group,entries in sorted(groups.items(),key=lambda x:str(x[0])):
        # Ryhmän yksilöllinen pelaajatunniste lasketaan kerran; epäselvät monirivit piilotetaan.
        unique={v[0] for v in entries}
        if len(unique)<minimum or len(unique)!=len(entries):continue
        _,*labels=group
        data={'taso':group[0],'syntymavuosi':group[-1], 'pelaajia':len(unique),
              'ottelumerkintoja':sum(v[1] for v in entries),
              'maalit':sum(v[2] for v in entries),'syotot':sum(v[3] for v in entries),
              'pisteet':sum(v[4] for v in entries)}
        if group[0]=='alue': data['alue']=group[1]
        if group[0]=='joukkue':
            if group[1] not in team_labels:continue
            data['joukkue']=team_labels[group[1]]
        output.append(data)
    # Ei julkaista yhteistotaleja, joista pieniä piilotettuja luokkia voisi päätellä.
    # Jos yksikin ottelu puuttuu, EI julkaista ikäyhteenvedon lukuarvoja.
    complete = bool(chosen) and len(found)==len(chosen)
    return {'tila':'ok' if complete else 'puutteellinen', 'minimiryhma':minimum,
            'yhteenveto':output if complete else [],
            'huomautus':'Vain vähintään 15 pelaajan ryhmät. Pelaajakohtaisia tietoja ei julkaista.'}

async def collect(ids):
    from playwright.async_api import async_playwright
    received={}
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(headless=True)
        page=await browser.new_page(locale='fi-FI')
        for mid in ids:
            pending=[];candidates=[]
            async def capture(response):
                try:
                    data=await response.json()
                    if extract(data,mid):candidates.append(data)
                except Exception:pass
            def observed(resp):
                u=urlsplit(resp.url)
                if u.hostname==API and u.path.endswith('/getMatch') and resp.status==200:
                    pending.append(asyncio.create_task(capture(resp)))
            page.on('response',observed)
            try:
                await page.goto(f'{SITE}/match/{mid}/match',wait_until='domcontentloaded',timeout=30000)
                await page.wait_for_timeout(2200)
                if pending: await asyncio.gather(*pending)
                if candidates:received[mid]=candidates[-1]
            except Exception:pass
            finally:page.remove_listener('response',observed)
        await browser.close()
    return received

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--stats',default='data/tilastot.json')
    parser.add_argument('--output',default='data/sv_ikaryhmat.json')
    args=parser.parse_args()
    stats=json.loads(Path(args.stats).read_text(encoding='utf-8'))
    ids=sorted({str(m['id']) for m in stats['matches'] if m.get('verified') and re.fullmatch(r'\d+',str(m.get('id','')))})
    records=asyncio.run(collect(ids))
    result=aggregate(stats,records)
    if result['tila']!='ok':
        # Ei ylikirjoiteta aiempaa raporttia uusilla puutteellisilla tuloksilla.
        raise SystemExit('Kaikkia otteluita ei voitu lukea; julkaisu estetty.')
    target=Path(args.output);target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Ryhmitelty tiedosto muodostettu; yksilötietoja ei tulostettu.')
if __name__=='__main__':main()
