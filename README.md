# 同花顺热榜 · 板块热度追踪

每个交易日收盘后（北京时间 15:10）自动抓取同花顺 App「热榜 > 板块」的**概念板块 / 行业板块**热榜快照，累积历史并生成看板。

## 文件

| 文件 | 说明 |
|---|---|
| `ths_hot_tracker.py` | 抓取脚本（仅用 Python 标准库，无第三方依赖） |
| `trend_board.py` | 5 日趋势看板生成器（读 history.csv，输出 `trend.html`） |
| `data/history.csv` | 历史快照（每次抓取追加 40 行：概念 20 + 行业 20） |
| `dashboard.html` | 最新快照看板（纯单文件 HTML） |
| `trend.html` | 5 日趋势看板：一个板块一行（按最新交易日排名排序），横向 5 个交易日，每格 = 排名 / 涨跌幅 / 热度，最右为最新状态（连续X天上榜、N家涨停） |
| `index.html` | 入口页，链接到趋势看板与最新快照看板 |
| `.github/workflows/ths-hot-tracker.yml` | GitHub Actions 定时任务（UTC 07:10 周一至周五 = 北京时间 15:10） |

## 本地运行

```bash
python ths_hot_tracker.py            # 抓一次快照 + 写入 history.csv + 重绘 dashboard.html
python ths_hot_tracker.py --no-fetch # 不抓取，仅用已有历史重绘看板
```

## 数据字段（history.csv）

`fetch_time`（北京时间）、`trade_date`、`board_type`（concept/industry）、`rank`、`code`、`name`、`pct`（涨跌幅%）、`heat`（热度值）、`hot_tag`（如「连续46天上榜」）、`limit_tag`（如「9家涨停」）、`etf_code`、`etf_name`、`etf_pct`、`rank_chg`（排名变化，正=上升）。

## 5 日趋势口径

- 只统计真实交易日：周六、周日直接排除；工作日中的休市日（法定节假日）按数据自动识别——若当天收盘快照与上一交易日全部共同板块的涨跌幅完全一致，判定为未开盘，不占交易日列（原始记录仍保留在 history.csv，看板页脚会注明被剔除的日期）。最新快照看板同样跳过休市日。
- 每个交易日取 **15:00:00 之后最早的一次快照**作为「收盘快照」；若当天没有 15:00 后的快照，则取当天最后一次。
- 展示最近 5 个交易日的收盘快照；不足 5 天时，未来交易日显示「待积累」占位。
- 板块行为该榜单全部 20 个板块按最新交易日排名排序；前几天在榜、最新交易日已掉出的板块补在末尾（最多 10 行），当天缺失的格子显示「未上榜」。

## 数据来源

同花顺热榜公开接口（免费、无需登录）：

- 概念板块：`https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/plate?type=concept`
- 行业板块：`https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/plate?type=industry`

接口为 App 内部公开接口、无官方文档，字段可能变化；热度值基于用户关注/讨论量，非交易时段也会小幅波动。本项目仅做数据记录与展示，不构成投资建议。

## 注意

- GitHub Actions 的 cron 在高峰期可能延迟几分钟到几十分钟触发。
- 法定节假日也会触发，会多记一条休市快照（热度可能与上一交易日略有差异），不影响排名。
- 公开仓库若连续 60 天无人工活动，GitHub 可能自动暂停 schedule，到 Actions 页面手动 Enable / Run workflow 即可恢复。
