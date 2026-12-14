#!/usr/bin/env python3
"""Public D match tabs: structure-only diagnostic, no player rows collected."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from playwright.async_api import async_playwright

OUT = Path('ottelut_diagnostiikka_tulokset')
OUT.mkdir(exist_ok=True)
BASE = 'https://tulospalvelu.ringette.fi'
MATCHES = {'D_ES_581075': 581075, 'D_ES_581078': 581078, 'D_ES_581079': 581079}
TABS = {'kokoonpanot': 'KOKOONPANOT', 'tilastot': 'TILASTOT'}

async def snapshot(page, prefix):
    data = {
        'url_path': '/' + page.url.split('/', 3)[-1].split('?', 1)[0],
        'table_count': await page.locator('table').count(),
        'table_row_count': await page.locator('table tr').count(),
        'role_row_count': await page.locator('[role="row"]').count(),
        'headings': (await page.locator('h1,h2,h3').all_inner_texts())[:15],
        'table_headers': await page.locator('table').evaluate_all('''tables => tables.map(t =>
            [...t.querySelectorAll('tr')].slice(0,1).map(r =>
                [...r.querySelectorAll('th,td')].map(c => c.innerText.trim().slice(0,60))))'''),
    }
    await page.screenshot(path=str(OUT / (prefix + '.png')), full_page=True, animations='disabled')
    return data

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(), 'matches': {},
              'note': 'Structure-only diagnostic. Some screenshot content may include public player names.'}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width': 1440, 'height': 900})
            for name, match_id in MATCHES.items():
                result = {'match_id': match_id, 'tabs': {}}
                try:
                    response = await page.goto(f'{BASE}/match/{match_id}', wait_until='domcontentloaded', timeout=30000)
                    result['http_status'] = response.status if response else None
                    await page.wait_for_timeout(4000)
                    result['overview'] = await snapshot(page, name + '_ottelu')
                    for key, label in TABS.items():
                        try:
                            tab = page.get_by_text(label, exact=True).first
                            await tab.click(timeout=8000)
                            await page.wait_for_timeout(4500)
                            result['tabs'][key] = await snapshot(page, name + '_' + key)
                            result['tabs'][key]['opened'] = True
                        except Exception as exc:
                            result['tabs'][key] = {'opened': False, 'error_type': type(exc).__name__}
                except Exception as exc:
                    result['error_type'] = type(exc).__name__
                report['matches'][name] = result
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUT / 'otteluraportti_v3.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        for name, result in report['matches'].items():
            print(name, 'HTTP', result.get('http_status'),
                  'tabs', {k: v.get('opened') for k, v in result.get('tabs', {}).items()})

if __name__ == '__main__':
    asyncio.run(main())
