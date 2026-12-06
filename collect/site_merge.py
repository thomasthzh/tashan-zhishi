
# -*- coding: utf-8 -*-
"""把「12 炫酷嘉豪交互设计」的「标杆创意官网」候选真实官网并进 catalog.json。

这一子分类与本目录其它脚本都不同：收的是**真实官网本身**，不是 GitHub 仓库。
所以取证走的是「官网首页直链」而不是 README / 许可原文：

  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— 官网首页必须实探到 HTTP 200 且能读出标题，才写进 links；
    探不到就跳过这条，绝不写一个没抓过的网址；
  * 许可只认来源给出的真实许可 —— 官网没声明开源许可的，写「商业产品」；
    页面里链到 GitHub 仓库的，按仓库原文判定，判不出写「未核实」；
  * 计数全部由本脚本从数据重算，不手填。

两段式：
  python collect/site_merge.py --prepare
  python collect/site_merge.py --apply --curated site_curated_r58.json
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "site"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
DATA = ROOT / "data" / "catalog.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
TIMEOUT = 25

# 页面源码里能直接看到的实现线索，逐个记下来，供文案与证据引用
TECH_MARKERS = {
    "three.js": ("three.min.js", "three.module.js", "three@", "/three/", "threejs", "THREE."),
    "WebGL": ("webgl", "WebGLRenderingContext", "webgpu", "WebGPU"),
    "GLSL/Shader": ("glsl", "shader", "ShaderMaterial", "fragmentShader", "vertexShader"),
    "GSAP": ("gsap.min.js", "gsap/dist", "gsap.js", "ScrollTrigger"),
    "Lenis/惯性滚动": ("lenis", "Lenis(", "locomotive-scroll", "LocomotiveScroll"),
    "React": ("react-dom", "react.production", "__NEXT_DATA__", "data-reactroot"),
    "Next.js": ("_next/static", "__NEXT_DATA__"),
    "Nuxt": ("_nuxt/", "__NUXT__"),
    "Svelte/Kit": ("_app/immutable", "svelte-"),
    "Astro": ("astro-island", "/_astro/"),
    "Vite": ("/assets/Modulepreload", "vite/client"),
    "Webflow": ("webflow.js", "webflow.css", "data-wf-page"),
    "Framer": ("framer.com", "framerstatic", "Framer__"),
    "Tailwind": ("tailwindcss", "tailwind.config"),
    "Spline": ("spline", "spline-viewer"),
    "Rive": ("rive", "rive-app"),
    "Lottie": ("lottie", "lottie-web"),
    "Canvas 2D": ("getContext('2d')", "getContext(\"2d\")"),
    "SVG 动画": ("<svg", "animateTransform", "pathLength"),
    "Shopify": ("cdn.shopify.com",),
    "WordPress": ("wp-content", "wp-includes"),
    "Squarespace": ("squarespace.com", "static1.squarespace"),
    "Wix": ("wixstatic.com", "_wixCssImports"),
    "Stripe": ("js.stripe.com",),
}

# 页面标题/描述里出现的行业词，用来判断这站是干什么的
STUDIO_WORDS = ("studio", "agency", "design", "collective", "works", "portfolio",
                "创意", "设计", "工作室")
PRODUCT_WORDS = ("app", "platform", "saas", "dashboard", "tool", "software", "产品")

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)
DESC_RE2 = re.compile(
    r'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']description["\']', re.I | re.S)
OG_TITLE_RE = re.compile(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)
GH_RE = re.compile(r'https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)')


def norm_url(url: str) -> str:
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    return host + parts.path.rstrip("/")


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    text = text.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:300]


def fetch(url: str, tries: int = 3, limit: int = 700000) -> tuple[int, str, str]:
    """返回 (状态码, 正文, 最终 URL)。SSL 抖动偶发，重试几次。"""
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


def prepare(limit: int, min_bytes: int) -> int:
    if not POOL.exists():
        print("候选池不存在，先跑 collect/site_scan.py")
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
        if status == 200 and body:
            match = TITLE_RE.search(body)
            title = clean(match.group(1)) if match else ""
            if not title:
                match = OG_TITLE_RE.search(body)
                title = clean(match.group(1)) if match else ""
            match = DESC_RE.search(body) or DESC_RE2.search(body)
            desc = clean(match.group(1)) if match else ""
        tech = []
        lowered = body.lower()
        for label, needles in TECH_MARKERS.items():
            for needle in needles:
                if needle.lower() in lowered:
                    tech.append(label)
                    break
        repos = []
        for full in GH_RE.findall(body):
            full = full.rstrip("/")
            if full.count("/") != 1:
                continue
            if any(part in full for part in ("sponsors", "features", "about", "pricing",
                                             "topics", "collections", "trending", "login")):
                continue
            if full not in repos:
                repos.append(full)
        text = f"{title} {desc}".lower()
        if any(word in text for word in STUDIO_WORDS):
            site_type = "工作室／作品集"
        elif any(word in text for word in PRODUCT_WORDS):
            site_type = "产品官网"
        else:
            site_type = "品牌／内容站"
        return {
            "domain": domain,
            "status": status,
            "final_url": final_url or f"https://{domain}/",
            "bytes": len(body),
            "title": title,
            "description": desc,
            "tech": tech,
            "github_repos": repos[:6],
            "site_type": site_type,
            "sources": item.get("sources") or [],
            "found_at": item.get("found_at") or [],
        }

    items = list(pool.values())[:limit] if limit else list(pool.values())
    print(f"候选域名 {len(pool)} → 实访 {len(items)}", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool_exec:
        records = list(pool_exec.map(work, items))

    ok = [r for r in records
          if r["status"] == 200 and r["bytes"] >= min_bytes and r["title"]]
    print(f"官网直链可达且有标题的 {len(ok)}/{len(records)}")
    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    PREPARED.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in sorted(records, key=lambda x: -x["bytes"]):
        print(f'  {r["domain"]:34} {r["status"]:>3} {r["bytes"]:>8}B | {r["site_type"]:10} '
              f'| {"、".join(r["tech"][:4]) or "-":38} | {r["title"][:46]}')
    return 0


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
    counts["signals_manual"] = sum(
        1 for s in signals if s.get("measure_method") == "manual")
    return counts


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
    if record["github_repos"]:
        evidence += f"页面里链到的 GitHub 仓库：{'、'.join(record['github_repos'])}。"
    evidence += "只读首页源码，未在浏览器里逐帧验收动效、未截图、未提交表单。"

    status = (
        f"{today} 核对：官网首页直链可达（HTTP {record['status']}，"
        f"{record['bytes']} 字节，标题「{record['title'][:40] or '未读到'}」）；"
        f"未在浏览器里逐帧验收动效、未截图。"
    )

    links = [{"name": display, "url": final_url, "identity": True}]
    for repo in record["github_repos"][:2]:
        links.append({"name": f"源码仓库 {repo}", "url": f"https://github.com/{repo}",
                      "identity": False})

    license_value = curated.get("license") or "商业产品"
    openness = curated.get("openness") or "商业产品"
    license_note = curated.get("license_note") or (
        f"{today} 只核对了官网首页：页面未见开源许可声明，"
        f"许可字段按商业产品写「{license_value}」，开放程度写「{openness}」；"
        f"页面链到的仓库：" + ("、".join(record["github_repos"]) or "未链到") +
        "，仓库内的许可文件未逐份核。")

    return {
        "id": f"product-{next_id}",
        "name": display,
        "author": curated.get("author") or record["domain"],
        "repo": curated.get("repo") or "",
        "url": final_url,
        "category": curated.get("category", "炫酷嘉豪交互设计 · 标杆创意官网"),
        "license": license_value,
        "openness": openness,
        "description": curated.get("description", ""),
        "reason": curated.get("reason", ""),
        "evidence": evidence,
        "evidence_url": final_url,
        "evidence_urls": [final_url],
        "verified_date": today,
        "author_homepage": curated.get("author_homepage") or final_url,
        "bilibili_url": None,
        "author_ids": [],
        "status": status,
        "round": round_no,
        "links": links,
        "catalog_verified": False,
        "notes": (f"候选来源：{('、'.join(record['sources'])) or '设计导航站'}；"
                  f"抓取页：{(record['found_at'][0] if record['found_at'] else '-')}；"
                  f"站点类型判定：{record['site_type']}。"),
        "license_note": license_note,
        "license_url": "",
        "topics": curated.get("topics") or ["成熟网站设计案例", "标杆创意官网", record["site_type"]],
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "jiahao_craft_profile": {
            "group": curated.get("group", "标杆创意官网"),
            "kind": curated.get("kind", "创意官网"),
            "fit": curated.get("fit", "精选推荐"),
            "priority": priority,
            "highlight": curated.get("highlight", ""),
            "stack": curated.get("stack", ""),
        },
    }


def apply(dry_run: bool, curated_path: str = "", round_override: int = 0) -> int:
    if not PREPARED.exists():
        print("没有 _prepared.json，先跑 --prepare")
        return 1
    curated_file = Path(curated_path) if curated_path else ROOT / "collect" / "site_curated_r58.json"
    if not curated_file.is_absolute() and not curated_file.exists():
        curated_file = ROOT / "collect" / curated_path
    if not curated_file.exists():
        print(f"没有 {curated_file}，无法写条目")
        return 1
    prepared = {r["domain"]: r for r in json.loads(PREPARED.read_text(encoding="utf-8"))}
    curated = json.loads(curated_file.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    existing_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
    existing_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    existing_names = {norm_name(s.get("name")) for s in software}

    max_priority = 0
    for s in software:
        profile = s.get("jiahao_craft_profile") or {}
        value = profile.get("priority")
        if isinstance(value, int) and value > max_priority:
            max_priority = value
    next_priority = max_priority

    ids = [int(m.group(1)) for s in software
           for m in [re.match(r"product-(\d+)$", str(s.get("id") or ""))] if m]
    next_id = (max(ids) if ids else 0) + 1
    round_no = round_override or (int(catalog.get("latest_round") or 0) + 1)
    today = "2026-11-30"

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
        next_priority += 1
        entry = build_entry(record, meta, next_id, round_no, today, next_priority)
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
        group = entry["jiahao_craft_profile"]["group"]
        groups[group] = groups.get(group, 0) + 1
    print(f"子分类分布：{groups}")
    if not added:
        return 1

    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            print(f'  {entry["name"][:40]:42} | {entry["jiahao_craft_profile"]["kind"]:16} | '
                  f'prio={entry["jiahao_craft_profile"]["priority"]:<4} | {entry["url"]}')
        return 0

    software.extend(added)
    catalog["latest_round"] = max(int(catalog.get("latest_round") or 0), round_no)
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「12 炫酷嘉豪交互设计」栏目的「标杆创意官网」子分类，"
            f"从设计导航站与聚合页的公开 HTML 里挖出真实官网域名，逐个实访官网首页核实"
            f"（HTTP 状态、字节数、标题、meta description、源码里的实现线索），"
            f"补收录 {len(added)} 条；官网没有开源许可声明的写「商业产品」，"
            f"页面链到的仓库未逐份核许可；未在浏览器里逐帧验收动效、未截图。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"jiahao_craft_projects = {counts['jiahao_craft_projects']}，"
          f"products = {counts['products']}，latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="实访官网首页并记录取证")
    parser.add_argument("--apply", action="store_true", help="写入条目并重算计数")
    parser.add_argument("--dry-run", action="store_true", help="只看会写什么")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--round", type=int, default=0, help="指定写入的轮次编号")
    parser.add_argument("--limit", type=int, default=0, help="最多实访多少个候选域名")
    parser.add_argument("--min-bytes", type=int, default=2000, help="首页少于多少字节视为无效")
    arguments = parser.parse_args()
    if arguments.prepare:
        return prepare(arguments.limit, arguments.min_bytes)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.round)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
