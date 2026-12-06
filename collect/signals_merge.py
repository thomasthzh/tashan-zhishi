#!/usr/bin/env python3
"""把实测过的信息源并进 catalog.json 的 signals 数组。

口径统一成「近 30 天里有几天更新过」——四条取证路径都能算，且可横向比较：
- 订阅源 / 站点地图 / 快照数据：条目时间戳去重成日期，统计近 30 天出现过的日期；
- 页面日期：同样是日期集合。
订阅源与快照数据另外能给出「每天多少条」，只写进详情卡，不混进可比的节奏列。

站点地图的 lastmod 常是按天批量重生成，「最近 10 条」会算出假速率（曾经一天算成 240 条），
所以节奏一律以日期覆盖为准；订阅源与快照数据的窗口速率可信，用来分「小时级」。

准入线：近 30 天至少更新过 2 天——只要是真的在动就收，量不到的不进站。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
SCAN = ROOT / "collect" / "cache" / "_signals.json"
MANUAL = ROOT / "collect" / "manual_signals.json"


def cadence_label(active30: int, rate: float | None, gap: float | None) -> str:
    """节奏标签只按实测分级，不夸大。"""
    if rate is not None:
        if gap is not None and gap <= 3 and rate >= 3:
            return "小时级"
        if rate >= 2:
            return "每日多次"
        if rate >= 0.7:
            return "每日"
    if active30 >= 26:
        return "每日"
    if active30 >= 12:
        return "每周数次"
    if active30 >= 4:
        return "每周"
    return "不定期"


KIND_HINTS = [
    ("漏洞 / 安全情报", ("漏洞", "安全", "cve", "exploit", "vulnerab", "patch", "advisory")),
    ("价格 / 成本情报", ("价格", "定价", "报价", "比价", "pricing", "cost", "cheap", "discount price")),
    ("优惠 / 折扣情报", ("折扣", "优惠", "特价", "直降", "deal", "coupon", "promo", "giveaway", "折扣情报")),
    ("基础设施 / 价格雷达", ("vps", "服务器", "主机", "线路", "带宽", "机房", "云服务器", "server", "hosting", "gpu 租用")),
    ("论文 / 研究速递", ("论文", "研究", "学术", "paper", "arxiv", "benchmark report")),
    ("模型发布 / Changelog", ("更新日志", "变更日志", "发布记录", "changelog", "release notes")),
    ("社区 / 热榜", ("社区", "热榜", "论坛", "讨论", "community", "forum", "discussion")),
    ("榜单 / 评测", ("榜单", "排行", "评测", "测评", "leaderboard", "ranking", "benchmark")),
    ("工具目录 / 排行", ("导航", "目录", "合集", "工具库", "导航站", "awesome")),
]


def refine_kind(current: str, blob: str) -> str:
    """按站点自己的标题与简介，把矿出来的条目归到更准的门类。"""
    low = blob.lower()
    for kind, keys in KIND_HINTS:
        if any(k in low for k in keys):
            return kind
    return current


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-active-days", type=int, default=2, help="近 30 天至少几天更新过")
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    scanned = json.loads(SCAN.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    reference = datetime.now(timezone.utc)
    cutoff = (reference - timedelta(days=29)).strftime("%Y-%m-%d")
    future_limit = (reference + timedelta(days=1)).strftime("%Y-%m-%d")

    kept: list[dict] = []
    skipped: list[dict] = []
    for url, row in scanned.items():
        measured = row.get("measured") or {}
        method = row.get("method") or measured.get("method") or ""
        stamps = measured.get("stamps") or []
        # 未来的日期是预告、预约或历史表里的排期，不是「更新过」——不算数
        valid = [s for s in stamps if s[:10] <= future_limit]
        days = sorted({s[:10] for s in valid})
        active30 = sum(1 for d in days if d >= cutoff)
        active7 = sum(1 for d in days if d >= (reference - timedelta(days=7)).strftime("%Y-%m-%d"))
        window = measured.get("window_days") or 0.0
        window_rate = measured.get("rate_per_day")
        gap = measured.get("median_gap_hours")
        items = measured.get("items_total", 0)

        if row.get("http_status") != 200:
            skipped.append({"url": url, "why": f"站点不可访问（HTTP {row.get('http_status')}）"})
            continue

        rate = None
        if method in ("rss", "data-json") and window_rate is not None and window >= 0.005:
            rate = window_rate
        if method in ("rss", "data-json") and rate is None and active30 >= 8:
            rate = active30 / 30.0

        if active30 < arguments.min_active_days:
            skipped.append({
                "url": url,
                "why": (f"近 30 天只有 {active30} 天更新过（取值方式 {method or '无'}，"
                        f"共认出 {len(days)} 个日期），达不到准入线"),
            })
            continue
        label = cadence_label(active30, rate, gap)

        latest = valid[0] if valid else ""
        latest_day = latest[:10]
        source = {"rss": f"订阅源 {row.get('feed_url')}",
                  "sitemap": f"站点地图 {row.get('sitemap_url')}",
                  "data-json": f"站点快照数据 {row.get('data_url')}"}.get(method, "页面内容")
        if method in ("rss", "data-json"):
            basis = (f"{source} 的最近 {items} 条覆盖 {window} 天，约 {rate} 条/天"
                     f"（按最近 10 条的窗口估算）")
        else:
            basis = (f"{source} 的 {items} 个时间戳去重后有 {len(days)} 个日期，"
                     f"近 30 天里有 {active30} 天更新过")
        basis += f"，最新一条 {latest_day}"
        name = row.get("name") or ""
        title = (row.get("title") or "").strip()
        # 矿出来的候选名常常就是域名；这时用站点自己的标题更像样
        if title and ("." in name and " " not in name):
            name = title
        kind = row.get("kind") or "信息源"
        if "." in (row.get("name") or "") and " " not in (row.get("name") or ""):
            kind = refine_kind(kind, f"{title} {row.get('description') or ''}")
        language = row.get("language") or ""
        if not language:
            # 没标注语言时，看标题与简介里有没有汉字；都没有就按英文站处理
            blob = f"{row.get('title') or ''} {row.get('description') or ''} {row.get('name') or ''}"
            language = "中文" if re.search(r"[\u4e00-\u9fff]", blob) else "英文"
        kept.append({
            "id": "",
            "name": name or title or url,
            "url": url,
            "final_url": row.get("final_url", url),
            "kind": kind,
            "language": language,
            "description": (row.get("description") or "").strip()[:300],
            "note": row.get("note", ""),
            "cadence": label,
            "cadence_hours": gap,
            "items_total": items,
            "span_days": measured.get("span_days"),
            "active_days_30d": active30,
            "active_days_7d": active7,
            "items_per_day": rate,
            "items_7d": measured.get("items_7d", 0),
            "items_30d": measured.get("items_30d", 0),
            "latest_at": latest,
            "feed_url": row.get("feed_url", ""),
            "measure_method": method,
            "evidence": f"{today} 核对：{basis}。",
            "evidence_url": row.get("feed_url") or row.get("sitemap_url") or row.get("data_url") or url,
            "evidence_urls": [row.get("feed_url") or row.get("sitemap_url") or row.get("data_url") or url],
            "status": ("订阅源可访问，条目发布时间逐条解析；未逐条阅读正文。"
                       if method == "rss" else
                       "站点公开的快照数据可访问，抓取时间逐条解析；未逐条阅读正文。"
                       if method == "data-json" else
                       "站点地图可访问，lastmod 逐条解析；未取到订阅源。"
                       if method == "sitemap" else
                       "首页可访问，日期取自页面内容；未取到订阅源，更新频率精度较低。"),
            "verified_date": today,
            "round": 1,
        })

    # 同源去重：主页与它的订阅源指向同一个站，只留证据最足的那条
    by_host: dict[str, dict] = {}
    for row in kept:
        host = row["url"].split("/")[2].lower().replace("www.", "")
        previous = by_host.get(host)
        if previous is None:
            by_host[host] = row
            continue
        better = (row["active_days_30d"], row["items_total"]) > (previous["active_days_30d"], previous["items_total"])
        if better:
            by_host[host] = row
    aliases = len(kept) - len(by_host)
    kept = list(by_host.values())

    # 人工核对的一批：浏览器渲染后逐页看过，能说清依据，但拿不到条目时间戳
    if MANUAL.exists():
        for row in json.loads(MANUAL.read_text(encoding="utf-8")):
            kept.append({
                "id": "",
                "name": row["name"],
                "url": row["url"],
                "final_url": row["url"],
                "kind": row["kind"],
                "language": row["language"],
                "description": "",
                "note": row.get("note", ""),
                "cadence": row["cadence"],
                "cadence_hours": None,
                "items_total": None,
                "span_days": None,
                "active_days_30d": None,
                "active_days_7d": None,
                "items_per_day": None,
                "items_7d": None,
                "items_30d": None,
                "latest_at": "",
                "feed_url": "",
                "measure_method": row.get("measure_method", "manual"),
                "evidence": row["evidence"],
                "evidence_url": row["url"],
                "evidence_urls": [row["url"]],
                "status": row.get("status", ""),
                "verified_date": today,
                "round": 1,
                "sort_rate": row.get("sort_rate", 0.5),
            })

    kept.sort(key=lambda x: (-(x.get("sort_rate") if x.get("sort_rate") is not None
                              else (x.get("active_days_30d") or 0)), x["name"]))
    for index, row in enumerate(kept, start=1):
        row["id"] = f"signal-{index:03d}"

    print(f"实测够格 {len(kept)} 个 / 探测 {len(scanned)} 个（同源合并 {aliases} 条）")
    print("类型分布:", dict(Counter(x["kind"] for x in kept).most_common()))
    print("节奏分布:", dict(Counter(x["cadence"] for x in kept).most_common()))
    print("语言分布:", dict(Counter(x["language"] for x in kept).most_common()))
    print("取值方式:", dict(Counter(x["measure_method"] for x in kept).most_common()))
    if skipped:
        print(f"\n未收录 {len(skipped)} 个：")
        for row in skipped:
            print(f"  {row['url'][:50]:50} {row['why']}")
    if arguments.dry_run:
        print("\n预览：")
        for row in kept:
            print(f"  {row['id']} {row['name'][:18]:18} {row['kind'][:12]:12} {row['cadence']:6}"
                  f" 30天更新 {str(row.get('active_days_30d') or '-'):>4} 天  {row['language']}")
        return 0

    catalog["signals"] = kept
    counts = catalog.setdefault("counts", {})
    counts["signals"] = len(kept)
    counts["signals_zh"] = sum(1 for x in kept if x["language"] == "中文")
    counts["signals_en"] = sum(1 for x in kept if x["language"] == "英文")
    counts["signals_daily"] = sum(1 for x in kept if x["cadence"] in ("小时级", "每日多次", "每日"))
    counts["signals_with_feed"] = sum(1 for x in kept if x["feed_url"])
    counts["signals_manual"] = sum(1 for x in kept if x["measure_method"] == "manual")
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n写入 signals {len(kept)} 条 → {DATA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
