# -*- coding: utf-8 -*-
"""
同花顺热榜 · 板块热度追踪器
数据源: 同花顺「热榜 > 板块」公开接口 (免费)
    https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/plate?type=concept|industry

用法:
    python ths_hot_tracker.py            # 抓一次快照 + 写入 history.csv + 重绘 dashboard.html
    python ths_hot_tracker.py --no-fetch # 不抓取，仅用已有历史重绘看板
"""
import argparse
import csv
import html
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

# 固定北京时间（GitHub Actions runner 默认 UTC，不能依赖本机时区）
CN_TZ = timezone(timedelta(hours=8))

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
HISTORY = os.path.join(DATA_DIR, "history.csv")
DASHBOARD = os.path.join(ROOT, "dashboard.html")

API = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/plate?type={t}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                  "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148",
    "Referer": "https://eq.10jqka.com.cn/",
    "Accept": "application/json, text/plain, */*",
}
BOARDS = [("concept", "概念板块"), ("industry", "行业板块")]
FIELDS = [
    "fetch_time", "trade_date", "board_type", "rank", "code", "name",
    "pct", "heat", "hot_tag", "limit_tag", "etf_code", "etf_name",
    "etf_pct", "rank_chg",
]


def fetch(board_type: str, retries: int = 3) -> list:
    url = API.format(t=board_type)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.loads(r.read().decode("utf-8"))
            if d.get("status_code") == 0 and d.get("data", {}).get("plate_list"):
                return d["data"]["plate_list"]
            last = d.get("status_msg") or "empty plate_list"
        except Exception as e:  # noqa
            last = repr(e)
        time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"fetch {board_type} failed: {last}")


def norm(row: dict, board_type: str, fetch_time: str, trade_date: str) -> dict:
    try:
        heat = float(row.get("rate") or 0)
    except (TypeError, ValueError):
        heat = 0.0
    try:
        pct = float(row.get("rise_and_fall") or 0)
    except (TypeError, ValueError):
        pct = 0.0
    try:
        etf_pct = float(row.get("etf_rise_and_fall") or 0)
    except (TypeError, ValueError):
        etf_pct = 0.0
    return {
        "fetch_time": fetch_time,
        "trade_date": trade_date,
        "board_type": board_type,
        "rank": int(row.get("order") or 0),
        "code": row.get("code") or "",
        "name": row.get("name") or "",
        "pct": f"{pct:.4f}",
        "heat": f"{heat:.1f}",
        "hot_tag": row.get("hot_tag") or "",
        "limit_tag": row.get("tag") or "",
        "etf_code": row.get("etf_product_id") or "",
        "etf_name": row.get("etf_name") or "",
        "etf_pct": f"{etf_pct:.4f}",
        "rank_chg": row.get("hot_rank_chg") or 0,
    }


def append_history(rows: list):
    os.makedirs(DATA_DIR, exist_ok=True)
    new_file = not os.path.exists(HISTORY)
    with open(HISTORY, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        w.writerows(rows)


def load_history() -> list:
    if not os.path.exists(HISTORY):
        return []
    with open(HISTORY, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def wan(x: float) -> str:
    if abs(x) >= 10000:
        return f"{x / 10000:.1f}万"
    return f"{x:.0f}"


def esc(s) -> str:
    return html.escape(str(s))


def pct_span(v: float, digits: int = 2) -> str:
    cls = "up" if v > 0 else ("down" if v < 0 else "flat")
    sign = "+" if v > 0 else ""
    return f'<span class="num {cls}">{sign}{v:.{digits}f}%</span>'


def rank_chg_html(chg: int) -> str:
    if chg > 0:
        return f'<span class="chg up">▲{chg}</span>'
    if chg < 0:
        return f'<span class="chg down">▼{abs(chg)}</span>'
    return '<span class="chg flat">—</span>'


def render_board(board_type: str, title: str, rows: list, ts: str) -> str:
    rows = sorted(rows, key=lambda r: int(r["rank"]))
    max_heat = max((float(r["heat"]) for r in rows), default=1) or 1
    out = []
    out.append(f'<section class="board"><h2>{esc(title)}<span class="cnt">{len(rows)} 个板块</span></h2>')
    out.append('<div class="thead"><span class="c-rank">#</span><span class="c-name">板块</span>'
               '<span class="c-pct">涨跌幅</span><span class="c-heat">热度</span>'
               '<span class="c-etf">关联ETF</span><span class="c-tag">标签 / 排名变化</span></div>')
    for r in rows:
        rank = int(r["rank"])
        heat = float(r["heat"])
        pct = float(r["pct"])
        etf_pct = float(r["etf_pct"])
        w = max(2.0, heat / max_heat * 100)
        badge = f'<span class="rk rk{rank}">{rank}</span>' if rank <= 3 else f'<span class="rk">{rank}</span>'
        hot_tag = f'<span class="pill">{esc(r["hot_tag"])}</span>' if r["hot_tag"] else ""
        limit_tag = f'<span class="pill pill-limit">{esc(r["limit_tag"])}</span>' if r["limit_tag"] else ""
        etf = ""
        if r["etf_name"]:
            etf = (f'<span class="etf-name">{esc(r["etf_name"])}</span>'
                   f'<span class="etf-code">{esc(r["etf_code"])}</span>')
        chg = rank_chg_html(int(float(r["rank_chg"] or 0)))
        out.append(
            '<div class="row">'
            f'<span class="c-rank">{badge}</span>'
            f'<span class="c-name"><b>{esc(r["name"])}</b><span class="code">{esc(r["code"])}</span></span>'
            f'<span class="c-pct">{pct_span(pct)}</span>'
            f'<span class="c-heat"><span class="bar"><i style="width:{w:.1f}%"></i></span>'
            f'<span class="heat-val">{wan(heat)}</span></span>'
            f'<span class="c-etf">{etf}<span class="num {"up" if etf_pct > 0 else ("down" if etf_pct < 0 else "flat")}">'
            f'{"+" if etf_pct > 0 else ""}{etf_pct:.2f}%</span></span>'
            f'<span class="c-tag">{hot_tag}{limit_tag}{chg}</span>'
            '</div>'
        )
    out.append('</section>')
    return "\n".join(out)


def build_dashboard(history: list):
    if not history:
        print("no history to render")
        return
    # 剔除休市日（如法定节假日）的重复快照，最新快照看板只展示最近一个真实交易日的数据
    try:
        from trend_board import split_trading_days
        _, closed = split_trading_days(history)
        if closed:
            history = [r for r in history if r.get("trade_date") not in set(closed)]
    except Exception as e:  # noqa
        print("warn: closed-day filter skipped:", repr(e), file=sys.stderr)
    latest_ts = history[-1]["fetch_time"]
    latest = [r for r in history if r["fetch_time"] == latest_ts]
    trade_date = latest[0]["trade_date"]

    concept = [r for r in latest if r["board_type"] == "concept"]
    industry = [r for r in latest if r["board_type"] == "industry"]

    def kpi(rows):
        if not rows:
            return ("-", "-", "-")
        s = sorted(rows, key=lambda r: int(r["rank"]))
        top = s[0]
        up = max(s, key=lambda r: float(r["pct"]))
        dn = min(s, key=lambda r: float(r["pct"]))
        return (f'{esc(top["name"])} <small>{wan(float(top["heat"]))}</small>',
                f'{esc(up["name"])} <small class="up">+{float(up["pct"]):.2f}%</small>',
                f'{esc(dn["name"])} <small class="down">{float(dn["pct"]):.2f}%</small>')

    c_top, c_up, c_dn = kpi(concept)
    i_top, i_up, i_dn = kpi(industry)

    # 快照次数
    snaps = sorted({r["fetch_time"] for r in history})

    body = f"""
<div class="wrap">
  <header>
    <div class="brand">
      <span class="logo">同花顺热榜 · 板块热度追踪</span>
      <h1>板块热榜快照</h1>
    </div>
    <div class="meta">
      <div><span class="k">数据时点</span><b>{esc(latest_ts)}</b></div>
      <div><span class="k">交易日</span><b>{esc(trade_date)}</b></div>
      <div><span class="k">累计快照</span><b>{len(snaps)} 次</b></div>
      <div><span class="k">数据来源</span><b>同花顺 App 热榜（免费公开接口）</b></div>
    </div>
  </header>

  <div class="kpis">
    <div class="kpi"><span class="lab">热度第1 · 概念</span><span class="val">{c_top}</span></div>
    <div class="kpi"><span class="lab">领涨 · 概念</span><span class="val">{c_up}</span></div>
    <div class="kpi"><span class="lab">领跌 · 概念</span><span class="val">{c_dn}</span></div>
    <div class="kpi"><span class="lab">热度第1 · 行业</span><span class="val">{i_top}</span></div>
    <div class="kpi"><span class="lab">领涨 · 行业</span><span class="val">{i_up}</span></div>
    <div class="kpi"><span class="lab">领跌 · 行业</span><span class="val">{i_dn}</span></div>
  </div>

  <div class="boards">
    {render_board("concept", "概念板块热榜", concept, latest_ts)}
    {render_board("industry", "行业板块热榜", industry, latest_ts)}
  </div>

  <footer>
    数据抓取自同花顺热榜板块接口（dq.10jqka.com.cn），与 App 内「热榜 &gt; 板块」同源；热度值为用户关注/讨论量的相对值，
    非交易时段也会小幅波动。本页仅为数据记录与展示，不构成投资建议。
  </footer>
</div>
"""
    css = """
*{box-sizing:border-box}
body{margin:0;background:#f4f6fa;color:#1b2330;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 40px}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap;margin-bottom:20px}
.brand .logo{display:inline-block;font-size:12px;letter-spacing:.08em;color:#fff;background:#e63946;padding:3px 9px;border-radius:4px;font-weight:600}
.brand h1{margin:10px 0 0;font-size:26px;letter-spacing:-.01em}
.meta{display:grid;grid-template-columns:repeat(2,auto);gap:6px 26px;font-size:12.5px;color:#5b6577}
.meta .k{color:#8a93a3;margin-right:8px}
.meta b{color:#26303f;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:20px}
.kpi{background:#fff;border:1px solid #e6eaf1;border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:4px}
.kpi .lab{font-size:11.5px;color:#8a93a3}
.kpi .val{font-size:15px;font-weight:700;color:#1b2330}
.kpi small{font-weight:600;font-size:12px;margin-left:2px}
.boards{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.board{background:#fff;border:1px solid #e6eaf1;border-radius:12px;padding:16px 16px 8px;overflow:hidden}
.board h2{margin:0 0 10px;font-size:16px;display:flex;align-items:center;gap:10px}
.board h2 .cnt{font-size:11.5px;font-weight:500;color:#8a93a3}
.thead,.row{display:grid;grid-template-columns:26px 1.15fr 74px 112px 1.15fr 1.2fr;align-items:center;gap:6px}
.thead{font-size:11px;color:#8a93a3;padding:6px 4px;border-bottom:1px solid #eef1f6}
.row{padding:9px 4px;border-bottom:1px solid #f2f4f8;font-size:13px}
.row:last-child{border-bottom:none}
.rk{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:5px;font-size:12px;font-weight:700;color:#6b7686;background:#eef1f6}
.rk1{background:#e63946;color:#fff}.rk2{background:#f77f3a;color:#fff}.rk3{background:#f4b740;color:#fff}
.c-name b{display:block;font-weight:600;color:#1b2330;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.c-name .code{font-size:10.5px;color:#a0a8b6}
.num{font-variant-numeric:tabular-nums;font-weight:700}
.up{color:#e63946}.down{color:#0e9f6e}.flat{color:#8a93a3}
.c-pct{font-size:13px}
.c-heat{display:flex;align-items:center;gap:6px}
.bar{flex:1;height:6px;border-radius:3px;background:#eef1f6;overflow:hidden}
.bar i{display:block;height:100%;border-radius:3px;background:linear-gradient(90deg,#ff8a7a,#e63946)}
.heat-val{font-size:11.5px;color:#5b6577;width:44px;text-align:right;font-variant-numeric:tabular-nums}
.c-etf{display:flex;flex-direction:column;line-height:1.35}
.etf-name{font-size:12px;color:#26303f;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.etf-code{font-size:10px;color:#a0a8b6}
.c-etf .num{font-size:12px}
.c-tag{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.pill{font-size:10.5px;padding:1px 5px;border-radius:3px;background:#fdecec;color:#d92d3a;white-space:nowrap}
.pill-limit{background:#eef4ff;color:#3b6fd8}
.chg{font-size:11px;font-weight:700}
footer{margin-top:22px;font-size:11.5px;color:#9aa3b2;line-height:1.7}
@media (max-width:1000px){.boards{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(3,1fr)}}
"""
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>同花顺热榜 · 板块热度追踪</title>
<style>{css}</style>
</head>
<body>
{body}
</body>
</html>
"""
    with open(DASHBOARD, "w", encoding="utf-8") as f:
        f.write(doc)
    print(f"dashboard written: {DASHBOARD}")


def sync_repo():
    """本地手动运行时先拉取云端最新历史，避免 history.csv 分叉（云端跑时无副作用）。"""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return
    try:
        r = subprocess.run(["git", "-C", ROOT, "pull", "--ff-only", "--quiet"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            print("repo synced with remote")
        else:
            print("warn: git pull skipped:", (r.stderr or r.stdout).strip()[:200], file=sys.stderr)
    except Exception as e:  # noqa
        print("warn: git pull skipped:", e, file=sys.stderr)


def write_github_summary(rows: list):
    """云端运行时把当次结果写成 Markdown 摘要，显示在 Actions 运行页面的 Summary 里。"""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path or not rows:
        return
    latest_ts = rows[0]["fetch_time"]
    lines = [f"## 同花顺热榜板块快照 · {latest_ts}（北京时间）", ""]
    for bt, title in BOARDS:
        sub = sorted([r for r in rows if r["board_type"] == bt], key=lambda r: int(r["rank"]))[:10]
        lines += [f"### {title} Top 10", "", "| # | 板块 | 涨跌幅 | 热度 | 状态 |", "|---:|---|---:|---:|---|"]
        for r in sub:
            pct = float(r["pct"])
            chg = int(float(r["rank_chg"] or 0))
            chg_s = f"▲{chg}" if chg > 0 else (f"▼{abs(chg)}" if chg < 0 else "")
            tags = " · ".join(x for x in (r["hot_tag"], r["limit_tag"], chg_s) if x)
            lines.append(
                f"| {r['rank']} | {r['name']} | {'+' if pct > 0 else ''}{pct:.2f}% | "
                f"{wan(float(r['heat']))} | {tags} |"
            )
        lines.append("")
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def snapshot():
    sync_repo()
    now = datetime.now(CN_TZ)
    fetch_time = now.strftime("%Y-%m-%d %H:%M:%S")
    trade_date = now.strftime("%Y-%m-%d")
    rows = []
    for bt, _ in BOARDS:
        data = fetch(bt)
        rows.extend(norm(r, bt, fetch_time, trade_date) for r in data)
    append_history(rows)
    print(f"snapshot saved: {fetch_time}, rows={len(rows)}")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true", help="only rebuild dashboard")
    args = ap.parse_args()
    if not args.no_fetch:
        rows = snapshot()
        write_github_summary(rows)
    history = load_history()
    build_dashboard(history)
    try:
        from trend_board import build_trend_dashboard
        build_trend_dashboard(history)
    except Exception as e:  # noqa
        print("warn: trend dashboard failed:", repr(e), file=sys.stderr)


if __name__ == "__main__":
    main()
