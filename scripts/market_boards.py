"""Structural exception: market (选市场) — 4 sub-modes + multi-station variants.

The 选市场 page (/home/choosemarketblock) auto-populates `marketBoard.items`
with the top 20 categories per station on page load (each item ~246 fields).
Pagination does NOT actually swap items in the VM (verified) — so we cap at
the default 20 categories per station. For deeper coverage, switch the
page's `marketType` between the 4 sub-modes (multi/buyer/new/lowprice).

Logic ported verbatim from:
  sorftime-market/scripts/fetch_markets.py + fetch_all14.py + fetch_retry.py
"""
import json
import sys
import time
from pathlib import Path

from bridge_browserskill import call, evaluate
from sections import (
    MARKET_URL, SUB_MODES, MARKET_SWITCH_TYPE_JS, MARKET_FIND_VM_JS,
    MARKET_READ_BOARD_JS, MARKET_READ_STATE_JS, MARKET_HIDE_PRO_DIALOG_JS,
    MARKET_BASE_FIELDS, SITE_TO_CODE, STATION_NAMES,
)
from core_domain import write_csv


def ensure_market_page(session, site=None, sleep_after=8.0):
    """Open the market page; optionally switch site (1-14) first."""
    if site is not None:
        call("navigate", {"url": MARKET_URL, "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(4.0)
        evaluate(f'localStorage.setItem("site","{site}")', session)
        evaluate('location.reload()', session)
        time.sleep(sleep_after)
    else:
        call("navigate", {"url": MARKET_URL, "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(sleep_after)


def switch_market_type(market_type, session):
    """Switch to one of the 4 sub-modes (1=multi, 2=buyer, 3=new, 4=lowprice).

    Idempotent: if already at requested marketType, no-op.
    """
    code = MARKET_SWITCH_TYPE_JS.format(market_type=json.dumps(market_type))
    return evaluate(code, session)


def find_market_vm(session):
    return evaluate(MARKET_FIND_VM_JS, session)


def read_market_board(session):
    """Read the full marketBoard.items array (top-20 categories)."""
    res = evaluate(MARKET_READ_BOARD_JS, session)
    return res if isinstance(res, list) else []


def read_market_state(session):
    return evaluate(MARKET_READ_STATE_JS, session)


def wait_for_items(session, min_count=10, max_wait=15.0, poll=1.0):
    """Poll the VM until `marketBoard.items` has at least `min_count` items."""
    elapsed = 0.0
    last_len = 0
    while elapsed < max_wait:
        state = read_market_state(session)
        if isinstance(state, dict):
            last_len = state.get("itemsLen", 0) or 0
            if last_len >= min_count:
                return state
        time.sleep(poll)
        elapsed += poll
    return {"itemsLen": last_len, "timed_out": True}


def hide_pro_dialog(session):
    """Remove the .el-overlay / .v-modal pro-upgrade dialog if present."""
    return evaluate(MARKET_HIDE_PRO_DIALOG_JS, session)


def fetch_station(station_code, sub_modes, sleep_after=10.0, log=print):
    """Scrape one station across all requested sub-modes.

    Strategy: navigate once per station, then for each sub_mode just
    switch the VM's `marketType` and wait for items to repopulate.
    """
    site_id = next((k for k, v in SITE_TO_CODE.items() if v == station_code), None)
    if site_id is None:
        log(f"[skip] unknown station {station_code}")
        return []

    session = f"market_{station_code.lower()}"
    log(f"[{station_code}] navigating (site={site_id}, session={session})...")
    ensure_market_page(session=session, site=site_id, sleep_after=sleep_after)

    rows = []
    for mode_name, mode_id in sub_modes:
        log(f"[{station_code}] switching to sub_mode={mode_name}({mode_id})")
        res = switch_market_type(mode_id, session)
        log(f"[{station_code}/{mode_name}] switch: {res}")

        if isinstance(res, dict) and res.get("changed"):
            time.sleep(sleep_after)
        elif isinstance(res, dict) and res.get("err"):
            log(f"[{station_code}/{mode_name}] VM not found, skipping")
            continue

        hide_pro_dialog(session)
        state = wait_for_items(session, min_count=10, max_wait=sleep_after + 8)
        log(f"[{station_code}/{mode_name}] state: {state}")

        items = read_market_board(session)
        log(f"[{station_code}/{mode_name}] got {len(items)} items")
        for item in items:
            row = {
                "station": station_code,
                "station_name": STATION_NAMES.get(station_code, ""),
                "site_id": site_id,
                "sub_mode": mode_name,
                "sub_mode_id": mode_id,
            }
            row.update(item)
            rows.append(row)
    return rows


def fetch_with_retry(station_code, max_retries=2, sleep_after=22.0, log=print):
    """Retry path for stations that returned 0 items initially: navigate
    fresh, longer sleep for slow Pro dialog, more retries."""
    site_id = next((k for k, v in SITE_TO_CODE.items() if v == station_code), None)
    if site_id is None:
        return []
    session = f"market_retry_{station_code.lower()}"
    log(f"[{station_code}] navigating (site={site_id}, sleep={sleep_after}s)...")

    # Fresh session + new tab
    call("navigate", {"url": MARKET_URL,
                      "newTab": True, "group_title": "sorftime-retry"}, session)
    time.sleep(5.0)
    res = call("evaluate", {"code": f'localStorage.setItem("site","{site_id}")'}, session)
    log(f"  setItem site={site_id}: ok={res.get('ok')}")
    call("evaluate", {"code": "location.reload()"}, session)
    time.sleep(sleep_after)

    rows = []
    for attempt in range(max_retries + 1):
        hide_pro_dialog(session)
        switch_market_type(SUB_MODES["multi"], session)
        state = wait_for_items(session, min_count=10, max_wait=sleep_after + 8)
        items_len = state.get("itemsLen", 0) if isinstance(state, dict) else 0
        log(f"  [{station_code}] attempt {attempt+1}: itemsLen={items_len}")
        if items_len >= 10:
            items = read_market_board(session)
            log(f"  [{station_code}] got {len(items)} items")
            for item in items:
                row = {
                    "station": station_code,
                    "station_name": STATION_NAMES.get(station_code, ""),
                    "site_id": site_id,
                    "sub_mode": "multi",
                    "sub_mode_id": SUB_MODES["multi"],
                }
                row.update(item)
                rows.append(row)
            return rows
        time.sleep(8)
    return rows


def run(stations, out, sub_modes="multi", sleep_after=10.0,
        us_only_4modes=False, all_4modes=False):
    """Scrape market boards across stations and write the CSV.

    us_only_4modes: only US gets 4 sub-modes, others just multi.
    all_4modes:    every station × 4 sub-modes (slow).
    """
    selected = []
    for m in sub_modes.split(","):
        m = m.strip()
        if m in SUB_MODES:
            selected.append((m, SUB_MODES[m]))
        else:
            print(f"warn: unknown sub_mode {m}; skipping", file=sys.stderr)

    all_rows = []
    for st in stations:
        if (us_only_4modes and st == "US") or all_4modes:
            sub_mode_list = list(SUB_MODES.items())
        else:
            sub_mode_list = selected or [("multi", SUB_MODES["multi"])]
        try:
            rows = fetch_station(st, sub_mode_list, sleep_after=sleep_after)
            all_rows.extend(rows)
            print(f"==> {st} total: {len(rows)} rows", file=sys.stderr)
        except Exception as e:
            print(f"[{st}] FAILED: {e}", file=sys.stderr)

    out = Path(out)
    if not all_rows:
        print("no rows collected; writing empty CSV", file=sys.stderr)
    fields = write_csv(out, all_rows, MARKET_BASE_FIELDS)
    print(f"wrote {len(all_rows)} rows × {len(fields)} fields → {out}")


def run_retry(stations, out, max_retries=2, sleep_after=22.0):
    """Retry stations that returned 0 items on a previous run."""
    all_rows = []
    for st in stations:
        try:
            rows = fetch_with_retry(st, max_retries=max_retries,
                                    sleep_after=sleep_after)
            print(f"==> {st} total: {len(rows)} rows", flush=True)
            all_rows.extend(rows)
        except Exception as e:
            print(f"[{st}] FAILED: {e}", flush=True)

    out = Path(out)
    if not all_rows:
        print("no retry rows collected", flush=True)
    base = ["station", "station_name", "site_id", "sub_mode", "sub_mode_id",
            "Name", "NodeId", "Number", "Url", "SaleCount", "BrandCount",
            "AveragePrice"]
    fields = write_csv(out, all_rows, base)
    print(f"wrote {len(all_rows)} rows × {len(fields)} fields → {out}",
          flush=True)
