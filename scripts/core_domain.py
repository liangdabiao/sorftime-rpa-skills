"""Generic engine for the 选品-domain sections (product / keyword / brand /
seller).

One engine + per-section config (sections.py). Flow per station:

  1. ensure page: navigate -> sleep 4s -> localStorage.setItem("site", N)
     -> location.reload() -> sleep(nav_sleep) [-> hide Pro dialog + sleep]
  2. wait until the section's VM is findable (poll find_js)
  3. [product only] set page size, poll vm_state until data populates
  4. read state; optionally retry once when items count is 0
  5. read items from the VM, run the section's extract_row
  6. write utf-8-sig CSV (+ optional per-station summary CSV)

The JS fragments and extract_row functions come verbatim from the original
per-skill common.py / fetch_*.py — see sections.py.
"""
import sys
import time
from pathlib import Path

from bridge_browserskill import call, evaluate
from sections import (
    SECTIONS, SITE_TO_CODE, STATION_NAMES, HIDE_PRO_DIALOG_JS,
)


def write_csv(path, rows, base_fields=None):
    """Write rows to CSV with utf-8-sig (BOM). Dynamic columns appended."""
    if base_fields is None:
        base_fields = list(rows[0].keys()) if rows else []
    extra = []
    seen = set(base_fields)
    for r in rows:
        for k in r.keys():
            if k not in seen:
                extra.append(k)
                seen.add(k)
    fields = base_fields + extra
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        import csv
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return fields


def ensure_domain_page(cfg, session, site=None, sleep_after=None):
    """Navigate to the section page (and optionally set site first).

    Two-step site switch: navigate first to get the right origin, then set
    localStorage + reload. Setting site requires a reload anyway because
    the page caches site-specific state in Vue on init.
    """
    if sleep_after is None:
        sleep_after = cfg["nav_sleep"]
    if site is not None:
        call("navigate", {"url": cfg["url"], "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(4.0)
        evaluate(f'localStorage.setItem("site","{site}")', session)
        evaluate('location.reload()', session)
        time.sleep(sleep_after)
    else:
        call("navigate", {"url": cfg["url"], "newTab": True,
                          "group_title": "sorftime"}, session)
        time.sleep(sleep_after)
    if cfg.get("hide_pro_dialog"):
        # The Pro upgrade dialog BLOCKS page interaction AND prevents the
        # data board from populating — remove it before the data window.
        evaluate(HIDE_PRO_DIALOG_JS, session)
        time.sleep(cfg.get("dialog_sleep", 2.0))


def find_vm(cfg, session):
    return evaluate(cfg["find_js"], session)


def read_state(cfg, session):
    return evaluate(cfg["state_js"], session)


def read_items(cfg, session, max_items=None):
    js = cfg["read_js"]
    if "{max_items}" in js:
        if max_items is None:
            max_items = cfg.get("max_items", 100)
        js = js.format(max_items=max_items)
    result = evaluate(js, session)
    if isinstance(result, dict) and result.get("err"):
        return []
    if isinstance(result, list):
        return result
    return []


def _resolve_session(cfg, station_code):
    if cfg.get("session_mode") == "per_station":
        return f"{cfg['session_prefix']}_{station_code.lower()}"
    return cfg["session_name"]


def _wait_for_data(cfg, session, expected_len, max_wait=20.0, poll=0.7):
    """[product] Poll vm_state until dataLen >= expected_len."""
    deadline = time.time() + max_wait
    while time.time() < deadline:
        state = read_state(cfg, session)
        if state.get("dataLen", 0) >= expected_len:
            return True
        time.sleep(poll)
    return False


def fetch_station(cfg, station_code, sleep_after=None, page_size=100):
    """Fetch one domain board for one station.

    Returns (rows, summary_dict).
    """
    session = _resolve_session(cfg, station_code)
    site_id = next((k for k, v in SITE_TO_CODE.items() if v == station_code), None)
    if site_id is None:
        print(f"[skip] unknown station {station_code}", file=sys.stderr)
        return [], {"station": station_code, "error": "unknown_station"}

    print(f"[{station_code}] navigate + reload (site={site_id}, session={session})...",
          file=sys.stderr)
    ensure_domain_page(cfg, session, site=site_id, sleep_after=sleep_after)

    # Wait for VM ready (product polled up to 20s; others check once)
    vm_check = None
    for _ in range(40):
        vm_check = find_vm(cfg, session)
        if isinstance(vm_check, dict) and vm_check.get("ok"):
            break
        time.sleep(0.5)
    if not (isinstance(vm_check, dict) and vm_check.get("ok")):
        print(f"[{station_code}] VM not found: {vm_check}", file=sys.stderr)
        return [], {"station": station_code, "vm_found": False}

    # [product] bump page size and wait for the bigger page to load
    if cfg.get("page_size"):
        evaluate(cfg["set_page_size_js"].replace("{size}", str(page_size)),
                 session)
        if not _wait_for_data(cfg, session, expected_len=page_size, max_wait=20):
            state = read_state(cfg, session)
            print(f"[{station_code}] WARN: data not ready ({state}), "
                  "attempting anyway", file=sys.stderr)

    state = read_state(cfg, session)
    if not isinstance(state, dict) or state.get("_error"):
        print(f"[{station_code}] state read failed: {state}", file=sys.stderr)
        return [], {"station": station_code, "vm_found": True, "state_err": True}

    items_count = state.get(cfg["state_items_key"], 0) or 0
    if items_count == 0 and cfg.get("empty_retry"):
        # Wait longer for slow data loads
        time.sleep(8)
        state = read_state(cfg, session)
        items_count = state.get(cfg["state_items_key"], 0) or 0

    print(f"[{station_code}] {cfg['state_items_key']}={items_count}",
          file=sys.stderr)

    items = read_items(cfg, session)
    if not items:
        print(f"[{station_code}] no items", file=sys.stderr)
        summary = {
            "station": station_code,
            "station_name": STATION_NAMES.get(station_code, ""),
            "site": site_id,
            "vm_found": True,
            "data_count": 0,
        }
        for k in cfg.get("summary_state_keys", []):
            summary[k] = state.get(k, "") if isinstance(state, dict) else ""
        return [], summary

    extract_row = cfg["extract_row"]
    rows = []
    for i, item in enumerate(items, 1):
        row = extract_row(item, station_code,
                          STATION_NAMES.get(station_code, ""), site_id, i)
        if row is None:
            continue  # masked row (product free tier)
        rows.append(row)
    print(f"[{station_code}] extracted {len(rows)} rows", file=sys.stderr)

    summary = {
        "station": station_code,
        "station_name": STATION_NAMES.get(station_code, ""),
        "site": site_id,
        "vm_found": True,
        "data_count": len(rows),
    }
    first_key = cfg.get("summary_first_key")
    if first_key:
        summary[first_key] = state.get(first_key, "")
    for k in cfg.get("summary_state_keys", []):
        summary[k] = state.get(k, "") if isinstance(state, dict) else ""
    return rows, summary


def run(section, stations, out, summary=None, sleep=None, page_size=100):
    """Scrape one domain section across stations and write CSVs."""
    cfg = SECTIONS[section]
    if sleep is None:
        sleep = cfg["nav_sleep"]

    all_rows = []
    summaries = []
    for st in stations:
        try:
            rows, smry = fetch_station(cfg, st, sleep_after=sleep,
                                       page_size=page_size)
            all_rows.extend(rows)
            summaries.append(smry)
        except Exception as e:
            print(f"[{st}] failed: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
            summaries.append({"station": st, "error": str(e)})

    write_csv(out, all_rows, cfg["fields"])
    print(f"wrote {len(all_rows)} rows → {out}", file=sys.stderr)

    if summary and cfg.get("summary_fields"):
        write_csv(summary, summaries, cfg["summary_fields"])
        print(f"wrote {len(summaries)} summaries → {summary}", file=sys.stderr)
