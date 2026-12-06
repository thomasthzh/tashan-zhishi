#!/usr/bin/env python3
"""补齐作者身份：从 GitHub 个人主页抓真实姓名、简介、博客地址。

不消耗 API 配额（公开 HTML），只读公开页面；抓到什么记什么，抓不到就留空，不编。
结果落在 collect/cache/_profiles.json，便于复跑。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache"
PROFILES = CACHE / "_profiles.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")


def clean(text: str) -> str:
    return SPACE.sub(" ", TAG.sub(" ", text)).strip()


def parse(html: str, login: str) -> dict:
    out: dict = {"login": login, "url": f"https://github.com/{login}"}

    meta = re.search(r'<meta name="description" content="([^"]{0,400})"', html)
    if meta:
        blob = meta.group(1)
        out["meta_description"] = blob
        repos = re.search(r"has ([\d,]+) repositories", blob)
        if repos:
            out["repositories"] = int(repos.group(1).replace(",", ""))
        bio = re.split(r"\s+(?:has \d+ repositories|—\s*GitHub is where)", blob)[0]
        bio = bio.replace(f"{login} ", "").strip(" .—")
        if bio and not bio.lower().startswith("github is where"):
            out["bio"] = bio

    name = re.search(r'itemprop="name"[^>]*>(.*?)</', html, re.S)
    if name:
        value = clean(name.group(1))
        if value and value.lower() != login.lower():
            out["name"] = value

    full = re.search(r'itemprop="additionalName"[^>]*>(.*?)</', html, re.S)
    if full:
        value = clean(full.group(1))
        if value:
            out["full_name"] = value

    blog = re.search(r'<a[^>]*itemprop="url"[^>]*href="([^"]+)"', html)
    if blog:
        value = blog.group(1).strip()
        if value.startswith("http"):
            out["blog"] = value

    bio_div = re.search(r'class="[^"]*user-profile-bio[^"]*"[^>]*>(.*?)</div>', html, re.S)
    if bio_div:
        value = clean(bio_div.group(1))
        if value:
            out["bio"] = value

    followers = re.search(r'id="followers"[^>]*>(.*?)</', html, re.S)
    if followers:
        value = clean(followers.group(1)).split(" ")[0].replace(",", "")
        if value.isdigit():
            out["followers"] = int(value)
    return out


def fetch(login: str, timeout: int = 25) -> tuple[str, dict | None]:
    url = f"https://github.com/{login}"
    request = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "text/html",
                      "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            html = response.read().decode("utf-8", "replace")
    except Exception:
        return login, None
    try:
        return login, parse(html, login)
    except Exception:
        return login, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", default=str(CACHE / "_pool.json"))
    parser.add_argument("--top", type=int, default=120, help="按总星标取前 N 个作者去抓")
    parser.add_argument("--workers", type=int, default=4)
    arguments = parser.parse_args()

    pool = json.loads(Path(arguments.pool).read_text(encoding="utf-8"))
    stars: dict[str, int] = {}
    for repo in pool.values():
        login = (repo.get("owner") or {}).get("login")
        if not login:
            continue
        stars[login] = stars.get(login, 0) + (repo.get("stargazers_count") or 0)
    ranked = [login for login, _ in sorted(stars.items(), key=lambda kv: -kv[1])]
    targets = ranked[: arguments.top]
    print(f"候选作者 {len(ranked)} 个 → 抓取前 {len(targets)} 个")

    existing: dict = {}
    if PROFILES.exists():
        existing = json.loads(PROFILES.read_text(encoding="utf-8"))
    todo = [login for login in targets if login not in existing]

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=arguments.workers) as pool_exec:
        for login, profile in pool_exec.map(fetch, todo):
            if profile:
                existing[login] = profile
            done += 1
            if done % 20 == 0:
                print(f"  {done}/{len(todo)}")
            time.sleep(0.25)

    PROFILES.write_text(json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"档案 {len(existing)} 份 → {PROFILES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
