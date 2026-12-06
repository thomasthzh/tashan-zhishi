
# -*- coding: utf-8 -*-
"""为「12 炫酷嘉豪交互设计」的「标杆创意官网」子分类采集候选真实官网。

这一子分类收的是**真实官网本身**（品牌官网、设计工作室站、作品集站），
不是 GitHub 仓库——所以候选不走 GitHub 搜索接口，而是从设计导航站／聚合页的
HTML 里把外链域名挖出来，再逐个官网直连核实。

只用公开页面，不写 token、不做登录。结果落在 collect/cache/site/ 里便于复跑。

  python collect/site_scan.py                 # 抓聚合页，抽域名
  python collect/site_scan.py --pages 2       # 聚合页翻页（部分站点支持 ?page=N）
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "site"
POOL = CACHE / "_pool.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

# 设计导航站 / 聚合页
GALLERIES = [
    ("godly", "https://godly.website/websites"),
    ("lapa", "https://lapa.ninja/"),
    ("minimal", "https://minimal.gallery/"),
    ("landingfolio", "https://www.landingfolio.com/"),
    ("curated", "https://www.curated.design/"),
    ("designspiration", "https://www.designspiration.com/"),
    ("codrops", "https://tympanus.net/codrops/"),
    ("webdesignerdepot", "https://www.webdesignerdepot.com/"),
]

# 聚合页自己的域名与 CDN / 统计 / 社交 / 平台类域名，挖域名时一律丢掉
JUNK_HOST = re.compile(
    r"^(www\.)?(google|gstatic|googleapis|google-analytics|googletagmanager|doubleclick|"
    r"facebook|twitter|x\.com|instagram|linkedin|youtube|reddit|pinterest|tiktok|"
    r"behance|dribbble|unsplash|pexels|envato|codepen|github|gitlab|medium|substack|"
    r"dev\.to|hashnode|discord|t\.me|telegram|wa\.me|weibo|zhihu|bilibili|douyin|"
    r"cdnjs|unpkg|jsdelivr|bootstrapcdn|fontawesome|jquery|sentry|bugsnag|rollbar|"
    r"raygun|newrelic|datadoghq|clarity\.ms|hotjar|mixpanel|segment|amplitude|"
    r"intercom|drift|crisp|hubspot|mailchimp|klaviyo|braze|marketo|pardot|eloqua|"
    r"stripe|paypal|braintree|adyen|klarna|gumroad|paddle|lemonsqueezy|polar|"
    r"shopify|bigcommerce|woocommerce|magento|squarespace|wix|weebly|webflow|"
    r"framer\.website|framer\.app|vercel\.app|vercel\.com|netlify\.app|netlify\.com|"
    r"herokuapp\.com|onrender\.com|pages\.dev|workers\.dev|github\.io|"
    r"cloudflare|fastly|bunny\.net|aws|azure|gcp|googlecloud|akamai|"
    r"schema\.org|w3\.org|whatwg|mozilla|creativecommons|"
    r"cloudinsight|clarity|matomo|plausible|umeng|cnzz|tongji|growingio|"
    r"adnxs|adsrvr|doubleclick|criteo|openx|pubmatic|rubiconproject|taboola|"
    r"outbrain|zemanta|crazyegg|quantcast|cookielaw|onetrust|"
    r"recaptcha|hcaptcha|gstatic|fonts\.g|ajax|apis|api|cdn|assets|static|img|images|"
    r"buysellads|onesignal|umami|flock|hotjar|revenue|apple|amazon|microsoft|"
    r"adobe|bing|yandex|baidu|alibaba|taobao|jd\.com|aliyun|qcloud|umeng\.com|"
    r"instagram\.com|youtu\.be|vimeo|twitch|twitter\.com|bsky|threads|mastodon)\.",
    re.I)

# 只有这些后缀的域名才可能是「独立站点」
GOOD_TLD = re.compile(
    r"\.(com|net|org|io|co|studio|design|agency|art|xyz|site|online|shop|"
    r"dev|app|ai|tech|cloud|space|world|life|works|space|tech|systems|"
    r"network|collective|group|house|lab|labs|media|creative|company|"
    r"team|works|run|one|page|club|fyi|wiki|blog|news|press|pro|me|gg|"
    r"so|is|it|to|be|at|sh|fm|tv|cc|ly|gl|hu|hr|fi|se|no|dk|nl|de|fr|uk|"
    r"es|it|pt|pl|cz|jp|kr|cn|hk|tw|sg|au|nz|ca|br|mx|in|ru|ua|tr|za)\.?$",
    re.I)


def fetch(url: str, tries: int = 4, limit: int = 900000) -> tuple[int, str]:
    """抓公开页面。SSL 抖动偶发，失败重试几次再放弃。"""
    for attempt in range(tries):
        request = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        })
        try:
            with urllib.request.urlopen(request, timeout=30, context=CTX) as response:
                return response.status, response.read(limit).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, ""
        except Exception:
            if attempt + 1 < tries:
                time.sleep(1.5 * (attempt + 1))
    return 0, ""


def registrable(host: str) -> str:
    parts = host.lower().split(".")
    if len(parts) < 2:
        return ""
    if len(parts) >= 3 and parts[-2] in {"co", "com", "net", "org", "gov", "edu"} \
            and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def extract_hosts(body: str, source_host: str) -> set[str]:
    found: set[str] = set()
    for raw in re.findall(r'(?:href|src|content)\s*=\s*["\'](https?://[^"\'\s>]+)', body):
        try:
            host = urllib.parse.urlsplit(raw).netloc.split("@")[-1].split(":")[0]
        except ValueError:
            continue
        host = host.lower().strip(".")
        if not host or "." not in host:
            continue
        if JUNK_HOST.search(host):
            continue
        if registrable(host) == registrable(source_host):
            continue
        if not GOOD_TLD.search(host):
            continue
        found.add(host)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1, help="每个聚合页抓几页")
    arguments = parser.parse_args()

    pool: dict[str, dict] = {}
    if POOL.exists():
        pool = json.loads(POOL.read_text(encoding="utf-8"))
    print(f"复用缓存 {len(pool)} 个域名", flush=True)

    for tag, base in GALLERIES:
        urls = [base]
        if arguments.pages > 1:
            urls += [base.rstrip("/") + f"/?page={n}" for n in range(2, arguments.pages + 1)]
        for url in urls:
            status, body = fetch(url)
            if status != 200 or not body:
                print(f"  {tag:16} {url:52} HTTP {status}", flush=True)
                continue
            source_host = urllib.parse.urlsplit(url).netloc
            hosts = extract_hosts(body, source_host)
            added = 0
            for host in hosts:
                key = registrable(host)
                if not key or key in pool:
                    continue
                pool[key] = {
                    "domain": key,
                    "host": host,
                    "sources": [tag],
                    "found_at": [url],
                }
                added += 1
            print(f"  {tag:16} {url:52} {status} {len(body):>8}B | 新增域名 {added} | 池 {len(pool)}",
                  flush=True)
            POOL.parent.mkdir(parents=True, exist_ok=True)
            tmp = POOL.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(POOL)
            time.sleep(1.2)

    print(f"候选域名共 {len(pool)} 个 → {POOL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
