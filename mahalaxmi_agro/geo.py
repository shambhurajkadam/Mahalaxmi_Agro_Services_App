"""Phone location and place search, kept apart from the screens so they can be tested without a browser.

Plain Python: no Reflex, no network. The scripts below run in the visitor's own browser (through
`rx.call_script`) and hand back one short text; the parse_* functions read that text.

  * locate_script   asks the phone for its position. It tries the first kind of fix, falls back to the
                    other kind when that fails, and always answers within a minute (some in-app browsers
                    never answer by themselves, which used to leave the button stuck on "Finding...").
                    Answers: "ok:<lat>,<lng>,<metres>" | "denied" | "timeout" | "unavailable" | "insecure".
  * place_search_script  looks an address up on OpenStreetMap (Nominatim). It is the search that works
                    with no Google key. Answers: "ok:<lat>,<lng>|<name>" | "none" | "error".
  * parse_coordinates  reads "17.68, 74.01" or a full Google Maps link pasted into the search box.

Nothing here invents a position: every number comes from the phone, from OpenStreetMap, or from what the
owner typed or pasted.
"""
from __future__ import annotations

import json
import math
import re
from urllib.parse import unquote

# A fix worse than this (metres) is still used, but the owner is told to double-check it on the map.
ROUGH_METRES = 150
LOCATE_WATCHDOG_MS = 45000
SEARCH_WATCHDOG_MS = 15000
NOMINATIM = "https://nominatim.openstreetmap.org/search"

_LAT = r"-?\d{1,2}(?:\.\d+)?"
_LNG = r"-?\d{1,3}(?:\.\d+)?"
_PAIR = re.compile(rf"^\s*({_LAT})\s*[,;\s]\s*({_LNG})\s*$")
_AT = re.compile(rf"@({_LAT}),({_LNG})")
_BANG = re.compile(rf"!3d({_LAT})!4d({_LNG})")
_PARAM = re.compile(rf"[?&](?:q|ll|query|destination|center)=({_LAT})(?:,|%2C)\s*({_LNG})", re.IGNORECASE)
_SHORT_HOSTS = ("goo.gl/", "maps.app.goo.gl", "g.co/kgs")


def locate_script(*, precise_first: bool, max_age_ms: int = 0) -> str:
    """JavaScript (a Promise) that resolves to the phone's position, or to the reason it could not."""
    first = "true" if precise_first else "false"
    second = "false" if precise_first else "true"
    return (
        "new Promise((resolve) => {"
        "let done = false, wd = null;"
        "const finish = (v) => { if (done) return; done = true; clearTimeout(wd); resolve(v); };"
        f"wd = setTimeout(() => finish('timeout'), {LOCATE_WATCHDOG_MS});"
        "if (window.isSecureContext === false) { finish('insecure'); return; }"
        "if (!navigator.geolocation) { finish('unavailable'); return; }"
        "const good = (p) => finish('ok:' + p.coords.latitude.toFixed(6) + ',' + p.coords.longitude.toFixed(6)"
        " + ',' + Math.round(p.coords.accuracy || 0));"
        "const why = (e) => finish(e && e.code === 1 ? 'denied' : e && e.code === 3 ? 'timeout' : 'unavailable');"
        f"const opts = (hi, t, age) => ({{ enableHighAccuracy: hi, timeout: t, maximumAge: age }});"
        "try {"
        "navigator.geolocation.getCurrentPosition(good, (e) => {"
        "if (e && e.code === 1) { why(e); return; }"
        f"try {{ navigator.geolocation.getCurrentPosition(good, why, opts({second}, 15000, {int(max_age_ms)})); }} catch (x) {{ finish('unavailable'); }}"
        f"}}, opts({first}, 15000, {int(max_age_ms)}));"
        "} catch (x) { finish('unavailable'); }"
        "})"
    )


def parse_fix(result) -> tuple[float, float, int] | None:
    """(latitude, longitude, accuracy in metres) from an 'ok:' answer, else None."""
    if not isinstance(result, str) or not result.startswith("ok:"):
        return None
    parts = result[3:].split(",")
    if len(parts) < 2:
        return None
    try:
        lat, lng = float(parts[0]), float(parts[1])
        acc = int(float(parts[2])) if len(parts) > 2 and parts[2] != "" else 0
    except ValueError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)) or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return lat, lng, max(acc, 0)


def fix_problem(result) -> str:
    """Why there is no position: 'denied', 'timeout', 'insecure' or (anything else) 'unavailable'."""
    return result if result in ("denied", "timeout", "insecure") else "unavailable"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance over the earth's surface, in kilometres."""
    r = math.pi / 180
    d_lat, d_lng = (lat2 - lat1) * r, (lng2 - lng1) * r
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1 * r) * math.cos(lat2 * r) * math.sin(d_lng / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(h)))


def place_search_script(query: str) -> str:
    """JavaScript (a Promise) that looks the address up on OpenStreetMap. Runs only when the owner presses
    the search button (one request per press), restricted to India, best match only."""
    q = json.dumps(query[:300])
    return (
        "new Promise((resolve) => {"
        "const ctl = new AbortController();"
        f"const wd = setTimeout(() => {{ ctl.abort(); resolve('error'); }}, {SEARCH_WATCHDOG_MS});"
        f"const url = '{NOMINATIM}?format=jsonv2&limit=1&countrycodes=in&accept-language=en&q=' + encodeURIComponent({q});"
        "fetch(url, { signal: ctl.signal, headers: { 'Accept': 'application/json' } })"
        ".then((r) => r.ok ? r.json() : Promise.reject(r.status))"
        ".then((rows) => {"
        "clearTimeout(wd);"
        "if (!Array.isArray(rows) || rows.length === 0) { resolve('none'); return; }"
        "const x = rows[0], lat = parseFloat(x.lat), lng = parseFloat(x.lon);"
        "if (!isFinite(lat) || !isFinite(lng)) { resolve('none'); return; }"
        "resolve('ok:' + lat.toFixed(6) + ',' + lng.toFixed(6) + '|' + String(x.display_name || '').slice(0, 300));"
        "})"
        ".catch(() => { clearTimeout(wd); resolve('error'); });"
        "})"
    )


def parse_place(result) -> tuple[float, float, str] | None:
    """(latitude, longitude, name) from an OpenStreetMap 'ok:' answer, else None."""
    if not isinstance(result, str) or not result.startswith("ok:"):
        return None
    body, _, name = result[3:].partition("|")
    fix = parse_fix("ok:" + body)
    if fix is None:
        return None
    return fix[0], fix[1], name.strip()


def is_short_map_link(text: str) -> bool:
    """A shortened Google Maps link (maps.app.goo.gl/...): it hides the numbers behind a redirect."""
    t = (text or "").lower()
    return t.startswith(("http://", "https://")) and any(h in t for h in _SHORT_HOSTS)


def parse_coordinates(text: str) -> tuple[float, float] | None:
    """Latitude and longitude typed or pasted as '17.6805, 74.0183', or inside a full Google Maps link
    (.../@17.68,74.01,17z  |  ...!3d17.68!4d74.01  |  ...?q=17.68,74.01). Nothing else counts as coordinates."""
    t = unquote((text or "").strip())
    if not t:
        return None
    m = None
    if t.lower().startswith(("http://", "https://")):
        m = _BANG.search(t) or _AT.search(t) or _PARAM.search(t)
    else:
        m = _PAIR.match(t)
        # A bare pair must have a decimal point in both numbers; "12 34" is far more likely a house number.
        if m and not ("." in m.group(1) and "." in m.group(2)):
            return None
    if not m:
        return None
    try:
        lat, lng = float(m.group(1)), float(m.group(2))
    except ValueError:
        return None
    return (lat, lng) if -90 <= lat <= 90 and -180 <= lng <= 180 else None
