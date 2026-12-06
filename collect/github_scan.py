#!/usr/bin/env python3
"""从 GitHub 公开搜索接口收集「值得借鉴的开发者与作品」候选。

只用公开搜索接口，不写任何 token、不改任何仓库；结果落在 cache/ 里便于复跑。
每个候选都带真实仓库地址、许可与作者，证据由 verify_urls.py 逐条回访。
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 主题式检索：先按主题圈定范围，再按星标收敛到「质量够高」的那一批
QUERIES = [
    ("vibe-coded", "topic:vibe-coded"),
    ("vibe-coding", "topic:vibe-coding"),
    ("ai-agent", "topic:ai-agent stars:>900"),
    ("llm-agent", "topic:llm-agent stars:>600"),
    ("agentic-ai", "topic:agentic-ai stars:>500"),
    ("ai-coding-agent", "topic:ai-coding-agent stars:>250"),
    ("mcp-server", "topic:mcp-server stars:>500"),
    ("claude-code", "topic:claude-code stars:>400"),
    ("ai-tools", "topic:ai-tools stars:>1200"),
    ("agent-framework", "topic:agent-framework stars:>350"),
    ("rag", "topic:rag stars:>2000"),
    ("llm", "topic:llm stars:>5000"),
    ("generative-ai", "topic:generative-ai stars:>4000"),
    ("local-first", "topic:local-first stars:>900"),
    ("self-hosted", "topic:self-hosted stars:>5000"),
    ("tauri", "topic:tauri stars:>2500"),
    ("electron", "topic:electron stars:>5000"),
    ("note-taking", "topic:note-taking stars:>4000"),
    ("knowledge-management", "topic:knowledge-management stars:>1000"),
    ("indie-hacker", "topic:indie-hacker stars:>400"),
    ("design-engineering", "topic:design-engineering stars:>400"),
    ("creative-tools", "topic:creative-tools stars:>250"),
    ("vibe-phrase", '"vibe coding" in:name,description,readme stars:>200'),
    ("ai-workspace", "topic:ai-workspace stars:>150"),
]

# 第二批：补上「vibe 编程」的各种说法、AI 原生桌面/画布，以及一批非 AI 的独立创作品类，
# 免得整册只剩 Agent 框架一种颜色。
WIDE_QUERIES = [
    ("vibe-app", "topic:vibe-coded-app stars:>30"),
    ("vibe-dev", '"vibe coded" in:description stars:>60'),
    ("vibe-build", '"vibe coding" in:description stars:>120'),
    ("agent-skills", "topic:agent-skills stars:>60"),
    ("opencode", "topic:opencode stars:>40"),
    ("mcp", "topic:mcp stars:>1500"),
    ("ai-desktop", "topic:ai-desktop stars:>60"),
    ("ai-canvas", "topic:ai-canvas stars:>30"),
    ("ai-image", "topic:ai-image-generation stars:>200"),
    ("ai-video", "topic:ai-video stars:>500"),
    ("ai-music", "topic:ai-music stars:>100"),
    ("voice-ai", "topic:voice-ai stars:>150"),
    ("browser-use", "topic:browser-use stars:>100"),
    ("workflow", "topic:workflow-automation stars:>400"),
    ("design-tool", "topic:design-tool stars:>80"),
    ("ui-kit", "topic:ui-kit stars:>800"),
    ("browser-ext", "topic:browser-extension stars:>2000"),
    ("terminal-ui", "topic:terminal-ui stars:>120"),
    ("devtools", "topic:developer-tools stars:>4000"),
    ("writing", "topic:writing stars:>800"),
    ("static-site", "topic:static-site-generator stars:>2000"),
    ("privacy", "topic:privacy stars:>1500"),
    ("game-dev", "topic:game-development stars:>600"),
    ("diagram", "topic:diagram stars:>800"),
    ("video-edit", "topic:video-editing stars:>500"),
    ("audio-work", "topic:audio-processing stars:>1200"),
    ("dataviz", "topic:dataviz stars:>1500"),
    ("education", "topic:education stars:>2500"),
]


def fetch(query: str, per_page: int = 50, pages: int = 2) -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        params = urllib.parse.urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page}
        )
        request = urllib.request.Request(
            f"{API}?{params}",
            headers={"User-Agent": UA, "Accept": "application/vnd.github+json"},
        )
        payload = None
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=40) as response:
                    payload = json.load(response)
                break
            except urllib.error.HTTPError as error:
                if error.code in (403, 429) and attempt < 4:
                    wait = 25 * (attempt + 1)
                    print(f"    限流，等待 {wait}s 后重试")
                    time.sleep(wait)
                    continue
                print(f"    HTTP {error.code}，放弃这一条检索")
                break
            except Exception as error:
                wait = 12 * (attempt + 1)
                print(f"    网络异常（{type(error).__name__}），{wait}s 后重试")
                time.sleep(wait)
        if payload is None:
            break
        items = payload.get("items", [])
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(8)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="忽略缓存重新抓取")
    parser.add_argument("--sleep", type=float, default=7.0, help="两次检索之间的间隔秒数")
    parser.add_argument("--set", default="core", choices=["core", "wide", "all"],
                        help="要跑的检索组")
    parser.add_argument("--per-page", type=int, default=0, help="覆盖每页条数（0=按组默认）")
    parser.add_argument("--pages", type=int, default=0, help="覆盖翻页数（0=按组默认）")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)

    if arguments.set == "core":
        plan = [(label, query, 50, 2) for label, query in QUERIES]
    elif arguments.set == "wide":
        plan = [(label, query, 100, 1) for label, query in WIDE_QUERIES]
    else:
        plan = ([(label, query, 50, 2) for label, query in QUERIES]
                + [(label, query, 100, 1) for label, query in WIDE_QUERIES])
    if arguments.per_page:
        plan = [(label, query, arguments.per_page, arguments.pages or 1) for label, query, _, _ in plan]
    elif arguments.pages:
        plan = [(label, query, per_page, arguments.pages) for label, query, per_page, _ in plan]

    for label, query, per_page, pages in plan:
        cache_file = CACHE / f"{label}.json"
        if cache_file.exists() and not arguments.refresh:
            items = json.loads(cache_file.read_text(encoding="utf-8"))
            print(f"{label:22} 缓存命中 {len(items)}")
            continue
        print(f"{label:22} 检索中 …")
        items = fetch(query, per_page=per_page, pages=pages)
        cache_file.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        print(f"{label:22} 取得 {len(items)}")
        time.sleep(arguments.sleep)

    # 候选池 = 全部缓存的并集（core + wide）
    all_repos: dict[str, dict] = {}
    for item in sorted(CACHE.glob("*.json")):
        if item.name.startswith("_"):
            continue
        try:
            rows = json.loads(item.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(rows, list):
            continue
        for repo in rows:
            if isinstance(repo, dict) and repo.get("full_name"):
                all_repos[repo["full_name"]] = repo

    out = CACHE / "_pool.json"
    out.write_text(json.dumps(all_repos, ensure_ascii=False), encoding="utf-8")
    print(f"\n候选池 {len(all_repos)} 个仓库 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
