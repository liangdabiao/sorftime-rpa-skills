# sorftime DOM / VM 契约（合并自 11 个旧技能的 api_notes.md）

## 为什么必须 DOM 驱动

sorftime 的 API（`api.sorftime.com/api/*`）对请求/响应体做 **AES 加密**，线上格式：

```json
{
  "v": 3,
  "k": "MjAyNjA3MDMxNzM4MDA=",   // base64(时间戳)
  "d": "LD+U3Lh6uewgUlEPNoj..."  // AES 密文
}
```

加密/解密逻辑在混淆过的 JS bundle（`app.js`）里，逆向不现实。直接调用 API 的全部姿势都会失败：

| 尝试 | 结果 |
|---|---|
| `fetch()` 直连 | CORS TypeError |
| `XMLHttpRequest` | Status 0 |
| `jQuery.ajax`（无头） | 405 |
| `jQuery.ajax` + token | 401（缺签名） |

**解法：把页面当 oracle** — 触发页面自身的 Vue VM 方法让它发加密请求，然后从 VM 的响应式状态里读**已解密**的数据。这就是本技能全部 11 个 section 的抓取原理。

## 全局机制

### 站点（14 个 Amazon 市场）切换

| 方式 | 适用 | 用法 |
|---|---|---|
| `localStorage.site` + reload | 6 个选品域页面 | `localStorage.setItem("site","N")` → `location.reload()`。URL `?i=` 参数**无效** |
| URL `?i=N` | 5 个查模块 | 直接拼进 URL，无需 reload |

站点 ID：US=1, GB=2, DE=3, FR=4, IN=5, CA=6, JP=7, ES=8, IT=9, MX=10, AE=11, AU=12, BR=13, SA=14。

### trusted-click 限制

部分 Vue 事件回调检查 `event.isTrusted`，合成 `dispatchEvent` 不触发。绕法：**直接调 VM 方法**（如 `vm.treeItemClick(node)`），这是 Vue 绑定的同一方法，会照常发请求并写状态。

### 页面初始化延迟

Vue 挂载 + jQuery 初始化 + 首个加密 POST 需要 **7~8 秒**。navigate 后必须 sleep（各 section 的 `nav_sleep` 见 sections.py 配置）。翻子模式/触发搜索后也要等 loading 标志位回落。

## 选品域（domain family）VM 契约

| section | 页面 | 数据位置（匿名父 VM） | 备注 |
|---|---|---|---|
| product | `/home/chooseproduct` | `productboard.data`（VM 同时含 `topAsinList` 键，depth≤8） | `onPageSizeChange(100)` 可提页大小；免费版仅前 ~20 行 ASIN 未遮罩（其余 `ASIN="--"`） |
| keyword | `/home/choosekeyword` | `keywordData.listData`（depth≤15，**不在** side-Keyword 组件里） | 默认加载 20 热词，无需选类目；side-Keyword 的 `List`/`table.node.data` 是筛选态，默认为空 |
| brand | `/home/choosebrand` | `board.items`（depth≤15） | 默认 20 品牌行；Pro 弹窗会阻塞数据填充，需先移除 |
| seller | `/home/chooseseller` | `sellerBoard.items`（depth≤18） | 默认 20 卖家行；同上需移除 Pro 弹窗 |

- Pro 升级弹窗移除逻辑见 `sections.py` 的 `HIDE_PRO_DIALOG_JS`（按文案「购买Sorftime/专业版」匹配 + 直接移除 `.v-modal/.el-overlay`）。
- brand/seller 每站点用独立 session（`brand_us` / `seller_jp`），避免 Vue 状态跨站污染；keyword/product 用固定 session。

## bestseller（zTree 遍历）

状态机：

```
navigate /home/bestseller?d=...&i=1
  → Vue 挂载 + zTree 初始化（4-7s）
  → zTree obj "bestseller110" 可用；vm._data.bestsellerData===[], selectNodeId===0
  → 每类目：nodes.find(slug) → vm.treeItemClick(node)
      → encrypted POST /api/bestseller/uncrawlernode
      → transformResponse 解密 → vm.bestsellerData = data（≤100 行）
      → vm.selectNodeId = node.NodeId（在 .finally() 里置位）
  → 轮询 selectNodeId==slug && bestDataLen>0 后读取
```

数据行 23 字段（Number/ASIN/Name/Brand/Price/SaleCount/Score/.../Image/NodeId）。

## market（4 子模式）

`/home/choosemarketblock` 初始加载自动填充 `marketBoard.items`（每站 20 类目 × ~246 字段），无需手动触发。分页翻页**不会**换数据（验证过）——要更多数据切 `vm.marketType`：

| sub_mode | marketType | 名称 |
|---|---|---|
| multi | 1 | 多维度选市场 |
| buyer | 2 | 消费需求选市场 |
| new | 3 | 自营新品选市场 |
| lowprice | 4 | 低价商城选市场 |

切换是响应式的：赋值 `vm.marketType = N` 后等 `itemsLen ≥ 10`。慢站（IN/CA/MX/AU/SA 常见）用 retry 路径（新 session + 22s sleep + 多次重试）。

## 查模块（check family）searchBox VM 契约

5 个查模块共用 `searchBox` VM（53 个键，depth≤12）。**结果不在 VM 里，在 DOM `.el-table`**。通用流程：

```
navigate /home/check<X>?d=<D_PARAM>&i=<site>  → sleep 8s
  → 找 searchBox VM（按 $options.name === 'searchBox'）
  → 写 search 字段 → 调触发方法 → 轮询 loading 标志（1s × 30）
  → loading=false 后读 .el-table tbody tr 的 td.textContent
```

各模块差异（全部收在 sections.py 配置里）：

| section | D_PARAM 解码后 | search 字段 | 触发方法 | loading 标志 | 模式 |
|---|---|---|---|---|---|
| checkproduct | `checkproduct_1` | `checkBox.asinCheck.*`（对话框序列） | `onCheckBoxOpen → onAsinDataChange → onAsinCheckedChange → onAsinDataOk → onProductSearch` | `btnLoading` | 无（ASIN 批量查） |
| checkbrand | `checkbrand_1` | `brand.search` | `onBrandSearch()` | `btnLoading` | 1=品牌 2=ASIN 3=卖家名 4=卖家公司 5=关键词 |
| checkseller | `checkseller_1` | `checkseller.model/search` | `onSellerSearch()` | `btnLoading` | 1=ASIN 2=品牌 3=卖家名 4=关键词 |
| checkmarket | `checkmarket_1` | `market.model/search` + `keywordSubject` | `onMarketSearchClick()` | **`checkMarketBtnLoading`**（不是 btnLoading） | 1=ASIN 2=垂直市场 3=关键词 5=nodeid 6=类目名 7=类目树 |
| checkkeyword | `checkkeyword_1` | `keywordSearch(+List)`；reverse 模式走 `keywordCheck.multipleCheck` 对话框序列 | `onKeywordSearch()` | `btnLoading` | 1=流量结构 2=出单词 3=反查关键词 trend/ad=实验性 |

- 触发方法都是 native-bound（`[native code]`），可直接在 VM 实例上调用。
- 表格列布局（td 下标 → 字段映射）逐字保留在各 `READ_CHECK*_TABLE_JS` 常量里，含品牌名清洗、卖家名可见 span 提取（对抗遮罩层）等补丁。
- checkkeyword 是 6+ 表格的复杂页，读取器返回所有有数据的表（`{idx, headers, rows}`），**实验性**。

## 观测到的 API 端点（仅供反查，均加密不可直调）

| 模块 | 端点 |
|---|---|
| bestseller | `/api/bestseller/uncrawlernode` |
| checkproduct | `/api/productboard/queryproductoverviewdata`、`/api/productboard/queryproductboardtrend` |
| keyword | `/api/keywordboard/querykeywordboard?site=NN` |
| 其余 | 见旧技能 `references/api_notes.md`（保留为备份） |
