#!/usr/bin/env python3
"""Ringeten SV-rakenteen kartoitus. Vain skeema/boole-arvot; ei henkilötietoja."""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SITE = "https://tulospalvelu.ringette.fi"
API_HOST = "ringette.api.torneopal.com"
MATCHES = ("581075", "581078")
OUT = Path("sv_diagnostiikka_raportti.json")
# Sallitut kenttien nimet, EI kenttäarvoja tai URL-osoitteita raporttiin.
FIELD = re.compile(r"^[A-Za-z_][A-Za-z_0-9]{0,63}$")
SV_FIELD = re.compile(r"(^sv$|birth|born|syntym|vuosi|year|age)", re.I)

def paths_for_birth_fields(node, prefix="", depth=0):
    """Palauta vain kenttäpolut ja arvotyyppi, ei arvoja."""
    if depth > 12:
        return set()
    out = set()
    if isinstance(node, list):
        for item in node[:6]:
            out.update(paths_for_birth_fields(item, prefix + "[]", depth+1))
    elif isinstance(node, dict):
        for raw_key, child in list(node.items())[:150]:
            if not isinstance(raw_key, str) or not FIELD.fullmatch(raw_key):
                continue
            path = (prefix + "." if prefix else "") + raw_key
            if SV_FIELD.search(raw_key):
                kind = "null" if child is None else type(child).__name__
                out.add((path, kind))
            if isinstance(child, (list, dict)):
                out.update(paths_for_birth_fields(child, path, depth+1))
    return out

def summarise_payload(payload):
    if not isinstance(payload, dict):
        return {"json_object": False, "sv_fields": []}
    return {"json_object": True,
            "has_match_object": isinstance(payload.get("match"), dict),
            "has_lineups": isinstance(payload.get("match"), dict) and isinstance(payload["match"].get("lineups"), list),
            "sv_fields": [{"path": p,"value_type": t} for p,t in sorted(paths_for_birth_fields(payload))[:60]]}

async def run():
    from playwright.async_api import async_playwright
    report = {"date_utc": datetime.now(timezone.utc).isoformat(),
              "purpose": "SV field metadata only; no juvenile personal data", "pages": [],
              "overall": "not_verified"}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(locale="fi-FI")
            for mid in MATCHES:
                current = {"page_type": "match", "sample": "1" if mid==MATCHES[0] else "2",
                           "api_responses": 0, "schemas": [], "sv_heading_visible": False, "error_code": None}
                pending = []
                async def inspect(response):
                    try:
                        payload = await response.json()
                        current["api_responses"] += 1
                        schema = summarise_payload(payload)
                        if schema not in current["schemas"]:
                            current["schemas"].append(schema)
                    except Exception:
                        current["error_code"] = "response_parse_failed"
                def on_response(response):
                    u = urlsplit(response.url)
                    if u.scheme == "https" and u.hostname == API_HOST and response.status == 200:
                        pending.append(asyncio.create_task(inspect(response)))
                page.on("response", on_response)
                try:
                    await page.goto(f"{SITE}/match/{mid}/match", wait_until="domcontentloaded", timeout=30000)
                    await page.wait_for_timeout(2500)
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                    # DOM: vain tieto otsakkeen olemassaolosta, ei tekstiä talteen.
                    current["sv_heading_visible"] = await page.locator("th").filter(has_text=re.compile(r"^SV$")).count() > 0
                except Exception:
                    current["error_code"] = "navigation_failed"
                finally:
                    page.remove_listener("response",on_response)
                report["pages"].append(current)
        finally:
            await browser.close()
    found = any(s["sv_fields"] for x in report["pages"] for s in x["schemas"])
    report["overall"] = "candidate_fields_found" if found else "no_sv_fields_in_sampled_api_responses"
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("SV-diagnostiikka valmis. Tulos:", report["overall"], "raportti:",OUT.name)

if __name__ == "__main__":
    asyncio.run(run())
