# -*- coding: utf-8 -*-
"""
同花顺热榜 · 5 日趋势看板生成器（极简版）
读取 data/history.csv，输出 trend.html（纯 HTML/CSS + 少量 tab 切换 JS，无外部依赖）。

版式：一个板块一行（按最新交易日排名排序），横向为最近 5 个交易日；
每个格子 = 当天的 排名 + 涨跌幅 + 热度；最右侧 = 最新状态（连续X天上榜 / 首次上榜 / N家涨停）。

口径:
  - 只取周一至周五作为「交易日」候选（周末快照一律排除）
  - 每个交易日取 15:00:00 之后最早的一次快照作为「收盘快照」；若当天没有 15:00 后的快照，则取当天最后一次
  - 展示最近 5 个交易日；不足 5 天时未来列显示「待积累」
"""
import html
import os
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "trend.html")
BOARDS = [("concept", "概念板块"), ("industry", "行业板块")]
WEEK = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
MAX_DROPPED = 10  # 已掉出最新榜单、但前几天出现过的板块，最多补 10 行


def esc(s):
    return html.escape(str(s))


def fnum(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def wan(x):
    if abs(x) >= 10000:
        return f"{x / 10000:.1f}万"
    return f"{x:.0f}"


def pct_html(v, digits=2):
    cls = "up" if v > 0 else ("down" if v < 0 else "flat")
    sign = "+" if v > 0 else ""
    return f'<span class="num {cls}">{sign}{v:.{digits}f}%</span>'


# ----------------------------------------------------------------------------
# 数据整理
# ----------------------------------------------------------------------------

def _weekday_close_candidates(history):
    """按日期聚合（仅周一至周五），每天取 15:00:00 后最早一次快照，没有则取当天最后一次。"""
    by_day = defaultdict(lambda: defaultdict(list))
    for r in history:
        d = r.get("trade_date", "")
        try:
            dt = datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            continue
        if dt.weekday() >= 5:  # 周六/周日不是交易日
            continue
        by_day[d][r["fetch_time"]].append(r)
    out = []
    for date in sorted(by_day):
        snaps = by_day[date]
        times = sorted(snaps)
        after_close = [t for t in times if t[11:19] >= "15:00:00"]
        pick = after_close[0] if after_close else times[-1]
        out.append({"date": date, "fetch_time": pick, "rows": snaps[pick], "n_snaps": len(times)})
    return out


def _pct_map(rows):
    return {r["code"]: fnum(r["pct"]) for r in rows if r.get("code")}


def is_closed_day(rows, prev_rows, min_common=5):
    """
    判断某工作日是否休市：当天快照与上一交易日收盘快照相比，
    所有共同板块的涨跌幅完全一致（行情没变），说明当天没有交易。
    休市日热度值会漂移导致排名洗牌，但涨跌幅、涨停家数等行情字段与上一交易日逐项相同。
    """
    cur, prev = _pct_map(rows), _pct_map(prev_rows)
    common = [c for c in cur if c in prev]
    if len(common) < min_common:
        return False
    return all(abs(cur[c] - prev[c]) < 1e-6 for c in common)


def split_trading_days(history):
    """返回 (交易日收盘快照列表, 被识别为休市并剔除的日期列表)。"""
    trading, closed = [], []
    prev_rows = None
    for d in _weekday_close_candidates(history):
        if prev_rows is not None and is_closed_day(d["rows"], prev_rows):
            closed.append(d["date"])
            continue
        trading.append(d)
        prev_rows = d["rows"]
    return trading, closed


def daily_close_snapshots(history, total=5):
    """返回最近 total 个交易日（自动剔除休市日）的收盘快照。"""
    return split_trading_days(history)[0][-total:]


def future_columns(days, total=5):
    """构造 5 个列：已有交易日 + 未来待积累交易日（跳过周末）。"""
    cols = []
    for d in days:
        dt = datetime.strptime(d["date"], "%Y-%m-%d")
        cols.append({"label": f"{dt.strftime('%m-%d')} {WEEK[dt.weekday()]}", "pending": False})
    cur = datetime.strptime(days[-1]["date"], "%Y-%m-%d") if days else datetime.now()
    while len(cols) < total:
        cur += timedelta(days=1)
        if cur.weekday() >= 5:
            continue
        cols.append({"label": f"{cur.strftime('%m-%d')} {WEEK[cur.weekday()]}", "pending": True})
    return cols


def all_map(rows, board_type):
    """当天该类型榜单的全部板块：name -> row。"""
    m = {}
    for r in rows:
        if r["board_type"] != board_type:
            continue
        m[r["name"]] = r
    return m


# ----------------------------------------------------------------------------
# 表格
# ----------------------------------------------------------------------------

def cell_html(r):
    rk = int(fnum(r["rank"]))
    pct = fnum(r["pct"])
    heat = fnum(r["heat"])
    rk_cls = f" rk{rk}" if rk <= 3 else ""
    return (f'<div class="cell-top"><span class="rk{rk_cls}">{rk}</span>{pct_html(pct)}</div>'
            f'<div class="cell-heat">热度 {wan(heat)}</div>')


def board_table(board_type, title, days, columns, active=False):
    panel_cls = "panel active" if active else "panel"
    maps = [all_map(d["rows"], board_type) for d in days]
    if not any(maps):
        return f'<div class="{panel_cls}" data-board="{board_type}"><div class="card"><p class="muted">暂无 {esc(title)} 数据</p></div></div>'

    latest_map = maps[-1]
    latest_names = sorted(latest_map, key=lambda nm: int(fnum(latest_map[nm]["rank"])))
    # 前几日出现过、但最新交易日已不在榜的板块，按最近一次上榜名次补在末尾
    dropped = []
    for m in reversed(maps[:-1]):
        for nm in sorted(m, key=lambda n: int(fnum(m[n]["rank"]))):
            if nm not in latest_map and nm not in dropped:
                dropped.append(nm)
    names = latest_names + dropped[:MAX_DROPPED]

    # 表头
    ths = ['<th class="th-name">板块</th>']
    for i, c in enumerate(columns):
        if c["pending"]:
            ths.append(f'<th class="th-day pending">{esc(c["label"])}<em>待积累</em></th>')
        elif i == len(maps) - 1:
            ths.append(f'<th class="th-day latest">{esc(c["label"])}<em>最新</em></th>')
        else:
            ths.append(f'<th class="th-day">{esc(c["label"])}</th>')
    ths.append('<th class="th-status">最新状态</th>')

    # 表体
    body = []
    for nm in names:
        cells = []
        for i, m in enumerate(maps):
            if nm in m:
                cls = "day latest" if i == len(maps) - 1 else "day"
                cells.append(f'<td class="{cls}">{cell_html(m[nm])}</td>')
            else:
                cells.append('<td class="day miss"><span>未上榜</span></td>')
        for _ in range(len(columns) - len(maps)):
            cells.append('<td class="day pending"><span class="dash">—</span></td>')
        r = latest_map.get(nm)
        if r:
            hot_tag = (r.get("hot_tag") or "").strip()
            limit_tag = (r.get("limit_tag") or "").strip()
            st = ""
            if hot_tag:
                st += f'<span class="pill">{esc(hot_tag)}</span>'
            if limit_tag:
                st += f'<span class="pill pill-limit">{esc(limit_tag)}</span>'
            if not st:
                st = '<span class="muted">—</span>'
        else:
            st = '<span class="muted">已掉出榜单</span>'
        body.append(f'<tr><td class="nm"><b>{esc(nm)}</b></td>{"".join(cells)}<td class="status">{st}</td></tr>')

    table = (f'<div class="table-wrap"><table class="trend-table">'
             f'<thead><tr>{"".join(ths)}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')

    filled = len(maps)
    note = ('每格从上到下：<b>排名</b>（榜单名次，前三名高亮）、<b>当日涨跌幅</b>（红涨绿跌）、<b>热度</b>。'
            '「未上榜」表示当天不在该榜单 20 个板块里；「—」表示未来交易日待积累。')
    if filled < 5:
        pending = [c["label"] for c in columns if c["pending"]]
        note += f' 当前已有 {filled} 个交易日收盘快照，还差 {5 - filled} 个（预计 {pending[-1]} 收盘后填满）。'

    return f'''
<div class="{panel_cls}" data-board="{board_type}">
  <div class="card">
    <div class="card-head"><h3>{esc(title)} <span class="hint">按最新交易日排名排序 · 每格 = 排名 / 涨跌幅 / 热度</span></h3></div>
    {table}
    <p class="note">{note}</p>
  </div>
</div>'''


def build_trend_dashboard(history):
    days, closed_dates = split_trading_days(history)
    days = days[-5:]
    if not days:
        page = ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>5日趋势看板</title></head>'
                '<body style="font-family:sans-serif;padding:40px;color:#1b2330"><h1>5 日趋势看板</h1>'
                '<p>还没有任何交易日的收盘快照（周末快照不计入）。等下一个交易日 15:10 云端自动抓取后即可生成。</p></body></html>')
        with open(OUT, "w", encoding="utf-8") as f:
            f.write(page)
        print(f"trend dashboard written (empty): {OUT}")
        return

    columns = future_columns(days, 5)
    latest = days[-1]
    panels = (board_table("concept", "概念板块", days, columns, active=True)
              + board_table("industry", "行业板块", days, columns))

    css = """
*{box-sizing:border-box}
body{margin:0;background:#f4f6fa;color:#1b2330;font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1240px;margin:0 auto;padding:28px 20px 44px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;margin-bottom:18px}
.brand .logo{display:inline-block;font-size:12px;letter-spacing:.08em;color:#fff;background:#e63946;padding:3px 9px;border-radius:4px;font-weight:600}
.brand h1{margin:10px 0 0;font-size:26px;letter-spacing:-.01em}
.meta{display:flex;gap:22px;flex-wrap:wrap;font-size:12.5px;color:#5b6577}
.meta .k{color:#8a93a3;margin-right:6px}
.meta b{color:#26303f;font-weight:600}
.tabs{display:flex;gap:8px;margin-bottom:14px}
.tab{border:1px solid #e0e5ee;background:#fff;color:#5b6577;padding:8px 18px;border-radius:8px;font-size:13.5px;font-weight:600;cursor:pointer}
.tab.active{background:#e63946;border-color:#e63946;color:#fff}
.panel{display:none}
.panel.active{display:block}
.card{background:#fff;border:1px solid #e6eaf1;border-radius:12px;padding:16px 18px;overflow:hidden}
.card-head{display:flex;align-items:baseline;gap:10px;margin-bottom:10px}
.card-head h3{margin:0;font-size:15.5px}
.hint{font-size:11.5px;color:#9aa3b2;font-weight:500;margin-left:6px}
.table-wrap{overflow-x:auto}
.trend-table{width:100%;border-collapse:separate;border-spacing:0;font-size:12.5px}
.trend-table th{font-size:11.5px;color:#7b8596;font-weight:600;padding:9px 8px;text-align:center;border-bottom:1px solid #e6eaf1;white-space:nowrap;vertical-align:bottom}
.trend-table th em{display:block;font-style:normal;font-weight:600;font-size:10px;color:#c3c9d4;margin-top:2px;letter-spacing:.04em}
.trend-table th.latest{color:#d92d3a;background:#fdf3f4}
.trend-table th.latest em{color:#e63946}
.trend-table th.pending{color:#b6bdc9}
.trend-table th.pending em{color:#c3c9d4}
.trend-table th.th-name{text-align:left;padding-left:10px;min-width:108px}
.trend-table th.th-status{text-align:left;padding-left:12px;min-width:128px}
.trend-table td{padding:8px;border-bottom:1px solid #f3f5f8;vertical-align:middle;text-align:center}
.trend-table tbody tr:last-child td{border-bottom:none}
.trend-table tbody tr:hover td{background:#fafbfd}
.trend-table td.nm{text-align:left;padding-left:10px;white-space:nowrap}
.trend-table td.nm b{font-weight:600;font-size:13px}
.trend-table td.day{min-width:118px;border-left:1px solid #f3f5f8}
.trend-table td.day.latest{background:#fffafa}
.trend-table td.day.miss{color:#c3c9d4;font-size:11.5px}
.trend-table td.day.pending{color:#d5dbe5}
.trend-table td.day.pending .dash{font-size:14px}
.trend-table td.status{text-align:left;padding-left:12px;white-space:nowrap}
.cell-top{display:flex;align-items:center;justify-content:center;gap:6px;line-height:1.3}
.rk{display:inline-flex;align-items:center;justify-content:center;min-width:22px;height:20px;padding:0 4px;border-radius:5px;font-size:11.5px;font-weight:700;color:#6b7686;background:#eef1f6;font-variant-numeric:tabular-nums}
.rk.rk1{background:#e63946;color:#fff}
.rk.rk2{background:#f4773a;color:#fff}
.rk.rk3{background:#f2a93b;color:#fff}
.num{font-variant-numeric:tabular-nums;font-weight:700}
.up{color:#e63946}.down{color:#0e9f6e}.flat{color:#8a93a3}
.cell-heat{font-size:10.5px;color:#9aa3b2;margin-top:2px;font-variant-numeric:tabular-nums}
.muted{color:#a0a8b6;font-size:12px}
.pill{display:inline-block;font-size:10.5px;padding:2px 6px;border-radius:4px;background:#fdecec;color:#d92d3a;white-space:nowrap;margin-right:4px;font-weight:600}
.pill-limit{background:#eef4ff;color:#3b6fd8}
.note{margin:10px 0 0;font-size:11.5px;color:#9aa3b2;line-height:1.7}
.note b{color:#7b8596;font-weight:600}
footer{margin-top:16px;font-size:11.5px;color:#9aa3b2;line-height:1.8}
@media (max-width:700px){.wrap{padding:18px 12px 32px}.brand h1{font-size:21px}}
"""

    js = """
document.querySelectorAll('.tab').forEach(function(btn){
  btn.addEventListener('click', function(){
    document.querySelectorAll('.tab').forEach(function(b){ b.classList.toggle('active', b === btn); });
    document.querySelectorAll('.panel').forEach(function(p){
      p.classList.toggle('active', p.getAttribute('data-board') === btn.getAttribute('data-board'));
    });
  });
});
"""

    closed_note = ""
    if closed_dates:
        closed_note = (" 已自动剔除休市日快照：" + "、".join(closed_dates) +
                       "（当天与上一交易日各板块涨跌幅完全一致，判定为未开盘，不占交易日列）。")
    body = f'''
<div class="wrap">
  <header>
    <div class="brand">
      <span class="logo">同花顺热榜 · 5 日趋势</span>
      <h1>连续 5 个交易日 · 板块热榜变化</h1>
    </div>
    <div class="meta">
      <div><span class="k">数据截至</span><b>{esc(latest["fetch_time"])}</b></div>
      <div><span class="k">交易日窗口</span><b>{esc(columns[0]["label"])} ~ {esc(columns[-1]["label"])}</b></div>
      <div><span class="k">收盘快照</span><b>{len(days)}/5</b></div>
    </div>
  </header>
  <div class="tabs">
    <button class="tab active" data-board="concept">概念板块</button>
    <button class="tab" data-board="industry">行业板块</button>
  </div>
  {panels}
  <footer>
    口径：只统计真实交易日（周末及休市日不占列）；每个交易日取 15:00 之后最早一次快照作为「收盘快照」。{esc(closed_note)}
    数据来自同花顺热榜板块公开接口，与 App 内「热榜 &gt; 板块」同源；热度值为用户关注/讨论量的相对值。
    本页仅为数据记录与展示，不构成投资建议。
  </footer>
</div>
<script>{js}</script>
'''
    doc = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>同花顺热榜 · 5 日趋势看板</title>
<style>{css}</style>
</head>
<body>
{body}
</body>
</html>
'''
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"trend dashboard written: {OUT} (trading days={len(days)}, columns={len(columns)})")
