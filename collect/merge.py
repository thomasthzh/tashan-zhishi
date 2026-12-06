#!/usr/bin/env python3
"""把候选池并进 catalog.json：去重、生成条目与作者、重算全部计数。

只增不改：现有条目一个字都不动，新条目追加在末尾，
避免把别人整理好的推荐顺序打乱。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
POOL = ROOT / "collect" / "cache" / "_pool.json"
PROFILES = ROOT / "collect" / "cache" / "_profiles.json"
DATA = ROOT / "data" / "catalog.json"

# 主题 → 站内的分类（沿用目录里已有的分类名）
CATEGORY_RULES = [
    (("vibe-coded", "vibe-coding", "vibecoding"), "AI开发与Agent"),
    (("ai-agent", "llm-agent", "agentic-ai", "ai-coding-agent", "agent-framework",
      "mcp-server", "claude-code", "ai-tools", "ai-workspace", "autonomous-agents",
      "multi-agent", "agentic-workflow", "agent-skills", "opencode", "mcp",
      "agent-runtime", "agent-platform", "ai-assistant", "ai-workflow",
      "ai-copilot", "coding-agent", "agent-os", "computer-use"), "AI开发与Agent"),
    (("rag", "retrieval-augmented-generation", "llm", "generative-ai", "llmops",
      "prompt-engineering", "large-language-model"), "AI开发与Agent"),
    (("ai-image", "image-generation", "text-to-image", "stable-diffusion", "comfyui",
      "ai-video", "text-to-video", "ai-music", "music-generation", "voice-clone",
      "text-to-speech", "ai-art", "ai-3d", "ai-audio", "diffusion", "ai-avatar"),
     "AI创作与发布工具"),
    (("local-first", "note-taking", "knowledge-management", "knowledge-base", "obsidian",
      "zettelkasten", "second-brain", "writing", "markdown", "blog", "journal"),
     "知识笔记"),
    (("self-hosted", "homelab", "syncthing", "nextcloud"), "桌面工具/开发与效率"),
    (("tauri", "electron", "desktop-application", "menubar", "raycast",
      "terminal-ui", "developer-tools", "cli", "cli-app", "tui", "devtools",
      "productivity", "task-management"), "桌面工具/开发与效率"),
    (("indie-hacker", "creative-tools", "design-engineering", "design-tools",
      "frontend", "ui-design", "design-tool", "ui-kit", "dataviz", "diagram",
      "creative-coding", "video-editing", "audio-processing"), "创意工具 / Web"),
    (("browser-extension", "webextension", "reader", "bookmark-manager", "chrome-extension"),
     "浏览器与阅读"),
    (("education", "learning", "flashcard", "spaced-repetition", "course"), "学习创作"),
    (("game-development", "gamedev", "godot", "unity", "phaser", "game-engine"), "游戏与互动"),
    (("privacy", "encryption", "offline-first", "secret-management"), "隐私与本地"),
]

# 明显不是「作品」而是清单、教程、模板的东西
JUNK_NAME = re.compile(
    r"(^awesome[-_]|curated[-_]?list|cheat[-_]?sheet|checklist|roadmap|tutorial|course|lecture|"
    r"interview|book$|books$|learning[-_]path|bootcamp|exercise|solution$|answers$|"
    r"resume$|portfolio[-_]template|starter[-_]kit|boilerplate$|awesome$)", re.I)
JUNK_TOPIC = re.compile(r"(awesome|curated-list|tutorial|course|roadmap|cheatsheet|interview)", re.I)
JUNK_DESC = re.compile(
    r"(a (curated |complete |comprehensive )?list of|collection of links|"
    r"roadmap for|cheat ?sheet|notes for learning)", re.I)

# Agent 归类：只看仓库自己声明的 topic 与描述，不猜
MEDIA_TOPICS = {
    "ai-image", "image-generation", "text-to-image", "stable-diffusion", "comfyui",
    "ai-video", "text-to-video", "ai-music", "music-generation", "voice-clone",
    "text-to-speech", "ai-art", "ai-3d", "ai-audio", "diffusion", "ai-avatar",
    "face-animation", "ai-image-generation",
}
MEDIA_KEY = re.compile(
    r"(image|video|music|voice|speech|avatar|anime|diffusion|pixel[- ]?art|"
    r"illustration|picture|film|song)", re.I)
AGENT_TOPICS = {
    "agent", "agents", "ai-agent", "agentic", "agentic-ai", "agent-framework",
    "ai-coding-agent", "coding-agent", "llm-agent", "multi-agent", "autonomous-agents",
    "agent-os", "computer-use", "ai-assistant", "ai-workspace", "ai-workflow",
    "workflow-automation", "ai-automation", "agent-skills", "mcp", "mcp-server",
    "claude-code", "opencode", "ai-copilot", "copilot", "ai-chatbot", "chatbot",
    "agent-toolkit", "agent-platform", "agent-runtime", "llm", "generative-ai",
    "rag", "llmops", "ai-tools", "browser-use", "ai-agent-platform",
}
BUSINESS_TOPICS = {
    "workflow-automation", "automation", "rpa", "no-code", "low-code", "form-builder",
    "backoffice", "customer-support", "ecommerce", "scraping", "crawler", "etl",
    "business-intelligence", "crm", "erp", "spreadsheet", "workflow",
}
PLATFORM_TOPICS = {
    "agent-runtime", "agent-platform", "runtime", "sandbox", "orchestration",
    "workflow-engine", "agent-gateway", "agent-server", "docker", "kubernetes",
    "serverless", "paas", "infrastructure", "deployment",
}
FRAMEWORK_TOPICS = {
    "sdk", "framework", "library", "toolkit", "devkit", "developer-tools",
    "cli", "cli-app", "tui", "python", "typescript", "rust", "go-lang",
    "api-client", "build-tool", "template-engine", "bindings",
}
AGENT_PRIORITY = {
    "图片与视频": 55, "通用执行": 58, "业务自动化": 60,
    "运行平台": 62, "开发框架": 64, "邻近方向": 70,
}

# 已经很有名的项目，站点多半收录过；这里只挡明显的大路货
STAR_FLOOR = 60


def norm_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    path = parts.path.rstrip("/")
    if host.endswith("github.com") and path.endswith(".git"):
        path = path[:-4]
    return f"{host}{path}"


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(name).lower())


def normalize_home(value: str | None) -> str:
    """主页地址统一成带 https:// 的完整 URL；认不出来就返回空，交给仓库地址兜底。"""
    text = (value or "").strip()
    if not text:
        return ""
    if text.startswith("https://") or text.startswith("http://"):
        return text
    if text.startswith("//"):
        return "https:" + text
    if re.match(r"^[\w.-]+\.[a-z]{2,}(/.*)?$", text, re.I):
        return "https://" + text.lstrip("/")
    return ""


def pick_category(topics: list[str], name: str) -> str:
    lowered = {t.lower() for t in topics}
    for keys, category in CATEGORY_RULES:
        if lowered & set(keys):
            return category
    return "GitHub项目"


def spdx_to_label(spdx: str | None) -> tuple[str, str]:
    """返回 (license 文案, openness 文案)。只认 GitHub 检出的标准 SPDX。"""
    if not spdx or spdx in ("NOASSERTION", "null"):
        return "许可待确认", "源码公开 / 许可待确认"
    if spdx.startswith("AGPL"):
        return spdx, "开源"
    if spdx.startswith("GPL"):
        return spdx, "开源"
    if spdx.startswith("LGPL"):
        return spdx, "开源"
    if spdx.startswith("MIT") or spdx.startswith("Apache") or spdx.startswith("BSD") \
            or spdx.startswith("ISC") or spdx.startswith("MPL") or spdx.startswith("Unlicense") \
            or spdx.startswith("CC0") or spdx.startswith("EPL") or spdx.startswith("Artistic") \
            or spdx in ("Python-2.0", "Zlib", "0BSD", "BSL-1.0", "PostgreSQL"):
        return spdx, "开源"
    if spdx in ("OSL-3.0", "EPL-2.0", "EUPL-1.2", "AGPL-3.0-or-later"):
        return spdx, "受限/混合许可"
    return spdx, "源码公开 / 许可待确认"


def is_vibe(repo: dict) -> bool:
    """仓库自报是不是 vibe 编程产物：只认 topic 与自己写的描述。"""
    topics = {t.lower() for t in (repo.get("topics") or [])}
    if topics & {"vibe-coded", "vibe-coding", "vibecoding", "vibe-coded-app"}:
        return True
    return bool(re.search(r"vibe[- ]?cod", repo.get("description") or "", re.I))


def agent_profile(repo: dict) -> dict | None:
    """按仓库自报的 topic 与描述判定 Agent 分组；判不出就返回 None。"""
    topics = {t.lower() for t in (repo.get("topics") or [])}
    description = (repo.get("description") or "")
    if not (topics & AGENT_TOPICS):
        return None
    if topics & MEDIA_TOPICS or (MEDIA_KEY.search(description) and topics & AGENT_TOPICS):
        group = "图片与视频"
    elif topics & BUSINESS_TOPICS:
        group = "业务自动化"
    elif topics & PLATFORM_TOPICS:
        group = "运行平台"
    elif topics & FRAMEWORK_TOPICS:
        group = "开发框架"
    else:
        group = "通用执行"
    profile: dict = {"group": group, "fit": "按场景选", "priority": AGENT_PRIORITY[group]}
    if group == "图片与视频":
        media = sorted(topics & MEDIA_TOPICS)
        if media:
            profile["media"] = media[:4]
    return profile


def build_counts(catalog: dict) -> dict:
    authors, software = catalog["authors"], catalog["software"]
    counts: dict[str, int] = {}
    counts["authors"] = len(authors)
    counts["products"] = len(software)
    counts["bilibili"] = sum(1 for a in authors if a.get("bilibili_url"))

    author_rounds = sorted({a.get("round") for a in authors if isinstance(a.get("round"), int)})
    for rnd in author_rounds:
        if rnd >= 4:
            counts[f"round{rnd}_authors"] = sum(1 for a in authors if a.get("round") == rnd)
    latest_author_round = catalog.get("latest_author_round")
    counts["latest_authors"] = sum(1 for a in authors if a.get("round") == latest_author_round)

    counts["agent_projects"] = sum(1 for s in software if s.get("agent_profile"))
    counts["agent_media_projects"] = sum(
        1 for s in software if (s.get("agent_profile") or {}).get("media"))
    counts["agent_studio_projects"] = sum(
        1 for s in software if (s.get("agent_profile") or {}).get("studio"))
    counts["verified_software"] = sum(1 for s in software if s.get("catalog_verified"))
    counts["open_source"] = sum(1 for s in software if s.get("openness") == "开源")
    counts["public_repositories"] = len({
        (s.get("repo") or "").rstrip("/").lower() for s in software if s.get("repo")
    })
    vids = set()
    for row in authors + software + catalog.get("references", []):
        for v in row.get("videos") or []:
            if v.get("url"):
                vids.add(v["url"])
    counts["videos"] = len(vids)
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="只统计不写文件")
    parser.add_argument("--max-software", type=int, default=400)
    parser.add_argument("--max-authors", type=int, default=80)
    parser.add_argument("--star-floor", type=int, default=STAR_FLOOR)
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    pool_path = POOL
    if not pool_path.exists():
        pool = {}
        for item in sorted((ROOT / "collect" / "cache").glob("*.json")):
            if item.name.startswith("_"):
                continue
            for repo in json.loads(item.read_text(encoding="utf-8")):
                pool[repo["full_name"]] = repo
    else:
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
    profiles = {}
    if PROFILES.exists():
        profiles = json.loads(PROFILES.read_text(encoding="utf-8"))
    today = "2026-11-18"

    # ---------- 去重基线 ----------
    seen_repos = {norm_url(s.get("repo")) for s in catalog["software"] if s.get("repo")}
    seen_urls = {norm_url(s.get("url")) for s in catalog["software"] if s.get("url")}
    seen_names = {norm_name(s.get("name")) for s in catalog["software"]}
    seen_author_home = {norm_url(a.get("homepage") or a.get("url")) for a in catalog["authors"]}
    seen_author_names = {norm_name(a.get("name")) for a in catalog["authors"]}

    # ---------- 过滤 ----------
    kept: list[dict] = []
    dropped = Counter()
    for name, repo in pool.items():
        if repo.get("archived"):
            dropped["archived"] += 1
            continue
        if repo.get("fork"):
            dropped["fork"] += 1
            continue
        if repo.get("disabled"):
            dropped["disabled"] += 1
            continue
        if (repo.get("stargazers_count") or 0) < arguments.star_floor:
            dropped["低星"] += 1
            continue
        if not (repo.get("description") or "").strip():
            dropped["无描述"] += 1
            continue
        if JUNK_NAME.search(repo.get("name") or "") or any(
                JUNK_TOPIC.search(t) for t in (repo.get("topics") or [])) \
                or JUNK_DESC.search(repo.get("description") or ""):
            dropped["清单/教程/模板"] += 1
            continue
        repo_url = repo.get("html_url") or ""
        if norm_url(repo_url) in seen_repos or norm_url(repo.get("homepage")) in seen_repos:
            dropped["仓库已收录"] += 1
            continue
        if norm_url(repo.get("homepage")) in seen_urls or norm_url(repo_url) in seen_urls:
            dropped["链接已收录"] += 1
            continue
        if norm_name(repo.get("name")) in seen_names:
            dropped["同名已收录"] += 1
            continue
        seen_repos.add(norm_url(repo_url))
        seen_urls.add(norm_url(repo.get("homepage")))
        seen_names.add(norm_name(repo.get("name")))
        kept.append(repo)

    kept.sort(key=lambda r: -(r.get("stargazers_count") or 0) * (1.6 if is_vibe(r) else 1.0))
    kept = kept[: arguments.max_software]

    agent_count = sum(1 for r in kept if agent_profile(r))
    print(f"候选池 {len(pool)} → 过滤后 {len(kept)}（其中可判为 Agent 项目 {agent_count}）")
    print("丢弃原因:", dict(dropped))

    if arguments.dry_run:
        print("\n前 20 条预览：")
        for r in kept[:20]:
            lic = (r.get("license") or {}).get("spdx_id")
            print(f"  {r['full_name']:52} {r.get('stargazers_count'):>7} 星  {lic}")
        return 0

    # ---------- 生成作品条目 ----------
    next_product = max(int(s["id"].split("-")[1]) for s in catalog["software"]) + 1
    next_author = max(int(a["id"].split("-")[1]) for a in catalog["authors"]) + 1
    new_round = catalog["latest_round"] + 1
    new_author_round = catalog["latest_author_round"] + 1

    owner_repos: dict[str, list[dict]] = {}
    for repo in kept:
        owner = (repo.get("owner") or {}).get("login") or ""
        if owner:
            owner_repos.setdefault(owner, []).append(repo)

    # 只有作品够多、或星标够高的作者才单独立档
    author_candidates = {
        owner: repos for owner, repos in owner_repos.items()
        if len(repos) >= 2 or (repos[0].get("stargazers_count") or 0) >= 3000
    }
    author_candidates = dict(sorted(
        author_candidates.items(),
        key=lambda kv: -(sum(r.get("stargazers_count") or 0 for r in kv[1]))))
    author_candidates = dict(list(author_candidates.items())[: arguments.max_authors])

    author_id_of: dict[str, str] = {}
    for owner, repos in author_candidates.items():
        profile = repos[0].get("owner") or {}
        login = profile.get("login") or owner
        display = login
        home = profile.get("html_url") or f"https://github.com/{owner}"
        if norm_url(home) in seen_author_home or norm_name(display) in seen_author_names:
            continue
        seen_author_home.add(norm_url(home))
        seen_author_names.add(norm_name(display))
        total_stars = sum(r.get("stargazers_count") or 0 for r in repos)
        cats = Counter(pick_category(r.get("topics") or [], r.get("name") or "") for r in repos)
        top_cat = cats.most_common(1)[0][0] if cats else "GitHub项目"
        chinese = bool(re.search(r"[\u4e00-\u9fff]", display))
        fit = "AI产品与工程" if top_cat == "AI开发与Agent" else "独立开发"

        # 公开主页档案：真实姓名、简介、博客地址；抓不到就留空
        card = profiles.get(owner) or {}
        real_name = (card.get("name") or card.get("full_name") or "").strip()
        bio = (card.get("bio") or "").strip()
        blog = normalize_home(card.get("blog"))
        if real_name and norm_name(real_name) in seen_author_names:
            real_name = ""
        if real_name:
            seen_author_names.add(norm_name(real_name))
        display_label = f"{real_name}（{login}）" if real_name else login

        products = []
        for repo in repos:
            spdx = (repo.get("license") or {}).get("spdx_id")
            license_label, openness = spdx_to_label(spdx)
            repo_url = repo.get("html_url") or ""
            full = repo.get("full_name") or ""
            products.append({
                "name": repo.get("name") or full,
                "url": normalize_home(repo.get("homepage")) or repo_url,
                "repo": repo_url,
                "category": pick_category(repo.get("topics") or [], repo.get("name") or ""),
                "description": (repo.get("description") or "").strip(),
                "status": f"GitHub 公开接口于 {today} 核对；未安装、部署或运行。",
                "license": license_label,
                "openness": openness,
                "links": [{"name": repo.get("name") or full, "url": repo_url, "identity": True}],
            })
        reason = (
            f"GitHub 账号 {login} 名下有 {len(repos)} 个公开项目，合计 {total_stars:,} 星；"
            f"其中 {top_cat} 方向 {cats.get(top_cat, 0)} 个。"
        )
        if bio:
            reason = f"{bio}｜{reason}"
        author_id_of[owner] = f"author-{next_author}"
        catalog["authors"].append({
            "id": author_id_of[owner],
            "name": display_label,
            "url": home,
            "homepage": home,
            "portfolio_url": blog or None,
            "reason": reason,
            "category": fit,
            "ai_evidence": (
                f"仓库 topic 自报：{', '.join(sorted({t for r in repos for t in (r.get('topics') or [])})) or '未填写'}；"
                f"本轮按 GitHub 公开接口核对，未运行验收。"
            ),
            "evidence": (
                f"GitHub 公开接口于 {today} 核对：账号 {login} 的公开仓库 {len(repos)} 个，"
                f"合计 {total_stars:,} 星，最近推送 "
                f"{max((r.get('pushed_at') or '') for r in repos)[:10]}。"
            ),
            "evidence_url": home,
            "evidence_urls": [home],
            "group": "中文与华语开发者" if chinese else "海外 AI、Agent 与独立产品",
            "priority": total_stars >= 5000,
            "verified_date": today,
            "round": new_author_round,
            "products": products,
            "videos": [],
            "description": bio or f"{login} 的 GitHub 主页与公开项目。",
            "bilibili_url": None,
            "chinese": chinese,
            "multi": len(repos) > 1,
            "ai": top_cat == "AI开发与Agent",
            "fit": fit,
            "rank": 30 if total_stars >= 20000 else (35 if total_stars >= 5000 else 45),
            "notes": (
                "身份以 GitHub 公开账号为准；简介与博客地址取自公开个人主页，"
                "未与本人其它渠道互相印证；未做运行验收。"
            ),
        })
        next_author += 1

    for repo in kept:
        owner = (repo.get("owner") or {}).get("login") or ""
        topics = repo.get("topics") or []
        spdx = (repo.get("license") or {}).get("spdx_id")
        license_label, openness = spdx_to_label(spdx)
        repo_url = repo.get("html_url") or ""
        home = normalize_home(repo.get("homepage")) or repo_url
        full = repo.get("full_name") or ""
        readme_raw = f"https://raw.githubusercontent.com/{full}/HEAD/README.md"
        license_raw = f"https://raw.githubusercontent.com/{full}/HEAD/LICENSE"
        stars = repo.get("stargazers_count") or 0
        pushed = (repo.get("pushed_at") or "")[:10]
        links = [{"name": repo.get("name") or full, "url": repo_url, "identity": True},
                 {"name": "官方 README", "url": readme_raw, "identity": False}]
        record = {
            "id": f"product-{next_product}",
            "name": repo.get("name") or full,
            "author": owner,
            "repo": repo_url,
            "url": home,
            "category": pick_category(topics, repo.get("name") or ""),
            "license": license_label,
            "openness": openness,
            "evidence": (
                f"GitHub 公开接口于 {today} 核对：仓库 {full} 存在，"
                f"许可字段 {spdx or '未检出'}，{stars:,} 星，最近推送 {pushed}。"
            ),
            "evidence_url": repo_url,
            "evidence_urls": [readme_raw],
            "verified_date": today,
            "author_homepage": (repo.get("owner") or {}).get("html_url"),
            "bilibili_url": None,
            "author_ids": [author_id_of[owner]] if owner in author_id_of else [],
            "description": (repo.get("description") or "").strip(),
            "reason": (repo.get("description") or "").strip(),
            "status": (
                f"GitHub 公开接口于 {today} 核对：仓库可访问，{stars:,} 星，最近推送 {pushed}；"
                f"未安装、部署或运行。"
            ),
            "round": new_round,
            "links": links,
            "catalog_verified": False,
            "notes": (
                "元数据来自 GitHub 公开搜索接口，许可与可用性以仓库原文为准；未做运行验收。"
            ),
        }
        if topics:
            record["topics"] = topics[:8]
        if is_vibe(repo):
            record["vibe_coded"] = True
        profile = agent_profile(repo)
        if profile:
            record["agent_profile"] = profile
        catalog["software"].append(record)
        next_product += 1

    # 作者与作品的双向索引已经建立，无需回填
    catalog["latest_round"] = new_round
    catalog["latest_author_round"] = new_author_round
    catalog["updated"] = today
    catalog["counts"] = build_counts(catalog)

    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n新增作品 {len(kept)} 条（第 {new_round} 轮），"
          f"新增作者 {len(author_id_of)} 位（第 {new_author_round} 轮）")
    print(f"作品总数 {catalog['counts']['products']}，作者总数 {catalog['counts']['authors']}")
    print(f"Agent 项目 {catalog['counts']['agent_projects']}，开源 {catalog['counts']['open_source']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
