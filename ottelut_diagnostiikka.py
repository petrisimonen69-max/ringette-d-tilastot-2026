#!/usr/bin/env python3
"""V4: inspect public match tab links and routes without collecting player data."""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

OUT = Path('ottelut_diagnostiikka_tulokset')
OUT.mkdir(exist_ok=True)
BASE = 'https://tulospalvelu.ringette.fi'
MATCH_IDS = [581075, 581078, 581079]

def path_only(url):
    parsed = urlsplit(url)
    return parsed.path[:200] if parsed.hostname == 'tulospalvelu.ringette.fi' else None

async def inspect(page, match_id):
    result = {'match_id': match_id, 'tabs': [], 'routes': [], 'errors': []}
    route_events = []
    def navigated(frame):
        if frame == page.main_frame:
            route_events.append(path_only(frame.url))
    page.on('framenavigated', navigated)
    try:
        response = await page.goto(f'{BASE}/match/{match_id}/match', wait_until='domcontentloaded', timeout=30000)
        result['http_status'] = response.status if response else None
        await page.wait_for_timeout(4000)
        candidates = await page.locator('a,button,[role="tab"]').evaluate_all('''els => els.map(e => ({
            tag:e.tagName.toLowerCase(), role:e.getAttribute('role'),
            label:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,80),
            href:e.getAttribute('href'),
            outer:e.outerHTML.slice(0,350)
        })).filter(x => /kokoonpanot|tilastot/i.test(x.label)).slice(0,20)''')
        # Remove raw outer HTML to avoid copying unexpected user or session data.
        result['tabs'] = [{'tag':x['tag'],'role':x['role'],'label':x['label'],
                           'href':path_only(x['href']) if x['href'] and x['href'].startswith('http') else x['href']}
                          for x in candidates]
        for label, key in [('KOKOONPANOT','kokoonpanot'), ('TILASTOT','tilastot')]:
            trial = {'label':label,'opened':False}
            try:
                # Try explicit observed path pattern first, then clickable semantic elements.
                direct = f'{BASE}/match/{match_id}/{key}'
                resp = await page.goto(direct,wait_until='domcontentloaded',timeout=20000)
                await page.wait_for_timeout(3500)
                trial['direct_status'] = resp.status if resp else None
                trial['direct_path'] = path_only(page.url)
                trial['table_count'] = await page.locator('table').count()
                trial['table_rows'] = await page.locator('table tr').count()
                trial['headings'] = (await page.locator('h1,h2,h3').all_inner_texts())[:12]
                trial['opened'] = trial['direct_status'] == 200
                await page.screenshot(path=str(OUT/f'{match_id}_{key}.png'),full_page=True,animations='disabled')
            except Exception as exc:
                trial['error_type'] = type(exc).__name__
            result['routes'].append(trial)
        result['navigations'] = [p for p in route_events if p][-15:]
    except Exception as exc:
        result['errors'].append(type(exc).__name__)
    finally:
        page.remove_listener('framenavigated',navigated)
    return result

async def main():
    report = {'created_utc':datetime.now(timezone.utc).isoformat(), 'matches':{},
              'note':'Route diagnostic; 200 does not prove player statistics exist.'}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
            for match_id in MATCH_IDS:
                report['matches'][str(match_id)] = await inspect(page,match_id)
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUT/'otteluraportti_v4.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        for k,v in report['matches'].items():
            print(k,'tabs',len(v['tabs']),'routes',[(r['label'],r.get('direct_status'),r.get('table_rows')) for r in v['routes']])

if __name__=='__main__':
    asyncio.run(main())
