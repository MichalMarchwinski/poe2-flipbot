import argparse
import sys

from .bot import admin, run

AKCJE = ["pokaz", "spread_min_pct", "volume_top_pct", "min_volume_div", "max_lines",
         "gems", "gem_lines", "fallback_lines", "league"]


def main(argv=None):
    p = argparse.ArgumentParser(prog="flipbot")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="komendy z Discorda + godzinny raport")
    r.add_argument("--mode", choices=["normal", "test"], default="normal")
    a = sub.add_parser("admin", help="panel admina (GitHub Actions)")
    a.add_argument("--akcja", required=True, choices=AKCJE)
    a.add_argument("--wartosc", default="")
    args = p.parse_args(argv)
    if args.cmd == "run":
        run(mode=args.mode)
    elif "BŁĄD:" in admin(args.akcja, args.wartosc):
        sys.exit(1)


if __name__ == "__main__":
    main()
