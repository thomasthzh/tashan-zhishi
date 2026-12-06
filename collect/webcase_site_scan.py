# -*- coding: utf-8 -*-
"""为「08 成熟网站设计案例」栏目的「成熟商业产品与经营模式」子分类采集候选真实官网。

这一子分类收的是**成熟商业产品自己的官网**（Airbnb、Notion、Shopify 这类），不是 GitHub 仓库，
所以候选不走 GitHub 搜索接口：

  1. 用 Wikipedia 公开 API 遍历一批「软件品类」分类页（如 Category:Accounting software），
     拿到该品类下的条目；
  2. 再取这些条目的 infobox，把里面的 website / url 参数取出来——那是产品自己的官网；
  3. 域名去重后落进 collect/cache/webcase_site/_pool.json，便于复跑。

只用公开 API，UA 里带站点地址，调用之间留间隔；不写 token、不改任何仓库。

  python collect/webcase_site_scan.py                 # 全量抓
  python collect/webcase_site_scan.py --limit-cats 8  # 只抓前 N 个分类
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "webcase_site"
POOL = CACHE / "_pool.json"
API = "https://en.wikipedia.org/w/api.php"
UA = ("thzh-idea-catalogue/1.0 (https://idea.thomasthzh.top; catalogue research) "
      "Python-urllib")

# 这些分类下的条目，多为有官网的成熟商业软件或服务
CATEGORIES = (
    "Customer relationship management software",
    "Project management software",
    "Accounting software",
    "Note-taking software",
    "Collaborative software",
    "Help desk software",
    "E-commerce software",
    "Marketing software",
    "Human resource management software",
    "Password managers",
    "Backup software",
    "Office suites",
    "Word processors",
    "Spreadsheet software",
    "Presentation software",
    "Video editing software",
    "Graphics software",
    "Web browsers",
    "Wiki software",
    "Learning management systems",
    "Mobile device management software",
)

# infobox 里取官网的几种写法
URL_PATTERNS = (
    r"website\s*=\s*\{\{URL\|(?:url\s*=\s*)?([^|\n}]+)",
    r"website\s*=\s*\{\{Official URL\|(?:url\s*=\s*)?([^|\n}]+)",
    r"website\s*=\s*\[?([^\n\]|}]+)",
    r"\|\s*website\s*=\s*([^\n\]|}]+)",
    r"url\s*=\s*(https?://[^\s\]|\}\]<>]+)",
)

SKIP_HOST = re.compile(
    r"(^|\.)(wikipedia|wikimedia|wikidata|mediawiki|wikiquote|wikisource)",
    r"(^|\.)(youtube|youtu\.be|facebook|twitter|x\.com|instagram|linkedin|reddit)",
    r"(^|\.)(github|gitlab|bitbucket|sourceforge|codeberg|gitee)",
    r"(^|\.)(archive\.org|web\.archive\.org)",
    r"(^|\.)(play\.google\.com|apps\.apple\.com)",
    r"(^|\.)(support|help|docs?|community|forum|forums|wiki|knowledge|blog)\.",
)

OK_HOST = re.compile(r"^[a-z0-9][a-z0-9-]*(\.[a-z0-9-]+)+\.?$", re.I)


def api(params: dict, tries: int = 5) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA,
                                                     "Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt + 1 < tries:
                time.sleep(12 * (attempt + 1))
                continue
            return {"error": error.code}
        except Exception:
            if attempt + 1 < tries:
                time.sleep(6)
                continue
            return {"error": "exc"}
    return {"error": "giveup"}


def category_members(name: str) -> list[str]:
    out: list[str] = []
    while True:
        data = api({"action": "query", "format": "json", "list": "categorymembers",
                    "cmlimit": "500", "cmtype": "page",
                    "cmtitle": "Category:" + name.replace(" ", "_")})
        out.extend(m["title"] for m in data.get("query", {}).get("categorymembers", []))
        if "continue" in data:
            time.sleep(1.5)
            continue
        break
    return out


def infobox_websites(titles: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    step = 20
    for start in range(0, len(titles), step):
        chunk = titles[start:start + step]
        data = api({"action": "query", "format": "json", "prop": "revisions",
                    "rvprop": "content", "rvslots": "main", "redirects": "1",
                    "titles": "|".join(chunk)})
        query = data.get("query", {})
        normalized = {q["to"]: q["from"] for q in query.get("normalized", []) or []}
        redirects = {q["to"]: q["from"] for q in query.get("redirects", []) or []}
        for page in query.get("pages", {}).values():
            title = page.get("title", "")
            source = normalized.get(title, title)
            source = redirects.get(source, source)
            try:
                text = page["revisions"][0]["slots"]["main"]["*"]
            except Exception:
                continue
            if not any(tag in text for tag in ("Infobox software", "Infobox web",
                                                "Infobox website", "Infobox company")):
                continue
            urls: list[str] = []
            for pattern in URL_PATTERNS:
                for match in re.finditer(pattern, text, re.I):
                    value = match.group(1).strip().strip("|").strip()
                    value = re.sub(r"^\[?(https?://)", r"\1", value)
                    if value.startswith("http") and " " not in value[:60]:
                        if value not in urls:
                            urls.append(value)
            if urls:
                out[source] = {"title": source, "website": urls[0], "all_urls": urls[:4]}
        time.sleep(2.2)
    return out


def host_of(url: str) -> str:
    host = urllib.parse.urlsplit(url).netloc.lower().strip()
    if host.startswith("www."):
        host = host[4:]
    if host.endswith("."):
        host = host[:-1]
    return host


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit-cats", type=int, default=0)
    parser.add_argument("--categories", default="", help="逗号分隔的分类名，覆盖默认表")
    arguments = parser.parse_args()
    names = ([c.strip() for c in arguments.categories.split(",") if c.strip()]
             if arguments.categories else list(CATEGORIES))
    if arguments.limit_cats:
        names = names[:arguments.limit_cats]

    titles: list[str] = []
    cats: dict[str, list[str]] = {}
    for name in names:
        members = category_members(name)
        cats[name] = members
        for title in members:
            if title not in titles:
                titles.append(title)
        print(f"  {name}: {len(members)}", flush=True)
        time.sleep(1.6)
    print(f"条目合计 {len(titles)}", flush=True)

    sites = infobox_websites(titles)
    print(f"取到官网的条目 {len(sites)}", flush=True)

    pool: dict[str, dict] = {}
    for title, row in sites.items():
        for url in row["all_urls"] or [row["website"]]:
            host = host_of(url)
            if not host or not OK_HOST.match(host):
                continue
            if SKIP_HOST.search(host):
                continue
            if host in pool:
                continue
            pool[host] = {
                "domain": host,
                "website": url,
                "title_source": title,
                "sources": ["Wikipedia:" + c for c in cats.get(title, [])],
            }
            break
    CACHE.mkdir(parents=True, exist_ok=True)
    POOL.write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"候选官网域名 {len(pool)} → {POOL}")
    for host, row in list(pool.items())[:40]:
        print(f"    {host:38} {row['title_source'][:36]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
