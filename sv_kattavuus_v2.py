#!/usr/bin/env python3
"""Ringette SV - vain muistissa tapahtuva kattavuusdiagnostiikka."""
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

SITE = "https://tulospalvelu.ringette.fi"
API_HOST = "ringette.api.torneopal.com"
DATA = Path("data/tilastot.json")
OUT = Path("sv_kattavuus_v2_raportti.json")


def ids_from_stats(document):
    matches = document.get("matches", []) if isinstance(document, dict) else []
    return sorted({str(m["id"]) for m in matches if isinstance(m, dict)
                   and m.get("verified") is True and re.fullmatch(r"[0-9]{5,10}", str(m.get("id", "")))})


def get_lineups(payload, expected_id):
    """Vain payload.match.lineups, ei payload.lineups; varmista ottelutunniste."""
    match = payload.get("match") if isinstance(payload, dict) else None
    if not isinstance(match, dict):
        return None, "ei_match_oliota"
    if str(match.get("match_id", "")) != str(expected_id):
        return None, "eri_ottelu"
    lineup = match.get("lineups")
    if not isinstance(lineup, list) or not lineup:
        return None, "ei_kokoonpanoa"
    players = [p for p in lineup if isinstance(p, dict) and p.get("player_id")]
    if not players:
        return None, "ei_pelaajariveja"
    return players, "ok"


def classify(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return "puuttuva"
    if isinstance(value, bool):
        return "virheellinen"
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        return "virheellinen"
    if re.fullmatch(r"[0-9]{4}", text) and 1900 <= int(text) <= datetime.now(timezone.utc).year:
        return "nelinumeroinen"
    if re.fullmatch(r"[0-9]{2}", text):
        return "kaksinumeroinen"
    return "virheellinen"


def summarize(counts, accepted, planned, reasons, seen):
    total = sum(counts.values())
    report = {"versio": 2, "yksikko": "ottelun_kokoonpanorivi_ei_yksilollinen_pelaaja",
              "suunniteltuja_otteluita": planned, "hyvaksyttyja_otteluita": accepted,
              "havaittuja_getMatch_vastauksia": seen,
              "tekniset_tilat": dict(sorted(reasons.items()))}
    if accepted < 2 or total < 20:
        report["tulokset"] = {"tila": "riittamaton_aineisto", "huomautus": "Lukumääriä ja prosentteja ei anneta."}
        return report
    valid = counts["nelinumeroinen"] + counts["kaksinumeroinen"]
    result = {"tila": "ok", "kokoonpanoriveja": total,
              "muodoltaan_taytettyja": valid,
              "kattavuus_prosenttia": round(100 * valid / total, 1)}
    # Luokkajakauma vain, jos mikään ei-tyhjä solu ole pieni.
    if all(n >= 5 for n in counts.values() if n):
        result["muotoluokat"] = dict(sorted(counts.items()))
    else:
        result["muotoluokat"] = "piilotettu_pienten_solujen_takia"
    report["tulokset"] = result
    return report


async def scan(ids):
    from playwright.async_api import async_playwright
    totals = Counter()
    states = Counter()
    successes = 0
    observed = 0
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(locale="fi-FI")
        page = await context.new_page()
        for mid in ids:
            pending, candidates = [], []
            async def capture(response):
                nonlocal observed
                observed += 1
                try:
                    data = await response.json()
                    rows, reason = get_lineups(data, mid)
                    if rows is not None:
                        candidates.append(rows)
                    else:
                        states[reason] += 1
                except Exception:
                    states["json_virhe"] += 1
            def on_response(response):
                parts = urlsplit(response.url)
                if (parts.scheme == "https" and parts.hostname == API_HOST
                        and parts.path.rstrip("/").endswith("/getMatch")
                        and response.status == 200):
                    pending.append(asyncio.create_task(capture(response)))
            page.on("response", on_response)
            try:
                await page.goto(f"{SITE}/match/{mid}/match", wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(2300)
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                if candidates:
                    # Samaa ottelua ei saa laskea toistuvista API-vastauksista kahdesti.
                    rows = max(candidates, key=len)
                    totals.update(classify(p.get("birthyear")) for p in rows)
                    successes += 1
                else:
                    states["ottelu_ilman_kokoonpanoa"] += 1
            except Exception:
                states["sivun_latausvirhe"] += 1
            finally:
                page.remove_listener("response", on_response)
        await browser.close()
    return summarize(totals, successes, len(ids), states, observed)


async def main():
    try:
        ids = ids_from_stats(json.loads(DATA.read_text(encoding="utf-8")))
        if not ids:
            report = summarize(Counter(), 0, 0, Counter({"ei_kelvollisia_otteluita": 1}), 0)
        else:
            report = await scan(ids)
    except Exception:
        report = summarize(Counter(), 0, 0, Counter({"ajo_epaonnistui": 1}), 0)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("SV-kattavuus v2: raportti luotu. Tila:", report["tulokset"]["tila"])


if __name__ == "__main__":
    asyncio.run(main())
