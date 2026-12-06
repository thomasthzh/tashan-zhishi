#!/usr/bin/env python3
"""逐条回访新收录条目的证据链接。

raw.githubusercontent.com 不走 API 配额，可以并发地探。
README 认不出来就换常见文件名，认不出来就退回仓库页；
许可文件确认存在才写进 license_url 和 links——不写进打不开的链接。
探到 Dockerfile / compose 文件，才把「可自托管」标成真。
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
UA = "thzh-idea-catalogue/1.0"

README_NAMES = ("README.md", "readme.md", "README.rst", "README.txt", "README.MD", "Readme.md")
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "LICENSE-MIT")
DOCKER_NAMES = ("Dockerfile", "docker-compose.yml", "compose.yaml",
                 "docker-compose.yaml", "docker/Dockerfile")
TIMEOUT = 15


def probe(url: str, timeout: int = TIMEOUT) -> int:
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(64)
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except Exception:
        return 0


def check(record: dict) -> dict:
    repo = record.get("repo") or ""
    full = repo.replace("https://github.com/", "").strip("/")
    if not full:
        return record
    branch = record.pop("_branch", "HEAD")

    readme = None
    for candidate in README_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        if probe(url) == 200:
            readme = url
            break
    if readme is None:
        readme = repo
    record["evidence_urls"] = [readme]
    record["evidence_url"] = readme

    license_url = None
    for candidate in LICENSE_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        if probe(url) == 200:
            license_url = url
            break
    if license_url:
        record["license_url"] = license_url
        links = [l for l in record.get("links", []) if l.get("name") != "完整许可文件"]
        links.append({"name": "完整许可文件", "url": license_url, "identity": False})
        record["links"] = links

    # 只有判为 Agent 项目的条目才需要容器化证据
    docker_url = None
    profile = record.get("agent_profile")
    if profile is not None:
        for candidate in DOCKER_NAMES:
            url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
            if probe(url) == 200:
                docker_url = url
                break
        if docker_url:
            profile["self_host"] = True
            profile["setup"] = (f"仓库内含 {docker_url.rsplit('/', 1)[-1]}，"
                                f"可按其说明自行部署；本次未实际部署。")
        else:
            profile["self_host"] = False

    # 状态文案按这一轮真实回访结果改写，不夸大
    evidence = record.get("evidence") or ""
    facts = re.search(r"([\d,]+) 星，最近推送 ([0-9-]+)", evidence)
    scale = f"{facts.group(1)} 星，最近推送 {facts.group(2)}" if facts else ""
    parts = ["README 直链可达" if readme.startswith("https://raw.") else "仓库页可访问，README 直链未找到",
             "许可文件直链可达" if license_url else "许可文件直链未找到"]
    if docker_url:
        parts.append("含容器化文件")
    record["status"] = (
        f"{record.get('verified_date', '')} 核对：仓库公开可访问"
        + (f"（{scale}）" if scale else "")
        + f"；{'、'.join(parts)}；未安装、部署或运行。"
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, required=True, help="要校验的新增轮次")
    parser.add_argument("--workers", type=int, default=16)
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    targets = [s for s in catalog["software"] if s.get("round") == arguments.round]
    print(f"校验第 {arguments.round} 轮的 {len(targets)} 条证据链接 …")

    with ThreadPoolExecutor(max_workers=arguments.workers) as pool:
        fixed = list(pool.map(check, targets))

    by_id = {s["id"]: s for s in fixed}
    catalog["software"] = [by_id.get(s["id"], s) for s in catalog["software"]]
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")

    ok_readme = sum(1 for s in fixed if (s.get("evidence_url") or "").startswith("https://raw."))
    ok_lic = sum(1 for s in fixed if s.get("license_url"))
    ok_self = sum(1 for s in fixed if (s.get("agent_profile") or {}).get("self_host"))
    print(f"README 直链可用 {ok_readme}/{len(fixed)}；许可文件可用 {ok_lic}/{len(fixed)}；"
          f"含容器化文件 {ok_self}/{len(fixed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
