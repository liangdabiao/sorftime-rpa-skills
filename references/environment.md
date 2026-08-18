# 环境与 Shell 注意点（必读）

## 路径

- 统一用正斜杠的 Windows 绝对路径（如 `D:/<project>/...`），或 `cd` 到项目根后用相对路径。
- **不要**把 Git Bash 风格的 `/d/<project>` 路径传给 Windows `python.exe` —— 会被当成相对路径拼成 `D:\d\<project>\...`，报 FileNotFoundError。
- 输出约定：CSV 进 `data/`，报告进 `reports/`（相对你运行 CLI 的工作目录）。写 CSV 的脚本会自建父目录。
- 用 `/dev/null`，不是 `NUL`。

## BrowserSkill (bsk) 传输层

- 本技能**没有**本地 HTTP daemon（旧 kimi-webbridge 监听 127.0.0.1:10086 的方案已废弃）。
- `bridge_browserskill.py` 通过 subprocess 调 `bsk` CLI 驱动你**真实已登录**的 Chrome/Edge（扩展连接），登录态/cookie 天然复用。
- bsk 路径默认取 PATH 上的 `bsk`，可用 `BSK_BIN` 环境变量覆盖。
- 跑抓取前先确认：`bsk status` → `browsers connected: N`（N≥1）。为 0 时让用户打开浏览器、点 BrowserSkill 扩展连接。
- 用户必须已登录 sorftime.com —— 数据全靠登录态；抓到 0 行/跳登录页 → 提示重新登录。
- session 懒启动、进程退出自动关闭（atexit）。session 名隔离不同 section/站点（如 `brand_us`、`checkbrand_us`）。
- 手动驱动速查：
  ```bash
  bsk status
  bsk session start --json          # -> {"session_id": "xxxx"}
  bsk navigate "https://..." --session xxxx --wait-until load
  bsk evaluate "document.title" --session xxxx
  bsk screenshot --session xxxx --out out.jpeg
  bsk session stop xxxx
  ```

## SPA 延迟（0 行 bug 的头号原因）

- sorftime 是 Vue2 + jQuery SPA，navigate 后 **7~8 秒** 才完成挂载 + 首个加密 POST。域引擎的 `nav_sleep`（product 7s / keyword 12s / brand 12s / seller 14s）别调小。
- 查模块 navigate 后固定 sleep 8s；触发搜索后轮询 loading 标志（1s × 30）+ 额外 3~5s。
- market 切子模式后若 `changed: true`，再等一个 `sleep_after`。
- 调试「抓到 0 行」时：先怀疑太快，再怀疑选择器错。

## Windows Python 编码

- `open()`/`read_text()` 默认 GBK。**读本技能产出的 CSV 一律 `encoding='utf-8-sig'`**（写入带 BOM，Excel 不乱码）。
- 写文件同样 `utf-8-sig`。

## Bash + JS 转义坑

- 在 bash heredoc `<<EOF` 里写 JS 正则（如 `/\n+/g`），bash 会吃掉一层反斜杠 → 传到浏览器变成 `//n+/g` → `Invalid regular expression`。
- 对策：JS 里用 `.split('\n')` 替代正则；复杂 JS 写成 `.js` 文件或放进 Python 脚本常量（本技能所有 JS 都在 `sections.py` 常量里，别在 shell 里内联重写）。

## Bash 沙箱

- ZCode/WorkBuddy 的 bash 沙箱可能吞掉脚本写入的 CSV（写入被隔离）。**实跑抓取/分析时用非沙箱方式执行**，或跑完确认文件真的存在再下一步。

## 免费版数据遮罩（影响预期）

| section | 遮罩情况 |
|---|---|
| bestseller | 完全开放（TOP100/类目） |
| product | 仅 ~20 个 ASIN/站 未遮罩（其余 `--`，引擎已过滤） |
| market | 趋势面板自动填充；其余面板需 UI 点击 |
| keyword/brand/seller | 默认 20 行自动加载（无需选类目）；更多数据需 Pro |
| check 系列 | 搜索结果按查询返回，无行数遮罩 |

## 已知行为（不是 bug，别"修"）

- check 系列 CSV 的 `site` 列写的是站点代码（如 `US`）而非数字 ID —— 原版行为，保留。
- brand/seller 的 analyze 报告是**诊断时代**的页面状态报告，期望的输入是 state/summary CSV（含 `vm_found`/`table_data_len` 等列），不是数据行 CSV。
- market 分页不换数据（页面本身如此），要更多数据切 4 个子模式。
