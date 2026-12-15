#!/usr/bin/env python3
"""Capture public getMatch JSON responses for a small sample of D matches.
No credentials, cookies, headers, or request query strings are exported.
"""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

API_HOST = 'ringette.api.torneopal.com'
SITE = 'https://tulospalvelu.ringette.fi'
DATA_FILE = Path('data/tilastot.json')
OUTPUT = Path('getmatch_aineisto')
OUTPUT.mkdir(exist_ok=True)
MAX_SAMPLES = 6
SENSITIVE = re.compile(r'(password|passwd|secret|token|cookie|authorization|session|api.?key)', re.I)


def choose_matches(data):
    """Prefer completed ES/LS matches, with distinct teams if metadata exists."""
    candidates = []
    for match in data.get('matches', []):
        if not isinstance(match, dict) or not match.get('verified'):
            continue
        mid = str(match.get('id', ''))
        if not re.fullmatch(r'\d{1,12}', mid):
            continue
        if not str(match.get('date', '')).startswith('2026-'):
            continue
        if not ('2026-08-01' <= str(match['date'])[:10] <= '2026-12-31'):
            continue
        candidates.append(match)
    selected = []
    seen = set()
    for area in ('ES', 'LS', 'IS'):
        for match in candidates:
            if match.get('alue') == area and str(match['id']) not in seen:
                selected.append(match)
                seen.add(str(match['id']))
                break
    for match in candidates:
        if len(selected) >= MAX_SAMPLES:
            break
        if str(match['id']) not in seen:
            selected.append(match)
            seen.add(str(match['id']))
    return selected[:MAX_SAMPLES]


def redact(value):
    if isinstance(value, dict):
        return {k: '[REDACTED]' if SENSITIVE.search(k) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


async def main():
    report = {'generated_utc': datetime.now(timezone.utc).isoformat(), 'matches': [], 'errors': []}
    try:
        data = json.loads(DATA_FILE.read_text(encoding='utf-8'))
        matches = choose_matches(data)
    except Exception as exc:
        matches = []
        report['errors'].append('input:' + type(exc).__name__)
    if not matches:
        report['errors'].append('No eligible completed autumn 2026 matches in data/tilastot.json')
    else:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI')
            for match in matches:
                mid = str(match['id'])
                item = {'match_id': mid, 'date': match.get('date'), 'area': match.get('alue'),
                        'responses': [], 'error_types': []}
                pending = []

                async def capture(response):
                    try:
                        payload = await response.json()
                        filename = f'getMatch_{mid}_{len(item["responses"]) + 1}.json'
                        (OUTPUT / filename).write_text(
                            json.dumps(redact(payload), ensure_ascii=False, indent=2), encoding='utf-8')
                        item['responses'].append({'file': filename, 'status': response.status,
                                                  'top_level_keys': list(payload) if isinstance(payload, dict) else []})
                    except Exception as exc:
                        item['error_types'].append('response:' + type(exc).__name__)

                def on_response(response):
                    parsed = urlsplit(response.url)
                    if parsed.hostname == API_HOST and parsed.path.endswith('/getMatch'):
                        if response.status == 200:
                            pending.append(asyncio.create_task(capture(response)))
                        else:
                            item['error_types'].append('HTTP_' + str(response.status))

                page.on('response', on_response)
                try:
                    response = await page.goto(f'{SITE}/match/{mid}/match',
                                               wait_until='domcontentloaded', timeout=30000)
                    item['page_status'] = response.status if response else None
                    await page.wait_for_timeout(4500)
                    for tab in ('KOKOONPANOT', 'TILASTOT'):
                        try:
                            locator = page.locator('[role="tab"]').filter(has_text=re.compile(tab, re.I))
                            if await locator.count():
                                await locator.first.click(timeout=6000)
                                await page.wait_for_timeout(2500)
                        except Exception as exc:
                            item['error_types'].append('tab_' + tab + ':' + type(exc).__name__)
                    if pending:
                        await asyncio.gather(*pending)
                except Exception as exc:
                    item['error_types'].append('navigation:' + type(exc).__name__)
                finally:
                    page.remove_listener('response', on_response)
                report['matches'].append(item)
            await browser.close()
    (OUTPUT / 'yhteenveto.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Otteluita tutkittu:', len(report['matches']))
    print('getMatch-vastauksia tallennettu:', sum(len(x['responses']) for x in report['matches']))
    print('Virheet:', report['errors'])
    if not any(x['responses'] for x in report['matches']):
        raise SystemExit('getMatch-vastauksia ei saatu. Tarkista yhteenveto.json.')


if __name__ == '__main__':
    asyncio.run(main())
