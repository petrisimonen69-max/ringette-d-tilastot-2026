#!/usr/bin/env python3
"""Vain kenttärakenne; ei pelaajatietojen arvoja tai raakavastauksia."""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SITE = 'https://tulospalvelu.ringette.fi'
API = 'ringette.api.torneopal.com'
MATCHES = ('581075', '581078')
OUTPUT = Path('sv_diagnostiikka_v2_raportti.json')
# Rajoitetaan kenttänimet yksinkertaisiin skeema-avaimiin; ei tunnisteita avaimina.
KEY = re.compile(r'^[a-zA-Z][a-zA-Z0-9_]{0,63}$')
BIRTH = re.compile(r'(^sv$|birth|syntym|year_of_birth|birth_year|born|dob)', re.I)


def typename(value):
    if value is None: return 'null'
    if isinstance(value, bool): return 'boolean'
    if isinstance(value, int): return 'integer'
    if isinstance(value, float): return 'number'
    if isinstance(value, str): return 'string'
    if isinstance(value, list): return 'array'
    if isinstance(value, dict): return 'object'
    return 'other'


def clean_keys(obj, prefix='', depth=0):
    """Palauta vain skeemapolut ja tyypit; ei ikinä kenenkään kenttäarvoja."""
    if depth > 3 or not isinstance(obj, dict): return []
    emitted=[]
    for k, v in obj.items():
        if not isinstance(k, str) or not KEY.fullmatch(k): continue
        # Vältä sanakirjojen dynaamiset avaimet (esim. tunnukset numeroina).
        path = f'{prefix}.{k}' if prefix else k
        emitted.append({'path':path,'type':typename(v),'birth_candidate': bool(BIRTH.search(k))})
        if isinstance(v, dict): emitted.extend(clean_keys(v,path,depth+1))
        elif isinstance(v,list):
            first = next((x for x in v if isinstance(x,dict)), None)
            if first is not None: emitted.extend(clean_keys(first,path+'[]',depth+1))
    return emitted[:200]


def inspect_response(payload):
    """Tarkastellaan vain match.lineups-pelaajarivejä; EI yleisiä age_group-osumia."""
    m = payload.get('match') if isinstance(payload,dict) else None
    if not isinstance(m,dict): return None
    lineups = m.get('lineups')
    if not isinstance(lineups,list): return {'lineups_type':typename(lineups),'has_player_rows':False,'fields':[]}
    sample=next((x for x in lineups if isinstance(x,dict)), None)
    fields=clean_keys(sample) if sample is not None else []
    return {'lineups_type':'array','has_player_rows':sample is not None,'fields':fields,
            'birth_candidate_paths':[f['path'] for f in fields if f['birth_candidate']]}


def status_group(status):
    if status == 200:return '200'
    if status in (401,403):return 'authorization_rejected'
    if status == 404:return '404'
    if 400 <= status < 500:return 'other_4xx'
    if 500 <= status:return '5xx'
    return 'other'


async def main():
    from playwright.async_api import async_playwright
    report={'version':2,'created_utc':datetime.now(timezone.utc).isoformat(),
            'purpose':'lineups schema only','samples':[], 'conclusion':'unconfirmed'}
    async with async_playwright() as playwright:
        browser=await playwright.chromium.launch(headless=True)
        try:
            for sample_number, match_id in enumerate(MATCHES,1):
                page=await browser.new_page(locale='fi-FI')
                slot={'sample_number':sample_number,'getMatch_responses':0,'parsed_getMatch':0,
                      'parse_failures':0,'http_status_groups':{},'lineups_found':False,
                      'player_field_schema':[], 'birth_candidate_paths':[], 'error_code':None}
                pending=[]
                async def process(response):
                    # Pidä käsittely muistissa - älä tallenna vastauksia, URL:eja tai virhetekstejä.
                    try:
                        url=urlsplit(response.url)
                        if url.hostname != API or not url.path.rstrip('/').endswith('/getMatch'):
                            return
                        slot['getMatch_responses']+=1
                        group=status_group(response.status)
                        slot['http_status_groups'][group]=slot['http_status_groups'].get(group,0)+1
                        if response.status != 200:return
                        try: payload=await response.json()
                        except Exception:
                            slot['parse_failures']+=1
                            return
                        slot['parsed_getMatch']+=1
                        inspected=inspect_response(payload)
                        if inspected and inspected.get('has_player_rows'):
                            slot['lineups_found']=True
                            previous={x['path']:x for x in slot['player_field_schema']}
                            previous.update({x['path']:x for x in inspected['fields']})
                            slot['player_field_schema']=list(previous.values())[:200]
                            slot['birth_candidate_paths']=sorted({x['path'] for x in slot['player_field_schema'] if x['birth_candidate']})
                    except Exception:
                        slot['error_code']='response_handler_failed'
                def handle(response):
                    pending.append(asyncio.create_task(process(response)))
                page.on('response',handle)
                try:
                    await page.goto(f'{SITE}/match/{match_id}/match',wait_until='domcontentloaded',timeout=30000)
                    await page.wait_for_timeout(3500)
                except Exception:
                    slot['error_code']='navigation_failed'
                finally:
                    page.remove_listener('response',handle)
                    if pending: await asyncio.gather(*pending,return_exceptions=True)
                    await page.close()
                report['samples'].append(slot)
        finally:
            await browser.close()
    if any(s['birth_candidate_paths'] for s in report['samples']):
        report['conclusion']='candidate_in_lineups_not_value_verified'
    elif any(s['lineups_found'] for s in report['samples']):
        report['conclusion']='lineups_without_obvious_birth_field'
    else: report['conclusion']='lineups_not_observed'
    OUTPUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('SV v2: raportti luotu. Tulos:',report['conclusion'])

if __name__=='__main__':
    asyncio.run(main())
