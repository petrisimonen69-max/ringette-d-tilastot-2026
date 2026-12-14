#!/usr/bin/env python3
"""Ringette D 2026-27: conservative HTML statistics collector.

Only genuine player-stat tables enter `players`. Team standings enter `teams`.
Full-season standings are NOT represented as verified autumn-only data.
Designed for GitHub Actions with Playwright installed.
"""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

BASE = 'https://tulospalvelu.ringette.fi'
SEASON = 'ringette2026'
OUT = Path('data/tilastot.json')
REGIONS = {'ES': 'Etelä-Suomi', 'LS': 'Länsi-Suomi', 'IS': 'Itä-Suomi'}


def text(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def canonical(label):
    return text(label).lower().replace('ä', 'a').replace('ö', 'o')


def identify_table(headers):
    h = {canonical(x) for x in headers if text(x)}
    team_markers = {'v', 't', 'h', 'mt', 'mp', 'me'}
    if len(h & team_markers) >= 4:
        return 'teams'
    player_name = any('pelaaja' in x or x in {'player', 'nimi'} for x in h)
    team_name = any('joukkue' in x or x == 'team' for x in h)
    if player_name and team_name:
        return 'players'
    return None


def extract_tables(tables, code, region, url):
    output = {'players': [], 'teams': []}
    for index, table in enumerate(tables):
        rows = [r for r in table.get('rows', []) if r and any(text(c) for c in r)]
        if len(rows) < 2:
            continue
        headers = rows[0]
        kind = identify_table(headers)
        if kind is None:
            continue
        for cells in rows[1:]:
            if any('no data available' in canonical(x) for x in cells):
                continue
            if not any(text(x) for x in cells):
                continue
            fields = {(text(h) or f'sarake_{i+1}'): text(cells[i]) if i < len(cells) else ''
                      for i, h in enumerate(headers)}
            if kind == 'teams':
                # Require a meaningful team name and played-game value.
                name = fields.get('sarake_2', '') or fields.get('Joukkue', '')
                if not name or not any(canonical(k) == 'o' for k in fields):
                    continue
            else:
                player = next((v for k, v in fields.items() if 'pelaaja' in canonical(k) or canonical(k) in {'player','nimi'}), '')
                team = next((v for k, v in fields.items() if 'joukkue' in canonical(k) or canonical(k) == 'team'), '')
                if not player or not team:
                    continue
            output[kind].append({'alue': region, 'sarja': code, 'taulukko': index,
                                 'lahde': url, 'sarakkeet': fields})
    return output


async def main():
    try:
        previous = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    except (ValueError, OSError):
        previous = {}
    data = {'updated': datetime.now(timezone.utc).isoformat(), 'state': 'virhe',
            'period': '2026-08-01/2026-12-31', 'period_verified': False,
            'players': [], 'teams': [], 'regions': {}, 'series': [], 'warnings': []}
    found = {'D_ES': 'ES', 'D_LS': 'LS'}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width': 1440, 'height': 900})

            async def load(url):
                response = await page.goto(url, wait_until='domcontentloaded', timeout=35000)
                if response and response.status >= 400:
                    raise RuntimeError(f'HTTP {response.status}')
                try:
                    await page.locator('table tr').first.wait_for(timeout=12000)
                except Exception:
                    await page.wait_for_timeout(4000)
                # Wait for data rows, not just a table skeleton.
                await page.wait_for_timeout(2500)

            try:
                await load(BASE + '/category')
                links = await page.locator('a[href]').evaluate_all(
                    '(els) => els.map(e => ({href:e.href,label:e.innerText}))')
                for item in links:
                    url = item['href']
                    if urlsplit(url).hostname != 'tulospalvelu.ringette.fi':
                        continue
                    match = re.search(r'/category/ringette2026/([^/?#]+)', url, re.I)
                    if not match:
                        continue
                    code = match.group(1)
                    label = item.get('label') or ''
                    if not (re.match(r'^D(?:[_-]|$)', code, re.I) or re.search(r'D[- ]?jun', label, re.I)):
                        continue
                    region = next((k for k, value in REGIONS.items()
                                   if re.search(r'(?:^|[_-])' + k + r'(?:[_-]|$)', code, re.I)
                                   or value.lower() in label.lower()), 'TUNTEMATON')
                    found[code] = region
            except Exception as exc:
                data['warnings'].append('Sarjaluettelon luku: ' + type(exc).__name__)

            data['series'] = [{'code': code, 'region': region} for code, region in sorted(found.items())]
            for code, region in sorted(found.items()):
                for view in ('groups', 'stars'):
                    url = f'{BASE}/category/{SEASON}/{code}/{view}'
                    try:
                        await load(url)
                        tables = await page.locator('table').evaluate_all('''els => els.map(t => ({rows:
                            [...t.querySelectorAll('tr')].map(r =>
                              [...r.querySelectorAll('th,td')].map(c => c.innerText.trim()))}))''')
                        parsed = extract_tables(tables, code, region, url)
                        data['players'].extend(parsed['players'])
                        # Only read team standings from the groups view.
                        if view == 'groups':
                            data['teams'].extend(parsed['teams'])
                        if view == 'stars' and not parsed['players']:
                            data['warnings'].append(f'{code}: julkinen pistepörssi ei sisältänyt pelaajatilastoja')
                    except Exception as exc:
                        data['warnings'].append(f'{code}/{view}: {type(exc).__name__}: {str(exc)[:100]}')
            await browser.close()
    except Exception as exc:
        data['warnings'].append('Keräimen virhe: ' + type(exc).__name__ + ': ' + str(exc)[:120])

    for region in REGIONS:
        players = sum(x['alue'] == region for x in data['players'])
        teams = sum(x['alue'] == region for x in data['teams'])
        data['regions'][region] = {'players': players, 'teams': teams,
                                    'state': 'osittain' if players or teams else 'puuttuu'}
    data['state'] = 'osittain' if data['players'] or data['teams'] else 'virhe'
    data['warnings'].append('Syksyn 2026 rajaus ei ole varmennettu; sarjataulukot voivat kattaa koko kauden.')
    if not data['players'] and not data['teams'] and previous.get('teams'):
        # Preserve previous valid team rows, but never preserve previously misclassified players.
        data['teams'] = [x for x in previous['teams'] if identify_table(list(x.get('sarakkeet', {}))) == 'teams']
        data['warnings'].append('Uusi keruu epäonnistui: aiemmat joukkuerivit säilytetty.')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Tila:', data['state'], 'Pelaajarivit:', len(data['players']), 'Joukkuerivit:', len(data['teams']))
    print('Sarjat:', data['series'])
    print('Varoitukset:', data['warnings'])


if __name__ == '__main__':
    asyncio.run(main())
