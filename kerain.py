import asyncio,json,re
from datetime import datetime,timezone
from pathlib import Path
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright
BASE='https://tulospalvelu.ringette.fi'
REGIONS={'ES':'Etelä-Suomi','LS':'Länsi-Suomi','IS':'Itä-Suomi'}
OUT=Path('data/tilastot.json')

def rows_from_html(html,region,kind):
    soup=BeautifulSoup(html,'html.parser');rows=[]
    for table in soup.select('table'):
        trs=table.select('tr')
        if len(trs)<2:continue
        head=[x.get_text(' ',strip=True) for x in trs[0].select('th,td')]
        for tr in trs[1:]:
            vals=[x.get_text(' ',strip=True) for x in tr.select('th,td')]
            if vals and len(vals)==len(head):rows.append({'alue':region,'sarakkeet':dict(zip(head,vals))})
    return rows

async def main():
    old=json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    data={'updated':datetime.now(timezone.utc).isoformat(),'state':'virhe','regions':{},'players':[],'teams':[],'warnings':[]}
    try:
        async with async_playwright() as pw:
            browser=await pw.chromium.launch()
            page=await browser.new_page(locale='fi-FI')
            # D_ES is verified; other regions must be discovered from real links.
            discovered={'ES':{'D_ES'}}
            for seed in [BASE+'/category',BASE+'/season']:
                try:
                    response=await page.goto(seed,wait_until='domcontentloaded',timeout=20000)
                    if response and response.status>=400:raise RuntimeError('HTTP '+str(response.status))
                    await page.wait_for_timeout(1200)
                    for a in await page.locator('a[href]').all():
                        href=await a.get_attribute('href') or ''
                        m=re.search(r'/category/ringette2026/(D[_-](ES|LS|IS)[^/?#]*)',href,re.I)
                        if m:discovered.setdefault(m.group(2).upper(),set()).add(m.group(1))
                except Exception as e:data['warnings'].append(seed+': '+str(e)[:160])
            for region in REGIONS:
                counts={'players':0,'teams':0}
                for code in sorted(discovered.get(region,set())):
                    for view,key in [('stars','players'),('groups','teams')]:
                        url=f'{BASE}/category/ringette2026/{code}/{view}'
                        try:
                            response=await page.goto(url,wait_until='domcontentloaded',timeout=20000)
                            if response and response.status>=400:raise RuntimeError('HTTP '+str(response.status))
                            await page.wait_for_timeout(1800)
                            rows=rows_from_html(await page.content(),region,key)
                            for row in rows:row.update(sarja=code,lahde=url)
                            data[key].extend(rows);counts[key]+=len(rows)
                            if not rows:data['warnings'].append(url+': taulukkorivejä ei löytynyt')
                        except Exception as e:data['warnings'].append(url+': '+str(e)[:160])
                state='valmis' if all(counts.values()) else 'osittain' if any(counts.values()) else 'puuttuu'
                data['regions'][region]={'state':state,**counts}
            await browser.close()
        data['state']='valmis' if all(v['state']=='valmis' for v in data['regions'].values()) and not data['warnings'] else 'osittain' if data['players'] or data['teams'] else 'virhe'
    except Exception as e:data['warnings'].append(str(e))
    # Never replace previously successful data with empty failed scrape.
    if data['state']=='virhe' and (old.get('players') or old.get('teams')):
        data['players']=old['players'];data['teams']=old['teams'];data['warnings'].append('Näytetään aiemmin kerätyt tiedot. Päivitys epäonnistui.')
    OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(data['state'],{k:len(data[k]) for k in ('players','teams')})

if __name__=='__main__':asyncio.run(main())
