#!/usr/bin/env python3
"""为「信息差平准」栏目采集信息源站点，并实测它们的更新频率。

判定「高频率更新」不靠感觉，靠时间戳，四条取证路径：
- 订阅源：RSS/Atom。每条只取一个时间（published 优先，其次 pubDate、dc:date、updated），
  免得同一条目多个日期字段把间隔算成 0。
- 站点地图：sitemap.xml 里的 <lastmod>。
- 站点自曝的快照数据：有些站点直接公开带抓取时间戳的 JSON（价格雷达、库存大盘），
  粒度能到分钟，是最硬的一条证据。
- 页面正文：全文里的日期串（很多站是 JS 渲染，链接里没有日期）。

频率按「最近 10 条覆盖的窗口」算下限速率：订阅源只保留最近若干条，
窗口越短说明产出越猛，所以下限比平均更接近真实节奏。
原始时间戳全部留在缓存里，改口径不必重跑网络。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import email.utils
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache"
SEEDS = ROOT / "collect" / "seeds_signals.json"
OUT = CACHE / "_signals.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
FEED_PATHS = ("/feed.xml", "/rss.xml", "/feed", "/rss", "/atom.xml", "/index.xml")
SITEMAP_PATHS = ("/sitemap.xml", "/sitemap_index.xml")
# 每个站最多探这么多 URL：死链会把每个超时都吃满，路径表越短越快
SITE_BUDGET = 42  # 秒
# 有些站点直接公开自己的快照数据（价格雷达、库存大盘），条目里就带抓取时间
DATA_PATHS = ("/data/products.json", "/.well-known/price-radar.json", "/data/radar.json")
ITEM = re.compile(r"<(item|entry)\b[^>]*>(.*?)</\1>", re.S | re.I)
DATE_TEXT = re.compile(r"(20\d{2})[-/](\d{2})[-/](\d{2})(?:[T ]\d{2}:\d{2})?")
LINK_TAG = re.compile(r"""<link[^>]+rel=["']alternate["'][^>]*>""", re.I)
HREF = re.compile(r"""href=["']([^"']+)["']""", re.I)
LASTMOD = re.compile(r"<lastmod>\s*([^<]+?)\s*</lastmod>", re.I)
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def now() -> datetime:
    return datetime.now(timezone.utc)


def get(url: str, timeout: int = 9, retries: int = 3) -> tuple[int, str, str]:
    """抓一次。SSL 抖动（UNEXPECTED_EOF）偶发，失败重试几次再放弃，
    否则会把本来能读到的站点误判成「不可访问」。"""
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(4_000_000)
                charset = response.headers.get_content_charset() or "utf-8"
                return response.status, raw.decode(charset, "replace"), response.geturl()
        except urllib.error.HTTPError as error:
            return error.code, "", url
        except Exception:
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
    return 0, "", url


def parse_one_date(blob: str) -> datetime | None:
    """从一段 XML 片段里取一个时间：published 优先，其次 pubDate、dc:date、updated。"""
    for pattern in (r"<published>(.*?)</published>", r"<pubDate>(.*?)</pubDate>",
                    r"<dc:date>(.*?)</dc:date>", r"<updated>(.*?)</updated>",
                    r"<lastBuildDate>(.*?)</lastBuildDate>"):
        found = re.search(pattern, blob, re.S | re.I)
        if not found:
            continue
        text = found.group(1).strip()
        parsed = None
        try:
            parsed = email.utils.parsedate_to_datetime(text)
        except Exception:
            try:
                parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except Exception:
                parsed = None
        if parsed is None:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def summarize(stamps: list[datetime], method: str) -> dict:
    stamps = sorted(set(stamps), reverse=True)
    if not stamps:
        return {"method": method, "items_total": 0, "span_days": 0.0, "items_per_day": 0.0,
                "median_gap_hours": None, "latest_at": "", "items_7d": 0, "items_30d": 0,
                "rate_per_day": 0.0, "window_days": 0.0, "stamps": []}
    reference = now()
    gaps = [(stamps[i] - stamps[i + 1]).total_seconds() / 3600.0 for i in range(len(stamps) - 1)]
    gaps.sort()
    span_days = round((stamps[0] - stamps[-1]).total_seconds() / 3600.0 / 24.0, 2)
    # 最近 10 条覆盖的窗口 = 近期真实产出的下限速率
    window = stamps[:10]
    if len(window) >= 2:
        window_days = round((window[0] - window[-1]).total_seconds() / 3600.0 / 24.0, 3)
        rate = round(len(window) / window_days, 2) if window_days >= 0.005 else float(len(window)) * 24.0
    else:
        window_days = 0.0
        rate = float(len(window))
    return {
        "method": method,
        "items_total": len(stamps),
        "span_days": span_days,
        "items_per_day": round(len(stamps) / span_days, 2) if span_days >= 0.5 else float(len(stamps)),
        "median_gap_hours": round(gaps[len(gaps) // 2], 2) if gaps else None,
        "latest_at": stamps[0].isoformat(),
        "items_7d": sum(1 for s in stamps if reference - s <= timedelta(days=7)),
        "items_30d": sum(1 for s in stamps if reference - s <= timedelta(days=30)),
        "rate_per_day": rate,
        "window_days": window_days,
        "stamps": [s.isoformat() for s in stamps],
    }


def active_days(measured: dict, days: int = 30) -> int:
    """近 N 天里有多少个不同的日期出现过时间戳。

    用来比较「订阅源」与「站点地图」哪一边的证据更强。
    不能比速率：站点地图的 lastmod 常被按天批量重生成，
    条目数与速率都会虚高，拿速率比反而会把订阅源里
    真实的逐条发布时间挤掉（实测 Palo Alto、钛媒体等站栽在这里）。
    """
    reference = now()
    cutoff = (reference - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    future_limit = (reference + timedelta(days=1)).strftime("%Y-%m-%d")
    stamps = (measured.get("stamps") or []) if measured else []
    return len({s[:10] for s in stamps if cutoff <= s[:10] <= future_limit})


def measure_feed(xml: str) -> dict:
    stamps = []
    for _, blob in ITEM.findall(xml):
        parsed = parse_one_date(blob)
        if parsed:
            stamps.append(parsed)
    return summarize(stamps, "rss")


def measure_sitemap(xml: str) -> dict:
    stamps = []
    for blob in LASTMOD.findall(xml):
        text = blob.strip()
        parsed = None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except Exception:
            try:
                parsed = email.utils.parsedate_to_datetime(text)
            except Exception:
                parsed = None
        if parsed is None:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        stamps.append(parsed.astimezone(timezone.utc))
    return summarize(stamps, "sitemap")


def measure_json(body: str) -> dict:
    """站点自曝的快照数据：条目里带抓取/更新时间，粒度通常到分钟。"""
    stamps = []
    for blob in re.findall(r"20\d{2}-\d{2}-\d{2}[T ]\d{2}:?\d{2}(?::?\d{2})?", body):
        text = blob.replace(" ", "T")
        if len(text) == 16:
            text += ":00"
        try:
            parsed = datetime.fromisoformat(text)
        except Exception:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        stamps.append(parsed.astimezone(timezone.utc))
    return summarize(stamps, "data-json")


def extra_dates(text: str) -> set[datetime]:
    """再认两种写法：Nov 20, 2026 与 2026年11月20日。"""
    found: set[datetime] = set()
    for month, day, year in re.findall(r"\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(20\d{2})\b", text):
        key = month.lower()[:3]
        if key in MONTHS:
            try:
                found.add(datetime(int(year), MONTHS[key], int(day), tzinfo=timezone.utc))
            except ValueError:
                continue
    for year, month, day in re.findall(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text):
        try:
            found.add(datetime(int(year), int(month), int(day), tzinfo=timezone.utc))
        except ValueError:
            continue
    return found


def measure_html(html: str) -> dict:
    days = set()
    for year, month, day in DATE_TEXT.findall(html):
        try:
            days.add(datetime(int(year), int(month), int(day), tzinfo=timezone.utc))
        except ValueError:
            continue
    days |= extra_dates(html)
    reference = now()
    recent = [d for d in days if reference - d <= timedelta(days=45)]
    return summarize(recent, "html-dates")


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

    # 1) 订阅源
    candidates: list[str] = []
    # 种子自带的直连订阅源最可靠，放最前面优先探
    if seed.get("feed"):
        candidates.append(urllib.parse.urljoin(final, seed["feed"]))
    for tag in LINK_TAG.findall(html):
        href = HREF.search(tag)
        if href:
            href = href.group(1)
            if "rss" in href.lower() or "atom" in href.lower() or "xml" in href.lower():
                candidates.append(urllib.parse.urljoin(final, href))
    for path in FEED_PATHS:
        candidates.append(urllib.parse.urljoin(final, path))

    for candidate in candidates:
        if time.time() > deadline:
            break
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

    # 2) 站点地图：订阅源如果是批量刷新同一个时间戳，站点地图的 lastmod 更有说服力，
    #    所以两边都测，取证据更强的一方。
    sitemap_measured = {}
    for path in SITEMAP_PATHS:
        if time.time() > deadline:
            break
        candidate = urllib.parse.urljoin(final, path)
        code, body, _ = get(candidate, timeout=9)
        if code != 200 or "<" not in body[:400]:
            continue
        measured = measure_sitemap(body)
        if measured["items_total"] >= 2:
            sitemap_measured = measured
            record["sitemap_url"] = candidate
            break

    if sitemap_measured:
        # 两边都测，取证据更强的一方：比的是「近 30 天里有几天更新过」，
        # 不是速率。站点地图的 lastmod 常被按天批量重生成，速率虚高，
        # 拿速率比会把订阅源里真实的逐条发布时间挤掉。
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
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seeds", default=str(SEEDS), help="种子清单路径，默认 seeds_signals.json")
    parser.add_argument("--out", default=str(OUT), help="探测结果缓存路径，默认 collect/cache/_signals.json")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)
    seeds_path = Path(arguments.seeds)
    out_path = Path(arguments.out)
    seeds = json.loads(seeds_path.read_text(encoding="utf-8"))
    existing: dict = {}
    if out_path.exists() and not arguments.refresh:
        existing = json.loads(out_path.read_text(encoding="utf-8"))
    todo = [s for s in seeds if s["url"] not in existing]
    print(f"候选 {len(seeds)} 个 → 本轮探测 {len(todo)} 个")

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
            if done % 40 == 0:
                out_path.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
            time.sleep(0.05)

    out_path.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in existing.values() if r.get("measured", {}).get("items_total"))
    print(f"记录 {len(existing)} 份，其中 {ok} 份量到时间戳 → {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
