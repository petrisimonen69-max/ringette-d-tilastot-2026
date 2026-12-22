"""Ringette SV-kattavuus: vain aggregaatit, ei henkilötietoja tiedostoihin."""
import asyncio
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SITE = 'https://tulospalvelu.ringette.fi'
API_HOST = 'ringette.api.torneopal.com'
MATCH_IDS = (581075, 581078)
MIN_ROWS = 20
OUTPUT = Path('sv_kattavuus_raportti.json')
CATEGORIES = ('nelinumeroinen', 'kaksinumeroinen', 'puuttuva', 'virheellinen')


def luokita(value):
    """Luokittele ilman vuosiarvon säilyttämistä tai tulostamista."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return 'puuttuva'
    if isinstance(value, bool):
        return 'virheellinen'
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return 'virheellinen'
    if re.fullmatch(r'\d{4}', text) and 1900 <= int(text) <= datetime.now(timezone.utc).year:
        return 'nelinumeroinen'
    if re.fullmatch(r'\d{2}', text):
        return 'kaksinumeroinen'
    return 'virheellinen'


def rivit(payload):
    """Palauta kokoonpanon pelaajarivit vain muistiin; älä tallenna tietuetta."""
    if not isinstance(payload, dict):
        return []
    a = payload.get('lineups')
    return [x for x in a if isinstance(x, dict)] if isinstance(a, list) else []


def laske(payload):
    lines = rivit(payload)
    if not lines:
        return None
    counts = Counter(luokita(obj.get('birthyear')) for obj in lines)
    return {'riveja': len(lines), 'luokat': {key: counts[key] for key in CATEGORIES},
            'kentta_olemassa': sum('birthyear' in obj for obj in lines)}


def yhdista(summaries):
    """Yksi paras vastaus/ottelu; vain riittävän suurista kokonaisuuksista lukumäärät."""
    combined = Counter()
    for data in summaries:
        if data:
            combined.update(data['luokat'])
    total = sum(combined.values())
    if total < MIN_ROWS:
        return {'tila': 'liian_pieni_otos', 'riittava_otos': False,
                'huomautus': 'Lukumääriä ei julkaista alle 20 rivin otoksesta.'}
    valid = combined['nelinumeroinen'] + combined['kaksinumeroinen']
    return {'tila': 'ok', 'riittava_otos': True, 'pelaajariveja': total,
            'luokat': {k: combined[k] for k in CATEGORIES},
            'taytettyja': valid, 'kattavuus_prosenttia': round(100 * valid / total, 1),
            'mittayksikko': 'ottelukokoonpanon rivit; ei yksilöllisiä pelaajia'}


async def tutki():
    from playwright.async_api import async_playwright
    parhaat = []
    tilat = Counter()
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            for mid in MATCH_IDS:
                outputs = []
                tasks = []
                def on_response(response):
                    u = urlsplit(response.url)
                    if u.hostname == API_HOST and u.path.endswith('/getMatch'):
                        async def käsittele():
                            if response.status != 200:
                                tilat['http_virhe'] += 1
                                return
                            try:
                                parsed = await response.json()
                                result = laske(parsed)
                                if result:
                                    outputs.append(result)  # Vain yhteenvedot
                                else:
                                    tilat['ei_kokoonpanoriveja'] += 1
                            except Exception:
                                tilat['jasennysvirhe'] += 1  # Ei poikkeustekstiä
                        tasks.append(asyncio.create_task(käsittele()))
                page.on('response', on_response)
                try:
                    await page.goto(f'{SITE}/match/{mid}/match', wait_until='domcontentloaded', timeout=35000)
                    await page.wait_for_timeout(9000)
                except Exception:
                    tilat['sivun_avausvirhe'] += 1
                finally:
                    page.remove_listener('response', on_response)
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                if outputs:
                    parhaat.append(max(outputs, key=lambda x: x['riveja']))
                    tilat['onnistuneet_ottelunaytteet'] += 1
                else:
                    tilat['puuttuvat_ottelunaytteet'] += 1
        finally:
            await browser.close()
    return parhaat, dict(tilat)


async def main():
    report = {'versio': 1, 'tarkoitus': 'SV-kentän kattavuus (vain aggregaatit)',
              'luotu_utc': datetime.now(timezone.utc).isoformat(),
              'otoksen_otteluita': len(MATCH_IDS),
              'rajoitus': 'Ei koko sarjan/yksilöllisten pelaajien kattavuus.',
              'tulokset': {'tila': 'ei_tietoa'}, 'tekniset_tilat': {}}
    try:
        results, statuses = await tutki()
        report['tulokset'] = yhdista(results)
        report['tekniset_tilat'] = statuses
    except Exception:
        report['tulokset'] = {'tila': 'ajoepaonnistui'}
        report['tekniset_tilat'] = {'yleinen_virhe': 1}
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('SV-kattavuustarkistus valmis. Raportti: sv_kattavuus_raportti.json')


if __name__ == '__main__':
    asyncio.run(main())
