#!/usr/bin/env python3
"""把「08 成熟网站设计案例」栏目采集到的候选并进 catalog.json。

硬规矩跟其它栏目一样：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— README 原文直链、许可原文直链都实探到 200 才写进 links，
    探不到就不写；许可只认许可原文首行认得出的名字，认不出写「未核实」；
  * 计数全部由本脚本从数据重算，不手填；
  * priority 在六个子分类里各自续排，接各组现有最大值往后。

两段式：
  python collect/webcase_merge.py --prepare
  python collect/webcase_merge.py --apply --curated webcase_curated_r57.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "webcase"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
DATA = ROOT / "data" / "catalog.json"
UA = "thzh-idea-catalogue/1.0"

README_NAMES = ("README.md", "readme.md", "README.rst", "README.txt", "Readme.md", "README.MD",
                 "README.adoc", "README.asciidoc", "README.ad", "README.markdown")
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "LICENSE-MIT")
TIMEOUT = 25

GROUPS = ("开源设计系统与后台模板", "前卫官网与营销着陆页", "AI API中转与算力网关",
          "SaaS管理后台与控制台", "开发者平台与文档站", "成熟商业产品与经营模式")

# 通用名：这类仓库名（如 ai-gateway / mcp-gateway / gateway / proxy）不同 owner 下的同名项目
# 并不是同一个东西，不能按裸名判重把后来的候选误杀。
GENERIC_NAME = re.compile(
    r"^(ai-gateway|mcp-gateway|gateway|proxy|router|hub|engine|server|api|llm|agent|"
    r"console|dashboard|platform|client|sdk|core|cli|relay|bridge|panel|port|edge|"
    r"openai-proxy|llm-proxy|model-gateway|ai-proxy|mcp-proxy|mcp-router|agent-gateway)$",
    re.I)


def repo_owner(repo: str) -> str:
    m = re.search(r"github\.com/([^/]+)/", (repo or "").lower())
    return m.group(1) if m else ""

# 策展型知识库仓库的识别：仓库名以 awesome 开头，或描述里自称清单/合集/教程
LIST_NAME = re.compile(r"^(awesome[-_ ]|curated[-_ ]list|a[-_ ]collection[-_ ]of)", re.I)
LIST_DESC = re.compile(
    r"(awesome list|curated list|a list of|collection of|资源合集|教程合集|学习路线|"
    r"roadmap|cheat ?sheet|cheat sheets|知识地图|导航站|大全|精选清单|gitbook)", re.I)

# 开发者平台与文档站的识别：描述里出现这些词，或 topics 命中这些标签
PLATFORM_HINT = re.compile(
    r"(api gateway|api management|api platform|developer portal|developer hub|"
    r"documentation site|docs site|documentation platform|api documentation|"
    r"api reference|openapi|swagger|documentation generator|doc generator|"
    r"static site generator|api client|sdk generator|developer experience|"
    r"developer center|developer portal|api mock|api testing|"
    r"接口管理|接口文档|文档站|开发者平台|开发者中心|网关|文档生成|"
    r"documentation as code|docs-as-code|self-hosted.*api|api spec|"
    r"changelog|api explorer|api playground|api catalog|api sandbox|"
    # 第 97 轮补充：08 栏「开发者平台与文档站」这一轮补的是 GraphQL 工具链、
    # API Mock 与契约测试、Markdown 书册/演示站、站内搜索、在线开发环境这几条线，
    # 它们在旧正则里没有对应的关键词，会被当成「不是开发者平台」丢掉。
    r"graphql ide|graphql explorer|graphql playground|graphql visual editor|"
    r"interactive graph|schema registry|"
    r"mock server|mocking http|service virtuali[sz]ation|test doubles?|"
    r"contract testing|consumer driven contract|"
    r"book from markdown|markdown.*(book|decks?|presentation)|"
    r"static site search|full.text search|search engine for|"
    r"code sandbox|web ide|browser.ide|developer platform|"
    r"api client|rest client|http client|"
    r"openapi diff|breaking change|"
    # 站内搜索与文档站离线搜索：这几个项目的描述很短（"Static low-bandwidth
    # search at scale"、"A bit like Solr..."），关键词要按它们的原话写。
    r"low-bandwidth search|like solr|full.text search|"
    r"search for (your )?docs|docs search|offline/local search|"
    r"local search for docusaurus|search plugin for)",
    re.I)

PLATFORM_TOPIC = {
    "openapi", "swagger", "api-gateway", "api-management", "developer-portal",
    "documentation", "docs-as-code", "static-site-generator", "developer-tools",
    "api-documentation", "postman", "graphql", "redoc", "api-mocking",
    "api-testing", "openapi-generator", "developer-experience", "apidoc",
    "docgen", "documentation-generator", "api-gateway", "sdk", "b2b",
    # 第 97 轮补充的域标签
    "graphql-ide", "graphql-tools", "graphql-explorer", "graphql-client",
    "contract-testing", "pact", "mockserver", "mocking", "mdbook", "mdx",
    "search-engine", "static-search", "codesandbox", "webcontainer",
    "developer-portal", "internal-developer-platform", "openapi-diff",
    "api-client", "openapi-generator-cli", "graphql-gateway",
    "fulltext-search", "full-text-search", "static-search", "search",
}

# AI API 中转与算力网关的识别：描述里出现这些词，或 topics 命中这些标签
AI_GATEWAY_HINT = re.compile(
    r"(llm gateway|ai gateway|llm proxy|ai proxy|model gateway|model router|"
    r"llm router|llm routing|llm api gateway|api gateway for llm|"
    r"inference server|inference engine|llm serving|model serving|"
    r"llm inference|serving engine|openai[- ]compatible (server|api)|"
    r"mcp gateway|agent gateway|mcp proxy|mcp router|inference endpoint|"
    r"llmops|llm infrastructure|ai infrastructure|gpu scheduling|ai platform|"
    r"api 中转|大模型中转|模型中转|接口中转|api relay|llm relay)",
    re.I)

AI_GATEWAY_TOPIC = {
    "llm-gateway", "ai-gateway", "llm-proxy", "ai-proxy", "llm-router",
    "model-gateway", "aigateway", "llm-api-gateway", "genai-gateway",
    "openai-proxy", "chatgpt-proxy", "openai-compatible", "one-api",
    "mcp-gateway", "mcp-proxy", "mcp-router", "agent-gateway", "a2a",
    "llm-serving", "llm-inference", "model-serving", "inference-server",
    "vllm", "sglang", "gguf", "local-llm", "llmops", "llm-infrastructure",
}

# SaaS 管理后台与控制台的识别：描述里出现这些产品信号，或 topics 命中这些标签
ADMIN_HINT = re.compile(
    r'(admin dashboard|admin panel|admin console|back ?office|backoffice|'
    r'control panel|control plane|operations console|operations dashboard|'
    r'dashboard for|console for|panel for|internal tool|internal platform|'
    r'low[- ]code|lowcode|no[- ]code|nocode|'
    r'business intelligence|data visualization|data exploration|'
    r'observability|monitoring dashboard|usage[- ]based billing|metering|'
    r'feature (flag|toggle|management)|identity provider|'
    r'help ?desk|ticketing|crm|erp|'
    r'multi[- ]tenant|workflow (engine|automation|orchestration)|'
    r'developer portal|service catalog|api gateway)',
    re.I)

ADMIN_TOPIC = {
    'admin-dashboard', 'admin-panel', 'admin-console', 'backoffice',
    'low-code', 'nocode', 'no-code', 'bi', 'business-intelligence',
    'observability', 'monitoring', 'feature-flags', 'helpdesk',
    'ticketing', 'crm', 'erp', 'multi-tenant', 'workflow-engine',
    'billing', 'usage-based-billing', 'metering', 'internal-tools',
    'data-platform', 'dashboard', 'control-plane', 'developer-portal',
}
LICENSE_PATTERNS = [
    (re.compile(r"MIT License|Permission is hereby granted, free of charge", re.I), "MIT"),
    (re.compile(r"Apache License\s*\n?\s*Version 2\.0", re.I), "Apache-2.0"),
    (re.compile(r"GNU AFFERO GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "AGPL-3.0"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "GPL-3.0"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 2", re.I), "GPL-2.0"),
    (re.compile(r"Mozilla Public License", re.I), "MPL-2.0"),
    (re.compile(r"BSD 3-Clause", re.I), "BSD-3-Clause"),
    (re.compile(r"BSD 2-Clause", re.I), "BSD-2-Clause"),
    (re.compile(r"The Unlicense|This is free and unencumbered software", re.I), "Unlicense"),
    (re.compile(r"Creative Commons Zero|CC0 1\.0 Universal", re.I), "CC0-1.0"),
    (re.compile(r"Attribution 4\.0 International|Attribution-ShareAlike", re.I), "CC-BY-4.0"),
    # CC BY-NC-SA 变体：原文首行写作 Attribution-NonCommercial-ShareAlike 4.0 International
    (re.compile(r"Attribution-NonCommercial-ShareAlike 4\.0 International", re.I), "CC-BY-NC-SA-4.0"),
    (re.compile(r"Boost Software License", re.I), "BSL-1.0"),
    (re.compile(r"ISC License", re.I), "ISC"),
    (re.compile(r"Business Source License", re.I), "BUSL-1.1"),
    # GNU 官方声明式写法：许可文件本身不含 GPL 全文，只写「按 FSF 发布的 GNU GPL，
    # 版本 N 或更高版本」，按声明原文判定为 -or-later。
    (re.compile(r"GNU General Public License as published by\s+the Free Software Foundation,\s*"
               r"either version 3 of the License", re.I), "GPL-3.0-or-later"),
    (re.compile(r"GNU General Public License as published by\s+the Free Software Foundation,\s*"
               r"either version 2 of the License", re.I), "GPL-2.0-or-later"),
]


def norm_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    return host + parts.path.rstrip("/")


def norm_name(name: str) -> str:
    return re.sub(r"[\W_]+", "", (name or "").lower(), flags=re.UNICODE)


# 本机的系统代理（127.0.0.1:7897）会掐断 raw.githubusercontent.com 的 TLS 握手，
# 抓取必须走直连 opener，否则 prepare 的回访会整片超时。
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_text(url: str, limit: int = 200000) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with _OPENER.open(request, timeout=TIMEOUT) as response:
            data = response.read(limit)
            return response.status, data.decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except Exception:
        return 0, ""


def find_readme(full: str, branch: str) -> tuple[str, str, int]:
    for candidate in README_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        status, body = fetch_text(url)
        if status == 200 and body.strip():
            return url, body, status
    repo_url = f"https://github.com/{full}"
    status, body = fetch_text(repo_url)
    return repo_url, body, status


def find_license(full: str, branch: str) -> tuple[str, str, int]:
    for candidate in LICENSE_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        status, body = fetch_text(url, 60000)
        if status == 200 and body.strip():
            return url, body, status
    return "", "", 0


def identify_license(text: str, spdx: str) -> tuple[str, str]:
    head = text[:1500]
    for pattern, name in LICENSE_PATTERNS:
        if pattern.search(head):
            return name, "按许可原文首行判定"
    spdx = (spdx or "").strip()
    if spdx and spdx != "NOASSERTION":
        return spdx, "GitHub 公开接口给出的 SPDX 许可标识；许可原文首行未识别出标准名字"
    return "未核实", "GitHub 公开接口未给出 SPDX 标识，许可原文首行也未识别出标准名字"


def excerpt(body: str, limit: int = 2200) -> str:
    lines = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("<", "![", "[![", "|", "---", "***")):
            continue
        line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"<[^>]+>", "", line)
        line = line.replace("**", "").replace("__", "").strip()
        if not line or line.startswith("="):
            continue
        lines.append(line)
        if sum(len(x) for x in lines) > limit:
            break
    return "\n".join(lines)[:limit]


def readme_facts(body: str) -> dict:
    headings = re.findall(r"^#{1,3}\s+(.+)$", body, re.M)
    links = re.findall(r"\]\((https?://[^)\s]+)\)", body)
    bullets = re.findall(r"^\s*[-*+]\s+\S", body, re.M)
    return {"headings": len(headings), "links": len(links), "bullets": len(bullets),
            "top_headings": [h.strip() for h in headings[:12]]}


def prepare(limit: int, star_floor: int, per_group: int = 0, only_path: str = "") -> int:
    if not POOL.exists():
        print("候选池不存在，先跑 collect/webcase_scan.py")
        return 1
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]


    # 只准备指定名单里的仓库：名单是 JSON 数组，或定稿文件的键。
    # 「先挑名单、再回访取证」比靠排序碰运气稳，也省掉整池的回访开销。
    only = None
    if only_path:
        only_file = Path(only_path)
        if not only_file.is_absolute() and not only_file.exists():
            only_file = ROOT / "collect" / only_path
        raw = json.loads(only_file.read_text(encoding="utf-8"))
        wanted = list(raw.keys()) if isinstance(raw, dict) else list(raw)
        only = set(wanted)
        print(f"指定名单 {len(only)} 个仓库，来自 {only_file}")

    seen_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
    seen_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    seen_names = set()
    for s in software:
        key = norm_name(s.get("name"))
        if not key:
            continue
        seen_names.add(key)
        # 展示名 -> 仓库 owner：通用名同名但 owner 不同就不是同一个东西
        owner = repo_owner(s.get("repo"))
        if owner:
            seen_names.add(key + "|" + owner)

    kept: list[dict] = []
    dropped: dict[str, int] = {}
    for repo in pool.values():
        def drop(tag: str) -> None:
            dropped[tag] = dropped.get(tag, 0) + 1
        if only is not None and repo.get("full_name") not in only:
            drop("不在名单里"); continue
        if repo.get("archived"):
            drop("archived"); continue
        if repo.get("fork"):
            drop("fork"); continue
        if repo.get("disabled"):
            drop("disabled"); continue
        if (repo.get("stargazers_count") or 0) < star_floor:
            drop("低星"); continue
        description = (repo.get("description") or "").strip()
        if not description:
            drop("无描述"); continue
        # 08 栏收的是真实软件产品本身（文档站、API 平台、开发者门户），
        # 不限策展型清单：只要它是一个可用的开发者平台/文档工具就收。
        # 但纯教程仓库、教程合集、课程仓库不算「网站/平台怎么做的」。
        topics_lower = {t.lower() for t in (repo.get("topics") or [])}
        if not (PLATFORM_HINT.search(description)
                or PLATFORM_TOPIC.intersection(topics_lower)
                or AI_GATEWAY_HINT.search(description)
                or AI_GATEWAY_TOPIC.intersection(topics_lower)
                or ADMIN_HINT.search(description)
                or ADMIN_TOPIC.intersection(topics_lower)):
            drop("不是开发者平台、文档工具、AI 网关或管理后台"); continue
        repo_url = repo.get("html_url") or ""
        if norm_url(repo_url) in seen_repos:
            drop("仓库已收录"); continue
        if norm_url(repo_url) in seen_urls:
            drop("链接已收录"); continue
        name = repo.get("name") or ""
        name_key = norm_name(name)
        owner_now = ((repo.get("owner") or {}).get("login")
                    or (repo.get("full_name") or "").split("/")[0]).lower()
        if GENERIC_NAME.match(name or ""):
            # 通用名：只有「同名同 owner」才算撞车
            if name_key + "|" + owner_now in seen_names:
                drop("同名同 owner 已收录"); continue
        elif name_key in seen_names:
            drop("同名已收录"); continue
        seen_repos.add(norm_url(repo_url))
        # 没填主页的仓库不能互相撞车：空串不入集合
        homepage = norm_url(repo.get("homepage"))
        if homepage:
            seen_urls.add(homepage)
        seen_names.add(name_key)
        seen_names.add(name_key + "|" + owner_now)
        kept.append(repo)

    kept.sort(key=lambda r: -(r.get("stargazers_count") or 0))
    if per_group:
        buckets: dict[str, list[dict]] = {}
        for repo in kept:
            tag = repo.get("_group_hint") or "未分组"
            bucket = buckets.setdefault(tag, [])
            if len(bucket) < per_group:
                bucket.append(repo)
        kept = [repo for tag in sorted(buckets) for repo in buckets[tag]]
    else:
        kept = kept[:limit]
    print(f"候选池 {len(pool)} → 过滤后 {len(kept)}（丢弃明细：{dropped}）")

    def work(repo: dict) -> dict:
        full = repo["full_name"]
        branch = repo.get("default_branch") or "main"
        readme_url, readme_body, readme_status = find_readme(full, branch)
        lic_url, lic_body, lic_status = find_license(full, branch)
        spdx = ((repo.get("license") or {}).get("spdx_id") or "")
        lic_name, lic_basis = identify_license(lic_body, spdx)
        facts = readme_facts(readme_body) if readme_status == 200 else {}
        raw_home = (repo.get("homepage") or "").strip()
        return {
            "full_name": full,
            "html_url": repo.get("html_url") or f"https://github.com/{full}",
            "homepage": raw_home if raw_home.startswith("http") else "",
            "description": repo.get("description") or "",
            "topics": repo.get("topics") or [],
            "stars": repo.get("stargazers_count") or 0,
            "forks": repo.get("forks_count") or 0,
            "language": repo.get("language") or "",
            "pushed_at": (repo.get("pushed_at") or "")[:10],
            "created_at": (repo.get("created_at") or "")[:10],
            "branch": branch,
            "owner": (repo.get("owner") or {}).get("login") or full.split("/")[0],
            "group_hint": repo.get("_group_hint") or "",
            "spdx_id": spdx,
            "readme_url": readme_url,
            "readme_status": readme_status,
            "readme_excerpt": excerpt(readme_body) if readme_status == 200 else "",
            "readme_head": readme_body[:6000] if readme_status == 200 else "",
            "readme_facts": facts,
            "license_raw_url": lic_url,
            "license_status": lic_status,
            "license_name": lic_name,
            "license_basis": lic_basis,
            "license_head": lic_body[:600] if lic_status == 200 else "",
        }

    cached: dict[str, dict] = {}
    if PREPARED.exists():
        for row in json.loads(PREPARED.read_text(encoding="utf-8")):
            cached[row["full_name"]] = row

    def work_or_reuse(repo: dict) -> dict:
        old = cached.get(repo["full_name"])
        if old and old.get("readme_status") == 200:
            return old
        return work(repo)

    todo = [r for r in kept if r["full_name"] not in cached]
    print(f"复用缓存 {len(kept) - len(todo)} 条，本次需实访 {len(todo)} 条", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool_exec:
        records = list(pool_exec.map(work_or_reuse, kept))

    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    PREPARED.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in records if r["readme_status"] == 200)
    print(f"回访完成：README 200 的 {ok}/{len(records)}，许可原文可达 "
          f"{sum(1 for r in records if r['license_status'] == 200)}/{len(records)} → {PREPARED}")
    for r in records:
        print(f'  {r["full_name"]:46} *{r["stars"]:<6} {r["group_hint"]:12} {r["license_name"]:12} '
              f'rd={r["readme_status"]} | {r["description"][:70]}')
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
        for v in row.get("videos") or []:
            if v.get("url"):
                vids.add(v["url"])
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


def build_entry(record: dict, curated: dict, next_id: int, round_no: int, today: str,
                priority: int) -> dict:
    full = record["full_name"]
    owner = record["owner"]
    raw_home = (record["homepage"] or "").strip()
    homepage = raw_home if raw_home.startswith("http") else record["html_url"]
    readme_ok = record["readme_status"] == 200
    lic_ok = record["license_status"] == 200
    facts = record.get("readme_facts") or {}
    display = curated.get("name") or record["description"].split(".")[0].strip() or full

    evidence = (
        f"GitHub 公开接口于 {today} 核对：仓库 {full} 存在，"
        f"{record['stars']} 星，{record['forks']} 个 fork，建仓 {record['created_at']}，"
        f"最近推送 {record['pushed_at']}，公开接口给出的许可标识为 {record['spdx_id'] or '（空）'}。"
    )
    fallback_readme = record["readme_url"] == record["html_url"]
    if readme_ok and not fallback_readme:
        evidence += (f"README 原文直链可达：全文 {record['readme_url']}，"
                     f"数出 {facts.get('headings', 0)} 个标题、{facts.get('bullets', 0)} 条列表项、"
                     f"{facts.get('links', 0)} 个外链。")
    elif fallback_readme:
        evidence += (f"README 原文直链未探到，回退到仓库主页 {record['html_url']}，"
                     f"未逐段统计其标题与列表项。")
    else:
        evidence += "README 原文直链未探到。"
    if lic_ok:
        evidence += f"许可原文直链可达（{record['license_raw_url']}）。"
    else:
        evidence += "未探到许可原文直链。"
    evidence += "未安装、部署或运行。"

    status = (
        f"{today} 核对：仓库公开可访问（{record['stars']} 星，最近推送 {record['pushed_at']}）；"
        f"{'README 直链可达' if readme_ok else 'README 直链未探到'}、"
        f"{'许可原文直链可达' if lic_ok else '许可原文直链未探到'}；未安装、部署或运行。"
    )

    links = [{"name": display, "url": record["html_url"], "identity": True},
             {"name": "官方 README", "url": record["readme_url"], "identity": False}]
    evidence_urls = [record["readme_url"]]
    license_url = ""
    if lic_ok:
        blob = (f"https://github.com/{full}/blob/{record['branch']}/"
                + record["license_raw_url"].rsplit("/", 1)[-1])
        links.append({"name": "完整许可文件", "url": blob, "identity": False})
        evidence_urls.append(record["license_raw_url"])
        license_url = blob

    return {
        "id": f"product-{next_id}",
        "name": display,
        "author": owner,
        "repo": record["html_url"],
        "url": homepage,
        "category": curated.get("category", "开发者平台与文档站"),
        "license": record["license_name"],
        "license_status": ("标准开源许可证"
                         if lic_ok and record["license_name"] != "未核实" else "未核实"),
        # 许可原文探到了但首行认不出标准名（如 Kong 专有协议）时，
        # 不能直接写「开源」——认不出就写未核实，与 license 字段保持一致。
        "openness": ("开源" if lic_ok and record["license_name"] != "未核实"
                     else ("受限源码" if lic_ok else "未核实")),
        "description": curated.get("description", ""),
        "reason": curated.get("reason", ""),
        "evidence": evidence,
        "evidence_url": record["readme_url"],
        "evidence_urls": evidence_urls,
        "verified_date": today,
        "author_homepage": f"https://github.com/{owner}",
        "bilibili_url": None,
        "author_ids": [],
        "status": status,
        "round": round_no,
        "links": links,
        "catalog_verified": False,
        "notes": "元数据来自 GitHub 公开搜索接口，许可与可用性以仓库原文为准；未做运行验收。",
        "license_url": license_url,
        "license_note": curated.get("license_note") or (
            f"许可原文取自 {record['html_url']} 的 {record['branch']} 分支许可文件；"
            f"判定依据：{record['license_basis']}；核查日期 {today}。"
            if lic_ok else (
                f"{today} 未探到可直链的许可原文文件；许可字段取自 GitHub 公开接口给出的 "
                f"SPDX 标识「{record['license_name']}」，许可原文未核实。"
                if record.get("spdx_id") else
                f"{today} 未探到可直链的许可原文文件，GitHub 公开接口也未给出 SPDX 标识，"
                f"许可字段写「未核实」。")),
        "topics": curated.get("topics") or record["topics"],
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "web_case_profile": {
            "group": curated.get("group", "开发者平台与文档站"),
            "dimensions": curated.get("dimensions") or ["交互", "布局"],
            "kind": curated.get("kind", "开源后台"),
            "fit": curated.get("fit", "精选收录"),
            "priority": priority,
            "design_highlight": curated.get("design_highlight", ""),
            "admin_pattern": curated.get("admin_pattern", ""),
            "business_model": curated.get("business_model", ""),
            "takeaway": curated.get("takeaway", ""),
            "stack": curated.get("stack", ""),
        },
    }


def apply(dry_run: bool, curated_path: str = "", round_override: int = 0,
          today_override: str = "") -> int:
    if not PREPARED.exists():
        print("没有 _prepared.json，先跑 --prepare")
        return 1
    curated_file = Path(curated_path) if curated_path else ROOT / "collect" / "webcase_curated.json"
    if not curated_file.is_absolute() and not curated_file.exists():
        curated_file = ROOT / "collect" / curated_path
    if not curated_file.exists():
        print(f"没有 {curated_file}，无法写条目")
        return 1
    prepared = {r["full_name"]: r for r in json.loads(PREPARED.read_text(encoding="utf-8"))}
    curated = json.loads(curated_file.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    existing_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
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
    for full, meta in curated.items():
        record = prepared.get(full)
        if record is None:
            skipped.append((full, "候选池里没有这一条"))
            continue
        if norm_url(record["html_url"]) in existing_repos:
            skipped.append((full, "已经收录过"))
            continue
        display = meta.get("name") or record["full_name"]
        if norm_name(display) in existing_names:
            skipped.append((full, "同名已收录"))
            continue
        if record["readme_status"] != 200:
            skipped.append((full, "README 原文直链没探到，不编造"))
            continue
        group = meta.get("group", "开发者平台与文档站")
        next_priority[group] = next_priority.get(group, 0) + 1
        entry = build_entry(record, meta, next_id, round_no, today, next_priority[group])
        added.append(entry)
        existing_repos.add(norm_url(entry["repo"]))
        existing_urls.add(norm_url(entry["url"]))
        existing_names.add(norm_name(entry["name"]))
        next_id += 1

    print(f"准备写入 {len(added)} 条，跳过 {len(skipped)} 条")
    for full, why in skipped:
        print(f"  跳过 {full}: {why}")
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
            print(f'  {entry["name"][:36]:38} | {entry["web_case_profile"]["group"]:<14} | '
                  f'prio={entry["web_case_profile"]["priority"]:<4} | {entry["license"]:<10} | {entry["repo"]}')
        return 0

    software.extend(added)
    catalog["latest_round"] = max(int(catalog.get("latest_round") or 0), round_no)
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「08 成熟网站设计案例」栏目用 GitHub 公开搜索接口"
            f"按 {len(added)} 个开发者平台与文档站仓库实访 README 与许可原文后补收录，"
            f"按仓库地址、主页地址、归一化名称去重；许可只认许可原文首行认得出的名字，"
            f"认不出的写「未核实」；未安装、部署或运行。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"web_case_projects = {counts['web_case_projects']}，products = {counts['products']}，"
          f"latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--round", type=int, default=0, help="指定写入的轮次编号")
    parser.add_argument("--today", default="", help="写入条目的核对日期（默认当天）")
    parser.add_argument("--limit", type=int, default=320)
    parser.add_argument("--star-floor", type=int, default=400)
    parser.add_argument("--per-group", type=int, default=0, help="每个子分类各留多少条（0 表示不分组）")
    parser.add_argument("--only", default="", help="只准备名单里的仓库（JSON 数组，或定稿文件的键）")
    arguments = parser.parse_args()
    if arguments.prepare:
        return prepare(arguments.limit, arguments.star_floor, arguments.per_group, arguments.only)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.round, arguments.today)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
