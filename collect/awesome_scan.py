#!/usr/bin/env python3
"""「10 Awesome 精选」栏目候选采集：用 GitHub 公开搜索接口找策展型知识库仓库。

只读公开接口，不写 token、不改任何结果；结果落在 collect/cache/awesome/_pool.json 便于复跑。
限流时脚本自带退避重试。
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "awesome"
POOL = CACHE / "_pool.json"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 六个子分类各按「策展清单 / 指南 / 教材」几种常见命名去检索
QUERIES = [
    ("AI与大模型", "awesome-llm in:name"),
    ("AI与大模型", "awesome-ai in:name"),
    ("AI与大模型", "awesome-chatgpt in:name"),
    ("AI与大模型", "awesome-machine-learning in:name"),
    ("后端与架构数据", "awesome-backend in:name"),
    ("后端与架构数据", "awesome-system-design in:name"),
    ("后端与架构数据", "awesome-database in:name"),
    ("后端与架构数据", "awesome-distributed-systems in:name"),
    ("前端与设计交互", "awesome-frontend in:name"),
    ("前端与设计交互", "awesome-css in:name"),
    ("前端与设计交互", "awesome-design in:name"),
    ("前端与设计交互", "awesome-web in:name"),
    ("安全运维与云原生", "awesome-security in:name"),
    ("安全运维与云原生", "awesome-devops in:name"),
    ("安全运维与云原生", "awesome-cloud in:name"),
    ("安全运维与云原生", "awesome-kubernetes in:name"),
    ("编程语言与系统", "awesome-rust in:name"),
    ("编程语言与系统", "awesome-python in:name"),
    ("编程语言与系统", "awesome-linux in:name"),
    ("编程语言与系统", "awesome-cpp in:name"),
    ("工具效率与独立开发", "awesome-cli in:name"),
    ("工具效率与独立开发", "awesome-selfhosted in:name"),
    ("工具效率与独立开发", "awesome-productivity in:name"),
    ("工具效率与独立开发", "awesome-terminal in:name"),
]


# 第 74 轮扩展检索组：补「后端与架构数据」与「工具效率与独立开发」这两个最薄子分类
EXTRA_QUERIES = [
    ("后端与架构数据", "awesome-kafka in:name"),
    ("后端与架构数据", "awesome-elasticsearch in:name"),
    ("后端与架构数据", "awesome-redis in:name"),
    ("后端与架构数据", "awesome-graphql in:name"),
    ("后端与架构数据", "awesome-grpc in:name"),
    ("后端与架构数据", "awesome-api in:name"),
    ("后端与架构数据", "awesome-data-engineering in:name"),
    ("后端与架构数据", "awesome-sql in:name"),
    ("后端与架构数据", "awesome-mysql in:name"),
    ("后端与架构数据", "awesome-spark in:name"),
    ("后端与架构数据", "awesome-airflow in:name"),
    ("后端与架构数据", "awesome-microservices in:name"),
    ("后端与架构数据", "awesome-event-sourcing in:name"),
    ("后端与架构数据", "awesome topic:distributed-systems"),
    ("后端与架构数据", "awesome topic:system-design"),
    ("后端与架构数据", "awesome topic:database"),
    ("后端与架构数据", "awesome topic:architecture"),
    ("后端与架构数据", "awesome topic:microservices"),
    ("后端与架构数据", "awesome topic:backend"),
    ("后端与架构数据", "awesome topic:api-design"),
    ("工具效率与独立开发", "awesome-git in:name"),
    ("工具效率与独立开发", "awesome-vim in:name"),
    ("工具效率与独立开发", "awesome-neovim in:name"),
    ("工具效率与独立开发", "awesome-emacs in:name"),
    ("工具效率与独立开发", "awesome-vscode in:name"),
    ("工具效率与独立开发", "awesome-jetbrains in:name"),
    ("工具效率与独立开发", "awesome-bash in:name"),
    ("工具效率与独立开发", "awesome-zsh in:name"),
    ("工具效率与独立开发", "awesome-tmux in:name"),
    ("工具效率与独立开发", "awesome-dotfiles in:name"),
    ("工具效率与独立开发", "awesome-indie in:name"),
    ("工具效率与独立开发", "awesome-saas in:name"),
    ("工具效率与独立开发", "awesome-startup in:name"),
    ("工具效率与独立开发", "awesome-automation in:name"),
    ("工具效率与独立开发", "awesome-macos in:name"),
    ("工具效率与独立开发", "awesome-tui in:name"),
    ("工具效率与独立开发", "awesome-launcher in:name"),
    ("工具效率与独立开发", "awesome-shell in:name"),
    ("工具效率与独立开发", "awesome topic:command-line"),
    ("工具效率与独立开发", "awesome topic:developer-tools"),
    ("工具效率与独立开发", "awesome topic:productivity"),
    ("工具效率与独立开发", "awesome topic:self-hosted"),
    ("工具效率与独立开发", "awesome topic:indie-hackers"),
]

def fetch(query: str, per_page: int = 100, pages: int = 2) -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        url = API + "?" + urllib.parse.urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page})
        data = None
        for attempt in range(4):
            try:
                headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
                # 带 token 时搜索端点的限额是每分钟 30 次，不带只有 10 次。
                # token 只从环境变量读，不落盘、不写进仓库。
                token = os.environ.get("GITHUB_TOKEN", "").strip()
                if token:
                    headers["Authorization"] = "Bearer " + token
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=40) as response:
                    data = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as error:
                if error.code in (403, 429):
                    wait = 20 + attempt * 10
                    print(f"  限流，等待 {wait}s 后重试", flush=True)
                    time.sleep(wait)
                    continue
                print(f"  HTTP {error.code}", flush=True)
                data = None
                break
            except Exception as error:  # 网络抖动
                print(f"  请求异常：{str(error)[:60]}", flush=True)
                time.sleep(5)
        if not data:
            break
        items = data.get("items") or []
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(6.5)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=2)
    parser.add_argument("--only", default="", help="只跑某个子分类")
    parser.add_argument("--extra", action="store_true", help="只跑第 74 轮新增的扩展检索组")
    parser.add_argument("--queries-file", default="", help="从 JSON 文件读本轮要跑的 [分组, 检索式] 列表")
    arguments = parser.parse_args()

    pool: dict[str, dict] = {}
    if POOL.exists():
        for row in json.loads(POOL.read_text(encoding="utf-8")).values():
            pool[row["full_name"]] = row
    print(f"复用缓存 {len(pool)} 条", flush=True)
    if arguments.queries_file:
        raw = json.loads(Path(arguments.queries_file).read_text(encoding="utf-8"))
        plan = [(g, q) for g, items in raw.items() for q in items]
    else:
        plan = EXTRA_QUERIES if arguments.extra else (QUERIES + EXTRA_QUERIES)
    for tag, query in plan:
        if arguments.only and tag != arguments.only:
            continue
        rows = fetch(query, pages=arguments.pages)
        added = 0
        for row in rows:
            full = row.get("full_name")
            if not full:
                continue
            if full in pool:
                continue
            row["_group_hint"] = tag
            pool[full] = row
            added += 1
        print(f"  {tag:14} {query:42} 取回 {len(rows):>3}，新增 {added:>3}，池子 {len(pool)}", flush=True)
        POOL.parent.mkdir(parents=True, exist_ok=True)
        POOL.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
        time.sleep(4.2 if os.environ.get("GITHUB_TOKEN", "").strip() else 6.6)
    print(f"候选池共 {len(pool)} 条 → {POOL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
