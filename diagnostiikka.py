#!/usr/bin/env python3
"""Public-page diagnostic only. No login, cookies, headers, tokens or response bodies logged."""
import asyncio, json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

OUT=Path('diagnostiikka_tulokset');OUT.mkdir(exist_ok=True)
URLS={
 'D_ES_groups':'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/groups',
 'D_ES_stars':'https://tulospalvelu.ringette.fi/category/ringette2026/D_ES/stars',
 'sarjat':'https://tulospalvelu.ringette.fi/category',
}

def sanitized_url(url):
    """Keep only same-origin URL paths; discard query, fragment and credentials."""
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname!='tulospalvelu.ringette.fi':return None
    return p.path[:250]

async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True)
  context=await browser.new_context(locale='fi-FI',viewport={'width':1440,'height':900})
  page=await context.new_page()
  report={'created_utc':datetime.now(timezone.utc).isoformat(),'pages':{}}
  for name,url in URLS.items():
   info={'url_path':sanitized_url(url),'requests':[],'console_errors':[],'page_errors':[]}
   req=[];errors=[];page_errors=[]
   def on_request(r):
    path=sanitized_url(r.url)
    if path is not None and len(req)<150:req.append({'method':r.method,'path':path,'resource_type':r.resource_type})
   def on_console(m):
    if m.type=='error' and len(errors)<20:errors.append('Browser console error (details withheld)')
   def on_page_error(e):
    if len(page_errors)<20:page_errors.append('JavaScript exception (details withheld)')
   def on_response(response):
    if response.status >= 400:
        print(
            "HTTP-VIRHE:",
            response.status,
            response.url.split("?")[0]
        )

def on_request_failed(request):
    print(
        "PYYNTÖ EPÄONNISTUI:",
        request.url.split("?")[0],
        request.failure
    )

page.on("response", on_response)
page.on("requestfailed", on_request_failed)
   page.on('request',on_request);page.on('console',on_console);page.on('pageerror',on_page_error)
   try:
    response=await page.goto(url,wait_until='domcontentloaded',timeout=30000)
    await page.wait_for_timeout(4500)
    info['http_status']=response.status if response else None
    info['title']=(await page.title())[:120]
    info['tables']=await page.locator('table').count()
    info['table_rows']=await page.locator('table tr').count()
    info['role_rows']=await page.locator('[role="row"]').count()
    info['body_text_length']=len(await page.locator('body').inner_text())
    info['link_paths']=sorted(set(x for href in await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)') if (x:=sanitized_url(href)) is not None))[:120]
    # Save screenshot only. Rendered HTML may contain session tokens or private data.
    await page.screenshot(path=str(OUT/f'{name}.png'),full_page=True,animations='disabled')
   except Exception as e:
    info['navigation_error_type']=type(e).__name__
   finally:
    info['requests']=req;info['console_errors']=errors;info['page_errors']=page_errors
    report['pages'][name]=info
    page.remove_listener('request',on_request);page.remove_listener('console',on_console);page.remove_listener('pageerror',on_page_error)
    page.remove_listener("response", on_response)
page.remove_listener("requestfailed", on_request_failed)
  await browser.close()
  (OUT/'raportti.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  for name,info in report['pages'].items():print(name,'HTTP',info.get('http_status'),'tables',info.get('tables'),'rows',info.get('table_rows'),'role_rows',info.get('role_rows'))

if __name__=='__main__':asyncio.run(main())
