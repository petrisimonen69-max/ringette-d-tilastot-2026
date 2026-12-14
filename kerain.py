#!/usr/bin/env python3
"""Ringette D 2026-27 public API collection, validation and conservative publication.

The group endpoint is a season aggregate. This collector DOES NOT claim that
those aggregates are the autumn 2026 statistics. No authentication bypass.
"""
import asyncio
import collections
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

BASE = 'https://tulospalvelu.ringette.fi'
API = 'ringette.api.torneopal.com'
OUT = Path('data/tilastot.json')
AUDIT = Path('data/keruuraportti.json')
REGIONS = {'ES': 'Etelä-Suomi', 'LS': 'Länsi-Suomi', 'IS': 'Itä-Suomi'}


def as_int(value):
    try:
        return int(value) if value is not None and value != '' else None
    except (ValueError, TypeError):
        return None


def code_region(code, area=''):
    for abbr, name in REGIONS.items():
        if re.search(r'(?:^|[_-])' + abbr + r'(?:[_-]|$)', str(code), re.I) or name.lower() in str(area).lower():
            return abbr
    return 'TUNTEMATON'


def normalize_group(group):
    """Translate documented observed group fields; never infer absent numbers."""
    if not isinstance(group, dict):
        return [], []
    code = str(group.get('category_abbrevation') or '')
    area = code_region(code, group.get('competition_area_name') or '')
    common = {'alue': area, 'sarja': code, 'lohko': str(group.get('group_name') or ''),
              'group_id': group.get('group_id')}
    players, teams = [], []
    for t in group.get('teams') or []:
        if not isinstance(t, dict) or not t.get('team_name'):
            continue
        teams.append({**common, 'joukkue': t['team_name'], 'team_id': t.get('team_id'),
                      'O': as_int(t.get('matches_played')), 'V': as_int(t.get('matches_won')),
                      'T': as_int(t.get('matches_tied')), 'H': as_int(t.get('matches_lost')),
                      'MT': as_int(t.get('goals_for')), 'MP': as_int(t.get('goals_against')),
                      'ME': as_int(t.get('goals_diff')), 'P': as_int(t.get('points'))})
    for p in group.get('player_statistics') or []:
        if not isinstance(p, dict):
            continue
        name = p.get('player_name') or ' '.join(filter(None, [p.get('first_name'), p.get('last_name')]))
        if not name or not p.get('team_name'):
            continue
        players.append({**common, 'pelaaja': name, 'player_id': p.get('player_id'),
                        'joukkue': p['team_name'], 'team_id': p.get('team_id'),
                        'O': as_int(p.get('matches_played')), 'M': as_int(p.get('goals')),
                        'S': as_int(p.get('assists')), 'P': as_int(p.get('points')),
                        'R': as_int(p.get('penaltyminutes')),
                        'data_period': 'kausi_2026_2027_ei_syksyrajattu'})
    return players, teams


def validate(players, teams):
    issues = []
    for p in players:
        if None not in (p['M'], p['S'], p['P']) and p['M'] + p['S'] != p['P']:
            issues.append('player_points_mismatch')
    for t in teams:
        if None not in (t['MT'], t['MP'], t['ME']) and t['MT'] - t['MP'] != t['ME']:
            issues.append('team_goal_difference_mismatch')
        if None not in (t['O'], t['V'], t['T'], t['H']) and t['V'] + t['T'] + t['H'] != t['O']:
            issues.append('team_matches_mismatch')
    return dict(collections.Counter(issues))


async def main():
    now = datetime.now(timezone.utc).isoformat()
    previous = {}
    try:
        previous = json.loads(OUT.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    data = {'updated': now, 'state': 'virhe', 'period': '2026-08-01/2026-12-31',
            'period_verified': False, 'players': [], 'teams': [], 'matches': [],
            'regions': {}, 'series': [], 'warnings': []}
    audit = {'updated': now, 'api_status': {}, 'groups': [], 'errors': [],
             'checks': {}, 'validation_issues': {}}
    response_tasks = []
    payloads = []
    series = {'D_ES', 'D_LS'}
    status_counts = collections.Counter()
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width': 1440, 'height': 900})

            async def capture(response):
                try:
                    payload = await response.json()
                    if isinstance(payload, dict):
                        payloads.append((urlsplit(response.url).path, payload))
                except Exception as exc:
                    audit['errors'].append('response_read:' + type(exc).__name__)

            def on_response(response):
                if urlsplit(response.url).hostname != API:
                    return
                status_counts[str(response.status)] += 1
                if response.status == 200 and urlsplit(response.url).path.endswith(('getGroup', 'getCategories')):
                    response_tasks.append(asyncio.create_task(capture(response)))

            page.on('response', on_response)

            async def visit(url):
                response = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
                await page.wait_for_timeout(3200)
                if response and response.status >= 400:
                    raise RuntimeError('HTTP ' + str(response.status))

            try:
                await visit(BASE + '/category')
                links = await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
                for url in links:
                    if urlsplit(url).hostname != 'tulospalvelu.ringette.fi':
                        continue
                    match = re.search(r'/category/ringette2026/([^/?#]+)', url, re.I)
                    if match and re.match(r'^D(?:[_-]|$)', match.group(1), re.I):
                        series.add(match.group(1))
            except Exception as exc:
                audit['errors'].append('series_discovery:' + type(exc).__name__)

            for code in sorted(series):
                for view in ('groups', 'stars'):
                    try:
                        await visit(f'{BASE}/category/ringette2026/{code}/{view}')
                    except Exception as exc:
                        audit['errors'].append(f'{code}/{view}:' + type(exc).__name__)
            if response_tasks:
                await asyncio.gather(*response_tasks)
            await browser.close()
    except Exception as exc:
        audit['errors'].append('fatal:' + type(exc).__name__ + ':' + str(exc)[:160])

    for endpoint, payload in payloads:
        if endpoint.endswith('getCategories'):
            for c in payload.get('categories') or []:
                if isinstance(c, dict):
                    code = str(c.get('category_abbrevation') or '')
                    if re.match(r'^D(?:[_-]|$)', code, re.I):
                        series.add(code)

    groups = {}
    for endpoint, payload in payloads:
        if not endpoint.endswith('getGroup') or not isinstance(payload.get('group'), dict):
            continue
        group = payload['group']
        code = str(group.get('category_abbrevation') or '')
        if not re.match(r'^D(?:[_-]|$)', code, re.I):
            continue
        key = (group.get('competition_id'), group.get('category_id'), group.get('group_id'))
        groups[key] = group

    for key, group in groups.items():
        pp, tt = normalize_group(group)
        data['players'].extend(pp)
        data['teams'].extend(tt)
        audit['groups'].append({'group_id': group.get('group_id'), 'category': group.get('category_abbrevation'),
                                'player_rows': len(pp), 'team_rows': len(tt)})
    audit['validation_issues'] = validate(data['players'], data['teams'])
    audit['api_status'] = dict(status_counts)
    audit['checks'] = {'series_identified': len(series), 'groups_parsed': len(groups),
                       'player_rows': len(data['players']), 'team_rows': len(data['teams']),
                       'autumn_verified': False, 'all_series_verified': False,
                       'player_aggregation_ready': False}
    data['series'] = [{'code': c, 'region': code_region(c)} for c in sorted(series)]
    if not data['teams']:
        data['teams'] = [t for t in previous.get('teams', []) if t.get('joukkue')]
        if data['teams']:
            data['warnings'].append('Näytetään aiemmat joukkuetiedot: uusi API-keruu epäonnistui.')
    for r in REGIONS:
        np = sum(p['alue'] == r for p in data['players'])
        nt = sum(t['alue'] == r for t in data['teams'])
        data['regions'][r] = {'players': np, 'teams': nt,
                              'state': 'osittain' if np or nt else 'puuttuu'}
    data['warnings'] += [
        'Pelaajatilastot ovat API:n kausisummia, eivät varmennettuja syksyn 2026 tuloksia.',
        'Kaikkien alueiden, lohkojen ja syksyn otteluiden kattavuutta ei ole varmennettu.'
    ]
    if audit['validation_issues']:
        data['warnings'].append('Tietojen ristiriitoja: ' + str(audit['validation_issues']))
    data['state'] = 'osittain' if data['teams'] or data['players'] else 'virhe'
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Keruun tarkistukset:', json.dumps(audit['checks'], ensure_ascii=False))
    print('API-virheet:', audit['errors'])
    print('Tietoristiriidat:', audit['validation_issues'])


if __name__ == '__main__':
    asyncio.run(main())
