"""Configuration registry for the unified sorftime-rpa skill.

"11 sections are 2 engines + 11 configs." Every URL / JS fragment /
extract_row / field list below was copied VERBATIM from the original
per-skill ``common.py`` + ``fetch_*.py`` under ``.claude/skills/sorftime-*/``.
Do NOT rewrite the JS or the parse functions — they encode hard-won
knowledge about sorftime's Vue VM layout (see references/dom_notes.md).

Section families:
  domain  — 选品 pages: navigate (localStorage.site + reload) → find VM →
            read decrypted reactive state → extract rows.
            Engine: core_domain.py (product / keyword / brand / seller)
  check   — 查 pages: navigate (?d=<D_PARAM>&i=<site>) → searchBox VM →
            set search field → call trigger method → poll loading flag →
            read .el-table DOM. Engine: core_check.py (5 check modules)
  custom  — structural exceptions with their own runner module:
            bestseller (zTree category walk) / market (4 sub-modes).
"""

import json

# ---------------------------------------------------------------------------
# Shared station tables (identical across all 11 original skills)
# ---------------------------------------------------------------------------

# sorftime site id ↔ Amazon marketplace code
SITE_TO_CODE = {
    "1": "US",   "2": "GB",  "3": "DE",  "4": "FR",  "5": "IN",
    "6": "CA",   "7": "JP",  "8": "ES",  "9": "IT",  "10": "MX",
    "11": "AE",  "12": "AU", "13": "BR", "14": "SA",
}
CODE_TO_SITE = {v: k for k, v in SITE_TO_CODE.items()}

# check-family name for the same table (code -> site id)
SITE_MAP = {
    "US": "1", "GB": "2", "DE": "3", "FR": "4",
    "IN": "5", "CA": "6", "JP": "7", "ES": "8",
    "IT": "9", "MX": "10", "AE": "11", "AU": "12",
    "BR": "13", "SA": "14"
}
CODE_MAP = {v: k for k, v in SITE_MAP.items()}

STATION_NAMES = {
    "US": "美国", "GB": "英国", "DE": "德国", "FR": "法国", "IN": "印度",
    "CA": "加拿大", "JP": "日本", "ES": "西班牙", "IT": "意大利", "MX": "墨西哥",
    "AE": "阿联酋", "AU": "澳大利亚", "BR": "巴西", "SA": "沙特",
}

ALL_14 = ["US", "GB", "DE", "FR", "IN", "CA", "JP", "ES", "IT", "MX",
          "AE", "AU", "BR", "SA"]


def amazon_tld(code):
    """Amazon TLD for a station code (used for ASIN URLs)."""
    return {
        "US": "com", "GB": "co.uk", "DE": "de", "FR": "fr", "IN": "in",
        "CA": "ca", "JP": "co.jp", "ES": "es", "IT": "it", "MX": "com.mx",
        "AE": "ae", "AU": "com.au", "BR": "com.br", "SA": "sa",
    }.get(code, "com")


# ---------------------------------------------------------------------------
# Shared JS fragments — domain 选品 family
# ---------------------------------------------------------------------------

# Hide the Sorftime Pro upgrade dialog overlay. The Pro dialog blocks the
# page (including Vue re-rendering) until dismissed; keyword/brand/seller
# pages need it removed before the data board populates.
HIDE_PRO_DIALOG_JS = r"""
    (function () {
      const allOverlays = document.querySelectorAll('div');
      let removed = 0;
      for (const d of allOverlays) {
        const t = d.textContent || '';
        if ((t.includes('购买Sorftime') || t.includes('专业版')) && t.length < 200) {
          let p = d;
          for (let i = 0; i < 5 && p; i++) {
            if (p.className && (String(p.className).includes('el-overlay') || String(p.className).includes('el-dialog'))) {
              p.style.display = 'none';
              p.remove();
              removed++;
              break;
            }
            p = p.parentElement;
          }
        }
      }
      document.querySelectorAll('.v-modal, .el-overlay').forEach(v => { v.remove(); removed++; });
      return JSON.stringify({ok: true, removed});
    })()
"""

# --- product (/home/chooseproduct) -----------------------------------------

PRODUCT_FIND_VM_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const seen = new Set();
  const visit = (n, d) => {
    if (d > 8 || !n || seen.has(n)) return;
    seen.add(n);
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('topAsinList') && dk.includes('productboard')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  return JSON.stringify({ok: true});
})()
"""

PRODUCT_SET_PAGE_SIZE_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const seen = new Set();
  const visit = (n, d) => {
    if (d > 8 || !n || seen.has(n)) return;
    seen.add(n);
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('topAsinList') && dk.includes('productboard')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  vm.onPageSizeChange({size});
  return JSON.stringify({ok: true});
})()
"""

PRODUCT_VM_STATE_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const seen = new Set();
  const visit = (n, d) => {
    if (d > 8 || !n || seen.has(n)) return;
    seen.add(n);
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('topAsinList') && dk.includes('productboard')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  return JSON.stringify({
    dataLen: vm._data.productboard.data.length,
    visibleAsin: vm._data.productboard.data.filter(r => r.ASIN && r.ASIN !== '--').length,
    pageIndex: vm._data.page.pageIndex,
    pageSize: vm._data.page.pageSize,
    totalCount: vm._data.page.totalCount
  });
})()
"""

PRODUCT_READ_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const seen = new Set();
  const visit = (n, d) => {
    if (d > 8 || !n || seen.has(n)) return;
    seen.add(n);
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('topAsinList') && dk.includes('productboard')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  return JSON.stringify(vm._data.productboard.data || []);
})()
"""

# --- keyword (/home/choosekeyword) ------------------------------------------

KEYWORD_FIND_VM_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      let sideKw = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const name = n.$options && (n.$options.name || n.$options._componentTag);
        const data = n._data || {};
        if (!sideKw && name === 'side-Keyword') sideKw = n;
        if (!vm && data.keywordData && Array.isArray(data.keywordData.listData) && data.keywordData.listData.length > 0) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      return JSON.stringify({
        ok: true,
        listData_vm_found: !!vm,
        side_keyword_found: !!sideKw,
      });
    })()
"""

KEYWORD_READ_STATE_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {};
        if (!vm && data.keywordData && Array.isArray(data.keywordData.listData) && data.keywordData.listData.length > 0) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({err: 'no listData VM'});
      const d = vm._data;
      const table = d.table && d.table.node;
      const kw = d.keywordData;
      return JSON.stringify({
        loading: d.loading,
        table_data_len: table && table.data ? table.data.length : 0,
        table_total: table && table.page ? table.page.totalCount : 0,
        table_page_size: table && table.page ? table.page.pageSize : 0,
        table_options_count: table && table.options ? table.options.length : 0,
        kw_list_len: kw && kw.List ? kw.List.length : 0,
        kw_listdata_len: kw && kw.listData ? kw.listData.length : 0,
        screen_select: d.screen && d.screen.select,
        screen_nodeData_keys: d.screen && d.screen.nodeData
          ? Object.keys(d.screen.nodeData) : [],
        site: d.site,
        first_row: table && table.data && table.data[0]
          ? JSON.stringify(table.data[0]).slice(0, 800) : null,
        first_kw: kw && kw.List && kw.List[0]
          ? JSON.stringify(kw.List[0]).slice(0, 800) : null,
        first_listdata: kw && kw.listData && kw.listData[0]
          ? JSON.stringify(kw.listData[0]).slice(0, 800) : null
      });
    })()
"""

KEYWORD_READ_ITEMS_JS = """
    (function () {{
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {{
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {{}};
        if (!vm && data.keywordData && Array.isArray(data.keywordData.listData) && data.keywordData.listData.length > 0) {{
          vm = n;
        }}
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      }};
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({{err: 'no listData VM'}});
      const kw = vm._data.keywordData;
      if (!kw || !kw.listData || !Array.isArray(kw.listData)) {{
        return JSON.stringify({{err: 'no listData'}});
      }}
      const items = kw.listData.slice(0, {max_items});
      return JSON.stringify(items);
    }})()
"""

# --- brand (/home/choosebrand) ----------------------------------------------

BRAND_FIND_VM_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {};
        if (!vm && data.board && Array.isArray(data.board.items) && data.board.items.length > 0) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      return JSON.stringify({
        ok: true,
        board_vm_found: !!vm,
        items_count: vm && vm._data.board ? vm._data.board.items.length : 0,
      });
    })()
"""

BRAND_READ_STATE_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {};
        if (!vm && data.board && Array.isArray(data.board.items)) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({err: 'no board VM'});
      const d = vm._data;
      const board = d.board;
      return JSON.stringify({
        loading: d.loading,
        board_items_len: board.items.length,
        board_page: board.page,
        board_topNum: board.topNum,
        board_monthTopNum: board.monthTopNum,
        board_options_count: board.options ? board.options.length : 0,
        board_options_props: board.options
          ? board.options.map(o => o.prop) : [],
        site: d.site,
        first_brand: board.items[0]
          ? board.items[0].Brand : null,
      });
    })()
"""

BRAND_READ_ITEMS_JS = """
    (function () {{
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {{
        if (d > 15 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {{}};
        if (!vm && data.board && Array.isArray(data.board.items)) {{
          vm = n;
        }}
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      }};
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({{err: 'no board VM'}});
      const items = vm._data.board.items.slice(0, {max_items});
      return JSON.stringify(items);
    }})()
"""

# --- seller (/home/chooseseller) ---------------------------------------------

SELLER_FIND_VM_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 18 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {};
        if (!vm && data.sellerBoard && Array.isArray(data.sellerBoard.items) && data.sellerBoard.items.length > 0) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      return JSON.stringify({
        ok: true,
        seller_board_vm_found: !!vm,
        items_count: vm && vm._data.sellerBoard ? vm._data.sellerBoard.items.length : 0,
      });
    })()
"""

SELLER_READ_STATE_JS = """
    (function () {
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 18 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {};
        if (!vm && data.sellerBoard && Array.isArray(data.sellerBoard.items)) {
          vm = n;
        }
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({err: 'no sellerBoard'});
      const d = vm._data;
      const b = d.sellerBoard;
      return JSON.stringify({
        loading: d.loading,
        seller_items_len: b.items.length,
        seller_page: b.page,
        site: d.site,
        first_seller: b.items[0] ? b.items[0].Name : null,
      });
    })()
"""

SELLER_READ_ITEMS_JS = """
    (function () {{
      const root = document.querySelector('#app');
      let vm = null;
      const seen = new Set();
      const visit = (n, d) => {{
        if (d > 18 || !n || seen.has(n)) return;
        seen.add(n);
        const data = n._data || {{}};
        if (!vm && data.sellerBoard && Array.isArray(data.sellerBoard.items)) {{
          vm = n;
        }}
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      }};
      visit(root.__vue__, 0);
      if (!vm) return JSON.stringify({{err: 'no sellerBoard'}});
      const items = vm._data.sellerBoard.items.slice(0, {max_items});
      return JSON.stringify(items);
    }})()
"""

# ---------------------------------------------------------------------------
# Domain extract_row functions + canonical field lists (VERBATIM)
# ---------------------------------------------------------------------------

KEYWORD_FIELDS = [
    "station", "station_name", "site", "rank",
    "name", "id",
    "avg_price", "avg_score", "avg_review", "avg_comment_count",
    "brand_count", "competitor_count", "coverage_count",
    "buy_rate", "cpc_storm", "cpc_low", "cpc_high",
    "growth_3m", "growth_6m", "growth_12m",
    "buy_monopoly",
    "fall_type_str",
    "busy_season", "cyclical_market",
    "extend_word_count",
]


def keyword_extract_row(item, station, station_name, site, rank):
    """Flatten one keyword item into a CSV row."""
    return {
        "station": station,
        "station_name": station_name,
        "site": site,
        "rank": rank,
        "name": item.get("Name") or item.get("name") or "",
        "id": item.get("Id") or item.get("id") or "",
        "avg_price": item.get("AveragePrice") or item.get("AvgPrice") or "",
        "avg_score": item.get("AvgScore") or "",
        "avg_review": item.get("AvgReview") or "",
        "avg_comment_count": item.get("AvgCommentCount") or item.get("AvgComentCount") or "",
        "brand_count": item.get("BrandCount") or "",
        "competitor_count": item.get("CompetitorCount") or "",
        "coverage_count": item.get("CoverageCount") or "",
        "buy_rate": item.get("BuyRate") or "",
        "cpc_storm": item.get("CpcStorm") or "",
        "cpc_low": item.get("CpcLow") or "",
        "cpc_high": item.get("CpcHigh") or "",
        "growth_3m": item.get("GrowthRateThree") or "",
        "growth_6m": item.get("GrowthRateSix") or "",
        "growth_12m": item.get("GrowthRateTwelve") or "",
        "buy_monopoly": item.get("BuyMonopoly") or "",
        "fall_type_str": item.get("FallTypeStr") or "",
        "busy_season": item.get("BusySeason") or "",
        "cyclical_market": item.get("CyclicalMarket") or "",
        "extend_word_count": item.get("ExtendWordCount") or "",
    }


BRAND_FIELDS = [
    "station", "station_name", "site", "rank",
    "brand", "id", "brand_url",
    "product_count", "seller_count",
    "top_product_count", "top_seller_count",
    "top_product_count_rate", "top_sale_count", "top_sale_volume",
    "top_avg_price", "top_avg_comment_count",
    "top_min_sale_time",
    "top_product_max_node", "top_sale_max_node",
    "month_product_count", "month_sale_count",
    "month_avg_price", "month_avg_sale_count",
    "top_asins",
]


def brand_extract_row(item, station, station_name, site, rank):
    """Flatten one brand item into a CSV row."""
    img_list = item.get("ImageList") or item.get("RowImage") or []
    asins = [str(x.get("ASIN") or "") for x in img_list if isinstance(x, dict)][:5]
    top_asins = "|".join(a for a in asins if a)

    return {
        "station": station,
        "station_name": station_name,
        "site": site,
        "rank": rank,
        "brand": item.get("Brand") or "",
        "id": item.get("Id") or "",
        "brand_url": item.get("BrandUrl") or "",
        "product_count": item.get("ProductCount") or "",
        "seller_count": item.get("SellerCount") or "",
        "top_product_count": item.get("TopProductCount") or "",
        "top_seller_count": item.get("TopSellerCount") or "",
        "top_product_count_rate": item.get("TopProductCountRate") or "",
        "top_sale_count": item.get("TopSaleCount") or "",
        "top_sale_volume": item.get("TopSaleVolume") or "",
        "top_avg_price": item.get("TopAvgPrice") or "",
        "top_avg_comment_count": item.get("TopAvgCommentCount") or "",
        "top_min_sale_time": item.get("TopMinSaleTime") or "",
        "top_product_max_node": item.get("TopProductMaxNodeId") or "",
        "top_sale_max_node": item.get("TopSaleMaxNodeId") or "",
        "month_product_count": item.get("MonthProductCount") or "",
        "month_sale_count": item.get("MonthSaleCount") or "",
        "month_avg_price": item.get("MonthAvgPrice") or "",
        "month_avg_sale_count": item.get("MonthAvgSaleCount") or "",
        "top_asins": top_asins,
    }


SELLER_FIELDS = [
    "station", "station_name", "site", "rank",
    "name", "id", "solder_id", "solder_url",
    "enterprise_name", "nationality", "online_time", "feedback_count",
    "business_address", "product_count", "all_brand_count",
    "compare_last_month_product_count",
    "bsr_product_count", "bsr_brand_count",
    "bsr_estimated_monthly_sale", "bsr_estimated_monthly_sale_amount",
    "bsr_operating_category_count", "bsr_operating_subcategory_count",
    "bsr_max_sale_subcategory", "bsr_max_product_source_subcategory",
    "bsr_fba_count", "bsr_fbm_count", "bsr_amazon_count", "bsr_no_brand_count",
    "bsr_avg_price", "bsr_avg_review", "bsr_variant_count",
    "bsr_avg_variant_count", "bsr_hot_search_word_home_product_count",
    "bsr_head_product_sale_rate", "bsr_earliest_product_launch_time",
    "bsr_new_product_count", "bsr_new_avg_price", "bsr_new_avg_rating",
    "bsr_new_avg_review", "bsr_new_max_sale", "bsr_new_avg_sale",
    "bsr_new_min_sale", "bsr_new_fbm_count", "bsr_new_fbm_product_rate",
    "bsr_new_fbm_sale_rate", "bsr_new_brand_count",
    "no_brand_ratio", "no_brand_sale_count", "no_brand_sale_ratio",
    "product_count_ratio", "sale_output",
    "is_collect", "top_asins",
]


def seller_extract_row(item, station, station_name, site, rank):
    """Flatten one seller item into a CSV row."""
    img_data = item.get("ImageData") or "[]"
    asins = []
    try:
        imgs = json.loads(img_data) if isinstance(img_data, str) else (img_data or [])
        asins = [str(x.get("ASIN") or "") for x in imgs if isinstance(x, dict)][:5]
    except Exception:
        asins = []
    top_asins = "|".join(a for a in asins if a)

    return {
        "station": station,
        "station_name": station_name,
        "site": site,
        "rank": rank,
        "name": item.get("Name") or "",
        "id": item.get("Id") or "",
        "solder_id": item.get("SolderId") or "",
        "solder_url": item.get("SolderUrl") or "",
        "enterprise_name": item.get("EnterpriseName") or "",
        "nationality": item.get("SellerNationalityOrRegion") or "",
        "online_time": item.get("SellerOnlineTime") or "",
        "feedback_count": item.get("FeedbackCount") or "",
        "business_address": (item.get("BusinessAddress") or "").replace("<br/>", " | "),
        "product_count": item.get("ProductCount") or "",
        "all_brand_count": item.get("AllBrandCount") or "",
        "compare_last_month_product_count": item.get("CompareLastMonthProductCount") or "",
        "bsr_product_count": item.get("BSRProductCount") or "",
        "bsr_brand_count": item.get("BSRBrandCount") or "",
        "bsr_estimated_monthly_sale": item.get("BSREstimatedMonthlySale") or "",
        "bsr_estimated_monthly_sale_amount": item.get("BSREstimatedMonthlySaleAmount") or "",
        "bsr_operating_category_count": item.get("BSROperatingCategoryCount") or "",
        "bsr_operating_subcategory_count": item.get("BSROperatingSUBCategoryCount") or "",
        "bsr_max_sale_subcategory": item.get("BSRMaxSaleSUBCategory") or "",
        "bsr_max_product_source_subcategory": item.get("BSRMaxProductSourceSUBCategoriy") or "",
        "bsr_fba_count": item.get("BSRFBACount") or "",
        "bsr_fbm_count": item.get("BSRFBMCount") or "",
        "bsr_amazon_count": item.get("BSRACount") or "",
        "bsr_no_brand_count": item.get("BSRNoBrandCount") or "",
        "bsr_avg_price": item.get("BSRAvgPrice") or "",
        "bsr_avg_review": item.get("BSRAvgReview") or "",
        "bsr_variant_count": item.get("BSRVariantCount") or "",
        "bsr_avg_variant_count": item.get("BSRAvgVariantCount") or "",
        "bsr_hot_search_word_home_product_count": item.get("BSRHotSearchWordHomeProductCount") or "",
        "bsr_head_product_sale_rate": item.get("BSRHeadProductSaleRate") or "",
        "bsr_earliest_product_launch_time": item.get("BSREarliestProductLaunchTime") or "",
        "bsr_new_product_count": item.get("BSRNewProductCount") or "",
        "bsr_new_avg_price": item.get("BSRNewAvgPrice") or "",
        "bsr_new_avg_rating": item.get("BSRNewAvgRating") or "",
        "bsr_new_avg_review": item.get("BSRNewAvgReview") or "",
        "bsr_new_max_sale": item.get("BSRNewMaxSale") or "",
        "bsr_new_avg_sale": item.get("BSRNewAvgSale") or "",
        "bsr_new_min_sale": item.get("BSRNewMinSale") or "",
        "bsr_new_fbm_count": item.get("BSRNewFBMCount") or "",
        "bsr_new_fbm_product_rate": item.get("BSRNewFBMProductRate") or "",
        "bsr_new_fbm_sale_rate": item.get("BSRNewFBMSaleRate") or "",
        "bsr_new_brand_count": item.get("BSRNewBrandCount") or "",
        "no_brand_ratio": item.get("NoBrandRatio") or "",
        "no_brand_sale_count": item.get("NoBrandSaleCount") or "",
        "no_brand_sale_ratio": item.get("NoBrandSaleRatio") or "",
        "product_count_ratio": item.get("ProductCountRatio") or "",
        "sale_output": item.get("SaleOutput") or "",
        "is_collect": item.get("IsCollet") if item.get("IsCollet") is not None else "",
        "top_asins": top_asins,
    }


PRODUCT_FIELDS = [
    "station", "station_name", "rank", "asin", "parent_asin", "name",
    "brand", "price", "single_price", "gross_profit", "fba_fee",
    "page_sale_count", "page_sale_volume", "year_sale_count",
    "score", "comment_count", "deliver", "seller_nationality",
    "node_id", "update_time", "image_url", "asin_url",
]


def product_extract_row(r, station, station_name, site, rank):
    """Flatten one productboard row into a CSV row.

    Returns None for masked rows (free tier blanks ASIN beyond ~rank 20).
    """
    asin = r.get("ASIN")
    if not asin or asin == "--":
        return None  # masked row
    return {
        "station": station,
        "station_name": station_name,
        "rank": rank,
        "asin": asin,
        "parent_asin": r.get("ParentAsin"),
        "name": r.get("Name"),
        "brand": r.get("Brand"),
        "price": r.get("Price"),
        "single_price": r.get("SinglePrice"),
        "gross_profit": r.get("GrossProfit"),
        "fba_fee": r.get("FBAFee"),
        "page_sale_count": r.get("PageSaleCount"),
        "page_sale_volume": r.get("PageSaleVolume"),
        "year_sale_count": r.get("YearSaleCount"),
        "score": r.get("Score"),
        "comment_count": r.get("CommentCount"),
        "deliver": r.get("Deliver"),
        "seller_nationality": r.get("SolderNationality"),
        "node_id": r.get("NodeId") or r.get("TopNodeID"),
        "update_time": r.get("UpdateTimeStr"),
        "image_url": r.get("Image"),
        "asin_url": f"https://www.amazon.{amazon_tld(station)}/dp/{asin}",
    }


# ---------------------------------------------------------------------------
# bestseller (/home/bestseller) — structural exception, runner: bestseller_walk
# ---------------------------------------------------------------------------

BESTSELLER_URL = "https://seller.sorftime.com/home/bestseller?d=JTdCJTIycGFyZW50JTIyJTNBJTIyYW1hem9uXzElMjIlMkMlMjJ0eXBlJTIyJTNBJTIyMSUyMiUyQyUyMnN0ZXAlMjIlM0ElMjIxJTIyJTJDJTIydmlld3MlMjIlM0ElMjJhbWF6b24lMjIlM0Q%3D&i=1"

BESTSELLER_GET_CATEGORIES_JS = """
(function () {
  if (!window.jQuery || !window.$.fn.zTree) return JSON.stringify({err: 'no zTree'});
  const t = window.$.fn.zTree.getZTreeObj('bestseller110');
  if (!t) return JSON.stringify({err: 'no tree obj'});
  const nodes = t.getNodes();
  return JSON.stringify(nodes.map(n => ({
    id: n.id, slug: n.NodeId || n.nodeId || null, name: n.name
  })));
})()
"""

# %SLUG% is replaced with json.dumps(slug) by the runner.
BESTSELLER_SELECT_CATEGORY_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const visit = (n, d) => {
    if (d > 8 || !n) return;
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('bestsellerData')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  const t = window.$.fn.zTree.getZTreeObj('bestseller110');
  if (!t) return JSON.stringify({err: 'no tree obj'});
  const nodes = t.getNodes();
  const match = nodes.find(n => (n.NodeId || n.nodeId) === %SLUG%);
  if (!match) return JSON.stringify({err: 'no match', slug: %SLUG%, available: nodes.map(n => n.NodeId || n.nodeId)});
  vm.treeItemClick(match);
  return JSON.stringify({ok: true, slug: match.NodeId || match.nodeId, name: match.name});
})()
"""

BESTSELLER_VM_STATE_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const visit = (n, d) => {
    if (d > 8 || !n) return;
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('bestsellerData')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  return JSON.stringify({
    bestDataLen: (vm._data.bestsellerData || []).length,
    selectNodeId: vm._data.selectNodeId,
    isLoading: vm._data.isLoading
  });
})()
"""

BESTSELLER_READ_DATA_JS = """
(function () {
  const root = document.querySelector('#app');
  let vm = null;
  const visit = (n, d) => {
    if (d > 8 || !n) return;
    const dk = n._data ? Object.keys(n._data) : [];
    if (dk.includes('bestsellerData')) vm = n;
    if (n.$children) n.$children.forEach(c => visit(c, d + 1));
  };
  visit(root.__vue__, 0);
  if (!vm) return JSON.stringify({err: 'no vm'});
  return JSON.stringify(vm._data.bestsellerData || []);
})()
"""

BESTSELLER_FIELDS = [
    "station", "station_name", "category_slug", "category_name",
    "rank", "asin", "name", "brand", "price", "sale_count",
    "sale_estimate", "gross_profit", "fba_fee", "deliver",
    "score", "comment_count", "seller", "seller_nationality",
    "sale_time", "sale_time_day", "asin_url", "image_url",
    "node_id", "single_price",
]

# ---------------------------------------------------------------------------
# market (/home/choosemarketblock) — structural exception, runner: market_boards
# ---------------------------------------------------------------------------

MARKET_URL = "https://seller.sorftime.com/home/choosemarketblock"

SUB_MODES = {
    "multi":     1,   # 多维度选市场
    "buyer":     2,   # 消费需求选市场
    "new":       3,   # 自营新品选市场
    "lowprice":  4,   # 低价商城选市场
}

# {market_type} is formatted with json.dumps(market_type) by the runner.
MARKET_SWITCH_TYPE_JS = """
    (function () {{
      const r = document.querySelector('#app');
      const seen = new Set();
      const visit = (n, d) => {{
        if (d > 15 || !n || seen.has(n)) return null;
        seen.add(n);
        const dk = n._data ? Object.keys(n._data) : [];
        if (dk.includes('marketBoard')) return n;
        if (n.$children) {{
          for (const c of n.$children) {{
            const r = visit(c, d + 1);
            if (r) return r;
          }}
        }}
        return null;
      }};
      const vm = visit(r.__vue__, 0);
      if (!vm) return JSON.stringify({{err: 'no marketBoard vm'}});
      if (vm.marketType === {market_type}) {{
        return JSON.stringify({{ok: true, marketType: vm.marketType, changed: false}});
      }}
      vm.marketType = {market_type};
      return JSON.stringify({{ok: true, marketType: vm.marketType, changed: true}});
    }})()
"""

MARKET_FIND_VM_JS = """
    (function () {
      const r = document.querySelector('#app');
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return null;
        seen.add(n);
        const dk = n._data ? Object.keys(n._data) : [];
        if (dk.includes('marketBoard')) return n;
        if (n.$children) {
          for (const c of n.$children) {
            const r = visit(c, d + 1);
            if (r) return r;
          }
        }
        return null;
      };
      const vm = visit(r.__vue__, 0);
      return JSON.stringify({ok: !!vm});
    })()
"""

MARKET_READ_BOARD_JS = """
    (function () {
      const r = document.querySelector('#app');
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return null;
        seen.add(n);
        const dk = n._data ? Object.keys(n._data) : [];
        if (dk.includes('marketBoard')) return n;
        if (n.$children) {
          for (const c of n.$children) {
            const r = visit(c, d + 1);
            if (r) return r;
          }
        }
        return null;
      };
      const vm = visit(r.__vue__, 0);
      if (!vm) return JSON.stringify({err: 'no marketBoard vm'});
      const items = vm.marketBoard && vm.marketBoard.items || [];
      return JSON.stringify(items);
    })()
"""

MARKET_READ_STATE_JS = """
    (function () {
      const r = document.querySelector('#app');
      const seen = new Set();
      const visit = (n, d) => {
        if (d > 15 || !n || seen.has(n)) return null;
        seen.add(n);
        const dk = n._data ? Object.keys(n._data) : [];
        if (dk.includes('marketBoard')) return n;
        if (n.$children) {
          for (const c of n.$children) {
            const r = visit(c, d + 1);
            if (r) return r;
          }
        }
        return null;
      };
      const vm = visit(r.__vue__, 0);
      if (!vm) return JSON.stringify({err: 'no vm'});
      return JSON.stringify({
        marketType: vm.marketType,
        categoryLoad: vm.categoryLoad,
        pageIndex: vm.selectAllParam && vm.selectAllParam.pageIndex,
        pageSize: vm.selectAllParam && vm.selectAllParam.pageSize,
        itemsLen: (vm.marketBoard && vm.marketBoard.items || []).length,
        tbloading: vm.tbloading,
        runStep: vm.runStep,
        recommendMode: vm.recommendMode,
      });
    })()
"""

# market variant of the pro-dialog removal (direct, no text matching)
MARKET_HIDE_PRO_DIALOG_JS = """
    (function () {
      let n = 0;
      document.querySelectorAll('.el-overlay, .v-modal, .el-dialog__wrapper')
        .forEach(el => { try { el.remove(); n++; } catch (e) {} });
      return JSON.stringify({removed: n});
    })()
"""

MARKET_BASE_FIELDS = [
    "station", "station_name", "site_id", "sub_mode", "sub_mode_id",
    "Name", "NodeId", "Number", "Url", "SaleCount", "BrandCount",
    "AveragePrice", "SolderNumberCN", "SolderRateCN",
    "OneMonthProductCount", "ThreeMonthProductCount", "SixMonthProductCount",
    "NewProductCount", "NewSalesVolumeRate",
    "OneMonthCommentCount", "OneMonthScoreCount",
    "AmzFbaRate", "EbcRate", "FBMCount",
    "LowPriceProductCount", "TariffValueNum", "AmazonHaul",
    "CPCAvgPrice", "AveragePriceHB",
    "SaleCountPrev", "SaleCountPrevThree", "SaleCountPrevTen",
    "SolderPrev", "BrandPrev",
    "SorfTimeNumber", "AddRate", "GrossProfitMargin",
]

# ---------------------------------------------------------------------------
# Shared JS fragments — check 查 family
# ---------------------------------------------------------------------------

# Identical across all 5 check modules.
CHECK_FIND_SEARCHBOX_JS = """(() => {
      const root = document.querySelector('#app');
      const seen = new Set();
      let sb = null;
      const visit = (n, d) => {
        if (d > 12 || !n || seen.has(n)) return;
        seen.add(n);
        const nm = n.$options && (n.$options.name || n.$options._componentTag);
        if (nm === 'searchBox') sb = n;
        if (n.$children) n.$children.forEach(c => visit(c, d + 1));
      };
      visit(root.__vue__, 0);
      return sb ? 'found' : 'not_found';
    })()"""

# %LOADING% is replaced with the section's loading-flag key.
CHECK_WAIT_LOADING_JS = """(() => {
          const root = document.querySelector('#app');
          const seen = new Set();
          let sb = null;
          const visit = (n, d) => {
            if (d > 12 || !n || seen.has(n)) return;
            seen.add(n);
            const nm = n.$options && (n.$options.name || n.$options._componentTag);
            if (nm === 'searchBox') sb = n;
            if (n.$children) n.$children.forEach(c => visit(c, d + 1));
          };
          visit(root.__vue__, 0);
          if (!sb) return JSON.stringify({loading: true});
          return JSON.stringify({loading: sb._data.%LOADING%});
        })()"""

_SEARCHBOX_PROLOGUE = (
    "(function(){"
    "const root=document.querySelector('#app');"
    "const seen=new Set();let sb=null;"
    "const visit=(n,d)=>{if(d>12||!n||seen.has(n))return;seen.add(n);"
    "const nm=n.$options&&(n.$options.name||n.$options._componentTag);"
    "if(nm==='searchBox')sb=n;"
    "if(n.$children)n.$children.forEach(c=>visit(c,d+1));};"
    "visit(root.__vue__,0);"
    "if(!sb)return'no_vm';"
)


def build_checkproduct_trigger_js(asins, mode=None):
    """checkproduct: full dialog sequence then onProductSearch().

    mode is unused (checkproduct has no mode switch) — kept for the
    uniform build_trigger_js(text, mode) engine signature.
    """
    if isinstance(asins, list):
        asin_str = ",".join(asins)
        asin_list = asins
    else:
        asin_str = asins
        asin_list = [a.strip() for a in asin_str.split(",") if a.strip()]

    asin_json = json.dumps(asin_list)
    return (
        _SEARCHBOX_PROLOGUE
        + "const cb=sb._data.checkBox;"
        "cb.asinCheck.textarea='" + asin_str + "';"
        "cb.asinCheck.checked=true;"
        "cb.asinCheck.data=" + asin_json + ";"
        "cb.search='" + asin_str + "';"
        "cb.searchList='" + asin_str + "';"
        "sb._data.keywordSearch='" + asin_str + "';"
        "sb._data.keywordSearchList='" + asin_str + "';"
        "sb._data.hasValue=true;"
        "try{sb.onCheckBoxOpen();}catch(e){}"
        "try{sb.onAsinDataChange('" + asin_str + "');}catch(e){}"
        "try{sb.onAsinCheckedChange(true);}catch(e){}"
        "try{sb.onAsinDataOk();}catch(e){}"
        "try{sb.onProductSearch();return'triggered';}"
        "catch(e){return'error:'+e.message;}"
        "})()"
    )


def build_checkbrand_trigger_js(text, mode):
    """checkbrand: set brand.search, call onBrandSearch()."""
    text_escaped = text.replace("'", "\\'").replace("\n", "\\n")
    return (
        _SEARCHBOX_PROLOGUE
        + "const b=sb._data.brand;"
        "b.search='" + text_escaped + "';"
        "b.textareaShow=true;"
        "sb._data.keywordSearch='" + text_escaped + "';"
        "sb._data.hasValue=true;"
        "try{sb.onBrandSearch();return'triggered';}"
        "catch(e){return'error:'+e.message;}"
        "})()"
    )


def build_checkseller_trigger_js(text, mode):
    """checkseller: set checkseller.model/search, call onSellerSearch()."""
    text_escaped = text.replace("'", "\\'").replace("\n", "\\n")
    return (
        _SEARCHBOX_PROLOGUE
        + "const cs=sb._data.checkseller;"
        "cs.model=" + str(mode) + ";"
        "cs.search='" + text_escaped + "';"
        "cs.textareaShow=true;"
        "sb._data.keywordSearch='" + text_escaped + "';"
        "sb._data.hasValue=true;"
        "try{sb.onSellerSearch();return'triggered';}"
        "catch(e){return'error:'+e.message;}"
        "})()"
    )


def build_checkmarket_trigger_js(text, mode):
    """checkmarket: set market.model/search, call onMarketSearchClick()."""
    text_escaped = text.replace("'", "\\'").replace("\n", "\\n")
    return (
        _SEARCHBOX_PROLOGUE
        + "const m=sb._data.market;"
        "m.model=" + str(mode) + ";"
        "m.search='" + text_escaped + "';"
        "m.textareaShow=true;"
        "sb._data.keywordSearch='" + text_escaped + "';"
        "sb._data.keywordSubject='" + text_escaped + "';"
        "sb._data.hasValue=true;"
        "try{sb.onMarketSearchClick();return'triggered';}"
        "catch(e){return'error:'+e.message;}"
        "})()"
    )


def build_checkkeyword_trigger_js(text, mode):
    """checkkeyword: onKeywordSearch(); 'reverse' mode uses dialog sequence."""
    text_escaped = text.replace("'", "\\'").replace("\n", "\\n")
    code = (
        _SEARCHBOX_PROLOGUE
        + "sb._data.keywordSearch='" + text_escaped + "';"
        "sb._data.keywordSearchList='" + text_escaped + "';"
        "sb._data.hasValue=true;"
    )
    if mode == "reverse":
        code += (
            "const kwc=sb._data.keywordCheck;"
            "kwc.multipleCheck.textarea='" + text_escaped + "';"
            "kwc.multipleCheck.checked=true;"
            "kwc.multipleCheck.data=['" + text_escaped + "'];"
            "try{sb.onKeywordBoxOpen();}catch(e){}"
            "try{sb.onKeywordDataChange('" + text_escaped + "');}catch(e){}"
            "try{sb.onKeywordCheckedChange(true);}catch(e){}"
            "try{sb.onKeywordDataOk();}catch(e){}"
        )
    code += (
        "try{sb.onKeywordSearch();return'triggered';}"
        "catch(e){return'error:'+e.message;}"
        "})()"
    )
    return code


# --- check table readers (one per section, VERBATIM) -------------------------

READ_CHECKPRODUCT_TABLE_JS = (
    "(function(){"
    "const table=document.querySelector('.el-table');"
    "if(!table)return JSON.stringify({err:'no_table'});"
    "const bodyRows=table.querySelectorAll('.el-table__body-wrapper tbody tr');"
    "const rows=[];"
    "for(const row of bodyRows){"
    "const cols=Array.from(row.querySelectorAll('td')).map(td=>td.textContent.trim());"
    "const cc=cols.length;"
    "const titleCol=cols[1]||'';"
    "const m=titleCol.match(/\\(B0[A-Z0-9]{7,9}\\)/);"
    "const asin=m?m[0].replace(/[()]/g,''):(titleCol.match(/B0[A-Z0-9]{7,9}/)?titleCol.match(/B0[A-Z0-9]{7,9}/)[0]:'');"
    "const title=asin?titleCol.split(asin)[0].replace(/[()]/g,'').trim():titleCol.slice(0,200);"
    "const r={"
    "asin:asin,"
    "title:title"
    "};"
    "if(cc>2)r.month_sales=cols[2];"
    "if(cc>3)r.month_sales_amount=cols[3];"
    "if(cc>4)r.year_sales=cols[4];"
    "if(cc>5)r.price=cols[5];"
    "if(cc>6)r.category=cols[6];"
    "if(cc>7)r.hidden_profit_score=cols[7];"
    "if(cc>8)r.ad_spend_index=cols[8];"
    "if(cc>9)r.ship_method=cols[9];"
    "if(cc>10)r.seller_type=cols[10];"
    "if(cc>11)r.brand=cols[11];"
    "if(cc>12)r.rating=cols[12];"
    "if(cc>13)r.reviews=cols[13];"
    "if(cc>14)r.listing_date=cols[14];"
    "rows.push(r);"
    "}"
    "return JSON.stringify({rows:rows,count:rows.length});"
    "})()"
)

READ_CHECKBRAND_TABLE_JS = (
    "(function(){"
    "const table=document.querySelector('.el-table');"
    "if(!table)return JSON.stringify({err:'no_table'});"
    "const bodyRows=table.querySelectorAll('.el-table__body-wrapper tbody tr');"
    "const rows=[];"
    "for(const row of bodyRows){"
    "const cols=Array.from(row.querySelectorAll('td')).map(td=>td.textContent.trim());"
    "const cc=cols.length;"
    "let brandName=cols[1]||'';"
    "const cleanBrand=brandName.replace(/产品图片|产品链接|品牌报告|销量趋势|运营类目分析|分析品牌产品|该品牌中销量最高的前\\d+名产品，点击产品图片可跳转对应的产品链接/g,'').trim();"
    "const r={"
    "brand:cleanBrand.split(/\\s+/)[0]"
    "};"
    "if(cc>2)r.total_products=(cols[2].match(/^\\d+/)||[''])[0];"
    "if(cc>3)r.total_sellers=cols[3];"
    "if(cc>4)r.top100_products=cols[4];"
    "if(cc>5)r.top100_new_products=cols[5];"
    "if(cc>6)r.product_count_ratio=cols[6];"
    "if(cc>7)r.monthly_sales_sum=cols[7];"
    "if(cc>8)r.monthly_sales_amount_sum=cols[8];"
    "if(cc>9)r.avg_price=cols[9];"
    "if(cc>10)r.avg_reviews=cols[10];"
    "if(cc>11)r.head_product_sales_ratio=cols[11];"
    "if(cc>12)r.new_product_count=cols[12];"
    "if(cc>13)r.new_seller_count=cols[13];"
    "if(cc>14)r.new_avg_price=cols[14];"
    "if(cc>15)r.new_avg_rating=cols[15];"
    "if(cc>16)r.new_avg_reviews=cols[16];"
    "if(cc>17)r.new_avg_sales=cols[17];"
    "rows.push(r);"
    "}"
    "return JSON.stringify({rows:rows,count:rows.length});"
    "})()"
)

READ_CHECKSELLER_TABLE_JS = (
    "(function(){"
    "const table=document.querySelector('.el-table');"
    "if(!table)return JSON.stringify({err:'no_table'});"
    "const bodyRows=table.querySelectorAll('.el-table__body-wrapper tbody tr');"
    "const rows=[];"
    "for(const row of bodyRows){"
    "const tds=row.querySelectorAll('td');"
    "const cols=Array.from(tds).map(td=>td.textContent.trim());"
    "const cc=cols.length;"
    "let sellerName=cols[2]||'';"
    "try{"
    "const spans=tds[2].querySelectorAll('span');"
    "for(const sp of spans){"
    "if(sp.offsetParent!==null&&sp.children.length===0){"
    "const t=sp.textContent.trim();"
    "if(t&&!t.includes('我已知晓')&&!t.includes('产品看板')&&!t.includes('运营类目')&&!t.includes('分析卖家')&&t.length<60){sellerName=t;break;}"
    "}"
    "}"
    "}catch(e){}"
    "const r={"
    "seller:sellerName"
    "};"
    "if(cc>3)r.seller_country=cols[3];"
    "if(cc>4)r.total_products=(cols[4].match(/^[\\d,]+/)||[''])[0].replace(/,/g,'');"
    "if(cc>5)r.total_brands=cols[5];"
    "if(cc>6)r.top400_products=cols[6];"
    "if(cc>7)r.top400_brands=cols[7];"
    "if(cc>8)r.monthly_sales_sum=cols[8];"
    "if(cc>9)r.monthly_sales_amount_sum=cols[9];"
    "if(cc>10)r.avg_price=cols[10];"
    "if(cc>11)r.avg_reviews=cols[11];"
    "if(cc>12)r.head_product_sales_ratio=cols[12];"
    "if(cc>13)r.new_product_count=cols[13];"
    "if(cc>14)r.new_brand_count=cols[14];"
    "if(cc>15)r.new_avg_price=cols[15];"
    "if(cc>16)r.new_avg_rating=cols[16];"
    "if(cc>17)r.new_avg_reviews=cols[17];"
    "if(cc>18)r.new_avg_sales=cols[18];"
    "rows.push(r);"
    "}"
    "return JSON.stringify({rows:rows,count:rows.length});"
    "})()"
)

READ_CHECKMARKET_TABLE_JS = (
    "(function(){"
    "const table=document.querySelector('.el-table');"
    "if(!table)return JSON.stringify({err:'no_table'});"
    "const bodyRows=table.querySelectorAll('.el-table__body-wrapper tbody tr');"
    "const rows=[];"
    "for(const row of bodyRows){"
    "const tds=row.querySelectorAll('td');"
    "const cols=Array.from(tds).map(td=>td.textContent.trim());"
    "const cc=cols.length;"
    "let catName=cols[1]||'';"
    "catName=catName.replace(/我已知晓，不再提醒前往产品看板[\\s\\S]*?(?=[A-Za-z])/,'').trim();"
    "catName=catName.replace(/^\\d+/,'').trim();"
    "catName=catName.replace(/报告\\s*趋势\\s*竞争分析\\s*细分需求\\s*类目单品\\s*新品榜\\s*AI分析.*$/,'').trim();"
    "const r={"
    "category:catName"
    "};"
    "if(cc>2)r.parent_category=cols[2];"
    "if(cc>3)r.monthly_sales=(cols[3].match(/^[\\d,]+/)||[''])[0].replace(/,/g,'');"
    "if(cc>4)r.avg_price=cols[4];"
    "if(cc>5)r.new_product_ratio=cols[5];"
    "if(cc>6)r.fba_self_ratio=cols[6];"
    "if(cc>7)r.avg_reviews=(cols[7].match(/^[\\d,]+/)||[''])[0].replace(/,/g,'');"
    "if(cc>8)r.avg_rating=cols[8];"
    "if(cc>9)r.head_sales_ratio=cols[9];"
    "if(cc>10)r.sales_distribution=cols[10];"
    "if(cc>11)r.is_seasonal=cols[11];"
    "rows.push(r);"
    "}"
    "return JSON.stringify({rows:rows,count:rows.length});"
    "})()"
)

# checkkeyword: read ALL result tables (page has ~6 tables).
READ_CHECKKEYWORD_TABLES_JS = (
    "(function(){"
    "const tables=document.querySelectorAll('.el-table');"
    "const result=[];"
    "for(let i=0;i<tables.length;i++){"
    "const body=tables[i].querySelector('.el-table__body-wrapper');"
    "if(!body)continue;"
    "const rows=body.querySelectorAll('tr');"
    "if(rows.length===0)continue;"
    "const headers=Array.from(tables[i].querySelectorAll('.el-table__header-wrapper th')).map(th=>th.textContent.trim().slice(0,40));"
    "const data=[];"
    "for(const row of rows){"
    "const cols=Array.from(row.querySelectorAll('td')).map(td=>td.textContent.trim().slice(0,60));"
    "if(cols.length>1||cols[0].length>0)data.push(cols);"
    "}"
    "if(data.length>0)result.push({idx:i,headers:headers.slice(0,8),rows:data.slice(0,20),totalRows:data.length});"
    "}"
    "return JSON.stringify({tables:result});"
    "})()"
)

# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------

SECTIONS = {
    # ---- domain 选品 family (engine: core_domain) ----
    "product": {
        "family": "domain",
        "title": "产品 / 选品 (chooseproduct)",
        "url": "https://seller.sorftime.com/home/chooseproduct",
        "session_mode": "fixed",
        "session_name": "sorftime-product",
        "nav_sleep": 7.0,
        "hide_pro_dialog": False,
        "find_js": PRODUCT_FIND_VM_JS,
        "state_js": PRODUCT_VM_STATE_JS,
        "read_js": PRODUCT_READ_JS,          # no {max_items} placeholder
        "state_items_key": "dataLen",
        "empty_retry": False,
        "page_size": True,                   # engine passes --page-size, calls set_page_size + wait_for_data
        "set_page_size_js": PRODUCT_SET_PAGE_SIZE_JS,
        "extract_row": product_extract_row,
        "fields": PRODUCT_FIELDS,
        "summary_fields": None,              # original fetch_products has no --summary
    },
    "keyword": {
        "family": "domain",
        "title": "关键词趋势选品 (choosekeyword)",
        "url": "https://seller.sorftime.com/home/choosekeyword",
        "session_mode": "fixed",
        "session_name": "sorftime-keyword",
        "nav_sleep": 12.0,
        "hide_pro_dialog": True,
        "dialog_sleep": 2.0,
        "find_js": KEYWORD_FIND_VM_JS,
        "state_js": KEYWORD_READ_STATE_JS,
        "read_js": KEYWORD_READ_ITEMS_JS,    # {max_items} template
        "state_items_key": "kw_listdata_len",
        "empty_retry": False,
        "max_items": 200,
        "extract_row": keyword_extract_row,
        "fields": KEYWORD_FIELDS,
        "summary_fields": ["station", "station_name", "site", "vm_found",
                           "data_count", "kw_listdata_len", "screen_select",
                           "error"],
        "summary_state_keys": ["kw_listdata_len", "screen_select"],
        "summary_first_key": None,
    },
    "brand": {
        "family": "domain",
        "title": "选品牌 (choosebrand)",
        "url": "https://seller.sorftime.com/home/choosebrand",
        "session_mode": "per_station",
        "session_prefix": "brand",
        "nav_sleep": 12.0,
        "hide_pro_dialog": True,
        "dialog_sleep": 3.0,
        "find_js": BRAND_FIND_VM_JS,
        "state_js": BRAND_READ_STATE_JS,
        "read_js": BRAND_READ_ITEMS_JS,      # {max_items} template
        "state_items_key": "board_items_len",
        "empty_retry": True,
        "extract_row": brand_extract_row,
        "fields": BRAND_FIELDS,
        "summary_fields": ["station", "station_name", "site", "vm_found",
                           "data_count", "first_brand", "error"],
        "summary_state_keys": [],
        "summary_first_key": "first_brand",
    },
    "seller": {
        "family": "domain",
        "title": "选卖家 (chooseseller)",
        "url": "https://seller.sorftime.com/home/chooseseller",
        "session_mode": "per_station",
        "session_prefix": "seller",
        "nav_sleep": 14.0,
        "hide_pro_dialog": True,
        "dialog_sleep": 3.0,
        "find_js": SELLER_FIND_VM_JS,
        "state_js": SELLER_READ_STATE_JS,
        "read_js": SELLER_READ_ITEMS_JS,     # {max_items} template
        "state_items_key": "seller_items_len",
        "empty_retry": True,
        "extract_row": seller_extract_row,
        "fields": SELLER_FIELDS,
        "summary_fields": ["station", "station_name", "site", "vm_found",
                           "data_count", "first_seller", "error"],
        "summary_state_keys": [],
        "summary_first_key": "first_seller",
    },

    # ---- structural exceptions (own runner modules) ----
    "bestseller": {
        "family": "custom",
        "runner": "bestseller_walk",
        "title": "畅销榜 (bestseller) — zTree 类目遍历",
        "url": BESTSELLER_URL,
        "fields": BESTSELLER_FIELDS,
    },
    "market": {
        "family": "custom",
        "runner": "market_boards",
        "title": "选市场 (choosemarketblock) — 4 子模式",
        "url": MARKET_URL,
        "fields": MARKET_BASE_FIELDS,
    },

    # ---- check 查 family (engine: core_check) ----
    "checkproduct": {
        "family": "check",
        "title": "查-ASIN (checkproduct)",
        "path": "checkproduct",
        "d_param": "JTdCJTIycGFyZW50JTIyJTNBJTIyY2hlY2twcm9kdWN0XzElMjIlMkMlMjJ0eXBlJTIyJTNBJTIyMSUyMiUyQyUyMnN0ZXAlMjIlM0ElMjIxJTIyJTJDJTIydmlld3MlMjIlM0ElMjJjaGVja3Byb2R1Y3QlMjIlM0Q=",
        "modes": None,                        # no mode switch
        "mode_choices": None,
        "default_mode": None,
        "loading_flag": "btnLoading",
        "build_trigger_js": build_checkproduct_trigger_js,
        "read_kind": "table",
        "read_js": READ_CHECKPRODUCT_TABLE_JS,
        "annotate": ["station", "site"],      # no query/mode columns
        "batch_queries": True,                # one search with all ASINs
        "input_filter": "asin",
        "out_default": "data/checkproduct_results.csv",
    },
    "checkbrand": {
        "family": "check",
        "title": "查-品牌 (checkbrand)",
        "path": "checkbrand",
        "d_param": "JTdCJTIycGFyZW50JTIyJTNBJTIyY2hlY2ticmFuZF8xJTIyJTJDJTIydHlwZSUyMiUzQSUyMjElMjIlMkMlMjJzdGVwJTIyJTNBJTIyMSUyMiUyQyUyMnZpZXdzJTIyJTNBJTIyY2hlY2ticmFuZCUyMiU3RA==",
        "modes": {"brand": 1, "asin": 2, "seller-name": 3,
                  "seller-company": 4, "keyword": 5},
        "mode_choices": ["brand", "asin", "seller-name", "seller-company", "keyword"],
        "mode_display": {1: "按品牌名称查", 2: "按ASIN查", 3: "按卖家名称查",
                         4: "按卖家公司查", 5: "按热搜关键词查"},
        "default_mode": "brand",
        "loading_flag": "btnLoading",
        "build_trigger_js": build_checkbrand_trigger_js,
        "read_kind": "table",
        "read_js": READ_CHECKBRAND_TABLE_JS,
        "annotate": ["station", "site", "query", "mode"],
        "batch_queries": False,
        "input_filter": None,
        "out_default": "data/checkbrand_results.csv",
    },
    "checkseller": {
        "family": "check",
        "title": "查-卖家 (checkseller)",
        "path": "checkseller",
        "d_param": "JTdCJTIycGFyZW50JTIyJTNBJTIyY2hlY2tzZWxsZXJfMSUyMiUyQyUyMnR5cGUlMjIlM0ElMjIxJTIyJTJDJTIyc3RlcCUyMiUzQSUyMjElMjIlMkMlMjJ2aWV3cyUyMiUzQSUyMmNoZWNrc2VsbGVyJTIyJTdE",
        "modes": {"asin": 1, "brand": 2, "seller": 3, "keyword": 4},
        "mode_choices": ["asin", "brand", "seller", "keyword"],
        "mode_display": {1: "按ASIN查", 2: "按品牌名称查", 3: "按卖家名称查",
                         4: "按热搜关键词查"},
        "default_mode": "seller",
        "loading_flag": "btnLoading",
        "build_trigger_js": build_checkseller_trigger_js,
        "read_kind": "table",
        "read_js": READ_CHECKSELLER_TABLE_JS,
        "annotate": ["station", "site", "query", "mode"],
        "batch_queries": False,
        "input_filter": None,
        "out_default": "data/checkseller_results.csv",
    },
    "checkmarket": {
        "family": "check",
        "title": "查-市场 (checkmarket)",
        "path": "checkmarket",
        "d_param": "JTdCJTIycGFyZW50JTIyJTNBJTIyY2hlY2ttYXJrZXRfMSUyMiUyQyUyMnR5cGUlMjIlM0ElMjIxJTIyJTJDJTIyc3RlcCUyMiUzQSUyMjElMjIlMkMlMjJ2aWV3cyUyMiUzQSUyMmNoZWNrbWFya2V0JTIyJTdE",
        "modes": {"asin": 1, "niche": 2, "keyword": 3, "nodeid": 5,
                  "category": 6, "tree": 7},
        "mode_choices": ["asin", "niche", "keyword", "nodeid", "category", "tree"],
        "mode_display": {1: "查ASIN相关细分市场", 2: "垂直市场挖掘", 3: "热搜关键词查市场",
                         5: "指定类目查询", 6: "按类目名称查询", 7: "按类目树查询"},
        "default_mode": "category",
        "loading_flag": "checkMarketBtnLoading",
        "build_trigger_js": build_checkmarket_trigger_js,
        "read_kind": "table",
        "read_js": READ_CHECKMARKET_TABLE_JS,
        "annotate": ["station", "site", "query", "mode"],
        "batch_queries": False,
        "input_filter": None,
        "out_default": "data/checkmarket_results.csv",
    },
    "checkkeyword": {
        "family": "check",
        "title": "查-关键词 (checkkeyword) — EXPERIMENTAL",
        "path": "checkkeyword",
        "d_param": "JTdCJTIycGFyZW50JTIyJTNBJTIyY2hlY2tleXdvcmRfMSUyMiUyQyUyMnR5cGUlMjIlM0ElMjIxJTIyJTJDJTIyc3RlcCUyMiUzQSUyMjElMjIlMkMlMjJ2aWV3cyUyMiUzQSUyMmNoZWNra2V5d29yZCUyMiU3RA==",
        "modes": {"traffic": 1, "reverse": 3, "root-word": 2,
                  "trend": "trend", "ad-strategy": "ad"},
        "mode_choices": ["reverse", "traffic", "root-word", "trend", "ad-strategy"],
        "mode_display": {1: "查产品流量结构", 3: "反查关键词", 2: "反查出单词"},
        "default_mode": "reverse",
        "loading_flag": "btnLoading",
        "build_trigger_js": build_checkkeyword_trigger_js,
        "read_kind": "tables",               # multi-table reader
        "read_js": READ_CHECKKEYWORD_TABLES_JS,
        "annotate": ["station", "site", "query", "mode"],
        "batch_queries": False,
        "input_filter": None,
        "experimental": True,
        "out_default": "data/checkkeyword_results.csv",
    },
}


def get_section(name):
    if name not in SECTIONS:
        raise KeyError(
            f"unknown section {name!r}. Valid: {sorted(SECTIONS)}")
    return SECTIONS[name]
