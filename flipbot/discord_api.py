"""Klient REST API Discorda – bez stałego połączenia, więc działa w GitHub Actions."""
from .http import request_json

API = "https://discord.com/api/v10"
DISCORD_EPOCH_MS = 1420070400000
SUPPRESS_NOTIFICATIONS = 1 << 12  # wiadomość „cicha” (@silent): widoczna, ale bez powiadomienia


def snowflake_from_time(ts):
    return str((int(ts * 1000) - DISCORD_EPOCH_MS) << 22)


def time_from_snowflake(sf):
    return ((int(sf) >> 22) + DISCORD_EPOCH_MS) / 1000.0


class Discord:
    def __init__(self, token, http=request_json):
        self.http = http
        self.headers = {"Authorization": f"Bot {token}",
                        "User-Agent": "DiscordBot (https://github.com, 1.0) PoE2-FlipBot"}

    def _call(self, method, path, body=None, params=None):
        return self.http(method, API + path, headers=self.headers, body=body, params=params)

    def get_messages(self, channel_id, after):
        """Wiadomości nowsze niż `after`, od najstarszej."""
        out, cursor = [], after
        for _ in range(5):
            batch = self._call("GET", f"/channels/{channel_id}/messages",
                               params={"after": cursor, "limit": 100}) or []
            if not batch:
                break
            batch.sort(key=lambda m: int(m["id"]))
            out.extend(batch)
            cursor = batch[-1]["id"]
            if len(batch) < 100:
                break
        return out

    def send(self, channel_id, content=None, embeds=None, reply_to=None, ping_users=None, silent=False):
        body = {"allowed_mentions": {"parse": [], "users": list(ping_users or []),
                                     "replied_user": False}}
        if silent:
            body["flags"] = SUPPRESS_NOTIFICATIONS
        if content:
            body["content"] = content[:2000]
        if embeds:
            body["embeds"] = embeds[:10]
        if reply_to:
            body["message_reference"] = {"message_id": reply_to, "fail_if_not_exists": False}
        return self._call("POST", f"/channels/{channel_id}/messages", body=body)

    def get_channel(self, channel_id):
        return self._call("GET", f"/channels/{channel_id}")

    def get_member(self, guild_id, user_id):
        return self._call("GET", f"/guilds/{guild_id}/members/{user_id}")


class Webhook:
    """Wysyłka przez webhook kanału – nie wymaga bota."""

    def __init__(self, url, http=request_json):
        self.url, self.http = url, http

    def send(self, channel_id=None, content=None, embeds=None, reply_to=None, ping_users=None, silent=False):
        body = {"username": "FlipBot", "allowed_mentions": {"parse": []}}
        if content:
            body["content"] = content[:2000]
        if embeds:
            body["embeds"] = embeds[:10]
        if silent:
            body["flags"] = SUPPRESS_NOTIFICATIONS
        return self.http("POST", self.url, params={"wait": "true"}, body=body,
                         headers={"User-Agent": "PoE2-FlipBot/2.0"})


class PrintDiscord:
    """Zastępczy klient: wypisuje wiadomości w logu (gdy brak tokenu)."""

    def __init__(self):
        self.sent = []

    def get_messages(self, channel_id, after):
        return []

    def send(self, channel_id, content=None, embeds=None, reply_to=None, ping_users=None, silent=False):
        self.sent.append({"channel": channel_id, "content": content, "embeds": embeds, "reply_to": reply_to,
                          "silent": silent})
        print(render_text(content, embeds))
        return {"id": "0"}

    def get_channel(self, channel_id):
        return {}

    def get_member(self, guild_id, user_id):
        return {"roles": []}


def render_text(content=None, embeds=None):
    """Tekstowy podgląd wiadomości (do logów i testów)."""
    lines = ["─" * 60]
    if content:
        lines.append(content)
    for e in embeds or []:
        if e.get("title"):
            lines.append(f"▌ {e['title']}")
        if e.get("description"):
            lines.append(f"▌ {e['description']}")
        for f in e.get("fields", []):
            lines.append(f"▌ {f['name']}: {f['value']}")
        if e.get("footer"):
            lines.append(f"▌ ({e['footer']['text']})")
    return "\n".join(lines)
