"""Oficjalne API GGG: godzinne podsumowania giełdy walut PoE2 (Public API, bez klucza).

GET https://web.poecdn.com/api/currency-exchange/poe2/<godzina_unix>
Każdy rynek (para) ma: league, market_id ("A|B"), market_pair, volume_traded,
lowest/highest_stock i lowest/highest_ratio (słowniki: id waluty -> liczba).
"""
import math
import re
import time

from .http import HttpError, request_json

BASE = "https://web.poecdn.com/api/currency-exchange/poe2"
DIV, EX, CHAOS = "CurrencyModValues", "CurrencyAddModToRare", "CurrencyRerollRare"
REFS = (DIV, EX, CHAOS)
REF_SHORT = {DIV: "Div", EX: "Ex", CHAOS: "Chaos"}

KNOWN = {
    DIV: "Divine Orb", EX: "Exalted Orb", CHAOS: "Chaos Orb",
    "CurrencyCorrupt": "Vaal Orb", "CurrencyRemoveMod": "Orb of Annulment",
    "CurrencyUpgradeToRare": "Orb of Alchemy", "CurrencyUpgradeToMagic": "Orb of Transmutation",
    "CurrencyAddModToMagic": "Orb of Augmentation", "CurrencyUpgradeMagicToRare": "Regal Orb",
    "CurrencyGemQuality": "Gemcutter's Prism", "CurrencyDuplicate": "Mirror of Kalandra",
    "CurrencyAddEquipmentSocket": "Artificer's Orb", "CurrencyWeaponQuality": "Blacksmith's Whetstone",
    "CurrencyArmourQuality": "Armourer's Scrap", "CurrencyFlaskQuality": "Glassblower's Bauble",
}
GEM_RE = re.compile(r"(Skill|Support|Reservation)GemUncut(\d+)$")
GEM_KIND = {"Skill": "Skill", "Support": "Support", "Reservation": "Spirit"}


def short(item_id):
    return str(item_id).rsplit("/", 1)[-1]


def is_gem(sid):
    return "Gem" in sid


def name(sid, extra=None):
    if extra and sid in extra:
        return extra[sid]
    if sid in KNOWN:
        return KNOWN[sid]
    m = GEM_RE.match(sid)
    if m:
        return f"Uncut {GEM_KIND[m.group(1)]} Gem (poz. {m.group(2)})"
    m = re.match(r"SupportGem(\w+?)Lineage$", sid)
    if m:
        return f"{m.group(1)} (lineage support)"
    s = re.sub(r"^Currency", "", sid)
    s = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z])", " ", s)
    return s.strip() or sid


def ref_short(sid, extra=None):
    return REF_SHORT.get(sid) or name(sid, extra)


# ---------- pobieranie ----------

def _headers(contact):
    return {"User-Agent": f"PoE2-FlipBot/2.0 (spread report; contact: {contact or 'brak'})",
            "Accept": "application/json"}


def fetch_hour(hour_ts, contact, http=request_json):
    try:
        data = http("GET", f"{BASE}/{int(hour_ts)}", headers=_headers(contact)) or {}
    except HttpError as e:
        if e.status == 404:
            return []
        raise
    return data.get("markets") or []


def latest_hour(now):
    """Ostatnia pełna godzina (dane bieżącej godziny nie są dostępne)."""
    return int(now // 3600 * 3600) - 3600


def fetch_hours(end_hour, n, contact, http=request_json):
    """Pobiera n godzin kończących się na end_hour. Zwraca listę (godzina, rynki)."""
    out = []
    for i in range(n):
        h = end_hour - i * 3600
        out.append((h, fetch_hour(h, contact, http)))
    return out


# ---------- analiza ----------

def parse_market(m):
    pair = m.get("market_pair") or str(m.get("market_id", "")).split("|")
    pair = [short(x) for x in pair][:2]
    if len(pair) != 2:
        return None

    def norm(d):
        return {short(k): float(v) for k, v in (d or {}).items() if isinstance(v, (int, float))}
    return {"league": m.get("league"), "pair": pair, "vol": norm(m.get("volume_traded")),
            "lo": norm(m.get("lowest_ratio")), "hi": norm(m.get("highest_ratio")),
            "lo_stock": norm(m.get("lowest_stock")), "hi_stock": norm(m.get("highest_stock"))}


def rate_of(ratio, x, y):
    """Cena 1 x w y z kursu {x: a, y: b} (a x za b y)."""
    if ratio.get(x, 0) > 0 and ratio.get(y, 0) > 0:
        return ratio[y] / ratio[x]
    return None


def leagues_in(hours):
    counts = {}
    for _, markets in hours:
        for m in markets:
            lg = m.get("league")
            if lg:
                counts[lg] = counts.get(lg, 0) + 1
    return counts


def pick_league(setting, hours):
    counts = leagues_in(hours)
    if setting and setting.lower() != "auto":
        return setting
    perm = re.compile(r"standard|hardcore|\bhc\b|ssf|ruthless", re.I)
    temp = {lg: c for lg, c in counts.items() if not perm.search(lg)}
    pool = temp or {lg: c for lg, c in counts.items() if lg == "Standard"} or counts
    return max(pool, key=pool.get) if pool else None


def aggregate(hours, league):
    """Łączy godziny w jeden widok na parę: suma wolumenu i zakres kursów."""
    agg = {}
    for _, markets in hours:
        for raw in markets:
            m = parse_market(raw)
            if not m or m["league"] != league:
                continue
            a, b = sorted(m["pair"])
            e = agg.setdefault((a, b), {"a": a, "b": b, "vol": {a: 0.0, b: 0.0}, "rates": [], "hours": 0,
                                         "stock": {a: [], b: []}})
            e["hours"] += 1
            for k in (a, b):
                e["vol"][k] += m["vol"].get(k, 0.0)
                for st in (m["lo_stock"], m["hi_stock"]):
                    if k in st:
                        e["stock"][k].append(st[k])
            for r in (m["lo"], m["hi"]):
                v = rate_of(r, a, b)
                if v:
                    e["rates"].append(v)
    for e in agg.values():
        if e["rates"]:
            e["low"], e["high"] = min(e["rates"]), max(e["rates"])
            e["mid"] = math.sqrt(e["low"] * e["high"])
            e["spread"] = e["high"] / e["low"] - 1
        else:
            e["low"] = e["high"] = e["mid"] = e["spread"] = None
    return agg


def valuations(agg):
    """Wartość każdej waluty w Divine, liczona z par z Div, potem Ex, potem Chaos."""
    val = {DIV: 1.0}

    def mid(x, y):
        e = agg.get(tuple(sorted((x, y))))
        if not e or not e["mid"]:
            return None
        return e["mid"] if (x, y) == (e["a"], e["b"]) else 1 / e["mid"]

    for ref in (EX, CHAOS):
        r = mid(ref, DIV)
        if r:
            val[ref] = r
    if CHAOS not in val and EX in val:
        r = mid(CHAOS, EX)
        if r:
            val[CHAOS] = r * val[EX]
    for ref in REFS:
        if ref not in val:
            continue
        for (a, b), e in agg.items():
            other = b if a == ref else a if b == ref else None
            if other and other not in val:
                r = mid(other, ref)
                if r:
                    val[other] = r * val[ref]
    return val


def market_rows(agg, val):
    rows = []
    for (a, b), e in agg.items():
        if e["spread"] is None:
            continue
        sides = [e["vol"][k] * val[k] for k in (a, b) if k in val and e["vol"][k] > 0]
        vol_div = max(sides) if sides else None
        # Wyświetlamy cenę „towaru” w walucie odniesienia (Div > Ex > Chaos), jeśli jest w parze.
        if a in REFS and b in REFS:  # np. Div/Ex: droższa waluta wyceniana w tańszej
            item, quote = (a, b) if val.get(a, 0) >= val.get(b, 0) else (b, a)
        else:
            quote = next((r for r in REFS if r in (a, b)), None)
            item = (b if quote == a else a) if quote else a
            quote = quote or b
        lo = e["low"] if (item, quote) == (a, b) else 1 / e["high"]
        hi = e["high"] if (item, quote) == (a, b) else 1 / e["low"]
        stock = e["stock"].get(item) or []
        rows.append({"item": item, "quote": quote, "low": lo, "high": hi, "spread": e["spread"],
                     "vol_div": vol_div, "vol_item": e["vol"][item], "hours": e["hours"],
                     "stock": (min(stock), max(stock)) if stock else None})
    return rows


def analyse(hours, league_setting="auto"):
    league = pick_league(league_setting, hours)
    agg = aggregate(hours, league)
    val = valuations(agg)
    return {"league": league, "leagues": leagues_in(hours), "agg": agg, "val": val,
            "rows": market_rows(agg, val), "hours": [h for h, _ in hours]}
