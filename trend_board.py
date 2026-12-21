# -*- coding: utf-8 -*-
"""
同花顺热榜 · 5 日趋势看板生成器
读取 data/history.csv，输出 trend.html（纯 HTML + 内联 SVG，无外部依赖）。

口径:
  - 只取周一至周五的日期作为「交易日」候选（法定节假日无官方日历，若当天误跑会多一条休市快照，
    但不影响排名；周末快照一律排除）
  - 每个交易日取 15:00:00 之后最早的一次快照作为「收盘快照」；若当天没有 15:00 后的快照，则取当天最后一次
  - 展示最近 5 个交易日的排名 / 热度变化
"""
import html
import math
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "trend.html")
BOARDS = [("concept", "概念板块"), ("industry", "行业板块")]
WEEK = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
COLORS = ["#e63946", "#f08c3a", "#2a9d8f", "#3f6fb5", "#8e5bd0",
          "#d94f8a", "#0f9bd7", "#b5651d", "#5b8c2a", "#7a6ff0",
          "#c0392b", "#00897b"]
TOPN = 10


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

def daily_close_snapshots(history):
    """按交易日聚合，返回最近 5 个交易日的收盘快照。"""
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
    days = []
    for date in sorted(by_day):
        snaps = by_day[date]
        times = sorted(snaps)
        after_close = [t for t in times if t[11:19] >= "15:00:00"]
        pick = after_close[0] if after_close else times[-1]
        days.append({"date": date, "fetch_time": pick, "rows": snaps[pick], "n_snaps": len(times)})
    return days[-5:]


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


def top_map(rows, board_type, topn=TOPN):
    m = {}
    for r in rows:
        if r["board_type"] != board_type:
            continue
        rk = int(fnum(r["rank"]))
        if 1 <= rk <= topn:
            m[r["name"]] = r
    return m


def build_series(maps, topn=TOPN):
    """把多天 top 榜单转成 bump 序列：出现在任意一天 TopN 的板块都画。"""
    names = []
    for m in maps:
        for nm in m:
            if nm not in names:
                names.append(nm)

    def sort_key(nm):
        for m in reversed(maps):
            if nm in m:
                return int(fnum(m[nm]["rank"]))
        return 99

    names.sort(key=sort_key)
    series = []
    for nm in names[:12]:
        ranks = [int(fnum(m[nm]["rank"])) if nm in m else None for m in maps]
        series.append({"name": nm, "ranks": ranks})
    return series


# ----------------------------------------------------------------------------
# SVG 图表
# ----------------------------------------------------------------------------

def bump_svg(columns, series, topn=TOPN, width=1120, height=430):
    n = len(columns)
    L, R, T, B = 46, 190, 26, 48
    plot_w = width - L - R
    plot_h = height - T - B
    xs = [L + (plot_w * i / (n - 1) if n > 1 else 0) for i in range(n)]

    def Y(rank):
        return T + (rank - 1) * plot_h / max(1, topn - 1)

    out = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img" class="chart">']
    # 网格 + 排名刻度
    for r in range(1, topn + 1):
        y = Y(r)
        out.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L + plot_w}" y2="{y:.1f}" stroke="#eef1f6" stroke-width="1"/>')
        out.append(f'<text x="{L - 12}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#9aa3b2">{r}</text>')
    # x 轴日期
    for i, col in enumerate(columns):
        x = xs[i]
        fill = "#b6bdc9" if col["pending"] else "#5b6577"
        out.append(f'<text x="{x:.1f}" y="{height - 20}" text-anchor="middle" font-size="11.5" fill="{fill}">{esc(col["label"])}</text>')
        if col["pending"]:
            out.append(f'<text x="{x:.1f}" y="{height - 6}" text-anchor="middle" font-size="10" fill="#c3c9d4">待积累</text>')

    labels = []
    for idx, s in enumerate(series):
        color = COLORS[idx % len(COLORS)]
        ranks = s["ranks"]
        # 连续段折线（缺失日断开）
        segs, seg = [], []
        for i, rk in enumerate(ranks):
            if rk is None:
                if seg:
                    segs.append(seg)
                    seg = []
            else:
                seg.append((xs[i], Y(rk)))
        if seg:
            segs.append(seg)
        for sg in segs:
            if len(sg) > 1:
                pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in sg)
                out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.3" '
                           f'stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>')
        for i, rk in enumerate(ranks):
            if rk is not None:
                out.append(f'<circle cx="{xs[i]:.1f}" cy="{Y(rk):.1f}" r="3.8" fill="{color}" stroke="#fff" stroke-width="1.6"/>')
        last_i = max(i for i, rk in enumerate(ranks) if rk is not None)
        labels.append({"name": s["name"], "x": xs[last_i], "y": Y(ranks[last_i]),
                       "color": color, "ly": Y(ranks[last_i])})

    # 标签防重叠
    labels.sort(key=lambda t: t["y"])
    gap = 15.5
    for i, lb in enumerate(labels):
        if i > 0 and lb["ly"] < labels[i - 1]["ly"] + gap:
            lb["ly"] = labels[i - 1]["ly"] + gap
    top_lim, bot_lim = T - 8, T + plot_h + 12
    if labels and labels[-1]["ly"] > bot_lim:
        over = labels[-1]["ly"] - bot_lim
        for lb in labels:
            lb["ly"] -= over
        for i, lb in enumerate(labels):
            if lb["ly"] < top_lim:
                lb["ly"] = top_lim if i == 0 else max(lb["ly"], labels[i - 1]["ly"] + gap)

    for lb in labels:
        lx = lb["x"] + 9
        anchor = "start"
        if lx + len(lb["name"]) * 12.5 > width - 6:
            lx = lb["x"] - 9
            anchor = "end"
        if abs(lb["ly"] - lb["y"]) > 2:
            out.append(f'<line x1="{lb["x"] + 3:.1f}" y1="{lb["y"]:.1f}" x2="{lx:.1f}" y2="{lb["ly"]:.1f}" '
                       f'stroke="{lb["color"]}" stroke-width="1" opacity="0.35"/>')
        out.append(f'<text x="{lx:.1f}" y="{lb["ly"] + 4:.1f}" text-anchor="{anchor}" font-size="11.5" '
                   f'font-weight="600" fill="{lb["color"]}">{esc(lb["name"])}</text>')
    out.append("</svg>")
    return "".join(out)


def _axis_fmt(v):
    if v >= 10000:
        return f"{v / 10000:g}万"
    return f"{v:.0f}"


def heat_svg(columns, series, width=1120, height=300):
    n = len(columns)
    L, R, T, B = 62, 190, 26, 48
    plot_w = width - L - R
    plot_h = height - T - B
    xs = [L + (plot_w * i / (n - 1) if n > 1 else 0) for i in range(n)]
    vals = [v for s in series for v in s["values"] if v is not None]
    mx = max(vals) if vals else 1.0
    target = mx * 1.12 / 4
    exp = math.floor(math.log10(target)) if target > 0 else 0
    base = 10 ** exp
    step = base * 10
    for m in (1, 2, 2.5, 5, 10):
        if base * m >= target:
            step = base * m
            break
    y_max = step * 4

    def Y(v):
        return T + (1 - v / y_max) * plot_h

    out = [f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" role="img" class="chart">']
    for i in range(5):
        v = step * i
        y = Y(v)
        out.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L + plot_w}" y2="{y:.1f}" stroke="#eef1f6" stroke-width="1"/>')
        out.append(f'<text x="{L - 10}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#9aa3b2">{_axis_fmt(v)}</text>')
    for i, col in enumerate(columns):
        fill = "#b6bdc9" if col["pending"] else "#5b6577"
        out.append(f'<text x="{xs[i]:.1f}" y="{height - 20}" text-anchor="middle" font-size="11.5" fill="{fill}">{esc(col["label"])}</text>')
        if col["pending"]:
            out.append(f'<text x="{xs[i]:.1f}" y="{height - 6}" text-anchor="middle" font-size="10" fill="#c3c9d4">待积累</text>')

    labels = []
    for idx, s in enumerate(series):
        color = COLORS[idx % len(COLORS)]
        vs = s["values"]
        segs, seg = [], []
        for i, v in enumerate(vs):
            if v is None:
                if seg:
                    segs.append(seg)
                    seg = []
            else:
                seg.append((xs[i], Y(v)))
        if seg:
            segs.append(seg)
        for sg in segs:
            if len(sg) > 1:
                pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in sg)
                out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.3" '
                           f'stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>')
        for i, v in enumerate(vs):
            if v is not None:
                out.append(f'<circle cx="{xs[i]:.1f}" cy="{Y(v):.1f}" r="3.8" fill="{color}" stroke="#fff" stroke-width="1.6"/>')
        last_i = max(i for i, v in enumerate(vs) if v is not None)
        lv = vs[last_i]
        labels.append({"name": s["name"], "x": xs[last_i], "y": Y(lv), "color": color, "ly": Y(lv),
                       "text": f'{s["name"]} {wan(lv)}'})

    labels.sort(key=lambda t: t["y"])
    gap = 16
    for i, lb in enumerate(labels):
        if i > 0 and lb["ly"] < labels[i - 1]["ly"] + gap:
            lb["ly"] = labels[i - 1]["ly"] + gap
    top_lim, bot_lim = T - 8, T + plot_h + 12
    if labels and labels[-1]["ly"] > bot_lim:
        over = labels[-1]["ly"] - bot_lim
        for lb in labels:
            lb["ly"] -= over
        for i, lb in enumerate(labels):
            if lb["ly"] < top_lim:
                lb["ly"] = top_lim if i == 0 else max(lb["ly"], labels[i - 1]["ly"] + gap)
    for lb in labels:
        out.append(f'<text x="{lb["x"] + 10:.1f}" y="{lb["ly"] + 4:.1f}" font-size="11.5" font-weight="600" '
                   f'fill="{lb["color"]}">{esc(lb["text"])}</text>')
    out.append("</svg>")
    return "".join(out)


# ----------------------------------------------------------------------------
# HTML 片段
# ----------------------------------------------------------------------------

def matrix_html(columns, maps, latest_rows):
    names = []
    for m in maps:
        for nm in m:
            if nm not in names:
                names.append(nm)

    def sort_key(nm):
        latest = 99
        for m in reversed(maps):
            if nm in m:
                latest = int(fnum(m[nm]["rank"]))
                break
        best = min(int(fnum(m[nm]["rank"])) for m in maps if nm in m)
        return (latest, best)

    names.sort(key=sort_key)
    latest_map = maps[-1]
    ths = "".join(
        f'<th class="{"th-pending" if c["pending"] else ""}">{esc(c["label"])}</th>' for c in columns
    )
    rows_html = []
    for nm in names:
        cells = []
        for i, m in enumerate(maps):
            if nm in m:
                rk = int(fnum(m[nm]["rank"]))
                alpha = round(max(0.18, 0.92 - (rk - 1) * 0.075), 2)
                fg = "#fff" if alpha >= 0.5 else "#7a2029"
                cells.append(f'<td class="mx"><span class="cell" style="background:rgba(230,57,70,{alpha});color:{fg}">{rk}</span></td>')
            else:
                cells.append('<td class="mx"><span class="cell empty">—</span></td>')
        for _ in range(len(columns) - len(maps)):
            cells.append('<td class="mx"><span class="cell empty">—</span></td>')
        if nm in latest_map:
            r = latest_map[nm]
            pct = pct_html(fnum(r["pct"]))
            heat = f'{wan(fnum(r["heat"]))}'
            tag = esc(r.get("hot_tag") or "")
            tag_html = f'<span class="pill">{tag}</span>' if tag else '<span class="muted">—</span>'
        else:
            pct, heat, tag_html = '<span class="muted">—</span>', '<span class="muted">—</span>', '<span class="muted">已掉出</span>'
        rows_html.append(
            f'<tr><td class="nm"><b>{esc(nm)}</b></td>{"".join(cells)}'
            f'<td class="num-cell">{pct}</td><td class="num-cell">{heat}</td><td>{tag_html}</td></tr>'
        )
    head = ('<thead><tr><th class="nm">板块</th>' + ths +
            '<th>最新涨跌</th><th>最新热度</th><th>最新状态</th></tr></thead>')
    return f'<table class="mx-table">{head}<tbody>{"".join(rows_html)}</tbody></table>'


def insights_html(maps, columns):
    if len(maps) < 2:
        nxt = columns[len(maps)]["label"] if len(columns) > len(maps) else "下一交易日"
        return ('<div class="insight-empty">当前只有 1 个交易日收盘快照，至少需要 2 个交易日才能计算'
                f'「新进 / 掉出 / 名次升降」。下一份收盘快照（{esc(nxt)}）到位后这里会自动生成。</div>')
    first, last = maps[0], maps[-1]
    new_in = sorted([(int(fnum(last[nm]["rank"])), nm) for nm in last if nm not in first])
    dropped = sorted([(int(fnum(first[nm]["rank"])), nm) for nm in first if nm not in last])
    diffs = []
    for nm in last:
        if nm in first:
            diffs.append((int(fnum(first[nm]["rank"])) - int(fnum(last[nm]["rank"])), nm,
                          int(fnum(first[nm]["rank"])), int(fnum(last[nm]["rank"]))))
    riser = max(diffs, key=lambda x: x[0]) if diffs else None
    faller = min(diffs, key=lambda x: x[0]) if diffs else None
    stayed = [nm for nm in last if all(nm in m for m in maps)]

    def pills(items, fmt):
        if not items:
            return '<span class="muted">暂无</span>'
        return "".join(f'<span class="tag">{esc(fmt(it))}</span>' for it in items[:6]) + (
            f'<span class="muted"> 等 {len(items)} 个</span>' if len(items) > 6 else "")

    def rank_move(it):
        return f"{it[1]} #{it[0]}"

    boxes = [
        ("新进 Top10", pills(new_in, rank_move), "up"),
        ("掉出 Top10", pills(dropped, rank_move), "down"),
    ]
    if riser and riser[0] > 0:
        boxes.append(("名次升幅最大", f'<b>{esc(riser[1])}</b> <span class="up">#{riser[2]} → #{riser[3]} ▲{riser[0]}</span>', "up"))
    else:
        boxes.append(("名次升幅最大", '<span class="muted">无上升</span>', "flat"))
    if faller and faller[0] < 0:
        boxes.append(("名次降幅最大", f'<b>{esc(faller[1])}</b> <span class="down">#{faller[2]} → #{faller[3]} ▼{abs(faller[0])}</span>', "down"))
    else:
        boxes.append(("名次降幅最大", '<span class="muted">无下降</span>', "flat"))
    boxes.append(("连续在榜 Top10", f'{len(stayed)} 个 <span class="muted">（{len(maps)} 个交易日全程在榜）</span>', "flat"))
    out = ['<div class="insight-grid">']
    for title, body, cls in boxes:
        out.append(f'<div class="insight"><div class="i-title">{title}</div><div class="i-body">{body}</div></div>')
    out.append("</div>")
    return "".join(out)


def board_panel(board_type, title, days, columns, day_snaps=None, active=False):
    panel_cls = "panel active" if active else "panel"
    maps = [top_map(d["rows"], board_type) for d in days]
    maps = [m for m in maps if m]  # 某天该板块缺失则跳过
    if not maps:
        return f'<div class="{panel_cls}" data-board="{board_type}"><div class="card"><p class="muted">暂无 {esc(title)} 数据</p></div></div>'

    series = build_series(maps)
    bump = bump_svg(columns, series)

    # 热度走势：最新热度 Top5
    heat_series = []
    for s in series[:5]:
        vals = []
        for i, m in enumerate(maps):
            vals.append(fnum(m[s["name"]]["heat"]) if s["name"] in m else None)
        heat_series.append({"name": s["name"], "values": vals})
    heat = heat_svg(columns, heat_series)

    matrix = matrix_html(columns, maps, days[-1]["rows"])
    insight = insights_html(maps, columns)

    # 今日快照演变（预览）：用最新交易日当天全部快照（含盘中/盘后）
    preview_html = ""
    snaps = day_snaps or {}
    times = sorted(snaps)
    if len(times) >= 2:
        pmaps = [top_map(snaps[t], board_type) for t in times]
        pseries = build_series(pmaps)
        pcols = [{"label": t[11:16], "pending": False} for t in times]
        preview_html = (
            '<div class="card">'
            '<div class="card-head"><h3>今日快照演变 <span class="hint">预览：用当日全部快照演示走势图效果</span></h3></div>'
            f'{bump_svg(pcols, pseries, height=380)}'
            '<p class="note">正式趋势以上方「收盘快照」为准；这里只是用今天的多次快照提前看走势图效果。</p>'
            '</div>'
        )

    return f'''
<div class="{panel_cls}" data-board="{board_type}">
  <div class="card">
    <div class="card-head"><h3>5 日排名走势 <span class="hint">Top 10 板块 · 纵轴为榜单名次（越靠上越热）</span></h3></div>
    {bump}
    <p class="note">每条线是一个板块；出现在任意一天 Top10 的板块都会被画出。缺失的点表示当天不在 Top10 或尚无数据。</p>
  </div>
  <div class="card">
    <div class="card-head"><h3>5 日热度走势 <span class="hint">最新热度 Top 5 板块 · 热度值</span></h3></div>
    {heat}
  </div>
  <div class="card">
    <div class="card-head"><h3>5 日排名矩阵 <span class="hint">颜色越深 = 名次越靠前</span></h3></div>
    <div class="table-wrap">{matrix}</div>
  </div>
  <div class="card">
    <div class="card-head"><h3>榜单变动洞察 <span class="hint">首日 vs 最新交易日 Top10 对比</span></h3></div>
    {insight}
  </div>
  {preview_html}
</div>'''


def build_trend_dashboard(history):
    days = daily_close_snapshots(history)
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
    latest_rows = latest["rows"]

    def board_first(board_type, field):
        rows = [r for r in latest_rows if r["board_type"] == board_type]
        if not rows:
            return "-", 0.0
        top = min(rows, key=lambda r: int(fnum(r["rank"])))
        return top["name"], fnum(top[field])

    c1, c1v = board_first("concept", "heat")
    c2, c2v = board_first("concept", "pct")
    i1, i1v = board_first("industry", "heat")
    i2, i2v = board_first("industry", "pct")
    first_time = sum(1 for r in latest_rows if r.get("hot_tag") == "首次上榜")
    longest_name, longest_days = "-", 0
    for r in latest_rows:
        m = re.search(r"连续(\d+)天上榜", r.get("hot_tag") or "")
        if m and int(m.group(1)) > longest_days:
            longest_days = int(m.group(1))
            longest_name = r["name"]

    def kpi(label, value, sub=""):
        sub_html = f'<small>{sub}</small>' if sub else ""
        return f'<div class="kpi"><span class="lab">{label}</span><span class="val">{value}{sub_html}</span></div>'

    kpis = "".join([
        kpi("已积累交易日", f"{len(days)}/5", "个收盘快照"),
        kpi("概念热度第 1", esc(c1), wan(c1v)),
        kpi("概念领涨", esc(c2), f'<span class="{"up" if c2v > 0 else ("down" if c2v < 0 else "flat")}">{"+" if c2v > 0 else ""}{c2v:.2f}%</span>'),
        kpi("行业热度第 1", esc(i1), wan(i1v)),
        kpi("行业领涨", esc(i2), f'<span class="{"up" if i2v > 0 else ("down" if i2v < 0 else "flat")}">{"+" if i2v > 0 else ""}{i2v:.2f}%</span>'),
        kpi("今日新上榜", f"{first_time} 个", f"连续最久 {esc(longest_name)} {longest_days}天"),
    ])

    slots = []
    for c in columns:
        if c["pending"]:
            slots.append(f'<div class="slot"><b>{esc(c["label"])}</b><span>待积累</span></div>')
        else:
            slots.append(f'<div class="slot done"><b>{esc(c["label"])}</b><span>已记录</span></div>')
    progress = f'<div class="progress">{"".join(slots)}</div>'

    # 最新交易日当天的全部快照（用于「今日快照演变」预览）
    day_snaps = defaultdict(list)
    for r in history:
        if r.get("trade_date") == latest["date"]:
            day_snaps[r["fetch_time"]].append(r)

    panels = (board_panel("concept", "概念板块", days, columns, day_snaps, active=True)
              + board_panel("industry", "行业板块", days, columns, day_snaps))
    filled = len(days)
    eta = ""
    if filled < 5:
        pending = [c["label"] for c in columns if c["pending"]]
        eta = f'还差 {5 - filled} 个交易日（预计 {pending[-1]} 收盘后）填满 5 日窗口。'

    css = """
*{box-sizing:border-box}
body{margin:0;background:#f4f6fa;color:#1b2330;font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 44px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;margin-bottom:16px}
.brand .logo{display:inline-block;font-size:12px;letter-spacing:.08em;color:#fff;background:#e63946;padding:3px 9px;border-radius:4px;font-weight:600}
.brand h1{margin:10px 0 0;font-size:26px;letter-spacing:-.01em}
.meta{display:flex;gap:22px;flex-wrap:wrap;font-size:12.5px;color:#5b6577}
.meta .k{color:#8a93a3;margin-right:6px}
.meta b{color:#26303f;font-weight:600}
.progress{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:16px}
.slot{background:#fff;border:1px dashed #d5dbe5;border-radius:10px;padding:10px 14px;display:flex;flex-direction:column;gap:2px;color:#a0a8b6}
.slot b{font-size:13px;font-weight:700}
.slot span{font-size:11px}
.slot.done{border-style:solid;border-color:#e6eaf1;color:#1b2330;box-shadow:inset 3px 0 0 #e63946}
.slot.done span{color:#5b6577}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:18px}
.kpi{background:#fff;border:1px solid #e6eaf1;border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:4px}
.kpi .lab{font-size:11.5px;color:#8a93a3}
.kpi .val{font-size:15px;font-weight:700;color:#1b2330;line-height:1.35}
.kpi small{display:block;font-weight:600;font-size:11.5px;margin-top:1px}
.tabs{display:flex;gap:8px;margin-bottom:14px}
.tab{border:1px solid #e0e5ee;background:#fff;color:#5b6577;padding:8px 18px;border-radius:8px;font-size:13.5px;font-weight:600;cursor:pointer}
.tab.active{background:#e63946;border-color:#e63946;color:#fff}
.panel{display:none}
.panel.active{display:block}
.card{background:#fff;border:1px solid #e6eaf1;border-radius:12px;padding:16px 18px;margin-bottom:16px;overflow:hidden}
.card-head{display:flex;align-items:baseline;gap:10px;margin-bottom:8px}
.card-head h3{margin:0;font-size:15.5px}
.hint{font-size:11.5px;color:#9aa3b2;font-weight:500;margin-left:6px}
.chart{width:100%;height:auto;display:block}
.note{margin:8px 0 0;font-size:11.5px;color:#9aa3b2;line-height:1.6}
.table-wrap{overflow-x:auto}
.mx-table{width:100%;border-collapse:collapse;font-size:13px}
.mx-table th{font-size:11.5px;color:#8a93a3;font-weight:600;text-align:center;padding:8px 6px;border-bottom:1px solid #eef1f6;white-space:nowrap}
.mx-table th.nm{text-align:left;padding-left:4px}
.mx-table th.th-pending{color:#c3c9d4}
.mx-table td{padding:7px 6px;border-bottom:1px solid #f3f5f8;text-align:center}
.mx-table tr:last-child td{border-bottom:none}
.mx-table td.nm{text-align:left;padding-left:4px;white-space:nowrap}
.mx-table td.nm b{font-weight:600}
.cell{display:inline-flex;align-items:center;justify-content:center;width:34px;height:24px;border-radius:6px;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums}
.cell.empty{background:#f5f7fa;color:#c3c9d4}
.num{font-variant-numeric:tabular-nums;font-weight:700}
.up{color:#e63946}.down{color:#0e9f6e}.flat{color:#8a93a3}
.muted{color:#a0a8b6;font-size:12px}
.num-cell{white-space:nowrap}
.pill{font-size:10.5px;padding:1px 6px;border-radius:3px;background:#fdecec;color:#d92d3a;white-space:nowrap}
.insight-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.insight{border:1px solid #eef1f6;border-radius:10px;padding:12px 14px;background:#fbfcfe}
.i-title{font-size:11.5px;color:#8a93a3;margin-bottom:6px}
.i-body{font-size:13px;line-height:1.9}
.tag{display:inline-block;background:#eef4ff;color:#3b6fd8;font-size:12px;font-weight:600;padding:1px 7px;border-radius:4px;margin:0 4px 4px 0}
.insight-empty{border:1px dashed #d5dbe5;border-radius:10px;padding:16px;color:#7b8596;font-size:12.5px;background:#fbfcfe}
footer{margin-top:10px;font-size:11.5px;color:#9aa3b2;line-height:1.8}
@media (max-width:1000px){.kpis{grid-template-columns:repeat(3,1fr)}.insight-grid{grid-template-columns:repeat(2,1fr)}}
@media (max-width:640px){.kpis{grid-template-columns:repeat(2,1fr)}.progress{grid-template-columns:repeat(5,1fr);gap:6px}.slot{padding:8px}.insight-grid{grid-template-columns:1fr}}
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

    body = f'''
<div class="wrap">
  <header>
    <div class="brand">
      <span class="logo">同花顺热榜 · 5 日趋势</span>
      <h1>连续 5 个交易日 · 板块热榜如何变化</h1>
    </div>
    <div class="meta">
      <div><span class="k">数据截至</span><b>{esc(latest["fetch_time"])}</b></div>
      <div><span class="k">交易日窗口</span><b>{esc(columns[0]["label"])} ~ {esc(columns[-1]["label"])}</b></div>
      <div><span class="k">收盘快照</span><b>{filled}/5</b></div>
    </div>
  </header>
  {progress}
  <div class="kpis">{kpis}</div>
  <div class="tabs">
    <button class="tab active" data-board="concept">概念板块</button>
    <button class="tab" data-board="industry">行业板块</button>
  </div>
  {panels}
  <footer>
    口径：只统计周一至周五；每个交易日取 15:00 之后最早一次快照作为「收盘快照」（周末快照不计入）。{esc(eta)}
    数据来自同花顺热榜板块公开接口，与 App 内「热榜 &gt; 板块」同源；热度值为用户关注/讨论量的相对值。本页仅为数据记录与展示，不构成投资建议。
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
