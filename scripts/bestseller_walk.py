"""Structural exception: bestseller (畅销榜) — zTree category walk.

For each requested station, walks every top-level category in the Amazon
Best Sellers zTree and dumps TOP100 products per category. The zTree
onClick callback is bound through Vue's @click which requires a trusted
event — synthetic dispatches don't fire it — so we call
``vm.treeItemClick(node)`` directly (same method Vue binds; it issues the
encrypted API call, then sets bestsellerData + selectNodeId).

Logic ported verbatim from:
  sorftime-bestseller/scripts/fetch_bestseller.py + common.py
"""
import csv
import json
import sys
import time
from pathlib import Path

from bridge_browserskill import call, evaluate
from sections import (
    BESTSELLER_URL, BESTSELLER_GET_CATEGORIES_JS,
    BESTSELLER_SELECT_CATEGORY_JS, BESTSELLER_VM_STATE_JS,
    BESTSELLER_READ_DATA_JS, BESTSELLER_FIELDS,
    CODE_TO_SITE, STATION_NAMES, amazon_tld,
)
from core_domain import write_csv

DEFAULT_SESSION = "sorftime-bestseller"


def ensure_bestseller_page(session, site=None, sleep_after=6.0):
    """Navigate to the bestseller page (and optionally set site first)."""
    if site is not None:
        # Two-step: navigate first to get the right origin, then set
        # localStorage + reload.
        call("navigate", {"url": BESTSELLER_URL, "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(4.0)
        evaluate(f'localStorage.setItem("site","{site}")', session)
        evaluate('location.reload()', session)
        time.sleep(sleep_after)
    else:
        call("navigate", {"url": BESTSELLER_URL, "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(sleep_after)


def get_categories(session):
    """Return list of {id, slug, name} for all top-level categories."""
    return evaluate(BESTSELLER_GET_CATEGORIES_JS, session)


def select_category(slug, session, max_wait=25.0, poll=0.7):
    """Trigger Vue's treeItemClick(node) directly and wait for data load.

    Returns the populated bestsellerData array (max 100 rows) or an
    error dict. Both bestsellerData populated AND selectNodeId updated —
    the API call resolves and sets selectNodeId in a .finally() block.
    """
    code = BESTSELLER_SELECT_CATEGORY_JS.replace(
        "%SLUG%", json.dumps(slug))
    res = evaluate(code, session)
    if res.get("err"):
        return res

    deadline = time.time() + max_wait
    last_select = None
    while time.time() < deadline:
        state = _vm_state(session)
        last_select = state
        if state.get("selectNodeId") == slug and state.get("bestDataLen", 0) > 0:
            return read_bestseller_data(session)
        time.sleep(poll)
    return {"_error": "timeout waiting for bestsellerData", "slug": slug,
            "last_state": state}


def _vm_state(session):
    return evaluate(BESTSELLER_VM_STATE_JS, session)


def read_bestseller_data(session):
    """Pull bestsellerData array out of the Vue VM."""
    res = evaluate(BESTSELLER_READ_DATA_JS, session)
    if isinstance(res, list):
        return res
    return res or []


def bestseller_row(r, code, cn_name, cat):
    """Flatten one bestsellerData row into a CSV row (verbatim mapping)."""
    return {
        "station": code,
        "station_name": cn_name,
        "category_slug": cat["slug"],
        "category_name": cat["name"],
        "rank": r.get("Number"),
        "asin": r.get("ASIN"),
        "name": r.get("Name"),
        "brand": r.get("Brand"),
        "price": r.get("Price"),
        "sale_count": r.get("SaleCount"),
        "sale_estimate": r.get("SaleEstimate"),
        "gross_profit": r.get("GrossProfit"),
        "fba_fee": r.get("FBAFee"),
        "deliver": r.get("Deliver"),
        "score": r.get("Score"),
        "comment_count": r.get("CommentCount"),
        "seller": r.get("Solder"),
        "seller_nationality": r.get("SolderNationality"),
        "sale_time": r.get("SaleTime"),
        "sale_time_day": r.get("SaleTimeDay"),
        "asin_url": f"https://www.amazon.{amazon_tld(code)}/dp/{r.get('ASIN')}" if r.get("ASIN") else "",
        "image_url": r.get("Image"),
        "node_id": r.get("NodeId"),
        "single_price": r.get("SinglePrice"),
    }


def run(stations, out, categories=None, max_categories=None):
    """Walk every top-level category per station; write one CSV."""
    session = DEFAULT_SESSION
    all_rows = []
    seen_keys = set()  # (station, category_slug, asin) dedup
    wanted = categories.split(",") if categories else None

    for idx, code in enumerate(stations):
        site = CODE_TO_SITE[code]
        cn_name = STATION_NAMES[code]
        print(f"\n=== [{idx+1}/{len(stations)}] {code} ({cn_name}, site={site}) ===")

        ensure_bestseller_page(session, site=site)
        # Wait for zTree to be ready (varies by network)
        cats = []
        for _ in range(40):
            res = get_categories(session)
            if isinstance(res, list):
                cats = res
                break
            time.sleep(0.5)
        if not cats:
            print(f"  WARN: zTree never loaded for {code}, skipping")
            continue
        print(f"  {len(cats)} top-level categories available")

        if wanted:
            cats = [c for c in cats if c["slug"] in wanted]
        if max_categories:
            cats = cats[:max_categories]

        for ci, cat in enumerate(cats):
            print(f"  [{ci+1}/{len(cats)}] {cat['slug']} ({cat['name'][:30]})...",
                  end=" ", flush=True)
            rows = select_category(cat["slug"], session, max_wait=25)
            if not isinstance(rows, list):
                print(f"FAIL ({rows})")
                continue
            count_new = 0
            for r in rows:
                key = (code, cat["slug"], r.get("ASIN"))
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                all_rows.append(bestseller_row(r, code, cn_name, cat))
                count_new += 1
            print(f"{len(rows)} rows, {count_new} new")

    write_csv(out, all_rows, BESTSELLER_FIELDS)
    print(f"\nWrote {len(all_rows)} rows → {out}")
