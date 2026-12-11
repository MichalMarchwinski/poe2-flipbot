"""Budowa raportu: duży spread przy dużym wolumenie + gemy."""
import datetime as dt
import math

from .ggg import CHAOS, DIV, EX, is_gem, name, ref_short


def fmt(x):
    if x is None:
        return "–"
    ax = abs(x)
    if ax >= 1000:
        s = f"{x:,.0f}".replace(",", " ")
    elif ax >= 100:
        s = f"{x:.0f}"
    elif ax >= 10:
        s = f"{x:.1f}"
    elif ax >= 1:
        s = f"{x:.2f}"
    elif ax == 0:
        s = "0"
    else:
        s = f"{x:.2g}"
    return s.replace(".", ",")


def pct(x):
    return f"{x * 100:.0f}%"


def price_str(low, high, quote, names):
    q = ref_short(quote, names)
    if high < 1 and quote in (DIV, EX, CHAOS):  # tanie rzeczy: ile sztuk za 1 jednostkę
        return f"{fmt(1 / high)}–{fmt(1 / low)} szt. za 1 {q}"
    return f"{fmt(low)}–{fmt(high)} {q}"


def select_spreads(rows, s):
    """Top X% par wg wolumenu (w Div), z nich te ze spreadem ≥ progu; malejąco po wolumenie."""
    valued = [r for r in rows if r["vol_div"] and r["vol_div"] >= s["min_volume_div"]]
    valued.sort(key=lambda r: -r["vol_div"])
    n_top = max(1, math.ceil(len(valued) * s["volume_top_pct"] / 100)) if valued else 0
    top = valued[:n_top]
    hits = [r for r in top if r["spread"] >= s["spread_min_pct"] / 100]
    cutoff = top[-1]["vol_div"] if top else None
    return hits, len(valued), n_top, cutoff


def gem_stats(analysis):
    val, agg = analysis["val"], analysis["agg"]
    gems = {}
    for (a, b), e in agg.items():
        for g in (a, b):
            if is_gem(g):
                d = gems.setdefault(g, {"id": g, "vol_div": 0.0, "qty": 0.0, "spread": 0.0})
                d["qty"] += e["vol"][g]
                if g in val:
                    d["vol_div"] += e["vol"][g] * val[g]
                if e["spread"] is not None:
                    d["spread"] = max(d["spread"], e["spread"])
    for g, d in gems.items():
        d["price_div"] = val.get(g)
    return list(gems.values())


def build_report(analysis, s, names=None, now=None):
    names = names or {}
    lg = analysis["league"]
    hours = sorted(analysis["hours"])
    t_from = dt.datetime.fromtimestamp(hours[0], dt.timezone.utc)
    t_to = dt.datetime.fromtimestamp(hours[-1] + 3600, dt.timezone.utc)
    span = f"{t_from:%d.%m %H:%M}–{t_to:%H:%M} UTC"
    ex_div = analysis["val"].get(EX)
    div_line = f"1 Div ≈ {fmt(1 / ex_div)} Ex · " if ex_div else ""

    hits, n_valued, n_top, cutoff = select_spreads(analysis["rows"], s)
    lines = []
    for r in hits[: s["max_lines"]]:
        lines.append(f"**{name(r['item'], names)}** ↔ {ref_short(r['quote'], names)} · wol. **{fmt(r['vol_div'])} Div** "
                     f"· spread **{pct(r['spread'])}** ({price_str(r['low'], r['high'], r['quote'], names)})")
    more = len(hits) - len(lines)
    if more > 0:
        lines.append(f"…i {more} więcej (zmień `max_lines`).")
    if not lines:
        lines.append(f"Brak par ze spreadem ≥ {s['spread_min_pct']}% w top {s['volume_top_pct']}% wolumenu. Spokojny rynek.")

    desc = (f"Liga **{lg}** · dane: {span} · {div_line}par z wyceną: {n_valued}\n"
            f"Top {s['volume_top_pct']}% wolumenu = {n_top} par (od {fmt(cutoff)} Div). "
            f"Pokazuję te ze spreadem ≥ {s['spread_min_pct']}%, od największego wolumenu:\n\n" + "\n".join(lines))
    embeds = [{
        "title": "📊 Duży spread przy dużym wolumenie",
        "description": desc[:4000],
        "color": 0xD2803A,
        "footer": {"text": "Spread = rozpiętość kursu pary w tym okresie (min–max z godzinnych danych GGG). "
                           "Wolumen w Divine. To podpowiedź, nie gwarancja zysku."},
    }]

    if s.get("gems", True):
        gems = gem_stats(analysis)
        by_price = sorted([g for g in gems if g["price_div"]], key=lambda g: -g["price_div"])[: s["gem_lines"]]
        by_vol = sorted([g for g in gems if g["vol_div"] > 0], key=lambda g: -g["vol_div"])[: s["gem_lines"]]
        if by_price or by_vol:
            def gl(g):
                qty = f"{g['qty']:,.0f}".replace(",", " ")
                return (f"**{name(g['id'], names)}** · {fmt(g['price_div'])} Div · wol. {fmt(g['vol_div'])} Div "
                        f"({qty} szt.) · spread {pct(g['spread'])}")
            embeds.append({
                "title": "💎 Gemy na giełdzie – najdroższe i najczęściej handlowane",
                "fields": [
                    {"name": "Najwyższa cena", "value": "\n".join(gl(g) for g in by_price)[:1024] or "–"},
                    {"name": "Największy wolumen", "value": "\n".join(gl(g) for g in by_vol)[:1024] or "–"},
                ],
                "color": 0x6A6AC8,
                "footer": {"text": "Uncut i lineage gemy z Currency Exchange. Corrupted skill gemów nie ma w żadnym "
                                   "publicznym API (handluje się nimi tylko na stronie trade)."},
            })
    return embeds, {"hits": len(hits), "valued": n_valued, "top": n_top}
