#!/usr/bin/env python3
"""Offline validation for the unified sorftime-rpa skill (no browser needed).

Monkeypatches the bsk transport (bridge_browserskill.call) with canned VM /
table responses, then asserts:
  - domain engine: brand / keyword / product CSV schemas match the canonical
    field lists exactly (name + order); station/site/rank annotations correct;
    product masked rows (ASIN="--") are dropped.
  - check engine: checkbrand / checkproduct CSV rows carry the right
    station/site/query/mode annotations; checkkeyword multi-table flattening.
  - analyze engine: brand / bestseller / checkbrand analyzers render without
    KeyError and produce a report file.

Run:  python test_offline.py
"""
import json
import sys
import time
import csv
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import bridge_browserskill

# --- fixtures ---------------------------------------------------------------

BRAND_ITEMS = [
    {"Brand": "Anker", "Id": 111, "BrandUrl": "https://anker.example",
     "ProductCount": 10, "SellerCount": 5, "TopProductCount": 3,
     "TopSellerCount": 2, "TopProductCountRate": 0.3, "TopSaleCount": 100,
     "TopSaleVolume": 200, "TopAvgPrice": 25.5, "TopAvgCommentCount": 4000,
     "TopMinSaleTime": "2020-01", "TopProductMaxNodeId": 7,
     "TopSaleMaxNodeId": 8, "MonthProductCount": 6, "MonthSaleCount": 60,
     "MonthAvgPrice": 24.0, "MonthAvgSaleCount": 10,
     "ImageList": [{"ASIN": "B0AAAAAAA1"}, {"ASIN": "B0AAAAAAA2"}]},
    {"Brand": "Baseus", "Id": 222, "ProductCount": 8, "ImageList": []},
]

KEYWORD_ITEMS = [
    {"Name": "wireless charger", "Id": 1, "AveragePrice": "15.99",
     "AvgScore": "4.6", "CpcStorm": "1.2", "GrowthRateThree": "12.5",
     "CompetitorCount": "300", "BrandCount": "40"},
    {"Name": "phone case", "Id": 2, "AveragePrice": "9.99"},
]

PRODUCT_ITEMS = [
    {"ASIN": "B0GOODPROD", "Name": "Good Product", "Brand": "Anker",
     "Price": 19.99, "ParentAsin": "B0PARENT1", "SinglePrice": 18.5,
     "GrossProfit": 5.0, "FBAFee": 3.0, "PageSaleCount": 1000,
     "PageSaleVolume": 20000, "YearSaleCount": 12000, "Score": 4.5,
     "CommentCount": 500, "Deliver": "FBA", "SolderNationality": "CN",
     "NodeId": 7, "UpdateTimeStr": "2026-08", "Image": "img.jpg",
     "TopNodeID": 7},
    {"ASIN": "--", "Name": "Masked Product", "Brand": "--"},  # masked row
    {"ASIN": "B0GOODPR02", "Name": "Good Product 2", "Brand": "Baseus",
     "Price": 29.99},
]

CHECKBRAND_ROWS = [
    {"brand": "Anker", "total_products": "1234", "total_sellers": "56",
     "top100_products": "90", "avg_price": "$21.99"},
    {"brand": "Baseus", "total_products": "987", "total_sellers": "45",
     "top100_products": "80", "avg_price": "$15.99"},
]

CHECKPRODUCT_ROWS = [
    {"asin": "B0CHX1W1XY", "title": "Widget", "month_sales": "1,200",
     "price": "$19.99", "rating": "4.5", "reviews": "300"},
]

CHECKKEYWORD_TABLES = [
    {"idx": 0, "headers": ["kw", "cpc", "vol"], "rows": [["wireless", "$1.2", "9000"]]},
    {"idx": 1, "headers": ["asin", "share"], "rows": [["B0XYZ", "12%"]]},
]


def _ev(value):
    return {"ok": True, "data": {"type": "string",
                                 "value": json.dumps(value)}}


def _ev_raw(value):
    return {"ok": True, "data": {"type": "string", "value": value}}


def make_mock_call(state):
    def mock_call(action, args, session):
        state["calls"].append((action, (args.get("code") or args.get("url") or "")[:60]))
        assert action in ("navigate", "evaluate", "screenshot", "close_session",
                          "session_stop"), action
        if action != "evaluate":
            return {"ok": True}
        code = args.get("code", "")
        # domain: ensure page
        if code.startswith("localStorage") or code == "location.reload()":
            return _ev_raw("true")
        # domain: hide pro dialog
        if "购买Sorftime" in code:
            return _ev({"ok": True, "removed": 1})
        # brand
        if "board_vm_found" in code:
            return _ev({"ok": True, "board_vm_found": True, "items_count": 2})
        if "board_items_len" in code:
            return _ev({"board_items_len": 2, "first_brand": "Anker",
                        "site": "1"})
        if "vm._data.board.items.slice" in code:
            return _ev(BRAND_ITEMS)
        # keyword
        if "side_keyword_found" in code:
            return _ev({"ok": True, "listData_vm_found": True,
                        "side_keyword_found": True})
        if "kw_listdata_len" in code:
            return _ev({"kw_listdata_len": 2, "kw_list_len": 0,
                        "table_data_len": 0, "screen_select": ""})
        if "kw.listData.slice" in code:
            return _ev(KEYWORD_ITEMS)
        # product
        if "topAsinList" in code and "onPageSizeChange" in code:
            return _ev({"ok": True})
        if "topAsinList" in code and "dataLen" in code:
            return _ev({"dataLen": 100, "visibleAsin": 2})
        if "topAsinList" in code and "productboard.data" in code:
            return _ev(PRODUCT_ITEMS)
        if "topAsinList" in code:
            return _ev({"ok": True})
        # check family
        if "searchBox" in code and "'not_found'" in code:
            return _ev_raw("found")
        if "btnLoading" in code or "checkMarketBtnLoading" in code:
            return _ev({"loading": False})
        if "onProductSearch" in code or "onBrandSearch" in code or \
                "onSellerSearch" in code or "onMarketSearchClick" in code or \
                "onKeywordSearch" in code:
            return _ev_raw("triggered")
        if "el-table__body-wrapper" in code and '"{rows:rows,count:rows.length}"' not in code:
            pass  # fallthrough handled below
        if ".el-table" in code:
            if "querySelectorAll('.el-table')" in code:  # checkkeyword multi-table
                return _ev({"tables": CHECKKEYWORD_TABLES})
            if "asin" in code:  # checkproduct reader
                return _ev({"rows": CHECKPRODUCT_ROWS, "count": 1})
            if "brand:" in code:  # checkbrand reader
                return _ev({"rows": CHECKBRAND_ROWS, "count": 2})
        raise AssertionError(f"unmocked evaluate: {code[:120]!r}")
    return mock_call


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    # neutralize all sleeps for offline speed
    time.sleep = lambda s: None

    state = {"calls": []}
    bridge_browserskill.call = make_mock_call(state)

    import core_domain
    import core_check
    import sections
    import analyze

    tmp = Path(tempfile.mkdtemp(prefix="sorftime_rpa_test_"))
    failures = []

    def check(name, cond, detail=""):
        if cond:
            print(f"  PASS  {name}")
        else:
            failures.append(name)
            print(f"  FAIL  {name}  {detail}")

    # ---- 1. brand (domain, per-station session, empty-retry, summary) ----
    print("[1] domain/brand")
    out = tmp / "brands.csv"
    sumry = tmp / "brands_summary.csv"
    core_domain.run("brand", ["US"], str(out), summary=str(sumry))
    rows = read_csv(out)
    check("brand: header == BRAND_FIELDS",
          list(rows[0].keys())[:len(sections.BRAND_FIELDS)] == sections.BRAND_FIELDS,
          str(list(rows[0].keys())))
    check("brand: 2 rows", len(rows) == 2, len(rows))
    check("brand: station annotation", rows[0]["station"] == "US")
    check("brand: station_name annotation", rows[0]["station_name"] == "美国")
    check("brand: site annotation", rows[0]["site"] == "1")
    check("brand: rank", rows[0]["rank"] == "1" and rows[1]["rank"] == "2")
    check("brand: top_asins joined", rows[0]["top_asins"] == "B0AAAAAAA1|B0AAAAAAA2",
          rows[0]["top_asins"])
    check("brand: summary csv exists", sumry.exists())

    # ---- 2. keyword (domain, fixed session, max_items=200) ----
    print("[2] domain/keyword")
    out = tmp / "keywords.csv"
    core_domain.run("keyword", ["JP"], str(out))
    rows = read_csv(out)
    check("keyword: header == KEYWORD_FIELDS",
          list(rows[0].keys())[:len(sections.KEYWORD_FIELDS)] == sections.KEYWORD_FIELDS)
    check("keyword: 2 rows", len(rows) == 2)
    check("keyword: site=7 for JP", rows[0]["site"] == "7", rows[0]["site"])
    check("keyword: extract fields", rows[0]["name"] == "wireless charger"
          and rows[0]["cpc_storm"] == "1.2")

    # ---- 3. product (domain, page-size flow, masked filter) ----
    print("[3] domain/product")
    out = tmp / "products.csv"
    core_domain.run("product", ["US"], str(out), page_size=100)
    rows = read_csv(out)
    check("product: masked rows dropped", len(rows) == 2, len(rows))
    check("product: header == PRODUCT_FIELDS",
          list(rows[0].keys())[:len(sections.PRODUCT_FIELDS)] == sections.PRODUCT_FIELDS)
    check("product: asin_url built",
          rows[0]["asin_url"] == "https://www.amazon.com/dp/B0GOODPROD",
          rows[0]["asin_url"])

    # ---- 4. checkbrand (check family, per-query loop + annotations) ----
    print("[4] check/checkbrand")
    out = tmp / "checkbrand.csv"
    core_check.run("checkbrand", ["US"], "brand", ["Anker"], str(out))
    rows = read_csv(out)
    check("checkbrand: 2 rows", len(rows) == 2, len(rows))
    check("checkbrand: annotations", rows[0]["station"] == "US"
          and rows[0]["site"] == "US"   # legacy behavior: site column carries the code
          and rows[0]["query"] == "Anker"
          and rows[0]["mode"] == "按品牌名称查", str(rows[0]))

    # ---- 5. checkproduct (batch ASINs, station/site only) ----
    print("[5] check/checkproduct")
    out = tmp / "checkproduct.csv"
    core_check.run("checkproduct", ["US"], None,
                   ["B0CHX1W1XY", "B0BDHZ8Q63"], str(out))
    rows = read_csv(out)
    check("checkproduct: 1 row", len(rows) == 1, len(rows))
    check("checkproduct: annotations", rows[0]["station"] == "US"
          and "query" not in rows[0] and "mode" not in rows[0], str(rows[0]))

    # ---- 6. checkkeyword (multi-table flatten, experimental) ----
    print("[6] check/checkkeyword")
    out = tmp / "checkkeyword.csv"
    core_check.run("checkkeyword", ["US"], "reverse", ["B0XYZ"], str(out))
    rows = read_csv(out)
    check("checkkeyword: 2 flattened rows", len(rows) == 2, len(rows))
    check("checkkeyword: table metadata", rows[0]["table_idx"] == "0"
          and rows[0]["col0"] == "wireless", str(rows[0]))

    # ---- 7. analyze: bestseller (data CSV) ----
    print("[7] analyze/bestseller")
    best_csv = tmp / "best.csv"
    with best_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["station", "station_name",
                                          "category_slug", "category_name",
                                          "rank", "asin", "name", "brand",
                                          "price", "sale_count", "score",
                                          "comment_count", "seller"])
        w.writeheader()
        w.writerow({"station": "US", "station_name": "美国",
                    "category_slug": "electronics", "category_name": "Electronics",
                    "rank": "1", "asin": "B0AAAAAAA1", "name": "Widget A",
                    "brand": "Anker", "price": "19.99", "sale_count": "5000",
                    "score": "4.6", "comment_count": "300", "seller": "AnkerDirect"})
        w.writerow({"station": "JP", "station_name": "日本",
                    "category_slug": "electronics", "category_name": "Electronics",
                    "rank": "2", "asin": "B0AAAAAAA1", "name": "Widget A",
                    "brand": "Anker", "price": "2100", "sale_count": "3000",
                    "score": "4.4", "comment_count": "150", "seller": "AnkerJP"})
    rep = tmp / "best.md"
    analyze.analyze_bestseller(str(best_csv), str(rep))
    text = rep.read_text(encoding="utf-8")
    check("bestseller report: rendered", "Best Seller 对比报告" in text)
    check("bestseller report: cross-station table", "B0AAAAAAA1" in text)

    # ---- 8. analyze: checkbrand ----
    print("[8] analyze/checkbrand")
    cb_csv = tmp / "cb.csv"
    with cb_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["station", "site", "query", "mode",
                                          "brand", "total_products",
                                          "total_sellers", "avg_price"])
        w.writeheader()
        w.writerow({"station": "US", "site": "1", "query": "Anker",
                    "mode": "按品牌名称查", "brand": "Anker",
                    "total_products": "1234", "total_sellers": "56",
                    "avg_price": "$21.99"})
    rep = tmp / "cb.md"
    analyze.analyze_checkbrand(str(cb_csv), str(rep))
    text = rep.read_text(encoding="utf-8")
    check("checkbrand report: rendered", "checkbrand 跨站点对比报告" in text)
    check("checkbrand report: summary numbers", "1,234" in text)

    # ---- 9. analyze: brand (state/diagnostic CSV, legacy shape) ----
    print("[9] analyze/brand")
    b_csv = tmp / "b_state.csv"
    with b_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["station", "vm_found", "loading",
                                          "table_data_len", "table_total_count",
                                          "column_count", "screen_select",
                                          "column_props", "sample_row_json"])
        w.writeheader()
        w.writerow({"station": "US", "vm_found": "True", "loading": "False",
                    "table_data_len": "20", "table_total_count": "100",
                    "column_count": "11", "screen_select": "",
                    "column_props": "Name,SaleCount", "sample_row_json": "{}"})
        w.writerow({"station": "JP", "vm_found": "True", "loading": "False",
                    "table_data_len": "0", "table_total_count": "0",
                    "column_count": "11", "screen_select": "",
                    "column_props": "Name,SaleCount", "sample_row_json": ""})
    rep = tmp / "b.md"
    analyze.analyze_brand(str(b_csv), str(rep))
    text = rep.read_text(encoding="utf-8")
    check("brand report: rendered", "品牌页面状态报告" in text)
    check("brand report: populated/unpopulated split",
          "已填充数据站点" in text and "未填充数据站点" in text)

    print()
    if failures:
        print(f"FAILED: {len(failures)} → {failures}")
        sys.exit(1)
    print(f"ALL OFFLINE TESTS PASSED (outputs in {tmp})")


if __name__ == "__main__":
    main()
