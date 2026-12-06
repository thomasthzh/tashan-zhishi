#!/usr/bin/env python3
"""「信息差平准」扩展取证：比 signals_scan.py 多找三条证据路径。

为什么另写一个而不改 signals_scan.py：那个脚本被历轮复用，
改它的取证路径会让旧批次的实测口径悄悄变掉。这一份只在本轮用，
产出记录的结构与 signals_scan.py 完全一致，signals_append.py 可以直接读。

多出来的三条路径：
- robots.txt：很多站把 Sitemap 写在 robots.txt 里，首页与 <link rel=alternate> 都不提。
- 站点地图索引的子表：/sitemap_index.xml 里只有几条 lastmod，
  真正的条目时间在子表里（按 <sitemap><loc> 跟进，最多 MAX_CHILD 张）。
- 更宽的订阅源路径表：/blog/feed、/news/rss、/rss/all 这类非标准路径。

另外允许种子用 sitemap 字段直接指定站点地图地址。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collect"))
from signals_scan import (  # noqa: E402  复用同一条取证与汇总口径
    DATA_PATHS,
    HREF,
    HEADERS,
    ITEM,
    LASTMOD,
    LINK_TAG,
    active_days,
    get,
    measure_feed,
    measure_html,
    measure_json,
    measure_sitemap,
    summarize,
)

CACHE = ROOT / "collect" / "cache"

FEED_PATHS_EXT = (
    "/feed", "/feed/", "/feed.xml", "/feed/index.xml", "/rss", "/rss/", "/rss.xml",
    "/rss/index.xml", "/atom.xml", "/atom", "/index.xml", "/feed.rss", "/rss2.xml",
    "/blog/feed", "/blog/feed.xml", "/blog/rss", "/blog/index.xml", "/blog.rss",
    "/news/feed", "/news/rss", "/news/feed.xml", "/news/index.xml",
    "/posts/feed", "/articles/feed", "/en/feed", "/en/rss", "/rss/all",
    "/feeds/posts/default", "/feed/all", "/blog/feeds/posts/default",
)
SITEMAP_PATHS_EXT = (
    "/sitemap.xml", "/sitemap_index.xml", "/sitemap-index.xml", "/sitemap/sitemap.xml",
    "/sitemap/sitemap-index.xml", "/wp-sitemap.xml", "/sitemap1.xml",
    "/sitemap-posts.xml", "/sitemap/post-sitemap.xml", "/sitemap/news-sitemap.xml",
)
MAX_CHILD = 8
SITE_BUDGET = 60  # 秒：多探 robots.txt 与子表，比基础版给得宽
SITEMAP_LOC = re.compile(r"<sitemap>\s*(.*?)</sitemap>", re.S | re.I)
LOC = re.compile(r"<loc>\s*([^<]+?)\s*</loc>", re.I)


def discover_robots(base: str, deadline: float) -> tuple[list[str], list[str]]:
    """从 robots.txt 里挖 Sitemap 与看起来像订阅源的地址。"""
    if time.time() > deadline:
        return [], []
    code, body, _ = get(urllib.parse.urljoin(base, "/robots.txt"), timeout=8, retries=2)
    if code != 200 or not body:
        return [], []
    sitemaps, feeds = [], []
    for line in body.splitlines():
        low = line.strip().lower()
        if low.startswith("sitemap:"):
            target = line.split(":", 1)[1].strip()
            if target.startswith("http"):
                sitemaps.append(target)
        elif low.startswith("allow:") or low.startswith("disallow:"):
            target = line.split(":", 1)[1].strip()
            if re.search(r"(feed|rss|atom)", target, re.I) and target.startswith("/"):
                feeds.append(urllib.parse.urljoin(base, target))
    return sitemaps[:6], feeds[:4]


def measure_sitemap_deep(base: str, seed: dict, deadline: float,
                         robots_sitemaps: list[str]) -> tuple[dict, str]:
    """测站点地图：种子指定的、robots.txt 里的、常见路径的；命中索引就跟进子表。"""
    candidates: list[str] = []
    if seed.get("sitemap"):
        candidates.append(urllib.parse.urljoin(base, seed["sitemap"]))
    candidates += robots_sitemaps
    candidates += [urllib.parse.urljoin(base, path) for path in SITEMAP_PATHS_EXT]

    for candidate in candidates:
        if time.time() > deadline:
            break
        code, body, _ = get(candidate, timeout=9)
        if code != 200 or "<" not in body[:400]:
            continue
        measured = measure_sitemap(body)
        stamps = list(measured.get("stamps") or [])
        # 站点地图索引：条目时间在子表里
        children = [loc for block in SITEMAP_LOC.findall(body) for loc in LOC.findall(block)]
        for child in children[:MAX_CHILD]:
            if time.time() > deadline:
                break
            code2, body2, _ = get(child.strip(), timeout=9)
            if code2 != 200 or "<" not in body2[:400]:
                continue
            stamps += list(measure_sitemap(body2).get("stamps") or [])
        if len(stamps) < 2:
            continue
        if stamps != (measured.get("stamps") or []):
            parsed = []
            for text in stamps:
                try:
                    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
                except Exception:
                    continue
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                parsed.append(value.astimezone(timezone.utc))
            measured = summarize(parsed, "sitemap")
        if measured["items_total"] >= 2:
            return measured, candidate
    return {}, ""


def probe(seed: dict) -> dict:
    url = seed["url"]
    deadline = time.time() + SITE_BUDGET
    status, html, final = get(url)
    record = {
        "url": url,
        "final_url": final,
        "http_status": status,
        "title": "",
        "description": "",
        "feed_url": "",
        "measured": {},
        "method": "",
    }
    if status != 200 or not html:
        record["error"] = f"HTTP {status}"
        return record

    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if title:
        record["title"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title.group(1))).strip()[:160]
    desc = re.search(r"""<meta[^>]+name=["']description["'][^>]*content=["']([^"']{0,400})["']""", html, re.I)
    if not desc:
        desc = re.search(r"""<meta[^>]+property=["']og:description["'][^>]*content=["']([^"']{0,400})["']""", html, re.I)
    if desc:
        record["description"] = desc.group(1).strip()[:400]

    robots_sitemaps, robots_feeds = discover_robots(final, deadline)

    # 1) 订阅源
    candidates: list[str] = []
    if seed.get("feed"):
        candidates.append(urllib.parse.urljoin(final, seed["feed"]))
    for tag in LINK_TAG.findall(html):
        href = HREF.search(tag)
        if href:
            value = href.group(1)
            if "rss" in value.lower() or "atom" in value.lower() or "xml" in value.lower():
                candidates.append(urllib.parse.urljoin(final, value))
    candidates += robots_feeds
    candidates += [urllib.parse.urljoin(final, path) for path in FEED_PATHS_EXT]

    seen: set[str] = set()
    for candidate in candidates:
        if time.time() > deadline:
            break
        if candidate in seen:
            continue
        seen.add(candidate)
        code, body, _ = get(candidate, timeout=9)
        if code != 200 or "<" not in body[:400]:
            continue
        if not re.search(r"<(rss|feed)\b", body[:2000], re.I):
            continue
        measured = measure_feed(body)
        if measured["items_total"] >= 2:
            record["feed_url"] = candidate
            record["measured"] = measured
            record["rss_measured"] = measured
            record["method"] = "rss"
            break

    # 2) 站点地图（含索引子表）
    sitemap_measured, sitemap_url = measure_sitemap_deep(final, seed, deadline, robots_sitemaps)
    if sitemap_measured:
        record["sitemap_url"] = sitemap_url
        if not record["measured"] or active_days(sitemap_measured) > active_days(record["measured"]):
            record["measured"] = sitemap_measured
            record["method"] = "sitemap"
        record["sitemap_measured"] = sitemap_measured

    # 3) 站点自曝的快照数据
    for path in DATA_PATHS:
        if time.time() > deadline:
            break
        candidate = urllib.parse.urljoin(final, path)
        code, body, _ = get(candidate, timeout=12)
        if code != 200 or "{" not in body[:200]:
            continue
        measured = measure_json(body)
        if measured["items_total"] >= 3:
            record["data_url"] = candidate
            record["measured"] = measured
            record["method"] = "data-json"
            return record

    if record["measured"]:
        return record

    # 4) 页面正文里的日期
    record["measured"] = measure_html(html)
    record["method"] = "html-dates"
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workers", type=int, default=10)
    arguments = parser.parse_args()

    seeds = json.loads(Path(arguments.seeds).read_text(encoding="utf-8"))
    out_path = Path(arguments.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict = {}
    if out_path.exists():
        existing = json.loads(out_path.read_text(encoding="utf-8"))
    todo = [s for s in seeds if s["url"] not in existing]
    print(f"候选 {len(seeds)} 个 → 本轮探测 {len(todo)} 个", flush=True)

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=arguments.workers) as pool:
        futures = {pool.submit(probe, seed): seed for seed in todo}
        for future in concurrent.futures.as_completed(futures):
            seed = futures[future]
            try:
                record = future.result()
            except Exception as error:
                record = {"url": seed["url"], "error": f"{type(error).__name__}: {error}"}
            record["name"] = seed.get("name", "")
            record["kind"] = seed.get("kind", "")
            record["language"] = seed.get("language", "")
            record["note"] = seed.get("note", "")
            existing[seed["url"]] = record
            done += 1
            if done % 10 == 0:
                print(f"  {done}/{len(todo)}", flush=True)
            if done % 30 == 0:
                out_path.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")

    out_path.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in existing.values() if (r.get("measured") or {}).get("items_total"))
    print(f"记录 {len(existing)} 份，其中 {ok} 份量到时间戳 → {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
