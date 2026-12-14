#!/usr/bin/env python3
"""Inspect public Ringette match tabs via real role=tab buttons.
No player records, cookies, headers, or response bodies are exported.
"""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from playwright.async_api import async_playwright

OUT = Path('ottelut_diagnostiikka_tulokset')
OUT.mkdir(exist_ok=True)
BASE = 'https://tulospalvelu.ringette.fi'
MATCHES = [581075, 581078, 581079]

async def tab_structure(page):
    return {
        'url_path': '/' + page.url.split('/', 3)[-1].split('?', 1)[0],
        'table_count': await page.locator('table').count(),
        'table_rows': await page.locator('table tr').count(),
        'role_rows': await page.locator('[role="row"]').count(),
        'headings': (await page.locator('h1,h2,h3').all_inner_texts())[:12],
        'table_headers': await page.locator('table').evaluate_all('''tables => tables.map(t =>
            [...t.querySelectorAll('tr')].slice(0,1).map(r =>
                [...r.querySelectorAll('th,td')].map(c => c.innerText.trim().slice(0,70))))'''),
    }

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(), 'matches': {},
              'note': 'This test clicks real tab buttons. Screenshots may include public names.'}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width':1440,'height':900})
            for match_id in MATCHES:
                item = {'tabs': {}}
                try:
                    response = await page.goto(f'{BASE}/match/{match_id}/match',
                                               wait_until='domcontentloaded', timeout=30000)
                    item['http_status'] = response.status if response else None
                    await page.wait_for_timeout(3500)
                    for label, key in [('KOKOONPANOT','kokoonpanot'), ('TILASTOT','tilastot')]:
                        try:
                            tab = page.get_by_role('tab', name=label, exact=True)
                            item['tabs'][key] = {'button_count': await tab.count()}
                            await tab.click(timeout=10000)
                            await page.wait_for_timeout(6000)
                            item['tabs'][key].update(await tab_structure(page))
                            item['tabs'][key]['clicked'] = True
                            await page.screenshot(path=str(OUT / f'{match_id}_{key}.png'),
                                                  full_page=True, animations='disabled')
                        except Exception as exc:
                            item['tabs'][key] = {'clicked':False,'error_type':type(exc).__name__}
                except Exception as exc:
                    item['error_type'] = type(exc).__name__
                report['matches'][str(match_id)] = item
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUT/'otteluraportti_v5.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        for mid, info in report['matches'].items():
            print(mid, [(key, value.get('clicked'),value.get('table_rows'))
                        for key,value in info.get('tabs',{}).items()])

if __name__ == '__main__':
    asyncio.run(main())
