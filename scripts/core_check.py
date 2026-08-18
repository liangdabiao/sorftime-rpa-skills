"""Generic engine for the 查-check sections (checkproduct / checkbrand /
checkseller / checkmarket / checkkeyword).

One engine + per-section config (sections.py). Flow per station:

  1. navigate to https://seller.sorftime.com/home/<path>?d=<D_PARAM>&i=<site>
     and sleep 8s (page mounts Vue + fires the first encrypted POST)
  2. find the searchBox VM (all 5 check pages reuse it)
  3. per query (checkproduct: ONE batched search with all ASINs):
     set the section's search field on the VM -> call the section's trigger
     method -> poll the section's loading flag -> read the .el-table DOM
  4. annotate rows (station / site / query / mode per config)
  5. close the session between stations

The JS fragments and trigger sequences come verbatim from the original
per-skill common.py / fetch_*.py — see sections.py.
"""
import csv
import json
import sys
import time

from bridge_browserskill import call
from sections import SECTIONS, SITE_MAP, CODE_MAP, CHECK_FIND_SEARCHBOX_JS, \
    CHECK_WAIT_LOADING_JS


def _eval_raw(code, session):
    """Evaluate JS and return the raw string value (legacy check-family
    convention: callers compared ``data.value`` directly)."""
    res = call("evaluate", {"code": code}, session)
    if not res.get("ok"):
        return ""
    data = res.get("data")
    if isinstance(data, dict):
        return data.get("value", "")
    return ""


def ensure_check_page(cfg, site_code, session):
    """Navigate to the check page with site=i param."""
    site_param = SITE_MAP.get(site_code, "1")
    url = f"https://seller.sorftime.com/home/{cfg['path']}?d={cfg['d_param']}&i={site_param}"
    call("navigate", {"url": url, "newTab": True, "group_title": "sorftime"},
         session)
    time.sleep(8.0)


def find_searchbox_vm(session):
    out = _eval_raw(CHECK_FIND_SEARCHBOX_JS, session)
    return out == "found"


def trigger_search(cfg, text_or_asins, mode, session):
    """Build the section's trigger JS, run it, return the status string."""
    code = cfg["build_trigger_js"](text_or_asins, mode)
    return _eval_raw(code, session)


def wait_for_search(cfg, timeout=30, session=None):
    """Poll the section's loading flag until false or timeout."""
    code = CHECK_WAIT_LOADING_JS.replace("%LOADING%", cfg["loading_flag"])
    for i in range(timeout):
        val = _eval_raw(code, session)
        try:
            st = json.loads(val or "{}")
            if not st.get("loading", True):
                return True
        except (json.JSONDecodeError, TypeError):
            pass
        time.sleep(1)
    return False


def read_table(cfg, session):
    """Read the single results .el-table (checkkind == 'table')."""
    val = _eval_raw(cfg["read_js"], session)
    try:
        return json.loads(val or "{}").get("rows", [])
    except (json.JSONDecodeError, TypeError, AttributeError):
        return []


def read_tables(cfg, session):
    """Read ALL result tables (checkkeyword, read_kind == 'tables')."""
    val = _eval_raw(cfg["read_js"], session)
    try:
        return json.loads(val or "{}").get("tables", [])
    except (json.JSONDecodeError, TypeError, AttributeError):
        return []


def flatten_table_rows(tables, query, site_code, mode_label):
    """Flatten multi-table results into rows with metadata (checkkeyword)."""
    rows = []
    for t in tables:
        for r in t.get("rows", []):
            row = {
                "query": query,
                "station": site_code,
                "site": CODE_MAP.get(site_code, site_code),
                "mode": mode_label,
                "table_idx": t.get("idx", ""),
                "headers": ";".join(t.get("headers", [])[:5]),
            }
            for i, val in enumerate(r):
                row[f"col{i}"] = val
            rows.append(row)
    return rows


def parse_queries(args_queries, args_input, input_filter=None):
    """Parse queries from CLI arg or CSV file."""
    if args_queries:
        return [q.strip() for q in args_queries.split(",") if q.strip()]
    if args_input:
        with open(args_input, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            queries = []
            for row in reader:
                for cell in row:
                    cell = cell.strip()
                    if not cell:
                        continue
                    if input_filter == "asin" and not (
                            cell.startswith("B0") or len(cell) == 10):
                        continue
                    queries.append(cell)
            return queries
    return []


def write_csv(path, rows, extra_fields=None):
    """Write rows (list of dicts) to CSV."""
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    if extra_fields:
        for f in extra_fields:
            if f not in fieldnames:
                fieldnames.append(f)
    from pathlib import Path
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def close_session(session):
    call("close_session", {}, session)


def fetch_station(cfg, site_code, mode, queries, session_name, sleep_after=5):
    """Fetch one check section for one station. Returns list of rows."""
    print(f"  [{site_code}] Navigating to {cfg['path']} page...")
    ensure_check_page(cfg, site_code, session_name)

    if not find_searchbox_vm(session_name):
        print(f"  [{site_code}] WARNING: searchBox VM not found")
        return []

    mode_display = cfg.get("mode_display") or {}
    annotate = cfg["annotate"]
    all_rows = []

    if cfg.get("batch_queries"):
        # checkproduct: ONE search carrying all ASINs at once
        print(f"  [{site_code}] Searching for {len(queries)} ASIN(s): "
              f"{', '.join(queries[:3])}...")
        result = trigger_search(cfg, queries, mode, session_name)
        if result != "triggered":
            print(f"  [{site_code}] Trigger failed: {result}")
            return []
        wait_for_search(cfg, timeout=30, session=session_name)
        time.sleep(sleep_after)
        rows = read_table(cfg, session_name) if cfg["read_kind"] == "table" \
            else flatten_table_rows(read_tables(cfg, session_name), "", site_code, "")
        print(f"  [{site_code}] Got {len(rows)} result(s)")
        for r in rows:
            if "station" in annotate:
                r["station"] = site_code
            if "site" in annotate:
                r["site"] = CODE_MAP.get(site_code, site_code)
        return rows

    for query in queries:
        label = mode_display.get(mode, mode)
        print(f"  [{site_code}] Searching {label}: '{query}'...")
        result = trigger_search(cfg, query, mode, session_name)
        if result != "triggered":
            print(f"  [{site_code}] Trigger failed: {result}")
            continue

        completed = wait_for_search(cfg, timeout=30, session=session_name)
        if not completed and cfg.get("experimental"):
            print(f"  [{site_code}] Search timed out")
        time.sleep(sleep_after)

        if cfg["read_kind"] == "tables":
            tables = read_tables(cfg, session_name)
            print(f"  [{site_code}] Got {len(tables)} tables with data")
            rows = flatten_table_rows(tables, query, site_code, str(mode))
        else:
            rows = read_table(cfg, session_name)
            print(f"  [{site_code}] Got {len(rows)} result(s) for '{query}'")
            for r in rows:
                if "station" in annotate:
                    r["station"] = site_code
                if "site" in annotate:
                    r["site"] = CODE_MAP.get(site_code, site_code)
                if "query" in annotate:
                    r["query"] = query
                if "mode" in annotate:
                    r["mode"] = mode_display.get(mode, str(mode))

        all_rows.extend(rows)

    return all_rows


def run(section, sites, mode_name, queries, out, sleep_per_station=3):
    """Scrape one check section across stations and write the CSV."""
    cfg = SECTIONS[section]

    if cfg.get("modes"):
        mode = cfg["modes"].get(mode_name, cfg["modes"][cfg["default_mode"]])
        mode_display = cfg.get("mode_display") or {}
        print(f"Mode: {mode_display.get(mode, mode_name)} ({mode_name})")
    else:
        mode = None  # checkproduct has no mode switch
    print(f"Queries ({len(queries)}): "
          f"{', '.join(queries[:5])}{'...' if len(queries) > 5 else ''}")
    print(f"Stations: {', '.join(sites)}")

    all_rows = []
    for i, site in enumerate(sites):
        session_name = f"{section}_{site.lower()}"
        rows = fetch_station(cfg, site, mode, queries, session_name,
                             sleep_after=sleep_per_station)
        all_rows.extend(rows)

        if i < len(sites) - 1:
            try:
                close_session(session_name)
            except Exception:
                pass
            time.sleep(2)

    if all_rows:
        write_csv(out, all_rows)
        print(f"\nTotal: {len(all_rows)} rows → {out}")
    else:
        print("\nNo data collected. Check page state.")
