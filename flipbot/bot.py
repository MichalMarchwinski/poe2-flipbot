"""Główna logika: ustawienia, komendy z Discorda, godzinny raport spreadów, panel admina."""
import json
import os
import time
from pathlib import Path

from . import ggg
from .discord_api import Discord, PrintDiscord, Webhook, render_text, snowflake_from_time
from .report import build_report

ROOT = Path(os.environ.get("FLIPBOT_ROOT", Path(__file__).resolve().parent.parent))
PREFIX = "!flip"

DEFAULTS = {
    "league": "auto",        # auto = aktualna liga challenge (najwięcej rynków poza Standard/Hardcore)
    "spread_min_pct": 20,    # pokaż pary ze spreadem co najmniej tyle %
    "volume_top_pct": 20,    # ...spośród top X% par wg wolumenu
    "min_volume_div": 0,     # pomiń pary z mniejszym wolumenem (w Divine)
    "max_lines": 15,         # ile pozycji w raporcie
    "gems": True,            # sekcja gemów
    "gem_lines": 5,
    "fallback_lines": 5,     # ile największych spreadów pokazać, gdy nic nie przekracza progu
}

# klucz: (opis, typ, min, max) – wspólne dla komend Discorda i panelu admina
SETTINGS_SPEC = {
    "spread_min_pct": ("minimalny spread w %", float, 1, 500),
    "volume_top_pct": ("top X% par wg wolumenu", float, 1, 100),
    "min_volume_div": ("minimalny wolumen w Div", float, 0, 100000),
    "max_lines": ("liczba pozycji w raporcie", int, 1, 40),
    "gem_lines": ("liczba gemów w każdej liście", int, 1, 15),
    "fallback_lines": ("liczba największych spreadów przy braku trafień", int, 0, 15),
}
COMMAND_KEYS = {"spread": "spread_min_pct", "top": "volume_top_pct",
                "minwol": "min_volume_div", "pozycje": "max_lines", "gemlinie": "gem_lines",
                "zapas": "fallback_lines"}


class SettingError(ValueError):
    pass


def _load(path, default):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return json.loads(json.dumps(default))


def _save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")


class Store:
    def __init__(self, root=ROOT):
        root = Path(root)
        self.settings_path = root / "config" / "settings.json"
        self.state_path = root / "state" / "state.json"
        self.settings = {**DEFAULTS, **_load(self.settings_path, {})}
        self.settings.pop("hours", None)  # dawne „okno” – raport zawsze z ostatniej godziny
        self.state = _load(self.state_path, {})
        self._orig = json.dumps(self.settings, sort_keys=True)

    def save(self):
        if json.dumps(self.settings, sort_keys=True) != self._orig:
            _save(self.settings_path, self.settings)
        _save(self.state_path, self.state)

    def set(self, key, raw):
        if key == "league":
            self.settings["league"] = str(raw).strip() or "auto"
            return self.settings["league"]
        if key == "gems":
            v = str(raw).strip().lower()
            if v not in ("tak", "nie", "true", "false", "on", "off", "1", "0"):
                raise SettingError("Gemy: tak albo nie.")
            self.settings["gems"] = v in ("tak", "true", "on", "1")
            return "tak" if self.settings["gems"] else "nie"
        if key not in SETTINGS_SPEC:
            raise SettingError(f"Nieznane ustawienie „{key}”.")
        desc, typ, lo, hi = SETTINGS_SPEC[key]
        try:
            v = typ(str(raw).replace("%", "").replace(",", ".").replace("h", "").strip())
        except ValueError:
            raise SettingError(f"{desc}: podaj liczbę.")
        if not lo <= v <= hi:
            raise SettingError(f"{desc}: wartość od {lo} do {hi}.")
        self.settings[key] = v
        return v


def settings_text(s):
    return (f"Liga: **{s['league']}** · spread ≥ **{s['spread_min_pct']}%** · top **{s['volume_top_pct']}%** wolumenu · "
            f"dane: **ostatnia pełna godzina** · min. wolumen {s['min_volume_div']} Div · pozycji {s['max_lines']} · "
            f"top spreadów przy braku trafień: {s['fallback_lines']} · gemy: {'tak' if s['gems'] else 'nie'} ({s['gem_lines']})")


HELP = f"""**FlipBot – komendy** (bot odpowiada przy najbliższym przebiegu – o XX:05)
`{PREFIX} ustawienia` – obecne ustawienia raportu
`{PREFIX} spread <%>` – minimalny spread, np. `{PREFIX} spread 20`
`{PREFIX} top <%>` – ile % par z największym wolumenem brać pod uwagę, np. `{PREFIX} top 20`
`{PREFIX} zapas <n>` – ile największych spreadów pokazać, gdy nic nie przekracza progu (0 = wyłącz)
`{PREFIX} minwol <Div>` – pomiń pary z mniejszym wolumenem
`{PREFIX} pozycje <n>` – ile pozycji w raporcie
`{PREFIX} gemy tak|nie` · `{PREFIX} gemlinie <n>` – sekcja gemów
`{PREFIX} liga <nazwa|auto>` – liga
`{PREFIX} raport` – wyślij raport przy najbliższym przebiegu
Bot działa raz na godzinę o XX:05 (wtedy też odpowiada na komendy). Raport przychodzi zaraz po publikacji danych
przez GGG, jako cicha wiadomość (bez powiadomienia).
Pokazuje zawsze dokładne dane z ostatniej pełnej godziny."""


def _env_list(name):
    return {x.strip() for x in os.environ.get(name, "").split(",") if x.strip()}


class Commands:
    def __init__(self, store, dc, channel_id):
        self.store, self.dc, self.channel_id = store, dc, channel_id
        self.admin_roles, self.admin_users = _env_list("ADMIN_ROLE_IDS"), _env_list("ADMIN_USER_IDS")
        self._guild = None

    def can_change(self, msg):
        if not self.admin_roles and not self.admin_users:
            return True  # brak skonfigurowanych adminów = każdy może zmieniać ustawienia
        if msg["author"]["id"] in self.admin_users:
            return True
        try:
            if self._guild is None:
                self._guild = (self.dc.get_channel(self.channel_id) or {}).get("guild_id")
            roles = (self.dc.get_member(self._guild, msg["author"]["id"]) or {}).get("roles", [])
        except Exception:
            roles = []
        return bool(self.admin_roles & set(roles))

    def handle(self, msg):
        text = (msg.get("content") or "").strip()
        if not text.lower().startswith(PREFIX):
            return None
        parts = text.split()[1:]
        cmd = parts[0].lower() if parts else "pomoc"
        arg = " ".join(parts[1:])
        st = self.store
        if cmd in ("pomoc", "help", "?"):
            return HELP
        if cmd == "ustawienia":
            return settings_text(st.settings)
        if cmd == "okno":
            return ("ℹ️ Okna już nie ma: raport zawsze pokazuje dokładne dane z ostatniej pełnej godziny "
                    "(najświeższe, jakie publikuje GGG), bez uśredniania.")
        if cmd in COMMAND_KEYS or cmd in ("liga", "gemy", "raport"):
            if not self.can_change(msg):
                return "⚠️ Ustawienia raportu mogą zmieniać tylko admini bota."
            if cmd == "raport":
                st.state["force_report"] = True
                return "🕐 Raport pojawi się przy najbliższym przebiegu (o XX:05)."
            if not arg:
                return f"⚠️ Podaj wartość, np. `{PREFIX} {cmd} 20`."
            key = COMMAND_KEYS.get(cmd, "gems" if cmd == "gemy" else "league")
            try:
                v = st.set(key, arg)
            except SettingError as e:
                return f"⚠️ {e}"
            return f"⚙️ Zapisano: {key} = **{v}**.\n{settings_text(st.settings)}"
        return f"⚠️ Nie znam komendy „{cmd}”. Wpisz `{PREFIX} pomoc`."

    def process(self, now):
        st = self.store.state
        after = st.get("last_message_id") or snowflake_from_time(now - 30 * 60)
        n = 0
        for msg in self.dc.get_messages(self.channel_id, after):
            st["last_message_id"] = msg["id"]
            if msg.get("author", {}).get("bot"):
                continue
            reply = self.handle(msg)
            if reply:
                self.dc.send(self.channel_id, content=reply, reply_to=msg["id"], silent=True)
                n += 1
        return n


def make_senders(http=None):
    """(wysyłka raportu, klient do komend lub None)."""
    kw = {"http": http} if http else {}
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    hook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    bot_client = Discord(token, **kw) if token else None
    if hook:
        reporter = Webhook(hook, **kw)
    elif bot_client:
        reporter = bot_client
    else:
        print("ℹ️ Brak DISCORD_WEBHOOK_URL i DISCORD_BOT_TOKEN – raport trafi tylko do logu.")
        reporter = PrintDiscord()
    return reporter, bot_client


POLL_EVERY_S = 60                                       # co ile sekund ponawiać, gdy GGG jeszcze nie opublikowało
POLL_MAX_MIN = int(os.environ.get("POLL_MAX_MIN", "25"))  # najdłużej tyle minut czekać w jednym przebiegu


def record_publish(st, hour, seen_ts, waited):
    """Zapisuje, ile minut po końcu godziny dane były już dostępne (do dostrojenia harmonogramu)."""
    lag = round((seen_ts - (hour + 3600)) / 60, 1)
    log = st.setdefault("publish_log", [])
    log.append({"hour": hour, "min_after": lag, "waited": waited})
    del log[:-168]  # ostatni tydzień
    waited_lags = sorted(e["min_after"] for e in log if e["waited"])
    if waited_lags:
        med = waited_lags[len(waited_lags) // 2]
        print(f"⏱ Dane za godzinę dostępne {lag} min po jej końcu. Gdy trzeba było czekać, GGG publikowało "
              f"średnio (mediana) {med} min po pełnej godzinie (próbek: {len(waited_lags)}).")
    else:
        print(f"⏱ Dane były gotowe już przy pierwszym sprawdzeniu, {lag} min po końcu godziny.")
    return lag


def run(mode="normal", store=None, reporter=None, commands_client=None, http=None, now=None,
        clock=None, sleep=time.sleep):
    clock = clock or (lambda: time.time())
    now = now or clock()
    store = store or Store()
    if reporter is None:
        reporter, commands_client = make_senders()
    st, s = store.state, store.settings
    report_ch = os.environ.get("ALERT_CHANNEL_ID", "").strip()
    cmd_ch = os.environ.get("COMMAND_CHANNEL_ID", "").strip() or report_ch
    out = {"commands": 0, "report": False}

    if commands_client and cmd_ch:
        try:
            out["commands"] = Commands(store, commands_client, cmd_ch).process(now)
        except Exception as e:
            print(f"⚠️ Błąd przy odczycie komend: {e}")

    hour = ggg.latest_hour(now)
    due = mode == "test" or st.pop("force_report", False) or st.get("last_report_hour", 0) < hour
    if not due:
        print("ℹ️ Raport za tę godzinę już wysłany.")
        store.save()
        return out

    kw = {"http": http} if http else {}
    contact = os.environ.get("POE_CONTACT", "")
    hours = ggg.fetch_hours(hour, 1, contact, **kw)  # tylko najświeższa godzina, bez uśredniania
    waited = False
    if not hours[0][1] and mode == "test":
        hours = ggg.fetch_hours(hour - 3600, 1, contact, **kw)  # test: najnowsza dostępna godzina
    elif not hours[0][1]:
        # Uruchomienie jest o XX:05. Jeśli GGG jeszcze nie opublikowało godziny – czekamy w tym samym przebiegu.
        deadline = now + POLL_MAX_MIN * 60
        while not hours[0][1] and clock() + POLL_EVERY_S <= deadline:
            print(f"… dane za {hour} jeszcze niedostępne, sprawdzę ponownie za {POLL_EVERY_S} s")
            sleep(POLL_EVERY_S)
            hours = ggg.fetch_hours(hour, 1, contact, **kw)
            waited = True
    if not hours[0][1]:
        print(f"⚠️ Dane GGG za godzinę {hour} nadal niedostępne po {POLL_MAX_MIN} min – raport w następnym przebiegu.")
        store.save()
        return out

    sent_at = clock()
    if hours[0][0] == hour:
        out["publish_lag_min"] = record_publish(st, hour, sent_at, waited)
    analysis = ggg.analyse(hours, s["league"])
    embeds, info = build_report(analysis, s, now=sent_at)
    if mode == "test":
        embeds[0]["title"] = "🧪 TEST · " + embeds[0]["title"]
        debug(analysis)
    reporter.send(report_ch, embeds=embeds, silent=True)
    if hours[0][0] == hour:
        st["last_report_hour"] = hour
    out.update(report=True, **info, league=analysis["league"])
    print(f"✔ Raport wysłany: liga {analysis['league']}, par z wyceną {info['valued']}, trafień {info['hits']}")
    store.save()
    return out


def debug(analysis):
    print("Ligi w danych:", json.dumps(analysis["leagues"], ensure_ascii=False))
    print("Wybrana liga:", analysis["league"], "· walut z wyceną w Div:", len(analysis["val"]))
    for ref in (ggg.EX, ggg.CHAOS):
        if ref in analysis["val"]:
            print(f"  1 {ggg.name(ref)} = {analysis['val'][ref]:.6g} Div")
    rows = sorted([r for r in analysis["rows"] if r["vol_div"]], key=lambda r: -r["vol_div"])[:10]
    for r in rows:
        print(f"  {ggg.name(r['item'])} / {ggg.ref_short(r['quote'])}: vol {r['vol_div']:.2f} Div, "
              f"spread {r['spread'] * 100:.1f}%, kurs {r['low']:.4g}–{r['high']:.4g}")


def admin(akcja, wartosc="", store=None):
    """Panel admina z GitHub Actions: zmiana ustawień raportu."""
    store = store or Store()
    msg = ""
    try:
        if akcja != "pokaz":
            v = store.set(akcja, wartosc)
            msg = f"Zapisano: {akcja} = {v}\n\n"
    except SettingError as e:
        msg = f"BŁĄD: {e}\n\n"
    text = msg + settings_text(store.settings).replace("**", "")
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("# FlipBot – panel admina\n\n" + text + "\n")
    store.save()
    return text
