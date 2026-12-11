"""Podgląd raportu na przykładowych danych w formacie API GGG."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake import hour_markets
from flipbot import bot, ggg
from flipbot.discord_api import render_text
from flipbot.report import build_report

H = ggg.latest_hour(1797004800 + 1200)
a = ggg.analyse([(H, hour_markets())], "auto")
embeds, _ = build_report(a, dict(bot.DEFAULTS))
print("[#flip-raport · wiadomość cicha, bez powiadomienia]")
print(render_text(None, embeds))
