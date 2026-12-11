"""Atrapy API GGG (format z dokumentacji) i Discorda do testów."""
import random

P = "Metadata/Items/Currency/"
DIV, EX, CHAOS = "CurrencyModValues", "CurrencyAddModToRare", "CurrencyRerollRare"
LEAGUE = "Conquerors of Wraeclast"


def ratio_dict(item, ref, rate, full_ids):
    """Kurs „1 item = rate ref” jako para liczb całkowitych, jak w API."""
    k_item, k_ref = (P + item, P + ref) if full_ids else (item, ref)
    if rate >= 1:
        return {k_item: 10, k_ref: round(rate * 10)}
    return {k_item: round(10 / rate), k_ref: 10}


def market(item, ref, rate, spread, vol_div, val_ref, league=LEAGUE, full_ids=True):
    lo, hi = rate, rate * (1 + spread)
    qty_ref = vol_div / val_ref
    qty_item = qty_ref / ((lo + hi) / 2)
    ids = (P + item, P + ref) if full_ids else (item, ref)
    return {
        "league": league,
        "market_id": "|".join(ids),
        "market_pair": list(ids),
        "volume_traded": {ids[0]: round(qty_item), ids[1]: round(qty_ref)},
        "lowest_stock": {ids[0]: 5, ids[1]: 50},
        "highest_stock": {ids[0]: 50, ids[1]: 500},
        "lowest_ratio": ratio_dict(item, ref, lo, full_ids),
        "highest_ratio": ratio_dict(item, ref, hi, full_ids),
    }


def hour_markets(seed=1, league=LEAGUE):
    """Realistyczny zestaw rynków z jednej godziny."""
    ex_div = 1 / 880
    ch_div = 0.22
    m = [
        market(EX, DIV, ex_div, 0.02, 600, 1, league),
        market(CHAOS, DIV, ch_div, 0.04, 120, 1, league),
        market(CHAOS, EX, ch_div / ex_div, 0.03, 90, ex_div, league, full_ids=False),
        market("CurrencyCorrupt", DIV, 0.0066, 0.35, 45, 1, league),            # Vaal: duży spread, duży wolumen
        market("CurrencyRemoveMod", EX, 0.18 / ex_div, 0.25, 80, ex_div, league),  # Annul: spread 25%
        market("CurrencyUpgradeToRare", EX, 0.0025 / ex_div, 0.08, 40, ex_div, league),
        market("CurrencyCorruptedEssenceAbyss", EX, 0.05 / ex_div, 0.60, 0.4, ex_div, league),  # mały wolumen
        market("SkillGemUncut20", DIV, 5.0, 0.15, 40, 1, league),
        market("SupportGemAilithLineage", DIV, 8.0, 0.40, 12, 1, league),
        market("SkillGemUncut10", EX, 0.03 / ex_div, 0.30, 3, ex_div, league),
        market("ReservationGemUncut9", DIV, 0.6, 0.10, 6, 1, league),
    ]
    rnd = random.Random(seed)
    for i in range(40):  # drobne rynki: mały wolumen, różne spready
        m.append(market(f"CurrencyFiller{i}", EX, rnd.uniform(0.01, 2) / ex_div, rnd.uniform(0, 0.9),
                        rnd.uniform(0.05, 2), ex_div, league))
    m.append(market(EX, DIV, 1 / 1800, 0.01, 50, 1, "Standard"))  # inna liga – ma być pominięta
    return m


class FakeGGG:
    def __init__(self):
        self.available = {}  # godzina -> rynki
        self.calls = []

    def __call__(self, method, url, headers=None, body=None, params=None, **kw):
        assert "User-Agent" in headers and "contact" in headers["User-Agent"]
        self.calls.append(url)
        hour = int(url.rsplit("/", 1)[-1])
        return {"next_change_id": hour + 3600, "markets": self.available.get(hour, [])}


class FakeDiscord:
    def __init__(self, roles=None):
        self.inbox, self.sent, self.roles, self._n = [], [], roles or {}, 0

    def post_user(self, user_id, content, ts):
        from flipbot.discord_api import snowflake_from_time
        self._n += 1
        self.inbox.append({"id": str(int(snowflake_from_time(ts)) + self._n), "content": content,
                           "author": {"id": user_id, "username": f"u{user_id}"}})

    def get_messages(self, channel_id, after):
        return [m for m in self.inbox if int(m["id"]) > int(after)]

    def send(self, channel_id=None, content=None, embeds=None, reply_to=None, ping_users=None, silent=False):
        self.sent.append({"channel": channel_id, "content": content, "embeds": embeds,
                          "reply_to": reply_to, "silent": silent})
        return {"id": "1"}

    def get_channel(self, channel_id):
        return {"guild_id": "999"}

    def get_member(self, guild_id, user_id):
        return {"roles": self.roles.get(user_id, [])}
