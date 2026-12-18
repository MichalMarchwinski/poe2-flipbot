import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from fake import DIV, EX, LEAGUE, FakeDiscord, FakeGGG, hour_markets  # noqa: E402
from flipbot import bot, ggg, report  # noqa: E402
from flipbot.discord_api import SUPPRESS_NOTIFICATIONS, Discord, Webhook  # noqa: E402

T0 = 1797004800 + 20 * 60  # 11.12.2026 17:20 UTC
H = ggg.latest_hour(T0)


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.a = ggg.analyse([(H, hour_markets())], "auto")

    def test_league_and_valuation(self):
        self.assertEqual(self.a["league"], LEAGUE)
        self.assertAlmostEqual(1 / self.a["val"][EX], 880 / 1.01, delta=2)  # średnia geometryczna zakresu kursu
        self.assertAlmostEqual(self.a["val"]["CurrencyCorrupt"], 0.0066 * 1.16, delta=0.001)

    def test_short_and_full_ids(self):
        keys = {k for k in self.a["agg"]}
        self.assertIn(tuple(sorted((ggg.CHAOS, EX))), keys)  # rynek z krótkimi id
        self.assertTrue(all("/" not in a and "/" not in b for a, b in keys))

    def test_spread_selection(self):
        s = dict(bot.DEFAULTS)
        hits, n_valued, n_top, cutoff = report.select_spreads(self.a["rows"], s)
        names = [ggg.name(r["item"]) for r in hits]
        self.assertIn("Orb of Annulment", names)
        self.assertIn("Vaal Orb", names)
        self.assertNotIn("Corrupted Essence Abyss", names)  # spread 60%, ale mały wolumen
        self.assertTrue(all(r["spread"] >= 0.2 for r in hits))
        vols = [r["vol_div"] for r in hits]
        self.assertEqual(vols, sorted(vols, reverse=True))
        self.assertEqual(n_top, -(-n_valued * 20 // 100))

    def test_names(self):
        self.assertEqual(ggg.name("SkillGemUncut20"), "Uncut Skill Gem (poz. 20)")
        self.assertEqual(ggg.name("ReservationGemUncut9"), "Uncut Spirit Gem (poz. 9)")
        self.assertEqual(ggg.name("SupportGemAilithLineage"), "Ailith (lineage support)")
        self.assertEqual(ggg.name("CurrencyCorruptedEssenceAbyss"), "Corrupted Essence Abyss")

    def test_gems_section(self):
        embeds, _ = report.build_report(self.a, dict(bot.DEFAULTS))
        gem = embeds[1]
        top_price = gem["fields"][0]["value"].splitlines()[0]
        self.assertIn("Ailith", top_price)
        top_vol = gem["fields"][1]["value"].splitlines()[0]
        self.assertIn("Uncut Skill Gem (poz. 20)", top_vol)


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        shutil.copytree(HERE.parent / "config", Path(self.tmp) / "config")
        self.api = FakeGGG()
        self.dc = FakeDiscord(roles={"42": ["777"]})
        os.environ.update({"ALERT_CHANNEL_ID": "100", "COMMAND_CHANNEL_ID": "200", "POE_CONTACT": "test"})
        os.environ.pop("ADMIN_ROLE_IDS", None)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_at(self, t, mode="normal", on_sleep=None):
        st = bot.Store(self.tmp)
        clock = {"t": t}
        self.sleeps = 0

        def fake_sleep(sec):
            clock["t"] += sec
            self.sleeps += 1
            if on_sleep:
                on_sleep(self.sleeps)
        out = bot.run(mode, store=st, reporter=self.dc, commands_client=self.dc, http=self.api, now=t,
                      clock=lambda: clock["t"], sleep=fake_sleep)
        return out, bot.Store(self.tmp)

    def reports(self):
        return [m for m in self.dc.sent if m["channel"] == "100" and m["embeds"]]

    def test_hourly_silent_report(self):
        self.api.available[H] = hour_markets()
        out, _ = self.run_at(T0)
        self.assertTrue(out["report"])
        rep = self.reports()
        self.assertEqual(len(rep), 1)
        self.assertTrue(rep[0]["silent"])
        self.run_at(T0 + 900)                       # ta sama godzina – bez drugiego raportu
        self.assertEqual(len(self.reports()), 1)
        self.api.available[H + 3600] = hour_markets(2)
        self.run_at(T0 + 3600)                      # nowa godzina – nowy raport
        self.assertEqual(len(self.reports()), 2)

    def test_waits_for_data_in_same_run(self):
        # o XX:05 danych jeszcze nie ma; GGG publikuje je po 3 minutach oczekiwania
        start = H + 3600 + 5 * 60

        def publish(n):
            if n == 3:
                self.api.available[H] = hour_markets()
        out, st = self.run_at(start, on_sleep=publish)
        self.assertTrue(out["report"])
        self.assertEqual(self.sleeps, 3)
        self.assertEqual(out["publish_lag_min"], 8.0)
        self.assertTrue(st.state["publish_log"][-1]["waited"])
        self.assertEqual(len(self.reports()), 1)

    def test_gives_up_after_max_wait(self):
        out, st = self.run_at(H + 3600 + 5 * 60)
        self.assertFalse(out["report"])
        self.assertEqual(self.sleeps, bot.POLL_MAX_MIN)
        self.assertNotIn("last_report_hour", st.state)
        self.api.available[H + 3600] = hour_markets()   # następny przebieg: raport z najświeższej godziny
        out, _ = self.run_at(H + 3600 + 65 * 60)
        self.assertTrue(out["report"])

    def test_ready_at_first_check(self):
        self.api.available[H] = hour_markets()
        out, st = self.run_at(H + 3600 + 5 * 60)
        self.assertEqual(self.sleeps, 0)
        self.assertEqual(out["publish_lag_min"], 5.0)
        self.assertFalse(st.state["publish_log"][-1]["waited"])

    def test_commands_change_settings(self):
        self.dc.post_user("7", "!flip spread 30", T0 - 60)
        self.dc.post_user("7", "!flip okno 3h", T0 - 50)
        self.dc.post_user("7", "!flip top 150", T0 - 40)
        self.dc.post_user("7", "!flip gemy nie", T0 - 30)
        self.api.available[H] = hour_markets()
        self.api.available[H - 3600] = hour_markets(9)
        _, st = self.run_at(T0)
        replies = [m["content"] for m in self.dc.sent if m["reply_to"]]
        self.assertIn("spread_min_pct = **30.0**", replies[0])
        self.assertIn("ostatniej pełnej godziny", replies[1])
        self.assertIn("od 1 do 100", replies[2])
        self.assertFalse(bot.Store(self.tmp).settings["gems"])
        self.assertTrue(all(m["silent"] for m in self.dc.sent))
        self.assertEqual(self.api.calls, [f"{ggg.BASE}/{H}"])  # tylko najświeższa godzina
        self.assertEqual(len(self.reports()[0]["embeds"]), 1)  # bez sekcji gemów

    def test_latest_hour_exact_not_averaged(self):
        # godzina wcześniej Annul miał spread 25%, w ostatniej godzinie kurs i spread są inne
        self.api.available[H - 3600] = hour_markets()
        latest = hour_markets()
        for m in latest:
            if "CurrencyRemoveMod" in m["market_id"]:
                m["lowest_ratio"] = {k: 1 if "CurrencyRemoveMod" in k else 150 for k in m["lowest_ratio"]}
                m["highest_ratio"] = {k: 1 if "CurrencyRemoveMod" in k else 210 for k in m["highest_ratio"]}
        self.api.available[H] = latest
        self.run_at(T0)
        desc = self.reports()[0]["embeds"][0]["description"]
        line = next(l for l in desc.splitlines() if "Orb of Annulment" in l)
        self.assertIn("spread **40%**", line)
        self.assertIn("(150–210 Ex)", line)
        self.assertIn("stock 5–50", line)
        self.assertIn("min temu", desc)

    def test_fallback_widest_spreads(self):
        self.dc.post_user("7", "!flip spread 300", T0 - 60)
        self.api.available[H] = hour_markets()
        self.run_at(T0)
        embeds = self.reports()[0]["embeds"]
        self.assertIn("Brak par", embeds[0]["description"])
        fb = next(e for e in embeds if e["title"].startswith("🔎"))
        lines = fb["description"].splitlines()
        self.assertEqual(len(lines), 5)
        spreads = [int(l.split("spread **")[1].split("%")[0]) for l in lines]
        self.assertEqual(spreads, sorted(spreads, reverse=True))
        # gdy są trafienia – sekcji zapasowej nie ma
        self.dc.post_user("7", "!flip spread 20", T0 + 100)
        self.dc.post_user("7", "!flip raport", T0 + 110)
        self.run_at(T0 + 600)
        self.assertFalse(any(e["title"].startswith("🔎") for e in self.reports()[-1]["embeds"]))

    def test_admin_roles(self):
        os.environ["ADMIN_ROLE_IDS"] = "777"
        self.dc.post_user("7", "!flip spread 50", T0 - 60)
        self.dc.post_user("42", "!flip spread 40", T0 - 50)
        self.run_at(T0)
        replies = [m["content"] for m in self.dc.sent if m["reply_to"]]
        self.assertIn("tylko admini", replies[0])
        self.assertIn("40", replies[1])

    def test_force_and_test_mode(self):
        self.api.available[H] = hour_markets()
        self.run_at(T0)
        self.dc.post_user("7", "!flip raport", T0 + 100)
        self.run_at(T0 + 900)                       # odpowiedź na komendę + flaga
        self.run_at(T0 + 1800)
        self.assertGreaterEqual(len(self.reports()), 2)
        self.run_at(T0 + 2000, mode="test")
        self.assertIn("TEST", self.reports()[-1]["embeds"][0]["title"])


class DiscordPayloadTests(unittest.TestCase):
    def test_silent_flag(self):
        calls = []

        def http(method, url, headers=None, body=None, params=None, **kw):
            calls.append((method, url, body, params))
            return {}
        Webhook("https://discord.com/api/webhooks/1/x", http=http).send(embeds=[{"title": "t"}], silent=True)
        Discord("tok", http=http).send("100", content="x", silent=True)
        self.assertEqual(calls[0][2]["flags"], SUPPRESS_NOTIFICATIONS)
        self.assertEqual(calls[0][3], {"wait": "true"})
        self.assertEqual(calls[1][2]["flags"], 4096)
        self.assertEqual(calls[1][2]["allowed_mentions"]["parse"], [])


class AdminPanelTests(unittest.TestCase):
    def test_admin(self):
        tmp = tempfile.mkdtemp()
        try:
            shutil.copytree(HERE.parent / "config", Path(tmp) / "config")
            self.assertIn("spread_min_pct = 25", bot.admin("spread_min_pct", "25", store=bot.Store(tmp)))
            self.assertEqual(bot.Store(tmp).settings["spread_min_pct"], 25)
            self.assertIn("BŁĄD", bot.admin("max_lines", "99", store=bot.Store(tmp)))
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=1)
