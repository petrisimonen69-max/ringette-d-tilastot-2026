#!/usr/bin/env python3
"""Read-only connectivity diagnostics for public Ringette API host. No credentials or payloads."""
import asyncio
import json
import socket
import ssl
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

HOST = 'ringette.api.torneopal.com'
OUT = Path('api_diagnostiikka_tulokset')
OUT.mkdir(exist_ok=True)
TARGETS = {
    'sarjataulukko': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/groups',
    'pisteporssi': 'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/stars',
}

def describe_url(url):
    p = urlsplit(url)
    return {'host': p.hostname or '', 'path': p.path[:250], 'has_query': bool(p.query)}

async def connectivity():
    result = {}
    try:
        addrs = await asyncio.get_running_loop().getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
        result['dns'] = 'ok'
        result['address_count'] = len({entry[4][0] for entry in addrs})
    except Exception as exc:
        result['dns'] = type(exc).__name__
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(HOST, 443, ssl=ssl.create_default_context(), server_hostname=HOST), timeout=12)
        result['tls'] = 'ok'
        cert = writer.get_extra_info('ssl_object')
        result['tls_version'] = cert.version() if cert else None
        writer.close()
        await writer.wait_closed()
    except Exception as exc:
        result['tls'] = type(exc).__name__
    return result

async def main():
    report = {'created_utc': datetime.now(timezone.utc).isoformat(), 'host': HOST,
              'connectivity': await connectivity(), 'pages': {}}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI')
            for name, url in TARGETS.items():
                info = {'page': describe_url(url), 'api_requests': [], 'failures': [], 'api_responses': [], 'console_error_count': 0}
                def on_request(request):
                    if urlsplit(request.url).hostname == HOST and len(info['api_requests']) < 40:
                        info['api_requests'].append({'method': request.method, 'resource_type': request.resource_type, **describe_url(request.url)})
                def on_failed(request):
                    if urlsplit(request.url).hostname == HOST and len(info['failures']) < 40:
                        # Playwright failure is an error string; omit any full URL or sensitive values.
                        failure = str(request.failure or '')
                        failure_type = failure.split(':', 1)[0][:90]
                        info['failures'].append({'error_type': failure_type, **describe_url(request.url)})
                def on_response(response):
                    if urlsplit(response.url).hostname == HOST and len(info['api_responses']) < 40:
                        info['api_responses'].append({'status': response.status, **describe_url(response.url)})
                def on_console(message):
                    if message.type == 'error': info['console_error_count'] += 1
                handlers = [('request', on_request), ('requestfailed', on_failed), ('response', on_response), ('console', on_console)]
                for event, callback in handlers: page.on(event, callback)
                try:
                    response = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
                    info['page_status'] = response.status if response else None
                    await page.wait_for_timeout(12000)
                    info['tables'] = await page.locator('table').count()
                    info['rows'] = await page.locator('table tr').count()
                except Exception as exc:
                    info['navigation_error'] = type(exc).__name__
                finally:
                    report['pages'][name] = info
                    for event, callback in handlers: page.remove_listener(event, callback)
            await browser.close()
    except Exception as exc:
        report['browser_error'] = type(exc).__name__
    finally:
        (OUT / 'api_raportti.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print('DNS:', report['connectivity'].get('dns'), 'TLS:', report['connectivity'].get('tls'))
        for name, info in report['pages'].items():
            print(name, 'API requests:', len(info['api_requests']), 'failures:', len(info['failures']), 'responses:', len(info['api_responses']))

if __name__ == '__main__':
    asyncio.run(main())
