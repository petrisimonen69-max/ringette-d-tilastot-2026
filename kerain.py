#!/usr/bin/env python3
"""Ringette D 2026-27: collect public API group statistics and audit rejected payloads.
Season aggregates are NOT verified autumn 2026 statistics.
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
API_HOST = 'ringette.api.torneopal.com'
DATA = Path('data/tilastot.json')
REPORT = Path('data/keruuraportti.json')
AREAS = ('ES', 'LS', 'IS')


def intval(value):
    try:
        return int(value) if value not in (None, '') else None
    except (ValueError, TypeError):
        return None


def region(code):
    return next((r for r in AREAS if re.search(r'(?:^|[_-])' + r + r'(?:[_-]|$)', str(code), re.I)), 'TUNTEMATON')


def group_payload(payload):
    """Return group objects and a diagnostic reason, without guessing other data."""
    if not isinstance(payload, dict):
        return [], 'non_object_response'
    for key in ('group', 'groups', 'data'):
        obj = payload.get(key)
        if isinstance(obj, dict):
            if 'group' in obj and isinstance(obj['group'], dict):
                return [obj['group']], None
            if any(k in obj for k in ('player_statistics', 'teams', 'group_id')):
                return [obj], None
        if isinstance(obj, list):
            groups = [g for g in obj if isinstance(g, dict) and any(k in g for k in ('player_statistics', 'teams', 'group_id'))]
            if groups:
                return groups, None
    if any(k in payload for k in ('player_statistics', 'teams', 'group_id')):
        return [payload], None
    return [], 'unrecognized_group_envelope'


def normalize(group, category_code):
    code = str(group.get('category_abbrevation') or group.get('category_code') or category_code or '')
    area = region(code)
    common = {'alue': area, 'sarja': code, 'lohko': group.get('group_name') or '', 'group_id': group.get('group_id')}
    players, teams = [], []
    for t in group.get('teams') or []:
        if not isinstance(t, dict) or not (t.get('team_name') or t.get('name')):
            continue
        teams.append({**common, 'joukkue': t.get('team_name') or t['name'], 'team_id': t.get('team_id'),
                      'O': intval(t.get('matches_played')), 'V': intval(t.get('matches_won')),
                      'T': intval(t.get('matches_tied')), 'H': intval(t.get('matches_lost')),
                      'MT': intval(t.get('goals_for')), 'MP': intval(t.get('goals_against')),
                      'ME': intval(t.get('goals_diff')), 'P': intval(t.get('points'))})
    for p in group.get('player_statistics') or []:
        if not isinstance(p, dict):
            continue
        name = p.get('player_name') or ' '.join(filter(None, [p.get('first_name'), p.get('last_name')]))
        if not name:
            continue
        players.append({**common, 'pelaaja': name, 'player_id': p.get('player_id'),
                        'joukkue': p.get('team_name') or '', 'team_id': p.get('team_id'),
                        'O': intval(p.get('matches_played') if p.get('matches_played') is not None else p.get('matches')),
                        'M': intval(p.get('goals')), 'S': intval(p.get('assists')),
                        'P': intval(p.get('points')), 'R': intval(p.get('penaltyminutes')),
                        'data_period': 'kausi_2026_2027_ei_syksyrajattu'})
    return players, teams


def validate(players, teams):
    errors = collections.Counter()
    for p in players:
        if None not in (p['M'], p['S'], p['P']) and p['M'] + p['S'] != p['P']:
            errors['player_points_mismatch'] += 1
    for t in teams:
        if None not in (t['MT'], t['MP'], t['ME']) and t['MT'] - t['MP'] != t['ME']:
            errors['team_goal_difference_mismatch'] += 1
    return dict(errors)


async def main():
    now = datetime.now(timezone.utc).isoformat()
    data = {'updated': now, 'state': 'virhe', 'period': '2026-08-01/2026-12-31',
            'period_verified': False, 'players': [], 'teams': [], 'matches': [],
            'regions': {}, 'series': [], 'warnings': []}
    report = {'updated': now, 'api_status': {}, 'endpoint_responses': {}, 'rejected': [],
              'groups': [], 'errors': [], 'checks': {}, 'validation_issues': {}}
    status = collections.Counter()
    received = []
    pending = []
    discovered = {'D_ES', 'D_LS'}
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page(locale='fi-FI', viewport={'width': 1440, 'height': 900})

            async def read_response(response):
                endpoint = urlsplit(response.url).path.rsplit('/', 1)[-1]
                try:
                    payload = await response.json()
                    received.append((endpoint, payload))
                except Exception as exc:
                    report['errors'].append('response_read:' + endpoint + ':' + type(exc).__name__)

            def on_response(response):
                if urlsplit(response.url).hostname != API_HOST:
                    return
                endpoint = urlsplit(response.url).path.rsplit('/', 1)[-1]
                status[str(response.status)] += 1
                report['endpoint_responses'][endpoint] = report['endpoint_responses'].get(endpoint, 0) + 1
                if response.status == 200 and endpoint in ('getGroup', 'getCategories'):
                    pending.append(asyncio.create_task(read_response(response)))

            page.on('response', on_response)

            async def visit(url):
                response = await page.goto(url, wait_until='domcontentloaded', timeout=30000)
                await page.wait_for_timeout(4000)
                if response and response.status >= 400:
                    raise RuntimeError('HTTP ' + str(response.status))

            try:
                await visit(BASE + '/category')
                hrefs = await page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
                for url in hrefs:
                    if urlsplit(url).hostname != 'tulospalvelu.ringette.fi':
                        continue
                    match = re.search(r'/category/ringette2026/([^/?#]+)', url, re.I)
                    if match and re.match(r'^D(?:[_-]|$)', match.group(1), re.I):
                        discovered.add(match.group(1))
            except Exception as exc:
                report['errors'].append('category_navigation:' + type(exc).__name__)

            for code in sorted(discovered):
                for view in ('groups', 'stars'):
                    try:
                        await visit(f'{BASE}/category/ringette2026/{code}/{view}')
                    except Exception as exc:
                        report['errors'].append(code + '/' + view + ':' + type(exc).__name__)
            if pending:
                await asyncio.gather(*pending)
            await browser.close()
    except Exception as exc:
        report['errors'].append('browser:' + type(exc).__name__ + ':' + str(exc)[:160])

    for endpoint, payload in received:
        if endpoint == 'getCategories' and isinstance(payload, dict):
            for category in payload.get('categories') or []:
                if isinstance(category, dict):
                    code = str(category.get('category_abbrevation') or '')
                    if re.match(r'^D(?:[_-]|$)', code, re.I):
                        discovered.add(code)

    seen = set()
    for endpoint, payload in received:
        if endpoint != 'getGroup':
            continue
        groups, reason = group_payload(payload)
        if reason:
            report['rejected'].append({'endpoint': endpoint, 'reason': reason,
                                       'top_level_keys': sorted(payload.keys())[:40] if isinstance(payload, dict) else []})
        for group in groups:
            code = str(group.get('category_abbrevation') or group.get('category_code') or '')
            if not code:
                report['rejected'].append({'endpoint': endpoint, 'reason': 'category_code_missing',
                                           'group_keys': sorted(group.keys())[:40]})
                continue
            if not re.match(r'^D(?:[_-]|$)', code, re.I):
                continue
            key = (group.get('competition_id'), group.get('category_id'), group.get('group_id'), code)
            if key in seen:
                continue
            seen.add(key)
            players, teams = normalize(group, code)
            data['players'].extend(players)
            data['teams'].extend(teams)
            report['groups'].append({'code': code, 'group_id': group.get('group_id'),
                                     'players': len(players), 'teams': len(teams)})

    data['series'] = [{'code': c, 'region': region(c)} for c in sorted(discovered)]
    for area in AREAS:
        p = sum(x['alue'] == area for x in data['players'])
        t = sum(x['alue'] == area for x in data['teams'])
        data['regions'][area] = {'players': p, 'teams': t, 'state': 'osittain' if p or t else 'puuttuu'}
    report['api_status'] = dict(status)
    report['validation_issues'] = validate(data['players'], data['teams'])
    report['checks'] = {'series_identified': len(discovered), 'groups_parsed': len(seen),
                        'player_rows': len(data['players']), 'team_rows': len(data['teams']),
                        'autumn_verified': False, 'all_series_verified': False}
    data['state'] = 'osittain' if data['players'] or data['teams'] else 'virhe'
    data['warnings'] = ['getGroup-tilastot voivat kattaa koko kauden, eivät vain syksyä 2026.',
                        'Ottelukohtainen aikarajaus ja kaikkien D-sarjojen kattavuus eivät ole varmennettuja.']
    if report['validation_issues']:
        data['warnings'].append('Laskentapoikkeamia: ' + str(report['validation_issues']))
    DATA.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    # Preserve previous published statistics if the new API interpretation fails.
    if seen and (data['players'] or data['teams']):
        DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Tarkistukset:', json.dumps(report['checks'], ensure_ascii=False))
    print('Hylätyt vastaukset:', json.dumps(report['rejected'][:8], ensure_ascii=False))
    print('Virheet:', report['errors'])
    if not seen or not (data['players'] or data['teams']):
        raise SystemExit('API palautti vastauksia mutta yhtään D-lohkoa ei hyväksytty; aiempia tilastoja ei korvattu.')

if __name__ == '__main__':
    asyncio.run(main())
