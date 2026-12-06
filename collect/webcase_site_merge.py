# -*- coding: utf-8 -*-
"""把「08 成熟网站设计案例」栏目的「成熟商业产品与经营模式」子分类候选真实官网并进 catalog.json。

这一子分类与同栏其它子分类不同：收的是**成熟商业产品自己的官网**（Airbnb、Notion、Shopify 这类），
不是 GitHub 仓库。所以取证走的是「官网首页 + 定价页」两条直链，而不是 README / 许可原文：

  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— 官网首页必须实探到 HTTP 200 且能读出标题，才写进 links；
    定价页也必须实探（探不到就如实写「未探到」），绝不含一个没抓过的网址；
  * 许可只认来源给出的真实许可 —— 商业产品官网没声明开源许可的，写「商业产品」；
    页面里链到 GitHub 仓库的，链接照记，但仓库内的许可文件未逐份核，license_note 里写明；
  * 计数全部由本脚本从数据重算，不手填。

两段式：
  python collect/webcase_site_merge.py --prepare
  python collect/webcase_site_merge.py --apply --curated webcase_curated_r109.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "webcase_site"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
DATA = ROOT / "data" / "catalog.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
TIMEOUT = 12
SKIP_PRICING = False

GROUP = "成熟商业产品与经营模式"
CATEGORY = "成熟网站设计案例/" + GROUP

# 定价页常见路径，按顺序探，第一个 200 的算定价页
PRICING_PATHS = ("/pricing", "/plans", "/pricing-plans", "/pricing/", "/plan",
                  "/en/pricing", "/plans-pricing", "/membership", "/subscribe")

# 页面源码里能直接看到的实现线索，供 stack 字段引用
TECH_MARKERS = {
    "React": ("react-dom", "react.production", "__NEXT_DATA__", "data-reactroot"),
    "Next.js": ("_next/static", "__NEXT_DATA__"),
    "Vue": ("vue.runtime", "__NUXT__", "data-v-", "_nuxt/"),
    "Nuxt": ("_nuxt/", "__NUXT__"),
    "Svelte/Kit": ("_app/immutable", "svelte-"),
    "Astro": ("astro-island", "/_astro/"),
    "Angular": ("ng-version", "angular.min.js"),
    "Tailwind": ("tailwindcss", "tailwind.config"),
    "Webflow": ("webflow.js", "webflow.css", "data-wf-page"),
    "Framer": ("framerstatic", "Framer__"),
    "WordPress": ("wp-content", "wp-includes"),
    "Squarespace": ("squarespace.com", "static1.squarespace"),
    "Wix": ("wixstatic.com", "_wixCssImports"),
    "Shopify": ("cdn.shopify.com",),
    "Stripe": ("js.stripe.com",),
    "Intercom": ("intercom", "widget.intercom.io"),
    "HubSpot": ("hubspot", "js.hs-scripts.com"),
    "Salesforce": ("salesforce", "lightning.force.com"),
    "Adobe": ("adobe.com", "assets.adobedtm.com"),
    "Mailchimp": ("mailchimp", "chimpstatic.com"),
    "Segment": ("cdn.segment.com",),
    "Google Analytics": ("googletagmanager", "google-analytics", "gtag/js"),
    "Cloudflare": ("cdnjs.cloudflare.com", "cloudflare"),
    "Vercel": ("_next/static", "vercel"),
    "WebSocket": ("websocket", "wss://"),
    "GraphQL": ("graphql",),
    "Service Worker": ("serviceworker", "service-worker.js"),
}

PRICE_HINTS = ("$", "¥", "€", "£", "/month", "per month", "/mo", "per user",
                "per seat", "free trial", "start free", "free forever", "billed ",
                "免费", "试用", "每月", "套餐", "定价")

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)
DESC_RE2 = re.compile(
    r'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']description["\']', re.I | re.S)
OG_TITLE_RE = re.compile(
    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)
GH_RE = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")
STRIP_RE = re.compile(r"<script.*?</script>|<style.*?</style>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")


def norm_url(url: str) -> str:
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    return host + parts.path.rstrip("/")


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def clean(text: str, limit: int = 300) -> str:
    text = TAG_RE.sub(" ", text or "")
    text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def fetch(url: str, tries: int = 3, limit: int = 700000) -> tuple[int, str, str]:
    for attempt in range(tries):
        request = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        })
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT, context=CTX) as response:
                body = response.read(limit).decode("utf-8", "replace")
                return response.status, body, response.geturl()
        except urllib.error.HTTPError as error:
            return error.code, "", url
        except Exception:
            if attempt + 1 < tries:
                time.sleep(1.5 * (attempt + 1))
    return 0, "", url


def pricing_lines(body: str, limit: int = 14) -> list[str]:
    """从页面正文里挑出像定价/套餐的句子，供 business_model 引用。"""
    text = STRIP_RE.sub(" ", body or "")
    text = TAG_RE.sub(" ", text)
    out: list[str] = []
    for chunk in re.split(r"[\n;|]", text):
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if not (8 <= len(chunk) <= 220):
            continue
        low = chunk.lower()
        if not any(hint.lower() in low for hint in PRICE_HINTS):
            continue
        if chunk not in out:
            out.append(chunk)
        if len(out) >= limit:
            break
    return out


def prepare(limit: int, min_bytes: int) -> int:
    global SKIP_PRICING
    if not POOL.exists():
        print("候选池不存在，先跑 collect/webcase_site_scan.py")
        return 1
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    records: list[dict] = []

    def work(item: dict) -> dict:
        domain = item["domain"]
        status, body, final_url = fetch(f"https://{domain}/")
        if status != 200 or not body:
            status2, body2, final_url2 = fetch(f"http://{domain}/")
            if status2 == 200 and body2:
                status, body, final_url = status2, body2, final_url2
        title = ""
        desc = ""
        if body:
            match = TITLE_RE.search(body)
            if match:
                title = clean(match.group(1))
            if not title:
                match = OG_TITLE_RE.search(body)
                if match:
                    title = clean(match.group(1))
            match = DESC_RE.search(body) or DESC_RE2.search(body)
            if match:
                desc = clean(match.group(1), 400)
        tech: list[str] = []
        lowered = body.lower()
        for label, needles in TECH_MARKERS.items():
            for needle in needles:
                if needle.lower() in lowered:
                    tech.append(label)
                    break
        repos: list[str] = []
        for full in GH_RE.findall(body):
            full = full.rstrip("/")
            if full.count("/") != 1:
                continue
            if any(part in full for part in ("sponsors", "features", "about", "pricing",
                                             "topics", "collections", "trending", "login")):
                continue
            if full not in repos:
                repos.append(full)
        # 定价页：按常见路径探一遍，第一个 200 且正文里有价格线索的记下来
        pricing_url = ""
        pricing_status = 0
        pricing_bytes = 0
        pricing_snippets: list[str] = []
        base = final_url or f"https://{domain}/"
        for path in (PRICING_PATHS if (status == 200 and not SKIP_PRICING) else ()):
            probe = urllib.parse.urljoin(base, path)
            if probe.rstrip("/").endswith(base.rstrip("/")):
                continue
            pstatus, pbody, pfinal = fetch(probe, tries=1)
            if pstatus != 200 or not pbody:
                continue
            snippets = pricing_lines(pbody)
            pricing_url = pfinal
            pricing_status = pstatus
            pricing_bytes = len(pbody)
            pricing_snippets = snippets
            if snippets:
                break
        return {
            "domain": domain,
            "status": status,
            "final_url": final_url or f"https://{domain}/",
            "bytes": len(body),
            "title": title,
            "description": desc,
            "tech": tech,
            "github_repos": repos[:6],
            "pricing_url": pricing_url,
            "pricing_status": pricing_status,
            "pricing_bytes": pricing_bytes,
            "pricing_snippets": pricing_snippets,
            "sources": item.get("sources") or [],
            "title_source": item.get("title_source") or "",
        }

    done = {}
    if PREPARED.exists():
        done = {d["domain"]: d for d in json.loads(PREPARED.read_text(encoding="utf-8"))}
    items = [it for it in pool.values() if it["domain"] not in done]
    items = items[:limit] if limit else items
    BATCH = 40
    fresh: list[dict] = []
    for idx in range(0, len(items), BATCH):
        part = items[idx:idx + BATCH]
        with ThreadPoolExecutor(max_workers=16) as pool_exec:
            fresh.extend(pool_exec.map(work, part))
        allrec = list(done.values()) + fresh
        PREPARED.parent.mkdir(parents=True, exist_ok=True)
        PREPARED.write_text(json.dumps(allrec, ensure_ascii=False, indent=1), encoding="utf-8")
        print("  已取证 %d/%d，落盘 %d 条" % (len(fresh), len(items), len(allrec)), flush=True)
    records = fresh

    ok = [r for r in allrec
          if r["status"] == 200 and r["bytes"] >= min_bytes and r["title"]]
    print("官网直链可达且有标题的 %d/%d" % (len(ok), len(allrec)))
    for r in sorted(allrec, key=lambda x: -x["bytes"]):
        print("  %-34s %3s %8sB | price=%3s %7sB | %-30s | %s" % (
            r["domain"], r["status"], r["bytes"], r.get("pricing_status"),
            r.get("pricing_bytes"), "、".join(r["tech"][:3]) or "-", r["title"][:44]))
    return 0


def build_entry(record: dict, curated: dict, next_id: int, round_no: int,
                today: str, priority: int) -> dict:
    display = curated.get("name") or record["title"] or record["domain"]
    final_url = record["final_url"]
    tech = record["tech"]
    tech_text = ("、".join(tech[:6]) if tech else "未在源码里认出具体前端框架")
    evidence = (
        f"{today} 实访官网首页：{final_url} 返回 HTTP {record['status']}，"
        f"页面 {record['bytes']} 字节，标题「{record['title'] or '未读到'}」，"
        f"meta description「{record['description'][:120] or '未读到'}」。"
        f"首页源码里能直接认出的实现线索：{tech_text}。"
    )
    if record.get("pricing_url"):
        evidence += (
            f"定价页实访：{record['pricing_url']} 返回 HTTP {record['pricing_status']}，"
            f"{record['pricing_bytes']} 字节，页内可读到的价格/套餐语句："
            + ("；".join(record["pricing_snippets"][:6]) or "未读到") + "。"
        )
    else:
        evidence += "定价页未探到（常见路径 /pricing、/plans 等均未返回 200），经营信息只依据首页可读内容。"
    if record["github_repos"]:
        evidence += f"页面里链到的 GitHub 仓库：{'、'.join(record['github_repos'])}。"
    evidence += "只读首页与定价页源码，未在浏览器里逐帧验收、未截图、未提交表单。"

    status = (
        f"{today} 核对：官网首页直链可达（HTTP {record['status']}，"
        f"{record['bytes']} 字节，标题「{record['title'][:40] or '未读到'}」）；"
        + (f"定价页直链可达（HTTP {record['pricing_status']}，{record['pricing_bytes']} 字节）；"
           if record.get("pricing_url") else "定价页未探到；")
        + "未在浏览器里逐帧验收、未截图。"
    )

    links = [{"name": display, "url": final_url, "identity": True}]
    if record.get("pricing_url"):
        links.append({"name": "定价页", "url": record["pricing_url"], "identity": False})
    for repo in record["github_repos"][:2]:
        links.append({"name": f"源码仓库 {repo}", "url": f"https://github.com/{repo}",
                      "identity": False})

    license_value = curated.get("license") or "商业产品"
    openness = curated.get("openness") or "商业产品"
    license_note = curated.get("license_note") or (
        f"{today} 只核对了官网首页与定价页：页面未见开源许可声明，"
        f"许可字段按商业产品写「{license_value}」，开放程度写「{openness}」；"
        f"页面链到的仓库：" + ("、".join(record["github_repos"]) or "未链到") +
        "，仓库内的许可文件未逐份核。"
    )

    # 非 GitHub 条目按 0 记；有 repo 的条目留给 collect/fetch_stars.py 填真实星标，
    # 这里不写 0 假装成 0——build.py 的星标闸门会拦住「没带星标就出包」。
    stars_field = {} if (curated.get("repo") or "") else {"stars": 0}

    return {
        "id": f"product-{next_id}",
        "name": display,
        "author": curated.get("author") or record["domain"],
        "repo": curated.get("repo") or "",
        **stars_field,
        "url": final_url,
        "category": curated.get("category", CATEGORY),
        "license": license_value,
        "openness": openness,
        "description": curated.get("description", ""),
        "reason": curated.get("reason", ""),
        "evidence": evidence,
        "evidence_url": final_url,
        "evidence_urls": ([final_url] + ([record["pricing_url"]] if record.get("pricing_url") else [])),
        "verified_date": today,
        "author_homepage": curated.get("author_homepage") or final_url,
        "bilibili_url": None,
        "author_ids": [],
        "status": status,
        "round": round_no,
        "links": links,
        "catalog_verified": False,
        "notes": (f"候选来源：{('、'.join(record['sources'])) or 'Wikipedia 分类条目 infobox'}；"
                  f"条目名：{record.get('title_source') or '-'}；"
                  f"定价页：{record.get('pricing_url') or '未探到'}。"),
        "license_note": license_note,
        "license_url": "",
        "topics": curated.get("topics") or ["成熟网站设计案例", GROUP,
                                        curated.get("kind", "商业产品")],
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "web_case_profile": {
            "group": curated.get("group", GROUP),
            "kind": curated.get("kind", "商业产品"),
            "fit": curated.get("fit", "精选收录"),
            "priority": priority,
            "dimensions": curated.get("dimensions") or ["布局", "交互"],
            "design_highlight": curated.get("design_highlight", ""),
            "admin_pattern": curated.get("admin_pattern", ""),
            "business_model": curated.get("business_model", ""),
            "takeaway": curated.get("takeaway", ""),
            "stack": curated.get("stack", ""),
        },
    }


def recompute_counts(catalog: dict) -> dict:
    software = catalog["software"]
    authors = catalog["authors"]
    counts = catalog.setdefault("counts", {})
    counts["authors"] = len(authors)
    counts["products"] = len(software)
    counts["software"] = len(software)
    counts["bilibili"] = sum(1 for a in authors if a.get("bilibili_url"))
    counts["agent_projects"] = sum(1 for s in software if s.get("agent_profile"))
    counts["agent_media_projects"] = sum(
        1 for s in software if (s.get("agent_profile") or {}).get("media"))
    counts["agent_studio_projects"] = sum(
        1 for s in software if (s.get("agent_profile") or {}).get("studio"))
    counts["open_source"] = sum(1 for s in software if s.get("openness") == "开源")
    counts["public_repositories"] = len({
        (s.get("repo") or "").rstrip("/").lower() for s in software if s.get("repo")})
    vids = set()
    for row in authors + software + catalog.get("references", []):
        for video in row.get("videos") or []:
            if video.get("url"):
                vids.add(video["url"])
    counts["videos"] = len(vids)
    counts["learning_projects"] = sum(1 for s in software if s.get("learning_profile"))
    counts["xhh_projects"] = sum(1 for s in software if s.get("xhh_source"))
    counts["ui_motion_projects"] = sum(1 for s in software if s.get("ui_motion_profile"))
    counts["web_case_projects"] = sum(1 for s in software if s.get("web_case_profile"))
    counts["secops_projects"] = sum(1 for s in software if s.get("secops_profile"))
    counts["awesome_projects"] = sum(1 for s in software if s.get("awesome_profile"))
    counts["software_craft_projects"] = sum(1 for s in software if s.get("software_craft_profile"))
    counts["jiahao_craft_projects"] = sum(1 for s in software if s.get("jiahao_craft_profile"))
    signals = catalog.get("signals", [])
    counts["signals"] = len(signals)
    counts["signals_zh"] = sum(1 for s in signals if s.get("language") == "中文")
    counts["signals_en"] = sum(1 for s in signals if s.get("language") == "英文")
    counts["signals_daily"] = sum(
        1 for s in signals if s.get("cadence") in ("小时级", "每日多次", "每日"))
    counts["signals_with_feed"] = sum(1 for s in signals if s.get("feed_url"))
    counts["signals_manual"] = sum(1 for s in signals if s.get("measure_method") == "manual")
    # 星标合计跟作品星数保持一致（fetch_stars.py 用的是同一个口径，build.py 的闸门按它校验）
    counts["stars_total"] = sum(r.get("stars") or 0 for r in software)
    return counts


def apply(dry_run: bool, curated_path: str = "", round_override: int = 0,
          today_override: str = "") -> int:
    if not PREPARED.exists():
        print("没有 _prepared.json，先跑 --prepare")
        return 1
    curated_file = Path(curated_path) if curated_path else ROOT / "collect" / "webcase_curated_r109.json"
    if not curated_file.is_absolute() and not curated_file.exists():
        curated_file = ROOT / "collect" / curated_path
    if not curated_file.exists():
        print(f"没有 {curated_file}，无法写条目")
        return 1
    prepared = {r["domain"]: r for r in json.loads(PREPARED.read_text(encoding="utf-8"))}
    curated = json.loads(curated_file.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    existing_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    existing_names = {norm_name(s.get("name")) for s in software}

    next_priority: dict[str, int] = {}
    for s in software:
        profile = s.get("web_case_profile") or {}
        group = profile.get("group")
        if not group:
            continue
        value = profile.get("priority")
        if isinstance(value, int) and value >= next_priority.get(group, 0):
            next_priority[group] = value

    ids = [int(m.group(1)) for s in software
            for m in [re.match(r"product-(\d+)$", str(s.get("id") or ""))] if m]
    next_id = (max(ids) if ids else 0) + 1
    round_no = round_override or (int(catalog.get("latest_round") or 0) + 1)
    today = today_override or datetime.date.today().isoformat()

    added, skipped = [], []
    for domain, meta in curated.items():
        record = prepared.get(domain)
        if record is None:
            skipped.append((domain, "候选池里没有这一条"))
            continue
        if record["status"] != 200:
            skipped.append((domain, f"官网直链没探到（HTTP {record['status']}），不编造"))
            continue
        if not record["title"]:
            skipped.append((domain, "官网首页没读到标题，不编造"))
            continue
        final_norm = norm_url(record["final_url"])
        if final_norm in existing_urls or norm_url(record["domain"]) in existing_urls:
            skipped.append((domain, "链接已收录"))
            continue
        display = meta.get("name") or record["title"] or domain
        if norm_name(display) in existing_names:
            skipped.append((domain, "同名已收录"))
            continue
        group = meta.get("group", GROUP)
        next_priority[group] = next_priority.get(group, 0) + 1
        entry = build_entry(record, meta, next_id, round_no, today, next_priority[group])
        added.append(entry)
        existing_urls.add(final_norm)
        existing_urls.add(norm_url(record["domain"]))
        existing_names.add(norm_name(entry["name"]))
        next_id += 1

    print(f"准备写入 {len(added)} 条，跳过 {len(skipped)} 条")
    for domain, why in skipped:
        print(f"  跳过 {domain}: {why}")
    groups: dict[str, int] = {}
    for entry in added:
        g = entry["web_case_profile"]["group"]
        groups[g] = groups.get(g, 0) + 1
    print(f"子分类分布：{groups}")
    if not added:
        return 1

    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            print(f'  {entry["name"][:36]:38} | {entry["web_case_profile"]["kind"]:12} | '
                  f'prio={entry["web_case_profile"]["priority"]:<4} | {entry["url"]}')
        return 0

    software.extend(added)
    catalog["latest_round"] = max(int(catalog.get("latest_round") or 0), round_no)
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「08 成熟网站设计案例」栏目的「{GROUP}」子分类，"
            f"从 Wikipedia 分类条目的 infobox 官网参数取候选，逐个实访官网首页与定价页核实"
            f"（HTTP 状态、字节数、标题、meta description、源码里的实现线索、定价页价格语句），"
            f"补收录 {len(added)} 条；官网没有开源许可声明的写「商业产品」，"
            f"页面链到的仓库未逐份核许可；未在浏览器里逐帧验收、未截图。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"web_case_projects = {counts['web_case_projects']}，"
          f"products = {counts['products']}，latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--curated", default="", help="定稿文件路径")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--min-bytes", type=int, default=2000)
    parser.add_argument("--skip-pricing", action="store_true", help="只过首页，不探定价页")
    parser.add_argument("--round", type=int, default=0)
    parser.add_argument("--today", default="")
    arguments = parser.parse_args()
    global SKIP_PRICING
    SKIP_PRICING = bool(arguments.skip_pricing)
    if arguments.prepare:
        return prepare(arguments.limit, arguments.min_bytes)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.round, arguments.today)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
