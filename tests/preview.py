"""Podgląd raportu na przykładowych danych w formacie API GGG (zwykły i bez trafień)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake import hour_markets
from flipbot import bot, ggg
from flipbot.discord_api import render_text
from flipbot.report import build_report

NOW = 1797004800 + 7 * 60          # 7 min po pełnej godzinie
H = ggg.latest_hour(NOW)
a = ggg.analyse([(H, hour_markets())], "auto")
s = dict(bot.DEFAULTS)
print("=== RAPORT (cicha wiadomość) ===")
print(render_text(None, build_report(a, s, now=NOW)[0]))
s["spread_min_pct"] = 300
print("\n=== GDY ŻADNA PARA NIE OSIĄGA PROGU (tu: spread ≥ 300%) ===")
print(render_text(None, build_report(a, s, now=NOW)[0][:2]))
