#!/usr/bin/env python3
"""Read-only match page inspection; no player names or private payloads saved."""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

BASE = 'https://tulospalvelu.ringette.fi'
OUTPUT = Path('ottelut_diagnostiikka_tulokset')
OUTPUT.mkdir(parents=True, exist_ok=True)
MATCHES = {'ES_581075': '581075', 'ES_581078': '581078', 'ES_581079': '581079', 'ES_583005': '583005'}

def safe_path(url):
    p = urlsplit(url)
    return p.path[:180] if p.hostname == 'tulospalvelu.ringette.fi' else None

async def inspect(page, name, url):
    result = {'match_id': name.split('_')[-1], 'tested_url_path': safe_path(url),
              'requests': [], 'api_statuses': [], 'errors': []}
    def on_response(response):
        if len(result['api_statuses']) < 40 and response.request.resource_type in ('xhr', 'fetch'):
            result['api_statuses'].append({'host': urlsplit(response.url).hostname,
                                           'status': response.status, 'resource_type': response.request.resource_type})
    page.on('response', on_response)
    try:
        response = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        await page.wait_for_timeout(8000)
        result['status'] = response.status if response else None
        result['title'] = (await page.title())[:100]
        result['table_count'] = await page.locator('table').count()
        result['table_row_count'] = await page.locator('table tr').count()
        result['role_row_count'] = await page.locator('[role="row"]').count()
        result['section_headings'] = (await page.locator('h1,h2,h3,[role="tab"]').all_inner_texts())[:30]
        # Only column labels; never store actual player rows.
        result['table_headers'] = await page.locator('table').evaluate_all('''tables => tables.map(t =>
          [...t.querySelectorAll('tr')].slice(0,1).map(r =>
            [...r.querySelectorAll('th,td')].map(c => c.innerText.trim().slice(0,50))))''')
        result['match_links'] = await page.locator('a[href]').evaluate_all('''links => links.map(a => {
          const u=new URL(a.href); return u.hostname==='tulospalvelu.ringette.fi' && /^\\/match\\/\\d+/.test(u.pathname) ? u.pathname : null
        }).filter(Boolean).slice(0,30)''')
        await page.screenshot(path=str(OUTPUT / f'{name}.png'), full_page=True, animations='disabled')
    except Exception as exc:
        result['errors'].append(type(exc).__name__)
    finally:
        page.remove_listener('response', on_response)
    return result

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(), 'matches': {},
              'note': 'Only public page structures, headers and screenshot evidence. No player records extracted.'}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width':1440,'height':900})
            for name, match_id in MATCHES.items():
                # Try both observed URL forms, excluding the generic /match/ landing page.
                report['matches'][name] = []
                for suffix in ('', '/match'):
                    url = f'{BASE}/match/{match_id}{suffix}'
                    report['matches'][name].append(await inspect(page, name + ('_details' if suffix else '_main'), url))
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUTPUT / 'otteluraportti_v2.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        for name, views in report['matches'].items():
            print(name, [(x.get('status'), x.get('table_count'), x.get('table_row_count')) for x in views])

if __name__ == '__main__':
    asyncio.run(main())
