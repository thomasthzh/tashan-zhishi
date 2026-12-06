#!/usr/bin/env python3
"""把本轮实测合格的新信息源**追加**进 catalog.json 的 signals 数组。

与 signals_merge.py 的区别只有一条：那个脚本会整段重写 signals，
本脚本只往后追加——既有条目一个字段都不动，新条目编号接在现有最大号后面。
判定口径完全复用 signals_merge.py 的 cadence_label / refine_kind，保证两批可比。

  python collect/signals_append.py --dry-run
  python collect/signals_append.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collect"))
from signals_merge import cadence_label, refine_kind  # noqa: E402  复用同一套口径

DATA = ROOT / "data" / "catalog.json"
SCAN = ROOT / "collect" / "cache" / "_signals_r49.json"
CURATED = ROOT / "collect" / "signals_curated_r49.json"


def host_of(url: str) -> str:
    return url.split("/")[2].lower().replace("www.", "") if "//" in url else ""


def section_key(url: str) -> str:
    """同域不同栏目算不同信源（如 arxiv.org 的 cs.AI 与 cs.HC、microsoft.com 的研究与安全）。"""
    parts = url.split("/")
    host = parts[2].lower().replace("www.", "")
    tail = "/".join(parts[3:5]).rstrip("/").lower()
    return host + "/" + tail


def build_entry(row: dict, today: str, reference: datetime, next_id: int, round_no: int) -> dict:
    measured = row.get("measured") or {}
    method = row.get("method") or measured.get("method") or ""
    stamps = measured.get("stamps") or []
    future_limit = (reference + timedelta(days=1)).strftime("%Y-%m-%d")
    valid = [s for s in stamps if s[:10] <= future_limit]
    days = sorted({s[:10] for s in valid})
    cutoff = (reference - timedelta(days=29)).strftime("%Y-%m-%d")
    active30 = sum(1 for d in days if d >= cutoff)
    active7 = sum(1 for d in days if d >= (reference - timedelta(days=7)).strftime("%Y-%m-%d"))
    window = measured.get("window_days") or 0.0
    window_rate = measured.get("rate_per_day")
    gap = measured.get("median_gap_hours")
    items = measured.get("items_total", 0)

    rate = None
    if method in ("rss", "data-json") and window_rate is not None and window >= 0.005:
        rate = window_rate
    if method in ("rss", "data-json") and rate is None and active30 >= 8:
        rate = active30 / 30.0

    label = cadence_label(active30, rate, gap)
    latest = valid[0] if valid else ""
    source = {"rss": f"订阅源 {row.get('feed_url')}",
              "sitemap": f"站点地图 {row.get('sitemap_url')}",
              "data-json": f"站点快照数据 {row.get('data_url')}"}.get(method, "页面内容")
    if method in ("rss", "data-json"):
        basis = (f"{source} 的最近 {items} 条覆盖 {window} 天，约 {rate} 条/天"
                 f"（按最近 10 条的窗口估算）")
    else:
        basis = (f"{source} 的 {items} 个时间戳去重后有 {len(days)} 个日期，"
                 f"近 30 天里有 {active30} 天更新过")
    basis += f"，最新一条 {latest[:10]}"

    name = row.get("name") or ""
    title = (row.get("title") or "").strip()
    if title and ("." in name and " " not in name):
        name = title
    kind = row.get("kind") or "信息源"
    language = row.get("language") or ""
    if not language:
        blob = f"{row.get('title') or ''} {row.get('description') or ''} {row.get('name') or ''}"
        language = "中文" if re.search(r"[\u4e00-\u9fff]", blob) else "英文"

    status = ("订阅源可访问，条目发布时间逐条解析；未逐条阅读正文。"
              if method == "rss" else
              "站点公开的快照数据可访问，抓取时间逐条解析；未逐条阅读正文。"
              if method == "data-json" else
              "站点地图可访问，lastmod 逐条解析；未取到订阅源。"
              if method == "sitemap" else
              "首页可访问，日期取自页面内容；未取到订阅源，更新频率精度较低。")

    return {
        "id": f"signal-{next_id:03d}",
        "name": name,
        "url": row.get("url"),
        "final_url": row.get("final_url") or row.get("url"),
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
        "evidence_url": row.get("feed_url") or row.get("sitemap_url") or row.get("data_url") or row.get("url"),
        "evidence_urls": [row.get("feed_url") or row.get("sitemap_url") or row.get("data_url") or row.get("url")],
        "status": status,
        "verified_date": today,
        "round": round_no,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-active-days", type=int, default=2)
    parser.add_argument("--round", type=int, default=0, help="写入条目的轮次，默认取 latest_round + 1")
    parser.add_argument("--scan", default=str(SCAN), help="探测结果缓存路径，默认 collect/cache/_signals_r49.json")
    parser.add_argument("--curated", default=str(CURATED), help="定稿覆盖文件，默认 collect/signals_curated_r49.json")
    arguments = parser.parse_args()

    scan_path = Path(arguments.scan)
    curated_path = Path(arguments.curated)
    if not scan_path.exists():
        print(f"没有 {scan_path}，先跑 collect/signals_scan.py --seeds ... --out ...")
        return 1

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    existing = catalog.get("signals") or []
    scanned = json.loads(scan_path.read_text(encoding="utf-8"))
    curated = json.loads(curated_path.read_text(encoding="utf-8")) if curated_path.exists() else {}

    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    reference = datetime.now(timezone.utc)
    round_no = arguments.round or int(catalog.get("latest_round") or 0) + 1

    numbers = [int(m.group(1)) for s in existing
               for m in [re.match(r"signal-(\d+)$", str(s.get("id") or ""))] if m]
    next_id = (max(numbers) if numbers else 0) + 1

    existing_hosts = {host_of(s.get("url") or "") for s in existing}
    existing_hosts |= {host_of(s.get("final_url") or "") for s in existing}
    batch_keys: set[str] = set()
    # 同一条订阅源可能以不同地址出现（站点首页与它的 /feed 路径），
    # 按栏目去重挡不住，所以再按订阅源地址去一次重。
    seen_feeds = {s.get("feed_url") for s in existing if s.get("feed_url")}

    added, skipped = [], []
    for url, row in scanned.items():
        if row.get("http_status") != 200:
            skipped.append((url, f"站点不可访问（HTTP {row.get('http_status')}）"))
            continue
        entry = build_entry(row, today, reference, next_id, round_no)
        if (entry["active_days_30d"] or 0) < arguments.min_active_days:
            skipped.append((url, f"近 30 天只有 {entry['active_days_30d']} 天更新过，达不到准入线"))
            continue
        host = host_of(entry["url"])
        if host in existing_hosts:
            skipped.append((url, f"同域已收录（{host}）"))
            continue
        key = section_key(entry["url"])
        if key in batch_keys:
            skipped.append((url, "本批次内同栏目重复"))
            continue
        feed = entry.get("feed_url") or ""
        if feed and feed in seen_feeds:
            skipped.append((url, f"同一订阅源已收录（{feed}）"))
            continue

        override = curated.get(url) or curated.get(entry["url"]) or {}
        for field in ("name", "kind", "language", "note", "description"):
            if override.get(field):
                entry[field] = override[field]
        if override.get("kind"):
            entry["kind"] = override["kind"]

        batch_keys.add(key)
        if feed:
            seen_feeds.add(feed)
        # 批内按栏目去重即可：同一站点的不同栏目（如 microsoft.com 的研究 / 安全）
        # 是两条独立信源，只有整站已被目录收录时才跳过。
        added.append(entry)
        next_id += 1

    print(f"追加 {len(added)} 条，跳过 {len(skipped)} 条")
    kinds: dict[str, int] = {}
    cadences: dict[str, int] = {}
    for entry in added:
        kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
        cadences[entry["cadence"]] = cadences.get(entry["cadence"], 0) + 1
    print("类型分布：", kinds)
    print("节奏分布：", cadences)
    if skipped:
        print(f"\n未收录 {len(skipped)} 个：")
        for url, why in skipped:
            print(f"  {url[:60]:60} {why}")

    if arguments.dry_run:
        print("\n预览：")
        for entry in added:
            print(f"  {entry['id']} {entry['name'][:26]:26} {entry['kind'][:14]:14} "
                  f"{entry['cadence']:6} 30天更新 {str(entry['active_days_30d']):>4} 天 "
                  f"{entry['measure_method']:9} {entry['language']}")
        return 0

    if not added:
        return 1

    catalog["signals"] = existing + added
    catalog["latest_round"] = round_no
    catalog["updated"] = today
    counts = catalog.setdefault("counts", {})
    signals = catalog["signals"]
    counts["signals"] = len(signals)
    counts["signals_zh"] = sum(1 for x in signals if x.get("language") == "中文")
    counts["signals_en"] = sum(1 for x in signals if x.get("language") == "英文")
    counts["signals_daily"] = sum(
        1 for x in signals if x.get("cadence") in ("小时级", "每日多次", "每日"))
    counts["signals_with_feed"] = sum(1 for x in signals if x.get("feed_url"))
    counts["signals_manual"] = sum(1 for x in signals if x.get("measure_method") == "manual")
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"\n已追加 {len(added)} 条 → {DATA}")
    print(f"signals = {counts['signals']}（原有 {len(existing)}），latest_round = {round_no}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
