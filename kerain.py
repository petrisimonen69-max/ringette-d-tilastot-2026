#!/usr/bin/env python3
"""Public Ringette D-series HTML collector. No TLS bypass, no invented statistics."""
import asyncio, json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from playwright.async_api import async_playwright

BASE='https://tulospalvelu.ringette.fi'
OUT=Path('data/tilastot.json')
REGIONS={'ES':'Etelä-Suomi','LS':'Länsi-Suomi','IS':'Itä-Suomi'}

async def main():
    old=json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    result={'updated':datetime.now(timezone.utc).isoformat(),'state':'virhe','period':'2026-08-01/2026-12-31',
            'period_verified':False,'players':[],'teams':[],'regions':{},'series':[], 'warnings':[]}
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            page=await browser.new_page(locale='fi-FI',viewport={'width':1440,'height':900})
            async def visit(url):
                response=await page.goto(url,wait_until='domcontentloaded',timeout=35000)
                if response and response.status>=400:raise RuntimeError(f'HTTP {response.status}')
                try:await page.locator('table tr').first.wait_for(timeout=12000)
                except Exception:await page.wait_for_timeout(4000)
            # Discover actual series identifiers from links and visible category labels.
            found={'D_ES': 'ES'}
            try:
                await visit(BASE+'/category')
                links=await page.locator('a[href]').evaluate_all('(a)=>a.map(x=>({href:x.href,text:x.innerText}))')
                for a in links:
                    url=a['href'];label=a['text'] or ''
                    if urlsplit(url).hostname!='tulospalvelu.ringette.fi':continue
                    match=re.search(r'/category/ringette2026/([^/?#]+)',url,re.I)
                    if not match:continue
                    code=match.group(1)
                    if not (re.match(r'^D(?:[_-]|$)',code,re.I) or re.search(r'D[- ]?jun',label,re.I)):continue
                    region=next((r for r,name in REGIONS.items() if re.search(r'(?:^|[_-])'+r+r'(?:[_-]|$)',code,re.I) or name.lower() in label.lower()),'TUNTEMATON')
                    found[code]=region
            except Exception as e:result['warnings'].append('Sarjojen tunnistus: '+str(e)[:160])
            result['series']=[{'code':c,'region':r} for c,r in sorted(found.items())]
            for code,region in sorted(found.items()):
                for view,key in [('groups','teams'),('stars','players')]:
                    url=f'{BASE}/category/ringette2026/{code}/{view}'
                    try:
                        await visit(url)
                        tables=await page.locator('table').evaluate_all('''tables=>tables.map((t,i)=>({index:i,rows:[...t.querySelectorAll('tr')].map(tr=>[...tr.querySelectorAll('th,td')].map(c=>c.innerText.trim()))}))''')
                        count=0
                        for table in tables:
                            rows=[r for r in table['rows'] if r]
                            if len(rows)<2:continue
                            headers=rows[0]
                            for row in rows[1:]:
                                if not any(row):continue
                                result[key].append({'alue':region,'sarja':code,'taulukko':table['index'],'lahde':url,
                                                    'sarakkeet':{(h or 'sarake_'+str(i+1)):row[i] if i<len(row) else '' for i,h in enumerate(headers)}})
                                count+=1
                        if not count:result['warnings'].append(f'{code}/{view}: HTML-taulukkorivejä ei löytynyt')
                    except Exception as e:result['warnings'].append(f'{code}/{view}: {type(e).__name__}: {str(e)[:100]}')
            await browser.close()
    except Exception as e:result['warnings'].append('Keräimen virhe: '+type(e).__name__+': '+str(e)[:160])
    for region in REGIONS:
        pcount=sum(x['alue']==region for x in result['players'])
        tcount=sum(x['alue']==region for x in result['teams'])
        result['regions'][region]={'players':pcount,'teams':tcount,'state':'osittain' if pcount or tcount else 'puuttuu'}
    result['state']='osittain' if result['players'] or result['teams'] else 'virhe'
    result['warnings'].append('Koko Suomen kattavuutta ja syksyn 2026 aikarajausta ei ole varmennettu. Sarjasivut voivat näyttää koko kauden luvut.')
    if not result['players'] and not result['teams'] and (old.get('players') or old.get('teams')):
        result['players']=old['players'];result['teams']=old['teams']
        result['warnings'].append('Näytetään edellisen haun tiedot, sillä uusi haku epäonnistui.')
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Tila:',result['state'],'Pelaajarivit:',len(result['players']),'Joukkuerivit:',len(result['teams']))
    print('Sarjat:',result['series']);print('Varoitukset:',result['warnings'])

if __name__=='__main__':asyncio.run(main())
