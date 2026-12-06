#!/usr/bin/env python3
"""给每一件带 GitHub 仓库的作品补上 star 数。

GitHub REST 未认证只有 60 次/时，一万多个仓库跑不完；这里用 GraphQL 批量查
（一次请求几十个仓库），凭据用本机 gh CLI 已登录的账号，token 只在内存里用，不落盘。
GraphQL 里某个仓库解析不到只会让该字段为 null，不影响同批其它仓库；真失败时退回逐个查。

非 GitHub 条目按 0 记；作者条目取其名下作品星数之和。
快照落在 collect/cache/_stars.json，复跑只查新增或过期的。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
CACHE = ROOT / "collect" / "cache" / "_stars.json"
ENDPOINT = "https://api.github.com/graphql"
BATCH = 40
MAX_DAYS = 7


def gh_token() -> str:
    proc = subprocess.run(["gh", "auth", "token"], capture_output=True, timeout=60)
    if proc.returncode:
        raise RuntimeError("gh 未登录，取不到 token")
    return proc.stdout.decode("utf-8", "replace").strip()


def gh_graphql(token: str, query: str) -> dict:
    body = json.dumps({"query": query}).encode("utf-8")
    request = urllib.request.Request(
        ENDPOINT, data=body,
        headers={"Authorization": f"bearer {token}",
                 "Content-Type": "application/json",
                 "User-Agent": "thzh-idea-catalogue/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def repo_slug(record: dict) -> str:
    raw = (record.get("repo") or "").strip()
    if not raw.startswith("https://github.com/"):
        return ""
    parts = raw[len("https://github.com/"):].split("/")
    if len(parts) < 2 or not parts[0] or not parts[1]:
        return ""
    name = parts[1].removesuffix(".git")
    if name in ("", "orgs", "users", "topics", "sponsors", "collections", "settings"):
        return ""
    return f"{parts[0]}/{name}"


def fetch_batch(token: str, slugs: list[str]) -> tuple[dict[str, int], set[str]]:
    fields = []
    for index, slug in enumerate(slugs):
        owner, name = slug.split("/", 1)
        fields.append(f'r{index}: repository(owner: "{owner}", name: "{name}") {{ stargazerCount }}')
    payload = gh_graphql(token, "query { " + " ".join(fields) + " }")
    data = payload.get("data") or {}
    stars: dict[str, int] = {}
    missing: set[str] = set()
    for index, slug in enumerate(slugs):
        node = data.get(f"r{index}")
        if isinstance(node, dict) and isinstance(node.get("stargazerCount"), int):
            stars[slug] = node["stargazerCount"]
        else:
            missing.add(slug)
    return stars, missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--batch", type=int, default=BATCH)
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    cache: dict = {}
    if CACHE.exists() and not arguments.refresh:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stale_before = (datetime.now(timezone.utc) - timedelta(days=MAX_DAYS)).strftime("%Y-%m-%d")
    stars: dict[str, int] = {}
    for slug, entry in cache.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("stars"), int):
            continue
        if arguments.refresh:
            continue
        if entry.get("at", "")[:10] >= stale_before:
            stars[slug] = entry["stars"]

    wanted: dict[str, list[str]] = {}
    for record in catalog["software"]:
        slug = repo_slug(record)
        if slug:
            wanted.setdefault(slug, []).append(record["id"])

    todo = [s for s in wanted if s not in stars]
    print(f"需要查星标的仓库 {len(todo)} 个（缓存命中 {len(stars)}）", flush=True)

    token = gh_token()
    done = 0
    for start in range(0, len(todo), arguments.batch):
        chunk = todo[start:start + arguments.batch]
        try:
            got, missing = fetch_batch(token, chunk)
        except Exception as error:
            print("  批次失败，逐个重查：", str(error)[:120], flush=True)
            got, missing = {}, set()
            for slug in chunk:
                try:
                    one, gone = fetch_batch(token, [slug])
                    got.update(one)
                    missing |= gone
                except Exception:
                    continue
                time.sleep(0.15)
        for slug, count in got.items():
            stars[slug] = count
            cache[slug] = {"stars": count, "at": today}
        for slug in missing:
            cache[slug] = {"stars": 0, "at": today, "missing": True}
        done += len(chunk)
        if done % (arguments.batch * 20) < arguments.batch:
            print(f"  {done}/{len(todo)}", flush=True)
        time.sleep(0.2)

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    hit = miss = 0
    for record in catalog["software"]:
        slug = repo_slug(record)
        if slug and slug in stars:
            record["stars"] = stars[slug]
            hit += 1
        else:
            record["stars"] = 0
            miss += 1

    # 作者条目取其名下作品星数之和。作品侧用 author_ids 指回作者，
    # 与作者记录里的 products 一一对应（旧写法读 products[].software_ids，
    # 数据里没有这个键，会让作者星标恒为 0，作者视图的「按星标排序」就废了）。
    by_author: dict[str, int] = {}
    for record in catalog["software"]:
        for author_id in record.get("author_ids") or []:
            by_author[author_id] = by_author.get(author_id, 0) + (record.get("stars") or 0)
    for author in catalog["authors"]:
        author["stars"] = by_author.get(author.get("id"), 0)

    catalog.setdefault("counts", {})["stars_total"] = sum(r.get("stars") or 0 for r in catalog["software"])
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"写入星标：命中 {hit} 条作品，未查到 {miss} 条；作品星数合计 {catalog['counts']['stars_total']:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
