"""Unified report engine: 11 analyzers dispatched by --section.

Every analyzer's statistics logic is ported VERBATIM from the original
per-skill ``analyze.py`` under ``.claude/skills/sorftime-*/scripts/`` —
only the names are namespaced (``bs_`` bestseller, ``pr_`` product,
``kw_`` keyword, ``mk_`` market, ``cb_`` checkbrand, ``cs_`` checkseller,
``cm_`` checkmarket, ``ck_`` checkkeyword) and the "报告复现命令" blocks
now point at the unified CLI (``sorftime_rpa.py``).

Usage:
    python analyze.py --section brand --input data/brands.csv --out-md reports/brand.md

Notes:
  - brand / seller analyzers are the original *diagnostic-era* reports:
    they expect a state/summary CSV (vm_found / table_data_len / ...),
    not the data-row CSV. See SKILL.md.
"""
import csv
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def load_rows(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _write(out_md, content):
    out = Path(out_md)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    print(f"wrote report → {out}")


# ---------------------------------------------------------------------------
# helpers (per-family variants kept separate, verbatim)
# ---------------------------------------------------------------------------

def _safe_float(s, default=0.0):  # bestseller variant
    try:
        return float(s) if s else default
    except (ValueError, TypeError):
        return default


def _safe_int(s, default=0):  # bestseller variant
    try:
        return int(float(s)) if s else default
    except (ValueError, TypeError):
        return default


def _pr_safe_float(s, default=0.0):  # product variant (excludes -9999)
    try:
        return float(s) if s not in (None, "", "-9999") else default
    except (ValueError, TypeError):
        return default


def _pr_safe_int(s, default=0):
    try:
        return int(float(s)) if s not in (None, "", "-9999") else default
    except (ValueError, TypeError):
        return default


def _kw_to_float(v):  # keyword variant (None-aware)
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _mk_safe_float(s, default=0.0):  # market variant (strips % , $ ¥)
    if s is None:
        return default
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip().rstrip("%")
    s = re.sub(r"[,$¥€£￥\s]", "", s)
    try:
        return float(s) if s and s != "-9999" else default
    except (ValueError, TypeError):
        return default


def _dedupe_station_asin(rows):
    seen = set()
    out = []
    for r in rows:
        key = (r.get("station"), r.get("asin"))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


# ---------------------------------------------------------------------------
# bestseller
# ---------------------------------------------------------------------------

def bs_top_per_station(rows, n=10):
    by_station = defaultdict(list)
    for r in rows:
        by_station[r.get("station", "?")].append(r)
    lines = []
    for st, items in by_station.items():
        items.sort(key=lambda r: _safe_int(r.get("sale_count")), reverse=True)
        st_name = items[0].get("station_name", "") if items else ""
        lines.append(f"\n### {st} ({st_name})")
        lines.append("\n| # | ASIN | 标题 | 品牌 | 月销量 | 价格 | 评分 | 评论 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for i, it in enumerate(items[:n], 1):
            title = (it.get("name") or "")[:50].replace("|", "/")
            lines.append(
                f"| {i} | {it.get('asin','')} | {title} | {it.get('brand','')} | "
                f"{_safe_int(it.get('sale_count')):,} | ${_safe_float(it.get('price')):.2f} | "
                f"{_safe_float(it.get('score')):.1f} | {_safe_int(it.get('comment_count')):,} |"
            )
    return "\n".join(lines)


def bs_cross_station_asins(rows, top_n_per_station=50):
    by_station = defaultdict(set)
    for r in rows:
        st = r.get("station", "?")
        rank = _safe_int(r.get("rank"))
        asin = r.get("asin", "")
        if rank and rank <= top_n_per_station and asin:
            by_station[st].add(asin)
    if len(by_station) < 2:
        return "_（仅一个站点，无法跨站对比）_"
    all_asins = Counter()
    for st, asins in by_station.items():
        for a in asins:
            all_asins[a] += 1
    repeats = [(a, c) for a, c in all_asins.items() if c >= 2]
    repeats.sort(key=lambda x: -x[1])
    if not repeats:
        return f"_（无 ASIN 同时进入多站点 Top {top_n_per_station}）_"
    lines = [f"| ASIN | 进入站点数 | 站点列表 |", "|---|---|---|"]
    for asin, cnt in repeats[:20]:
        sts = [s for s, asins in by_station.items() if asin in asins]
        lines.append(f"| {asin} | {cnt} | {', '.join(sorted(sts))} |")
    return "\n".join(lines)


def bs_cross_station_brands(rows, top_n_asins_per_station=30):
    by_station = defaultdict(Counter)
    for r in rows:
        st = r.get("station", "?")
        rank = _safe_int(r.get("rank"))
        brand = (r.get("brand") or "").strip()
        if rank and rank <= top_n_asins_per_station and brand:
            by_station[st][brand] += 1
    if len(by_station) < 2:
        return "_（仅一个站点，无法跨站对比）_"
    all_brands = Counter()
    brand_stations = defaultdict(set)
    for st, brands in by_station.items():
        for b in brands:
            all_brands[b] += 1
            brand_stations[b].add(st)
    repeats = [(b, c) for b, c in all_brands.items() if c >= 2]
    repeats.sort(key=lambda x: -x[1])
    if not repeats:
        return f"_（无品牌同时进入多站点 Top {top_n_asins_per_station}）_"
    lines = ["| 品牌 | 进入站点数 |", "|---|---|"]
    for brand, _ in repeats[:20]:
        sts = sorted(brand_stations[brand])
        lines.append(f"| {brand} | {len(sts)} ({', '.join(sts)}) |")
    return "\n".join(lines)


def bs_brand_concentration(rows):
    by_station = defaultdict(lambda: defaultdict(lambda: {"sales": 0, "products": 0}))
    for r in rows:
        st = r.get("station", "?")
        brand = (r.get("brand") or "").strip()
        if not brand:
            continue
        by_station[st][brand]["sales"] += _safe_int(r.get("sale_count"))
        by_station[st][brand]["products"] += 1
    lines = ["| 站点 | Top 5 品牌 (产品数 / 总月销量) |", "|---|---|"]
    for st, brands in by_station.items():
        top = sorted(brands.items(), key=lambda x: -x[1]["sales"])[:5]
        cells = [f"{b}({v['products']}/{v['sales']:,})" for b, v in top]
        lines.append(f"| {st} | {', '.join(cells)} |")
    return "\n".join(lines)


def bs_price_band_distribution(rows):
    bands = [(0, 15), (15, 30), (30, 50), (50, 100), (100, 200), (200, float("inf"))]
    labels = ["<$15", "$15-30", "$30-50", "$50-100", "$100-200", "$200+"]
    by_station = defaultdict(lambda: defaultdict(int))
    for r in rows:
        st = r.get("station", "?")
        price = _safe_float(r.get("price"))
        for (lo, hi), label in zip(bands, labels):
            if lo <= price < hi:
                by_station[st][label] += 1
                break
    if not by_station:
        return "_（无价格数据）_"
    header = "| 站点 | " + " | ".join(labels) + " |"
    sep = "|---|" + "---|" * len(labels)
    lines = [header, sep]
    for st, dist in by_station.items():
        row = [st] + [str(dist.get(l, 0)) for l in labels]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def bs_seller_concentration(rows, top_n=5):
    by_station = defaultdict(Counter)
    for r in rows:
        st = r.get("station", "?")
        seller = (r.get("seller") or "").strip()
        if seller:
            by_station[st][seller] += 1
    lines = ["| 站点 | Top 5 卖家 (产品数) |", "|---|---|"]
    for st, sellers in by_station.items():
        top = sellers.most_common(top_n)
        cells = [f"{s}({n})" for s, n in top]
        lines.append(f"| {st} | {', '.join(cells)} |")
    return "\n".join(lines)


def bs_category_breakdown(rows):
    by_station_cat = defaultdict(lambda: defaultdict(int))
    for r in rows:
        st = r.get("station", "?")
        cat = (r.get("category_name") or "").split("(")[0] or "(unknown)"
        by_station_cat[st][cat] += 1
    lines = ["| 站点 | 类目数 | Top 3 类目（条数） |", "|---|---|---|"]
    for st, cats in by_station_cat.items():
        top = sorted(cats.items(), key=lambda x: -x[1])[:3]
        cells = [f"{c}({n})" for c, n in top]
        lines.append(f"| {st} | {len(cats)} | {', '.join(cells)} |")
    return "\n".join(lines)


def analyze_bestseller(path, out_md):
    rows = _dedupe_station_asin(load_rows(path))
    if not rows:
        raise SystemExit(f"no rows in {path}")

    station_count = len({r.get("station") for r in rows})
    cat_count = len({(r.get("station"), r.get("category_slug")) for r in rows})

    report = f"""# sorftime 多站点 Best Seller 对比报告

**抓取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')} | **样本量**: {len(rows)} 条 ASIN | **站点数**: {station_count} | **类目数**: {cat_count} | **数据源**: `{path}`

---

## 一、各站点 Top 10 商品（按月销量）
{bs_top_per_station(rows, 10)}

**核心洞察**: _（每个站点的销量头部 ASIN = 该市场的"主战场"；不同站点的差异 = 本地化竞争格局）_

---

## 二、跨站点重复 ASIN（Top 50 内）
{bs_cross_station_asins(rows, 50)}

**洞察方向**：
- 多站点出现的 ASIN = 全球热销品（学习其 listing 国际化策略）
- 这些 ASIN 没覆盖的站点 = 蓝海机会
- 跨站点评论数差异 = 该站点运营时间或资源投入

---

## 三、跨站点重复品牌（Top 30 ASIN 内）
{bs_cross_station_brands(rows, 30)}

**洞察方向**：
- 跨站点品牌 = 全球化玩家（供应链 + 品牌力双强）
- 优先研究这些品牌的产品线 + 国际化定价

---

## 四、各站点品牌集中度（按品牌总销量 Top 5）
{bs_brand_concentration(rows)}

**洞察方向**：
- 头部品牌占总销量比重高 = 品牌集中（红海，新进入者难）
- 多 ASIN 的品牌 = 产品线丰富（标杆）

---

## 五、价格带分布
{bs_price_band_distribution(rows)}

**洞察方向**：
- 主流价格带 = 大众接受度最高（用户期望价位）
- 高价格带集中 = 高端化市场（日/英/德）
- 低价带集中 = 性价比驱动市场（印度/墨西哥）

---

## 六、卖家集中度
{bs_seller_concentration(rows)}

**洞察方向**：
- 同一卖家多个 Top ASIN = 该卖家主导该站点
- Amazon 自己占多数 = Amazon Basics 主导品类

---

## 七、各站点类目覆盖
{bs_category_breakdown(rows)}

**洞察方向**：
- 不同站点的类目结构差异 = 当地消费偏好
- 同一品类在不同站点的销量差 = 优先扩张目标

---

## 八、行动建议（模板）

| 角色 | 建议（根据上方数据填写）|
|---|---|
| **跨境新手** | _（优先跨站点 ASIN 没覆盖的市场；找各站点 Top 类目的差异化机会）_ |
| **成熟品牌** | _（看跨站点品牌的 ASIN 矩阵，找产品线空白）_ |
| **PPC 投手** | _（Top 10 ASIN 的关键词值得埋词）_ |

---

## 报告复现命令

```bash
# Step 1: 拉取每个站点的 Best Seller 数据
python <skill>/scripts/sorftime_rpa.py scrape --section bestseller --station US,JP,GB \\
    --out <out-dir>/bestseller_by_station.csv

# Step 2: 生成报告
python <skill>/scripts/sorftime_rpa.py analyze --section bestseller \\
    --input <out-dir>/bestseller_by_station.csv \\
    --out-md <report>.md
```

`<skill>` = `.claude/skills/sorftime-rpa` for project install.
"""
    _write(out_md, report)


# ---------------------------------------------------------------------------
# product
# ---------------------------------------------------------------------------

def pr_top_per_station(rows, n=10):
    by_station = defaultdict(list)
    for r in rows:
        by_station[r.get("station", "?")].append(r)
    lines = []
    for st, items in by_station.items():
        items.sort(key=lambda r: _pr_safe_int(r.get("page_sale_count")), reverse=True)
        st_name = items[0].get("station_name", "") if items else ""
        lines.append(f"\n### {st} ({st_name})")
        lines.append("\n| # | ASIN | 标题 | 品牌 | 月销量 | 价格 | 评分 | 评论 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for i, it in enumerate(items[:n], 1):
            title = (it.get("name") or "")[:50].replace("|", "/")
            lines.append(
                f"| {i} | {it.get('asin','')} | {title} | {it.get('brand','')} | "
                f"{_pr_safe_int(it.get('page_sale_count')):,} | ${_pr_safe_float(it.get('price')):.2f} | "
                f"{_pr_safe_float(it.get('score')):.1f} | {_pr_safe_int(it.get('comment_count')):,} |"
            )
    return "\n".join(lines)


def pr_cross_station_asins(rows):
    by_station = defaultdict(set)
    for r in rows:
        asin = r.get("asin", "")
        if asin:
            by_station[r.get("station", "?")].add(asin)
    if len(by_station) < 2:
        return "_（仅一个站点，无法跨站对比）_"
    all_asins = Counter()
    for st, asins in by_station.items():
        for a in asins:
            all_asins[a] += 1
    repeats = [(a, c) for a, c in all_asins.items() if c >= 2]
    repeats.sort(key=lambda x: -x[1])
    if not repeats:
        return "_（无 ASIN 同时出现在多站点）_"
    lines = ["| ASIN | 进入站点数 | 站点列表 |", "|---|---|---|"]
    for asin, _ in repeats[:20]:
        sts = [s for s, asins in by_station.items() if asin in asins]
        lines.append(f"| {asin} | {len(sts)} | {', '.join(sorted(sts))} |")
    return "\n".join(lines)


def pr_brand_concentration(rows):
    by_station = defaultdict(lambda: defaultdict(lambda: {"sales": 0, "products": 0}))
    for r in rows:
        st = r.get("station", "?")
        brand = (r.get("brand") or "").strip()
        if not brand:
            continue
        by_station[st][brand]["sales"] += _pr_safe_int(r.get("page_sale_count"))
        by_station[st][brand]["products"] += 1
    lines = ["| 站点 | Top 5 品牌 (产品数 / 总月销量) |", "|---|---|"]
    for st, brands in by_station.items():
        top = sorted(brands.items(), key=lambda x: -x[1]["sales"])[:5]
        cells = [f"{b}({v['products']}/{v['sales']:,})" for b, v in top]
        lines.append(f"| {st} | {', '.join(cells)} |")
    return "\n".join(lines)


def pr_price_band_distribution(rows):
    bands = [(0, 15), (15, 30), (30, 50), (50, 100), (100, 200), (200, float("inf"))]
    labels = ["<$15", "$15-30", "$30-50", "$50-100", "$100-200", "$200+"]
    by_station = defaultdict(lambda: defaultdict(int))
    for r in rows:
        st = r.get("station", "?")
        price = _pr_safe_float(r.get("price"))
        for (lo, hi), label in zip(bands, labels):
            if lo <= price < hi:
                by_station[st][label] += 1
                break
    if not by_station:
        return "_（无价格数据）_"
    header = "| 站点 | " + " | ".join(labels) + " |"
    sep = "|---|" + "---|" * len(labels)
    lines = [header, sep]
    for st, dist in by_station.items():
        row = [st] + [str(dist.get(l, 0)) for l in labels]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def analyze_product(path, out_md):
    rows = _dedupe_station_asin(load_rows(path))
    if not rows:
        raise SystemExit(f"no rows in {path}")

    station_count = len({r.get("station") for r in rows})

    report = f"""# sorftime 多站点选品对比报告

**抓取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')} | **样本量**: {len(rows)} 条 ASIN | **站点数**: {station_count} | **数据源**: `{path}`

> sorftime 免费会员每站点仅暴露约 20 个 ASIN 的完整字段（ASIN/Name/Brand）；其余行 ASIN 显示为 `--`。本报告基于此 ~20 个未遮蔽 ASIN。

---

## 一、各站点 Top 10 商品（按月销量）

{pr_top_per_station(rows, 10)}

**核心洞察**: _（每个站点的头部 ASIN = 该市场的"主战场"；不同站点的差异 = 本地化竞争格局）_

---

## 二、跨站点重复 ASIN

{pr_cross_station_asins(rows)}

**洞察方向**：
- 多站点出现的 ASIN = 全球热销品
- 这些 ASIN 没覆盖的站点 = 蓝海机会

---

## 三、各站点品牌集中度

{pr_brand_concentration(rows)}

---

## 四、价格带分布

{pr_price_band_distribution(rows)}

---

## 五、行动建议（模板）

| 角色 | 建议 |
|---|---|
| **跨境新手** | _（优先跨站 ASIN 未覆盖的市场；价格带分析找差异化空间）_ |
| **成熟品牌** | _（看跨站品牌的 ASIN 矩阵）_ |

---

## 报告复现命令

```bash
python <skill>/scripts/sorftime_rpa.py scrape --section product --station US,JP,GB \\
    --out <out-dir>/products_by_station.csv
python <skill>/scripts/sorftime_rpa.py analyze --section product \\
    --input <out-dir>/products_by_station.csv \\
    --out-md <report>.md
```

`<skill>` = `.claude/skills/sorftime-rpa` for project install.
"""
    _write(out_md, report)


# ---------------------------------------------------------------------------
# keyword
# ---------------------------------------------------------------------------

def analyze_keyword(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("error: empty CSV", file=sys.stderr)
        sys.exit(2)

    by_station = defaultdict(list)
    for r in rows:
        st = r.get("station", "?")
        by_station[st].append(r)

    stations = sorted(by_station.keys())
    station_name = {}
    for r in rows:
        if r.get("station") and r.get("station_name"):
            station_name[r["station"]] = r["station_name"]

    station_stats = []
    for st in stations:
        items = by_station[st]
        cpcs = [_kw_to_float(r.get("cpc_storm")) for r in items]
        cpcs = [c for c in cpcs if c is not None]
        growths = [_kw_to_float(r.get("growth_3m")) for r in items]
        growths = [g for g in growths if g is not None]
        comp = [_kw_to_float(r.get("competitor_count")) for r in items]
        comp = [c for c in comp if c is not None]
        prices = [_kw_to_float(r.get("avg_price")) for r in items]
        prices = [p for p in prices if p is not None]
        station_stats.append({
            "station": st,
            "station_name": station_name.get(st, ""),
            "n": len(items),
            "avg_cpc": sum(cpcs)/len(cpcs) if cpcs else 0,
            "max_cpc": max(cpcs) if cpcs else 0,
            "avg_growth_3m": sum(growths)/len(growths) if growths else 0,
            "max_growth_3m": max(growths) if growths else 0,
            "avg_competitors": sum(comp)/len(comp) if comp else 0,
            "avg_price": sum(prices)/len(prices) if prices else 0,
        })

    all_with_cpc = [r for r in rows if _kw_to_float(r.get("cpc_storm")) is not None]
    top_cpc = sorted(all_with_cpc, key=lambda r: -_kw_to_float(r.get("cpc_storm")))[:15]

    all_with_g = [r for r in rows if _kw_to_float(r.get("growth_3m")) is not None]
    top_growth = sorted(all_with_g, key=lambda r: -_kw_to_float(r.get("growth_3m")))[:15]

    all_with_comp = [r for r in rows if _kw_to_float(r.get("competitor_count")) is not None]
    top_comp = sorted(all_with_comp, key=lambda r: -_kw_to_float(r.get("competitor_count")))[:15]

    name_to_stations = defaultdict(list)
    for r in rows:
        n = r.get("name", "").strip().lower()
        if n:
            name_to_stations[n].append(r)
    cross_station = [(n, items) for n, items in name_to_stations.items()
                     if len({r.get("station") for r in items}) >= 2]
    cross_station.sort(key=lambda x: -len(x[1]))

    today = datetime.now().strftime('%Y-%m-%d')
    lines = []
    lines.append(f"# sorftime 多站点热门关键词趋势报告")
    lines.append("")
    lines.append(f"> 自动生成。读取 `scrape --section keyword` 的 per-keyword CSV。")
    lines.append("")
    lines.append(f"**生成时间**: {today} | "
                 f"**站点数**: {len(stations)} | "
                 f"**关键词总数**: {len(rows)} | "
                 f"**每站**: 20 个热门词")
    lines.append("")
    lines.append("> 选关键词 page 默认加载 20 个该站点的热门词，"
                 f"无需类目选择。详细架构见 SKILL.md。")
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 一、各站点概览")
    lines.append("")
    lines.append("| 站点 | 站名 | 关键词数 | 平均 CPC | 最高 CPC | 平均 3 月增长 | 最高 3 月增长 | 平均竞品数 | 均价 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for s in station_stats:
        lines.append(
            f"| {s['station']} | {s['station_name']} | {s['n']} | "
            f"${s['avg_cpc']:.2f} | ${s['max_cpc']:.2f} | "
            f"{s['avg_growth_3m']:+.1f}% | {s['max_growth_3m']:+.1f}% | "
            f"{s['avg_competitors']:,.0f} | ${s['avg_price']:.0f} |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 二、全站 CPC Top 15（最贵关键词）")
    lines.append("")
    lines.append("| 站点 | 关键词 | 排名 | 平均价 | 平均分 | 竞品数 | 3 月增长 | CPC Storm |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in top_cpc:
        lines.append(
            f"| {r.get('station','')} | {r.get('name','')} | "
            f"{r.get('rank','')} | ${r.get('avg_price','')} | "
            f"{r.get('avg_score','')} | {r.get('competitor_count','')} | "
            f"{r.get('growth_3m','')}% | ${r.get('cpc_storm','')} |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 三、全站 3 月增长 Top 15（最热门）")
    lines.append("")
    lines.append("| 站点 | 关键词 | 3 月增长 | 6 月增长 | 12 月增长 | 竞品数 | 品牌数 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in top_growth:
        lines.append(
            f"| {r.get('station','')} | {r.get('name','')} | "
            f"{r.get('growth_3m','')}% | {r.get('growth_6m','')}% | "
            f"{r.get('growth_12m','')}% | {r.get('competitor_count','')} | "
            f"{r.get('brand_count','')} |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 四、全站竞品数 Top 15（红海）")
    lines.append("")
    lines.append("| 站点 | 关键词 | 竞品数 | 品牌数 | 平均价 | 均价增长率 3 月 |")
    lines.append("|---|---|---|---|---|---|")
    for r in top_comp:
        lines.append(
            f"| {r.get('station','')} | {r.get('name','')} | "
            f"{r.get('competitor_count','')} | {r.get('brand_count','')} | "
            f"${r.get('avg_price','')} | {r.get('growth_3m','')}% |"
        )
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 五、跨站点共现关键词（同时在多站热门）")
    lines.append("")
    if cross_station:
        lines.append(f"共 **{len(cross_station)}** 个关键词在 2+ 站点同时出现：")
        lines.append("")
        lines.append("| 关键词 | 出现站点数 | 站点列表 |")
        lines.append("|---|---|---|")
        for name, items in cross_station[:30]:
            sts = sorted({r.get("station", "?") for r in items})
            lines.append(f"| {name} | {len(sts)} | {', '.join(sts)} |")
    else:
        lines.append("_无跨站点共现词_")
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 六、各站点 Top 5（按竞品数）")
    lines.append("")
    for st in stations:
        items = by_station[st]
        items_sorted = sorted(
            [r for r in items if _kw_to_float(r.get("competitor_count")) is not None],
            key=lambda r: -_kw_to_float(r.get("competitor_count"))
        )[:5]
        if not items_sorted:
            continue
        sname = station_name.get(st, st)
        lines.append(f"### {st} {sname}")
        lines.append("")
        lines.append("| 排名 | 关键词 | 竞品数 | 品牌数 | 平均价 | CPC Storm | 3 月增长 |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in items_sorted:
            lines.append(
                f"| {r.get('rank','')} | {r.get('name','')} | "
                f"{r.get('competitor_count','')} | {r.get('brand_count','')} | "
                f"${r.get('avg_price','')} | ${r.get('cpc_storm','')} | "
                f"{r.get('growth_3m','')}% |"
            )
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## 七、数据说明")
    lines.append("")
    lines.append("- **数据源**: `/home/choosekeyword` 页面的 `keywordData.listData` (20 个默认热门词)")
    lines.append("- **每站 20 条**: 默认页面大小，分类页面可显示更多")
    lines.append("- **刷新周期**: sorftime 通常每周更新一次（每周一批次）")
    lines.append("- **不需选类目**: 这是与 brand/seller 页面的关键区别 — keyword 默认就加载")
    lines.append("- **完整字段**: 见抓取的原始 CSV（24+ 列）")
    lines.append("")

    _write(out_md, "\n".join(lines))


# ---------------------------------------------------------------------------
# market
# ---------------------------------------------------------------------------

def mk_station_summary(rows):
    by_st = defaultdict(int)
    sale_sum = defaultdict(float)
    brand_sum = defaultdict(int)
    fba_sum = defaultdict(float)
    for r in rows:
        st = r.get("station", "?")
        by_st[st] += 1
        sale_sum[st] += _mk_safe_float(r.get("SaleCount"))
        brand_sum[st] += int(_mk_safe_float(r.get("BrandCount")))
        fba_sum[st] += _mk_safe_float(r.get("AmzFbaRate"))
    if not by_st:
        return "_No rows_"
    lines = ["| Station | Categories | Brand Sum | Sale Sum | FBA Avg % |",
             "|---|---|---|---|---|"]
    for st in sorted(by_st.keys()):
        n = by_st[st]
        fba_avg = fba_sum[st] / n if n else 0
        lines.append(f"| {st} | {n} | {brand_sum[st]:,} | {sale_sum[st]:,.0f} | {fba_avg:.1f} |")
    return "\n".join(lines)


def mk_top_per_station(rows, n=10):
    sections = []
    by_station = defaultdict(list)
    for r in rows:
        by_station[r["station"]].append(r)
    for st in sorted(by_station.keys()):
        items = sorted(by_station[st], key=lambda r: -_mk_safe_float(r.get("SaleCount")))
        top = items[:n]
        if not top:
            continue
        lines = [f"### {st} — Top {len(top)} (按 SaleCount)",
                 "",
                 "| # | Category | Sale | Brand | Price($) | FBA% | Score |",
                 "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(top, 1):
            lines.append(
                f"| {i} | {(r.get('Name','') or '')[:30]} | "
                f"{int(_mk_safe_float(r.get('SaleCount'))):,} | "
                f"{int(_mk_safe_float(r.get('BrandCount'))):,} | "
                f"{_mk_safe_float(r.get('AveragePrice')):.2f} | "
                f"{_mk_safe_float(r.get('AmzFbaRate')):.1f} | "
                f"{_mk_safe_float(r.get('SorfTimeNumber')):.1f} |"
            )
        sections.append("\n".join(lines))
    return "\n\n".join(sections) if sections else "_No data_"


def mk_cross_station_categories(rows, min_stations=2):
    by_name = defaultdict(set)
    for r in rows:
        nm = (r.get("Name") or "").strip()
        if not nm:
            continue
        by_name[nm].add(r["station"])
    recurring = [(n, sts) for n, sts in by_name.items() if len(sts) >= min_stations]
    if not recurring:
        return "_No category appears in multiple stations_"
    recurring.sort(key=lambda x: -len(x[1]))
    lines = [f"### 跨站点出现 ≥ {min_stations} 次的类目（按出现站数）",
             "",
             "| Category | Stations | Count |",
             "|---|---|---|"]
    for nm, sts in recurring[:30]:
        lines.append(f"| {nm[:40]} | {', '.join(sorted(sts))} | {len(sts)} |")
    return "\n".join(lines)


def mk_cross_station_sale_compare(rows, top_n=15):
    by_name = defaultdict(dict)
    for r in rows:
        nm = (r.get("Name") or "").strip()
        if not nm:
            continue
        by_name[nm][r["station"]] = _mk_safe_float(r.get("SaleCount"))
    recurring = {n: sts for n, sts in by_name.items() if len(sts) >= 3}
    if not recurring:
        return "_No category with ≥3 stations_"
    sorted_cats = sorted(recurring.keys(),
                         key=lambda n: -max(recurring[n].values()))[:top_n]
    stations = sorted({s for sts in recurring.values() for s in sts.keys()})
    lines = [f"### Top 跨站类目销量对比 (SaleCount，按 max)",
             "",
             "| Category | " + " | ".join(stations) + " |",
             "|" + "---|" * (len(stations) + 1)]
    for nm in sorted_cats:
        row = [nm[:30]]
        for st in stations:
            v = recurring[nm].get(st, 0)
            row.append(f"{int(v):,}" if v else "—")
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def mk_china_seller_breakdown(rows):
    sections = []
    by_station = defaultdict(list)
    for r in rows:
        by_station[r["station"]].append(r)
    for st in sorted(by_station.keys()):
        items = by_station[st]
        cn_sellers = [r for r in items if _mk_safe_float(r.get("SolderNumberCN")) > 0]
        if not cn_sellers:
            continue
        cn_count = len(cn_sellers)
        cn_rate_sum = sum(_mk_safe_float(r.get("SolderRateCN")) for r in items) / len(items)
        cn_sale_sum = sum(_mk_safe_float(r.get("SolderSaleCountRateCN")) for r in items) / len(items)
        sections.append(f"| {st} | {cn_count}/{len(items)} | {cn_rate_sum:.1f}% | {cn_sale_sum:.1f}% |")
    if not sections:
        return "_No CN seller data_"
    header = "| Station | CN Categories | CN Rate Avg | CN Sale Rate Avg |\n|---|---|---|---|"
    return header + "\n" + "\n".join(sections)


def mk_amz_fba_breakdown(rows):
    sections = []
    by_station = defaultdict(list)
    for r in rows:
        by_station[r["station"]].append(r)
    for st in sorted(by_station.keys()):
        items = by_station[st]
        fba_avg = sum(_mk_safe_float(r.get("AmzFbaRate")) for r in items) / len(items)
        ebc_avg = sum(_mk_safe_float(r.get("EbcRate")) for r in items) / len(items)
        fbm_sum = sum(_mk_safe_float(r.get("FBMCount")) for r in items)
        haul = sum(1 for r in items if str(r.get("AmazonHaul", "")).lower() in ("true", "1", "yes"))
        sections.append(f"| {st} | {fba_avg:.1f}% | {ebc_avg:.1f}% | {int(fbm_sum):,} | {haul} |")
    if not sections:
        return "_No FBA data_"
    header = "| Station | FBA Avg | EBC Avg | FBM Sum | AmazonHaul Cat |\n|---|---|---|---|---|"
    return header + "\n" + "\n".join(sections)


def mk_profit_tariff_breakdown(rows):
    sections = []
    by_station = defaultdict(list)
    for r in rows:
        by_station[r["station"]].append(r)
    for st in sorted(by_station.keys()):
        items = by_station[st]
        gpm_avg = sum(_mk_safe_float(r.get("GrossProfitMargin")) for r in items) / len(items)
        tariff_avg = sum(_mk_safe_float(r.get("TariffValueNum")) for r in items) / len(items)
        cpc_avg = sum(_mk_safe_float(r.get("CPCAvgPrice")) for r in items) / len(items)
        add_rate = sum(_mk_safe_float(r.get("AddRate")) for r in items) / len(items)
        sections.append(f"| {st} | {gpm_avg:.1f}% | {tariff_avg:.1f}% | {cpc_avg:.2f} | {add_rate:.1f}% |")
    if not sections:
        return "_No profit data_"
    header = "| Station | GrossProfit | Tariff | CPC Avg | AddRate |\n|---|---|---|---|---|"
    return header + "\n" + "\n".join(sections)


def mk_new_product_trend(rows):
    sections = []
    by_station = defaultdict(list)
    for r in rows:
        by_station[r["station"]].append(r)
    for st in sorted(by_station.keys()):
        items = by_station[st]
        np_avg = sum(_mk_safe_float(r.get("NewProductCount")) for r in items) / len(items)
        ns_avg = sum(_mk_safe_float(r.get("NewSalesVolumeRate")) for r in items) / len(items)
        opc_avg = sum(_mk_safe_float(r.get("OneMonthProductCount")) for r in items) / len(items)
        tpc_avg = sum(_mk_safe_float(r.get("ThreeMonthProductCount")) for r in items) / len(items)
        spc_avg = sum(_mk_safe_float(r.get("SixMonthProductCount")) for r in items) / len(items)
        sections.append(
            f"| {st} | {np_avg:.0f} | {ns_avg:.1f}% | {opc_avg:.0f} | {tpc_avg:.0f} | {spc_avg:.0f} |"
        )
    if not sections:
        return "_No new product data_"
    header = "| Station | NewCat Avg | NewSale% | 1M Prod | 3M Prod | 6M Prod |\n|---|---|---|---|---|---|"
    return header + "\n" + "\n".join(sections)


def analyze_market(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("no rows loaded", file=sys.stderr)
        sys.exit(1)
    stations = sorted({r["station"] for r in rows})
    sample = len(rows)
    fields_per_row = len(rows[0].keys()) if rows else 0
    n_stations = len(stations)

    report = f"""# sorftime 多站点选市场综合报告（251 字段全维度）

> Auto-generated by `analyze.py` for rich market data.
> 数据源：sorftime `/home/choosemarketblock` 的 `marketBoard.items`（20 类目/站，{fields_per_row} 字段/类目）。

**抓取时间**: {datetime.now().strftime('%Y-%m-%d')} |
**样本量**: {sample} 条类目行 | **站点数**: {n_stations} |
**站点列表**: {", ".join(stations) or "无"}

> 这是 4 个 sub-modes 中的 `multi`（多维度选市场）模式，14 站点部分覆盖。
> 完整 80 条/站需要 4 个 sub-mode 都跑（multi/buyer/new/lowprice）。

---

## 一、站点汇总（按品牌、销量、FBA 比例）

{mk_station_summary(rows)}

---

## 二、各站点 Top 10 销量类目

{mk_top_per_station(rows, 10)}

---

## 三、跨站点重复类目

{mk_cross_station_categories(rows, min_stations=2)}

---

## 四、跨站类目销量对比 (Top 15)

{mk_cross_station_sale_compare(rows, top_n=15)}

---

## 五、中国卖家密度

{mk_china_seller_breakdown(rows)}

---

## 六、AMZ FBA / EBC / FBM 分布

{mk_amz_fba_breakdown(rows)}

---

## 七、利润/关税/CPC 概况

{mk_profit_tariff_breakdown(rows)}

---

## 八、新品增长趋势

{mk_new_product_trend(rows)}

---

## 九、行动建议（模板）

| 角色 | 建议 |
|---|---|
| **跨境新手** | 选 FBA 占比 >70% 且 中国卖家比例 <30% 的市场（低竞争、平台扶持） |
| **成熟品牌** | 跨站重复类目中：先看 max(SaleCount) 高的站做主战场，再覆盖 30% 以下的次战场 |
| **新卖家** | 找 NewProductCount 高 + GrossProfitMargin 高的类目（新品有机会 + 利润空间大） |
| **关税敏感** | 避开 TariffValueNum 高的类目（特别是 DE/FR/IT/ES），优先 AE/SA/JP 低关税区 |

---

## 报告复现命令

```bash
python <skill>/scripts/sorftime_rpa.py scrape --section market \\
    --station US,GB,DE,FR,IN,CA,JP,ES,IT,MX,AE,AU,BR,SA \\
    --out data/markets_14sites.csv
python <skill>/scripts/sorftime_rpa.py analyze --section market \\
    --input data/markets_14sites.csv \\
    --out-md reports/markets_14sites.md
```

`<skill>` = `.claude/skills/sorftime-rpa` for project install.

**数据说明**：

- 每条类目有 246 字段（CSV 总 251 列含 station/site_id/sub_mode 元数据）
- 字段涵盖：价格/销量/品牌/卖家/评论/星级/FBA/低价商品/关税/利润/CPC/趋势/竞争/中国卖家比例等
- 失败站：部分站点可能因登录态或地理限制返回 0 数据（`itemsLen: 0`）。通常 IN/CA/MX/AU/SA 较常见。
"""
    _write(out_md, report)


# ---------------------------------------------------------------------------
# brand / seller — original diagnostic-era state reports (verbatim)
# ---------------------------------------------------------------------------

def _state_report(path, out_md, kind):
    rows = load_rows(path)
    stations = sorted({r["station"] for r in rows if r.get("station")})

    by_station_lines = ["| Station | VM | Loading | Rows | Total | Cols | Screen Select |",
                        "|---|---|---|---|---|---|---|"]
    for r in rows:
        ss = (r.get("screen_select") or "")[:40]
        by_station_lines.append(
            f"| {r.get('station','')} | {r.get('vm_found','')} | "
            f"{r.get('loading','')} | {r.get('table_data_len',0)} | "
            f"{r.get('table_total_count',0)} | {r.get('column_count',0)} | "
            f"`{ss}` |"
        )

    populated = [r for r in rows if int(r.get("table_data_len", 0) or 0) > 0]
    unpopulated = [r for r in rows if int(r.get("table_data_len", 0) or 0) == 0]
    cols_sample = rows[0].get("column_props", "") if rows else ""

    if kind == "brand":
        title = "品牌"
        fetch_note = ("> sorftime 选品牌 (`/home/choosebrand`) 复用 keyword 页面的 side-Keyword VM，\n"
                      "> 但使用品牌专用列模式（11 列：Name, TopTypeName, SaleCount, AveragePrice,\n"
                      "> NewProductSaleCount, ProductCount, AvgComentCount, AvgScore,\n"
                      "> SaleCountPrevThree, BusySeason, CyclicalMarket）。\n"
                      "> 与 keyword 页面一样，需要先手动选类目才能填充数据。")
        redo_cmd = "fetch_brands.py"
    else:
        title = "卖家"
        fetch_note = ("> sorftime 选卖家 (`/home/chooseseller`) 复用 keyword/brand 页面的 side-Keyword VM，\n"
                      "> 列模式与 brand 相同（11 列：Name, TopTypeName, SaleCount, AveragePrice,\n"
                      "> NewProductSaleCount, ProductCount, AvgComentCount, AvgScore,\n"
                      "> SaleCountPrevThree, BusySeason, CyclicalMarket）。\n"
                      "> 同样需要先手动选类目才能填充数据。")
        redo_cmd = "fetch_sellers.py"

    report = f"""# sorftime 多站点{title}页面状态报告

> Auto-generated by `analyze.py`. Diagnostic report —
> 选{title} page requires category dialog interaction to populate data.

**抓取时间**: {datetime.now().strftime('%Y-%m-%d')} |
**站点数**: {len(stations)} |
**有数据站点**: {len(populated)} / {len(rows)}

{fetch_note}

**列模式**: `{cols_sample}`

---

## 一、各站点 VM 状态

{chr(10).join(by_station_lines)}

---

## 二、已填充数据站点

"""
    if populated:
        report += "| Station | Rows | Total | Sample |\n|---|---|---|---|\n"
        for r in populated:
            sample = (r.get("sample_row_json") or "")[:80]
            report += f"| {r['station']} | {r['table_data_len']} | {r['table_total_count']} | `{sample}` |\n"
    else:
        report += "_无站点有数据 — 所有站点均需手动选择类目_\n"

    report += f"""

---

## 三、未填充数据站点

"""
    if unpopulated:
        report += "| Station | VM Found | Reason |\n|---|---|---|\n"
        for r in unpopulated:
            reason = "VM not found" if r.get("vm_found") != "True" else "需手动开「类目」对话框"
            report += f"| {r.get('station','')} | {r.get('vm_found','')} | {reason} |\n"
    else:
        report += "_所有站点均已填充数据_\n"

    report += f"""

---

## 四、行动建议

| 场景 | 操作 |
|---|---|
| **本脚本捕获到数据** | 在浏览器同会话中，本站点的「类目」已选 — 可在 CSV 中查看 {title} rows |
| **本脚本未捕获数据** | 在 sorftime 页面手动打开「类目」对话框 → 选类目 → 重跑 `{redo_cmd}`（旧技能）或 `scrape --section {kind}` |

---

## 报告复现命令

```bash
python <skill>/scripts/sorftime_rpa.py scrape --section {kind} --station US,JP,GB \\
    --out <out-dir>/{kind}_state.csv
python <skill>/scripts/sorftime_rpa.py analyze --section {kind} \\
    --input <out-dir>/{kind}_state.csv \\
    --out-md <report>.md
```

`<skill>` = `.claude/skills/sorftime-rpa` for project install.
"""
    _write(out_md, report)


def analyze_brand(path, out_md):
    _state_report(path, out_md, "brand")


def analyze_seller(path, out_md):
    _state_report(path, out_md, "seller")


# ---------------------------------------------------------------------------
# checkproduct
# ---------------------------------------------------------------------------

CP_TEMPLATE = """# sorftime-checkproduct 跨站点对比报告

## 查询概览
- **ASIN 数量**: {asin_count}
- **站点数量**: {station_count}
- **数据时间**: {report_time}

## 跨站点对比

{cross_station_table}

## 各站点详情

{station_details}

## 价格对比

{price_comparison}

## 评价与星级对比

{review_comparison}

---
*报告生成时间: {report_time}*"""


def cp_cross_station_table(rows):
    by_asin = {}
    for r in rows:
        asin = r.get("asin", "")
        if not asin:
            continue
        by_asin.setdefault(asin, []).append(r)

    multi = {a: rs for a, rs in by_asin.items() if len(rs) > 1}
    if not multi:
        return "没有跨站点的 ASIN。\n"

    lines = []
    for asin, rs in sorted(multi.items()):
        title = rs[0].get("title", "")[:60]
        lines.append(f"\n### {asin} — {title}")
        header = "| 站点 | 月销量 | 年销量 | 价格 | 评分 | 评价数 | 品牌 | 上架时间 |"
        sep = "|------|--------|--------|------|------|--------|------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('station', '')} "
                f"| {r.get('month_sales', '')} "
                f"| {r.get('year_sales', '')} "
                f"| {r.get('price', '')} "
                f"| {r.get('rating', '')} "
                f"| {r.get('reviews', '')} "
                f"| {r.get('brand', '')} "
                f"| {r.get('listing_date', '')} |"
            )
    return "\n".join(lines)


def cp_station_details(rows):
    by_station = {}
    for r in rows:
        by_station.setdefault(r.get("station", "?"), []).append(r)

    lines = []
    for station, rs in sorted(by_station.items()):
        lines.append(f"\n### {station} ({len(rs)} ASINs)\n")
        header = "| ASIN | 月销量 | 年销量 | ASIN月销 | 价格 | 评分 | 评价数 | 品牌 | 上架时间 |"
        sep = "|------|--------|--------|----------|------|------|--------|------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('asin', '')} "
                f"| {r.get('month_sales', '')} "
                f"| {r.get('year_sales', '')} "
                f"| {r.get('asin_month_sales', '')} "
                f"| {r.get('price', '')} "
                f"| {r.get('rating', '')} "
                f"| {r.get('reviews', '')} "
                f"| {r.get('brand', '')} "
                f"| {r.get('listing_date', '')} |"
            )
    return "\n".join(lines)


def cp_price_comparison(rows):
    lines = ["| ASIN | 站点 | 价格 | 卖家类型 | 物流方式 |"]
    sep = "|------|------|------|----------|----------|"
    lines.append(sep)
    for r in sorted(rows, key=lambda x: (x.get("asin", ""), x.get("station", ""))):
        lines.append(
            f"| {r.get('asin', '')} "
            f"| {r.get('station', '')} "
            f"| {r.get('price', '')} "
            f"| {r.get('seller_type', '')} "
            f"| {r.get('ship_method', '')} |"
        )
    return "\n".join(lines)


def cp_review_comparison(rows):
    lines = ["| ASIN | 站点 | 评分 | 评价数 | 月销量 |"]
    sep = "|------|------|------|--------|--------|"
    lines.append(sep)
    for r in sorted(rows, key=lambda x: (x.get("asin", ""), x.get("station", ""))):
        lines.append(
            f"| {r.get('asin', '')} "
            f"| {r.get('station', '')} "
            f"| {r.get('rating', '')} "
            f"| {r.get('reviews', '')} "
            f"| {r.get('month_sales', '')} |"
        )
    return "\n".join(lines)


def analyze_checkproduct(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("No data to analyze.")
        return

    asin_set = set(r.get("asin", "") for r in rows if r.get("asin"))
    station_set = set(r.get("station", "") for r in rows)

    report = CP_TEMPLATE.format(
        asin_count=len(asin_set),
        station_count=len(station_set),
        report_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        cross_station_table=cp_cross_station_table(rows),
        station_details=cp_station_details(rows),
        price_comparison=cp_price_comparison(rows),
        review_comparison=cp_review_comparison(rows),
    )
    _write(out_md, report)


# ---------------------------------------------------------------------------
# checkbrand
# ---------------------------------------------------------------------------

CB_TEMPLATE = """# sorftime-checkbrand 跨站点对比报告

## 查询概览
- **查询数量**: {query_count}
- **站点数量**: {station_count}
- **查询模式**: {query_mode}
- **数据时间**: {report_time}

## 品牌概要

{brand_summary}

## 跨站点品牌对比

{cross_station_table}

## 各站点详情

{station_details}

## 品牌指标对比

{metrics_comparison}

---
*报告生成时间: {report_time}*"""


def cb_brand_summary(rows):
    brands = set(r.get("brand", "") for r in rows if r.get("brand"))
    stations = set(r.get("station", "") for r in rows)
    total_products = sum(int(r.get("total_products", "0").replace(",", "") or "0") for r in rows)
    total_sellers = sum(int(r.get("total_sellers", "0").replace(",", "") or "0") for r in rows)

    lines = [
        f"- **品牌数**: {len(brands)}",
        f"- **站点数**: {len(stations)}",
        f"- **总产品数**: {total_products:,}",
        f"- **总卖家数**: {total_sellers:,}",
    ]
    return "\n".join(lines)


def cb_cross_station_table(rows):
    by_brand = {}
    for r in rows:
        brand = r.get("brand", "")
        if not brand:
            continue
        by_brand.setdefault(brand, []).append(r)

    multi = {b: rs for b, rs in by_brand.items() if len(set(r.get("station", "") for r in rs)) > 1}
    if not multi:
        return "没有跨站点的品牌。\n"

    lines = []
    for brand, rs in sorted(multi.items()):
        lines.append(f"\n### {brand}")
        header = "| 站点 | 查询词 | 总产品数 | 总卖家数 | Top100产品 | Top100新品 | 月销量和 | 均价 | 平均评价 |"
        sep = "|------|--------|----------|----------|------------|------------|----------|------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('station', '')} "
                f"| {r.get('query', '')} "
                f"| {r.get('total_products', '')} "
                f"| {r.get('total_sellers', '')} "
                f"| {r.get('top100_products', '')} "
                f"| {r.get('top100_new_products', '')} "
                f"| {r.get('monthly_sales_sum', '')} "
                f"| {r.get('avg_price', '')} "
                f"| {r.get('avg_reviews', '')} |"
            )
    return "\n".join(lines)


def cb_station_details(rows):
    by_station = {}
    for r in rows:
        by_station.setdefault(r.get("station", "?"), []).append(r)

    lines = []
    for station, rs in sorted(by_station.items()):
        lines.append(f"\n### {station} ({len(rs)} brands)\n")
        header = "| 品牌 | 查询词 | 模式 | 总产品数 | 总卖家数 | Top100产品 | Top100新品 | 月销量和 | 平均价格 |"
        sep = "|------|--------|------|----------|----------|------------|------------|----------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('brand', '')} "
                f"| {r.get('query', '')} "
                f"| {r.get('mode', '')} "
                f"| {r.get('total_products', '')} "
                f"| {r.get('total_sellers', '')} "
                f"| {r.get('top100_products', '')} "
                f"| {r.get('top100_new_products', '')} "
                f"| {r.get('monthly_sales_sum', '')} "
                f"| {r.get('avg_price', '')} |"
            )
    return "\n".join(lines)


def cb_metrics_comparison(rows):
    lines = ["| 站点 | 品牌 | 产品数占比 | Top100产品数 | Top100新品数 | 月销量和 | 月销额和 | 头部产品占比 |"]
    sep = "|------|------|------------|-------------|-------------|----------|----------|-------------|"
    lines.append(sep)
    for r in sorted(rows, key=lambda x: (x.get("station", ""), x.get("brand", ""))):
        lines.append(
            f"| {r.get('station', '')} "
            f"| {r.get('brand', '')} "
            f"| {r.get('product_count_ratio', '')} "
            f"| {r.get('top100_products', '')} "
            f"| {r.get('top100_new_products', '')} "
            f"| {r.get('monthly_sales_sum', '')} "
            f"| {r.get('monthly_sales_amount_sum', '')} "
            f"| {r.get('head_product_sales_ratio', '')} |"
        )
    return "\n".join(lines)


def analyze_checkbrand(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("No data to analyze.")
        return

    query_set = set(r.get("query", "") for r in rows if r.get("query"))
    station_set = set(r.get("station", "") for r in rows)
    modes = set(r.get("mode", "") for r in rows if r.get("mode"))

    report = CB_TEMPLATE.format(
        query_count=len(query_set),
        station_count=len(station_set),
        query_mode=", ".join(sorted(modes)) if modes else "N/A",
        report_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        brand_summary=cb_brand_summary(rows),
        cross_station_table=cb_cross_station_table(rows),
        station_details=cb_station_details(rows),
        metrics_comparison=cb_metrics_comparison(rows),
    )
    _write(out_md, report)


# ---------------------------------------------------------------------------
# checkseller
# ---------------------------------------------------------------------------

CS_TEMPLATE = """# sorftime-checkseller 跨站点对比报告

## 查询概览
- **查询数量**: {query_count}
- **站点数量**: {station_count}
- **查询模式**: {query_mode}
- **数据时间**: {report_time}

## 卖家概要

{seller_summary}

## 跨站点卖家对比

{cross_station_table}

## 各站点详情

{station_details}

## 卖家指标对比

{metrics_comparison}

---
*报告生成时间: {report_time}*"""


def cs_seller_summary(rows):
    sellers = set(r.get("seller", "") for r in rows if r.get("seller"))
    stations = set(r.get("station", "") for r in rows)
    total_products = sum(int(r.get("total_products", "0").replace(",", "") or "0") for r in rows)
    top400_sellers = sum(1 for r in rows if r.get("top400_products") and r["top400_products"] not in ("--", ""))
    lines = [
        f"- **卖家数**: {len(sellers)}",
        f"- **站点数**: {len(stations)}",
        f"- **进入Top400卖家数**: {top400_sellers}",
        f"- **总产品数**: {total_products:,}",
    ]
    return "\n".join(lines)


def cs_cross_station_table(rows):
    by_seller = {}
    for r in rows:
        seller = r.get("seller", "")
        if not seller:
            continue
        by_seller.setdefault(seller, []).append(r)

    multi = {s: rs for s, rs in by_seller.items() if len(set(r.get("station", "") for r in rs)) > 1}
    if not multi:
        return "没有跨站点的卖家。\n"

    lines = []
    for seller, rs in sorted(multi.items()):
        lines.append(f"\n### {seller}")
        header = "| 站点 | 查询词 | 总产品数 | 总品牌数 | Top400产品 | 月销量和 | 月销额和 | 均价 |"
        sep = "|------|--------|----------|----------|------------|----------|----------|------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('station', '')} "
                f"| {r.get('query', '')} "
                f"| {r.get('total_products', '')} "
                f"| {r.get('total_brands', '')} "
                f"| {r.get('top400_products', '')} "
                f"| {r.get('monthly_sales_sum', '')} "
                f"| {r.get('monthly_sales_amount_sum', '')} "
                f"| {r.get('avg_price', '')} |"
            )
    return "\n".join(lines)


def cs_station_details(rows):
    by_station = {}
    for r in rows:
        by_station.setdefault(r.get("station", "?"), []).append(r)

    lines = []
    for station, rs in sorted(by_station.items()):
        lines.append(f"\n### {station} ({len(rs)} sellers)\n")
        header = "| 卖家 | 查询词 | 模式 | 国家/地区 | 总产品数 | Top400产品 | 月销量和 | 均价 |"
        sep = "|------|--------|------|-----------|----------|------------|----------|------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('seller', '')} "
                f"| {r.get('query', '')} "
                f"| {r.get('mode', '')} "
                f"| {r.get('seller_country', '')} "
                f"| {r.get('total_products', '')} "
                f"| {r.get('top400_products', '')} "
                f"| {r.get('monthly_sales_sum', '')} "
                f"| {r.get('avg_price', '')} |"
            )
    return "\n".join(lines)


def cs_metrics_comparison(rows):
    lines = ["| 站点 | 卖家 | 总品牌数 | 月销量和 | 月销额和 | 平均评价数 | 头部产品占比 |"]
    sep = "|------|------|----------|----------|----------|------------|-------------|"
    lines.append(sep)
    for r in sorted(rows, key=lambda x: (x.get("station", ""), x.get("seller", ""))):
        lines.append(
            f"| {r.get('station', '')} "
            f"| {r.get('seller', '')} "
            f"| {r.get('total_brands', '')} "
            f"| {r.get('monthly_sales_sum', '')} "
            f"| {r.get('monthly_sales_amount_sum', '')} "
            f"| {r.get('avg_reviews', '')} "
            f"| {r.get('head_product_sales_ratio', '')} |"
        )
    return "\n".join(lines)


def analyze_checkseller(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("No data to analyze.")
        return

    query_set = set(r.get("query", "") for r in rows if r.get("query"))
    station_set = set(r.get("station", "") for r in rows)
    modes = set(r.get("mode", "") for r in rows if r.get("mode"))

    report = CS_TEMPLATE.format(
        query_count=len(query_set),
        station_count=len(station_set),
        query_mode=", ".join(sorted(modes)) if modes else "N/A",
        report_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        seller_summary=cs_seller_summary(rows),
        cross_station_table=cs_cross_station_table(rows),
        station_details=cs_station_details(rows),
        metrics_comparison=cs_metrics_comparison(rows),
    )
    _write(out_md, report)


# ---------------------------------------------------------------------------
# checkmarket
# ---------------------------------------------------------------------------

CM_TEMPLATE = """# sorftime-checkmarket 跨站点对比报告

## 查询概览
- **查询数量**: {query_count}
- **站点数量**: {station_count}
- **查询模式**: {query_mode}
- **数据时间**: {report_time}

## 市场概要

{market_summary}

## 跨站点市场对比

{cross_station_table}

## 各站点详情

{station_details}

## 市场指标对比

{metrics_comparison}

---
*报告生成时间: {report_time}*"""


def cm_market_summary(rows):
    cats = set(r.get("category", "") for r in rows if r.get("category"))
    stations = set(r.get("station", "") for r in rows)
    total_sales = sum(int(r.get("monthly_sales", "0").replace(",", "") or "0") for r in rows)
    lines = [
        f"- **细分市场数**: {len(cats)}",
        f"- **站点数**: {len(stations)}",
        f"- **总月销量**: {total_sales:,}",
    ]
    return "\n".join(lines)


def cm_cross_station_table(rows):
    by_cat = {}
    for r in rows:
        cat = r.get("category", "")
        if not cat:
            continue
        by_cat.setdefault(cat, []).append(r)

    multi = {c: rs for c, rs in by_cat.items() if len(set(r.get("station", "") for r in rs)) > 1}
    if not multi:
        return "没有跨站点的市场。\n"

    lines = []
    for cat, rs in sorted(multi.items()):
        lines.append(f"\n### {cat}")
        header = "| 站点 | 月销量 | 均价 | 新品占比 | 平均评价 | 平均星级 | 头部占比 |"
        sep = "|------|--------|------|----------|----------|----------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('station', '')} "
                f"| {r.get('monthly_sales', '')} "
                f"| {r.get('avg_price', '')} "
                f"| {r.get('new_product_ratio', '')} "
                f"| {r.get('avg_reviews', '')} "
                f"| {r.get('avg_rating', '')} "
                f"| {r.get('head_sales_ratio', '')} |"
            )
    return "\n".join(lines)


def cm_station_details(rows):
    by_station = {}
    for r in rows:
        by_station.setdefault(r.get("station", "?"), []).append(r)

    lines = []
    for station, rs in sorted(by_station.items()):
        lines.append(f"\n### {station} ({len(rs)} markets)\n")
        header = "| 类目 | 查询词 | 所属大类 | 月销量 | 均价 | 新品占比 | FBA/自营 |"
        sep = "|------|--------|----------|--------|------|----------|----------|"
        lines.extend([header, sep])
        for r in rs:
            lines.append(
                f"| {r.get('category', '')} "
                f"| {r.get('query', '')} "
                f"| {r.get('parent_category', '')} "
                f"| {r.get('monthly_sales', '')} "
                f"| {r.get('avg_price', '')} "
                f"| {r.get('new_product_ratio', '')} "
                f"| {r.get('fba_self_ratio', '')} |"
            )
    return "\n".join(lines)


def cm_metrics_comparison(rows):
    lines = ["| 站点 | 类目 | 月销量 | 平均评价 | 平均星级 | 销量分布 | 周期市场 |"]
    sep = "|------|------|--------|----------|----------|----------|----------|"
    lines.append(sep)
    for r in sorted(rows, key=lambda x: (x.get("station", ""), x.get("category", ""))):
        lines.append(
            f"| {r.get('station', '')} "
            f"| {r.get('category', '')} "
            f"| {r.get('monthly_sales', '')} "
            f"| {r.get('avg_reviews', '')} "
            f"| {r.get('avg_rating', '')} "
            f"| {r.get('sales_distribution', '')} "
            f"| {r.get('is_seasonal', '')} |"
        )
    return "\n".join(lines)


def analyze_checkmarket(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("No data to analyze.")
        return

    query_set = set(r.get("query", "") for r in rows if r.get("query"))
    station_set = set(r.get("station", "") for r in rows)
    modes = set(r.get("mode", "") for r in rows if r.get("mode"))

    report = CM_TEMPLATE.format(
        query_count=len(query_set),
        station_count=len(station_set),
        query_mode=", ".join(sorted(modes)) if modes else "N/A",
        report_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        market_summary=cm_market_summary(rows),
        cross_station_table=cm_cross_station_table(rows),
        station_details=cm_station_details(rows),
        metrics_comparison=cm_metrics_comparison(rows),
    )
    _write(out_md, report)


# ---------------------------------------------------------------------------
# checkkeyword
# ---------------------------------------------------------------------------

CK_TEMPLATE = """# sorftime-checkkeyword 查询报告

## 查询概览
- **查询数量**: {query_count}
- **站点数量**: {station_count}
- **查询模式**: {query_mode}
- **数据时间**: {report_time}

## 表结构摘要

{table_summary}

## 各表数据

{table_details}

---
*报告生成时间: {report_time}*"""


def ck_table_summary(rows):
    by_table = {}
    for r in rows:
        key = f"Table {r.get('table_idx', '?')} ({r.get('headers', '')[:50]})"
        by_table.setdefault(key, set()).add(r.get("query", ""))
    lines = []
    for table, queries in sorted(by_table.items()):
        lines.append(f"- **{table}**: {len(queries)} query(s)")
    return "\n".join(lines)


def ck_table_details(rows):
    by_station = {}
    for r in rows:
        station = r.get("station", "?")
        by_station.setdefault(station, []).append(r)

    lines = []
    for station, rs in sorted(by_station.items()):
        lines.append(f"\n### {station}\n")
        for r in rs:
            lines.append(f"**{r.get('query', '')}** — Table {r.get('table_idx', '?')}")
            cols = {k: v for k, v in r.items() if k.startswith("col") and v}
            if cols:
                lines.append("| Col | Value |")
                lines.append("|-----|-------|")
                for k, v in sorted(cols.items()):
                    lines.append(f"| {k} | {v[:80]} |")
            lines.append("")
    return "\n".join(lines)


def analyze_checkkeyword(path, out_md):
    rows = load_rows(path)
    if not rows:
        print("No data to analyze.")
        return

    query_set = set(r.get("query", "") for r in rows if r.get("query"))
    station_set = set(r.get("station", "") for r in rows)
    modes = set(r.get("mode", "") for r in rows if r.get("mode"))

    report = CK_TEMPLATE.format(
        query_count=len(query_set),
        station_count=len(station_set),
        query_mode=", ".join(sorted(modes)) if modes else "N/A",
        report_time=datetime.now().strftime("%Y-%m-%d %H:%M"),
        table_summary=ck_table_summary(rows),
        table_details=ck_table_details(rows),
    )
    _write(out_md, report)


# ---------------------------------------------------------------------------
# dispatch
# ---------------------------------------------------------------------------

ANALYZERS = {
    "bestseller": analyze_bestseller,
    "product": analyze_product,
    "keyword": analyze_keyword,
    "market": analyze_market,
    "brand": analyze_brand,
    "seller": analyze_seller,
    "checkproduct": analyze_checkproduct,
    "checkbrand": analyze_checkbrand,
    "checkseller": analyze_checkseller,
    "checkmarket": analyze_checkmarket,
    "checkkeyword": analyze_checkkeyword,
}


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--section", required=True, choices=sorted(ANALYZERS))
    p.add_argument("--input", required=True, help="CSV from scrape")
    p.add_argument("--out-md", required=True, help="Output Markdown report path")
    args = p.parse_args(argv)
    ANALYZERS[args.section](args.input, args.out_md)


if __name__ == "__main__":
    main()
