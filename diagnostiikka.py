#!/usr/bin/env python3
"""Ringette public-page diagnostics. Do not record credentials or response bodies."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

OUT = Path('diagnostiikka_tulokset')
OUT.mkdir(exist_ok=True)
URLS = {
    'D_ES_groups': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/groups',
    'D_ES_stars': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/stars',
    'sarjat': 'https://tulospalvelu.ringette.fi/category',
}

def safe_path(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname != 'tulospalvelu.ringette.fi':
        return None
    return parsed.path[:250]

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(), 'pages': {}}
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            context = await browser.new_context(locale='fi-FI', viewport={'width': 1440, 'height': 900})
            page = await context.new_page()
            for name, url in URLS.items():
                info = {'url_path': safe_path(url), 'requests': [], 'http_errors': [],
                        'request_failures': [], 'console_error_count': 0, 'page_error_count': 0}
                def on_request(request):
                    path = safe_path(request.url)
                    if path is not None and len(info['requests']) < 150:
                        info['requests'].append({'method': request.method, 'path': path,
                                                 'resource_type': request.resource_type})
                def on_response(response):
                    if response.status >= 400 and len(info['http_errors']) < 50:
                        info['http_errors'].append({'status': response.status,
                                                    'origin': urlsplit(response.url).hostname or 'unknown',
                                                    'path': safe_path(response.url)})
                def on_failed(request):
                    if len(info['request_failures']) < 50:
                        info['request_failures'].append({'origin': urlsplit(request.url).hostname or 'unknown',
                                                         'path': safe_path(request.url),
                                                         'type': request.resource_type})
                def on_console(message):
                    if message.type == 'error':
                        info['console_error_count'] += 1
                def on_pageerror(error):
                    info['page_error_count'] += 1
                handlers = [('request', on_request), ('response', on_response),
                            ('requestfailed', on_failed), ('console', on_console), ('pageerror', on_pageerror)]
                for event, handler in handlers:
                    page.on(event, handler)
                try:
                    response = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
                    await page.wait_for_timeout(9000)
                    info['http_status'] = response.status if response else None
                    info['title'] = (await page.title())[:120]
                    info['tables'] = await page.locator('table').count()
                    info['table_rows'] = await page.locator('table tr').count()
                    info['role_rows'] = await page.locator('[role="row"]').count()
                    info['body_text_length'] = len(await page.locator('body').inner_text())
                    await page.screenshot(path=str(OUT / f'{name}.png'), full_page=True, animations='disabled')
                except Exception as exc:
                    info['navigation_error_type'] = type(exc).__name__
                finally:
                    report['pages'][name] = info
                    for event, handler in handlers:
                        page.remove_listener(event, handler)
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUT / 'raportti.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        for name, info in report['pages'].items():
            print(name, 'HTTP', info.get('http_status'), 'tables', info.get('tables'),
                  'rows', info.get('table_rows'), 'HTTP errors', len(info['http_errors']),
                  'request failures', len(info['request_failures']))
        if report.get('fatal_error_type'):
            print('Diagnostic failed:', report['fatal_error_type'])

if __name__ == '__main__':
    asyncio.run(main())
