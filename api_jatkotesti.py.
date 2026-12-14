#!/usr/bin/env python3
"""One-off read-only public Ringette API test, with isolated TLS exception.
Do not use the insecure result as authenticated/verified statistics.
"""
import asyncio
import json
import ssl
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

API_HOST = 'ringette.api.torneopal.com'
TARGETS = {
    'D_ES_groups': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/groups',
    'D_ES_stars': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/stars',
    'sarjat': 'https://tulospalvelu.ringette.fi/category',
}
OUT = Path('api_jatkotesti_tulokset')
OUT.mkdir(exist_ok=True)

def details(url):
    p = urlsplit(url)
    return {'host': p.hostname or '', 'path': p.path[:250], 'query_present': bool(p.query)}

async def inspect_page(browser, name, url, allow_expired):
    context = await browser.new_context(locale='fi-FI', viewport={'width':1440,'height':900},
                                        ignore_https_errors=allow_expired)
    page = await context.new_page()
    data = {'mode': 'diagnostic_unverified_tls' if allow_expired else 'normal_tls',
            'target': details(url), 'api_requests': [], 'api_responses': [],
            'api_failures': [], 'tables': 0, 'rows': 0, 'role_rows': 0}
    def on_request(req):
        if urlsplit(req.url).hostname == API_HOST and len(data['api_requests']) < 80:
            data['api_requests'].append({'method': req.method, 'resource': req.resource_type, **details(req.url)})
    def on_response(res):
        if urlsplit(res.url).hostname == API_HOST and len(data['api_responses']) < 80:
            data['api_responses'].append({'status': res.status, **details(res.url)})
    def on_failed(req):
        if urlsplit(req.url).hostname == API_HOST and len(data['api_failures']) < 80:
            error = str(req.failure or '')
            data['api_failures'].append({'error_class': error.split(':',1)[0][:100], **details(req.url)})
    page.on('request',on_request)
    page.on('response',on_response)
    page.on('requestfailed',on_failed)
    try:
        res = await page.goto(url,wait_until='domcontentloaded',timeout=30000)
        data['page_status'] = res.status if res else None
        await page.wait_for_timeout(12000)
        data['tables'] = await page.locator('table').count()
        data['rows'] = await page.locator('table tr').count()
        data['role_rows'] = await page.locator('[role="row"]').count()
        data['body_text_length'] = len(await page.locator('body').inner_text())
        await page.screenshot(path=str(OUT/f'{name}_{"test" if allow_expired else "normal"}.png'),
                              full_page=True, animations='disabled')
    except Exception as exc:
        data['navigation_error_type'] = type(exc).__name__
    finally:
        await context.close()
    return data

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(),
              'warning': 'TLS-bypass is only for diagnostics; no response content or player data is stored.',
              'results': {}}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for name,url in TARGETS.items():
                report['results'][name] = {
                    'normal': await inspect_page(browser,name,url,False),
                    'diagnostic_only': await inspect_page(browser,name,url,True)
                }
            await browser.close()
    except Exception as exc:
        report['fatal_error_type'] = type(exc).__name__
    finally:
        (OUT/'vertailuraportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        for name,modes in report['results'].items():
            print(name)
            for mode,info in modes.items():
                print(' ',mode,'API responses',len(info['api_responses']),
                      'failures',len(info['api_failures']),'HTML rows',info['rows'])

if __name__ == '__main__':
    asyncio.run(main())
