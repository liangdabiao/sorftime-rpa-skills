#!/usr/bin/env python3
"""sorftime-rpa unified CLI — single entry point for all 11 sections.

Usage:
    python sorftime_rpa.py scrape --section brand --station US,JP --out data/brands.csv
    python sorftime_rpa.py scrape --section checkbrand --station US \
        --mode brand --queries Anker --out data/checkbrand.csv
    python sorftime_rpa.py scrape --section bestseller --station US --out data/best.csv
    python sorftime_rpa.py scrape --section market --station US --sub-modes multi,buyer \
        --out data/markets.csv
    python sorftime_rpa.py analyze --section brand --input data/brands.csv \
        --out-md reports/brand.md
    python sorftime_rpa.py sections

Dispatch: sections.py SECTIONS registry decides which engine runs.
  family domain  -> core_domain.run   (product / keyword / brand / seller)
  family check   -> core_check.run    (5 查 modules)
  family custom  -> bestseller_walk / market_boards
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sections import SECTIONS, ALL_14


def cmd_scrape(args):
    cfg = SECTIONS[args.section]
    stations = [s.strip().upper() for s in args.station.split(",") if s.strip()]
    if not stations:
        print("error: --station required", file=sys.stderr)
        sys.exit(2)

    family = cfg["family"]
    if family == "domain":
        import core_domain
        core_domain.run(args.section, stations, args.out,
                        summary=args.summary, sleep=args.sleep,
                        page_size=args.page_size)
    elif family == "check":
        import core_check
        if args.mode and cfg.get("mode_choices") and \
                args.mode not in cfg["mode_choices"]:
            print(f"error: --mode {args.mode!r} invalid for {args.section}; "
                  f"valid: {cfg['mode_choices']}", file=sys.stderr)
            sys.exit(2)
        mode_name = args.mode or cfg.get("default_mode")
        queries = core_check.parse_queries(args.queries, args.input,
                                           input_filter=cfg.get("input_filter"))
        if not queries:
            print("ERROR: No queries provided. Use --queries or --input.",
                  file=sys.stderr)
            sys.exit(1)
        core_check.run(args.section, stations, mode_name, queries, args.out,
                       sleep_per_station=args.sleep_per_station)
    elif args.section == "bestseller":
        import bestseller_walk
        bestseller_walk.run(stations, args.out,
                            categories=args.categories,
                            max_categories=args.max_categories)
    elif args.section == "market":
        import market_boards
        if args.retry_failed:
            market_boards.run_retry(stations, args.out)
        else:
            market_boards.run(stations, args.out,
                              sub_modes=args.sub_modes,
                              sleep_after=args.sleep_after,
                              us_only_4modes=args.us_only_4modes,
                              all_4modes=args.all_4modes)
    else:
        print(f"error: unknown family {family!r}", file=sys.stderr)
        sys.exit(2)


def cmd_analyze(args):
    import analyze
    if args.section not in analyze.ANALYZERS:
        print(f"error: no analyzer for section {args.section!r}", file=sys.stderr)
        sys.exit(2)
    analyze.ANALYZERS[args.section](args.input, args.out_md)


def cmd_sections(args):
    print(f"{'section':<14} {'family':<8} title")
    print("-" * 72)
    for name, cfg in SECTIONS.items():
        flag = " [EXPERIMENTAL]" if cfg.get("experimental") else ""
        print(f"{name:<14} {cfg['family']:<8} {cfg.get('title', '')}{flag}")
    print(f"\n14 stations: {','.join(ALL_14)}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="sorftime_rpa.py",
        description="Unified sorftime RPA skill: scrape & analyze 11 sections "
                    "via BrowserSkill (bsk) driving your logged-in browser.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    # ---- scrape ----
    sp = sub.add_parser("scrape", help="Scrape a section to CSV")
    sp.add_argument("--section", required=True, choices=sorted(SECTIONS))
    sp.add_argument("--station", default="US",
                    help=f"Comma-separated site codes (default US; all: {','.join(ALL_14)})")
    sp.add_argument("--out", required=True, help="Output CSV path")
    # domain family
    sp.add_argument("--summary", default=None,
                    help="[domain] Optional per-station summary CSV path")
    sp.add_argument("--sleep", type=float, default=None,
                    help="[domain] Page init sleep seconds (default per section)")
    sp.add_argument("--page-size", type=int, default=100,
                    help="[product] Page size (default 100)")
    # bestseller
    sp.add_argument("--categories", default=None,
                    help="[bestseller] Comma-separated category slugs (default all)")
    sp.add_argument("--max-categories", type=int, default=None,
                    help="[bestseller] Cap categories per station (debug)")
    # market
    sp.add_argument("--sub-modes", default="multi",
                    help="[market] Comma-separated: multi,buyer,new,lowprice")
    sp.add_argument("--sleep-after", type=float, default=10.0,
                    help="[market] Seconds to wait after navigate/switch")
    sp.add_argument("--us-only-4modes", action="store_true",
                    help="[market] US gets 4 sub-modes, others just multi")
    sp.add_argument("--all-4modes", action="store_true",
                    help="[market] All stations × 4 sub-modes (slow)")
    sp.add_argument("--retry-failed", action="store_true",
                    help="[market] Retry path: fresh session, longer sleeps")
    # check family
    sp.add_argument("--mode", default=None,
                    help="[check] Search mode (choices depend on section)")
    sp.add_argument("--queries", default=None,
                    help="[check] Comma-separated search queries / ASINs")
    sp.add_argument("--input", default=None,
                    help="[check] CSV file with queries (one per row)")
    sp.add_argument("--sleep-per-station", type=int, default=3,
                    help="[check] Extra sleep after each search")
    sp.set_defaults(func=cmd_scrape)

    # ---- analyze ----
    ap2 = sub.add_parser("analyze", help="Aggregate a scrape CSV into a Markdown report")
    ap2.add_argument("--section", required=True, choices=sorted(SECTIONS))
    ap2.add_argument("--input", required=True, help="CSV produced by scrape")
    ap2.add_argument("--out-md", required=True, help="Output Markdown report path")
    ap2.set_defaults(func=cmd_analyze)

    # ---- sections ----
    ap3 = sub.add_parser("sections", help="List all sections")
    ap3.set_defaults(func=cmd_sections)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
