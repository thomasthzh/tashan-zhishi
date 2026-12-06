#!/usr/bin/env python3
"""把「10 Awesome 精选」栏目采集到的候选并进 catalog.json。

硬规矩跟其它栏目一样：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— README 原文直链、许可原文直链都实探到 200 才写进 links，
    探不到就不写；许可只认许可原文首行认得出的名字，认不出写「未核实」；
  * 计数全部由本脚本从数据重算，不手填；
  * priority 在六个子分类里各自续排，接各组现有最大值往后。

两段式：
  python collect/awesome_merge.py --prepare
  python collect/awesome_merge.py --apply --curated awesome_curated_r56.json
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
CACHE = ROOT / "collect" / "cache" / "awesome"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
DATA = ROOT / "data" / "catalog.json"
UA = "thzh-idea-catalogue/1.0"

README_NAMES = ("README.md", "readme.md", "README.rst", "readme.rst", "README.txt", "Readme.md", "README.MD", "README.org", "readme.org", "README.adoc", "readme.adoc", "README.markdown", "README.Markdown")
LICENSE_NAMES = (
    "LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "LICENCE.md", "COPYING",
    "COPYING.md", "COPYING.txt", "License", "license", "license.md",
    "LICENSE-MIT", "LICENSE-APACHE", "LICENSE-ELASTIC",
    # 真实存在但容易漏探的许可文件名：漏了会被误记成「未核实」
    "license.txt", "License.txt", "licence.txt", "License.md", "LICENCE.md",
    # 同一份许可换个大小写就探不到（raw.githubusercontent 大小写敏感），会误记成「未核实」
    "LICENSE.MD", "License.MD", "LICENCE.MD",
    "License.rst", "LICENSE.rst", "licence", "Licence",
    "LICENSE-APACHE-2.0.txt", "UNLICENSE", "UNLICENSE.md",
    "GPLv3.txt", "GPL-3.0.txt", "GPLv2.txt", "LGPLv3.txt", "LGPL-3.0.txt",
    "LGPLv2.txt", "LGPL-2.1.txt", "AGPLv3.txt", "COPYING.LESSER",
    "COPYING.LIB", "COPYING3", "COPYING2", "LICENSE.GPL3", "LICENSE.GPL2",
    "LICENSE.APACHE2", "License-Apache-2.0.txt", "LICENSE.APACHE",
)
TIMEOUT = 25

# 非 OSI 自由许可：写「受限源码」而不是「开源」，避免把非自由许可当成可自由商用
RESTRICTED_LICENSES = {
    "Hippocratic-2.1", "BUSL-1.1", "SSPL-1.0", "Elastic-2.0",
    "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0", "CC-BY-NC-4.0",
    "CC-BY-SA-4.0", "CC-BY-4.0",
}

GROUPS = ("AI与大模型", "后端与架构数据", "前端与设计交互",
          "安全运维与云原生", "编程语言与系统", "工具效率与独立开发")

# 策展型知识库仓库的识别：仓库名以 awesome 开头，或描述里自称清单/合集/教程
LIST_NAME = re.compile(r"^(awesome[-_ ]|curated[-_ ]list|a[-_ ]collection[-_ ]of)", re.I)
LIST_DESC = re.compile(
    r"(awesome list|curated list|a list of|collection of|资源合集|教程合集|学习路线|"
    r"roadmap|cheat ?sheet|cheat sheets|知识地图|导航站|大全|精选清单|gitbook)", re.I)

LICENSE_PATTERNS = [
    (re.compile(r"MIT License|Permission is hereby granted, free of charge", re.I), "MIT"),
    (re.compile(r"Apache License\s*\n?\s*Version 2\.0", re.I), "Apache-2.0"),
    (re.compile(r"GNU AFFERO GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "AGPL-3.0"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "GPL-3.0"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 2", re.I), "GPL-2.0"),
    (re.compile(r"Mozilla Public License", re.I), "MPL-2.0"),
    (re.compile(r"BSD 3-Clause", re.I), "BSD-3-Clause"),
    # 有些项目只放 BSD 三条款正文、不写「BSD 3-Clause」字样。
    # 必须同时命中「再分发条款」和「不得用其名背书」这条，才算三条款；
    # 少第三条款的是两条款，不能混。
    (re.compile(r"Redistribution and use in source and binary forms, with or without\s+"
                r"modification, are permitted provided that the following conditions are met", re.I)
     and re.compile(r"may be used to endorse or promote products derived from this software", re.I),
     "BSD-3-Clause"),
    (re.compile(r"BSD 2-Clause", re.I), "BSD-2-Clause"),
    (re.compile(r"The Unlicense|This is free and unencumbered software", re.I), "Unlicense"),
    (re.compile(r"Creative Commons Zero", re.I), "CC0-1.0"),
    # CC0 也有只放徽章图、不写正文名目的写法，徽章链接指向的就是 CC0-1.0 正式页面
    (re.compile(r"creativecommons\.org/publicdomain/zero/1\.0", re.I), "CC0-1.0"),
    (re.compile(r"Boost Software License", re.I), "BSL-1.0"),
    (re.compile(r"ISC License", re.I), "ISC"),
    (re.compile(r"Business Source License", re.I), "BUSL-1.1"),
]


def norm_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    return host + parts.path.rstrip("/")


def norm_name(name: str) -> str:
    return re.sub(r"[\W_]+", "", (name or "").lower(), flags=re.UNICODE)


# 这台机器上设了 HTTP(S)_PROXY / ALL_PROXY 指向本地代理，走代理抓 raw.githubusercontent.com
# 会在 TLS 握手阶段被掐断（UNEXPECTED_EOF / handshake timed out），把本来可读的
# README 与许可原文误判成「探不到」。这里显式用不走代理的 opener 直连。
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_text(url: str, limit: int = 200000) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with _DIRECT_OPENER.open(request, timeout=TIMEOUT) as response:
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


# 不少项目的 LICENSE 文件只是一行指针，指向真正的许可正文文件。
LICENSE_POINTER_RE = re.compile(
    r"^(?P<path>[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*/[A-Za-z0-9._-]+\.(?:txt|md))$")
LICENSE_POINTER_NAMES = {
    "GPL-2.0": "GPL-2.0", "GPL-2.0-or-later": "GPL-2.0-or-later",
    "GPL-3.0": "GPL-3.0", "GPL-3.0-or-later": "GPL-3.0-or-later",
    "LGPL-2.1": "LGPL-2.1", "LGPL-2.1-or-later": "LGPL-2.1-or-later",
    "LGPL-3.0": "LGPL-3.0", "LGPL-3.0-or-later": "LGPL-3.0-or-later",
    "AGPL-3.0": "AGPL-3.0", "AGPL-3.0-or-later": "AGPL-3.0-or-later",
    "Apache-2.0": "Apache-2.0", "MIT": "MIT",
    "BSD-3-Clause": "BSD-3-Clause", "BSD-2-Clause": "BSD-2-Clause",
}


def pointer_hint(path: str) -> str:
    name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return LICENSE_POINTER_NAMES.get(name, "")


def find_license(full: str, branch: str) -> tuple[str, str, int, str]:
    """回访许可原文。许可文件本身只是指针时，跟到指针指向的真正许可正文。
    返回 (原文直链, 原文正文, 状态码, 指针声明的许可名提示)。"""
    for candidate in LICENSE_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        status, body = fetch_text(url, 60000)
        if status == 200 and body.strip():
            m = LICENSE_POINTER_RE.match(body.strip())
            if m:
                target = m.group("path")
                turl = f"https://raw.githubusercontent.com/{full}/{branch}/{target}"
                tstatus, tbody = fetch_text(turl, 60000)
                if tstatus == 200 and tbody.strip():
                    return turl, tbody, tstatus, pointer_hint(target)
            return url, body, status, ""
    return "", "", 0, ""


def identify_license(text: str, spdx: str, hint: str = "") -> tuple[str, str]:
    head = text[:1500]
    matched = ""
    for pattern, name in LICENSE_PATTERNS:
        if pattern.search(head):
            matched = name
            break
    # 许可文件本身是一行指针时，文件名给的更具体（例如 GPL-2.0-or-later.txt 指向的正文
    # 只会匹配到通用的 GPL-2.0），这时以指针声明为准。
    if hint and (not matched or hint.startswith(matched + "-")):
        return hint, "许可文件只是一行指针，按其指向的许可文件名判定"
    if matched:
        return matched, "按许可原文首行判定"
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
    """从 README 里数出可核对的结构事实，供条目 evidence 用。"""
    headings = re.findall(r"^#{1,3}\s+(.+)$", body, re.M)
    links = re.findall(r"\]\((https?://[^)\s]+)\)", body)
    bullets = re.findall(r"^\s*[-*+]\s+\S", body, re.M)
    return {"headings": len(headings), "links": len(links), "bullets": len(bullets),
            "top_headings": [h.strip() for h in headings[:12]]}


def prepare(limit: int, star_floor: int, per_group: int = 0, only_path: str = "") -> int:
    if not POOL.exists():
        print("候选池不存在，先跑 collect/awesome_scan.py")
        return 1
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    # 只准备指定名单里的仓库：名单是 JSON 数组，或定稿文件（取它的键）。
    only = None
    if only_path:
        only_file = Path(only_path)
        if not only_file.is_absolute() and not only_file.exists():
            only_file = ROOT / "collect" / only_path
        raw = json.loads(only_file.read_text(encoding="utf-8"))
        wanted = list(raw.keys()) if isinstance(raw, dict) else list(raw)
        only = set(wanted)
        print(f"指定名单 {len(only)} 个仓库，来自 {only_file}")
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    seen_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
    seen_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    seen_names = {norm_name(s.get("name")) for s in software}

    kept: list[dict] = []
    dropped: dict[str, int] = {}
    for repo in pool.values():
        if only is not None and (repo.get("full_name") or "") not in only:
            continue
        def drop(tag: str) -> None:
            dropped[tag] = dropped.get(tag, 0) + 1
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
        name = repo.get("name") or ""
        if not (LIST_NAME.search(name) or LIST_DESC.search(description)
                or "awesome" in (repo.get("topics") or [])):
            drop("不是策展清单"); continue
        repo_url = repo.get("html_url") or ""
        if norm_url(repo_url) in seen_repos or norm_url(repo.get("homepage")) in seen_repos:
            drop("仓库已收录"); continue
        if norm_url(repo.get("homepage")) in seen_urls or norm_url(repo_url) in seen_urls:
            drop("链接已收录"); continue
        if norm_name(name) in seen_names:
            drop("同名已收录"); continue
        seen_repos.add(norm_url(repo_url))
        # 没填主页的仓库不能互相撞车：空串不入集合，否则后面所有空主页都被判成「链接已收录」
        homepage = norm_url(repo.get("homepage"))
        if homepage:
            seen_urls.add(homepage)
        seen_names.add(norm_name(name))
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
        lic_url, lic_body, lic_status, lic_hint = find_license(full, branch)
        spdx = ((repo.get("license") or {}).get("spdx_id") or "")
        lic_name, lic_basis = identify_license(lic_body, spdx, lic_hint)
        facts = readme_facts(readme_body) if readme_status == 200 else {}
        return {
            "full_name": full,
            "html_url": repo.get("html_url") or f"https://github.com/{full}",
            "homepage": repo.get("homepage") or "",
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
    if readme_ok:
        evidence += (f"README 原文直链可达：全文 {record['readme_url']}，"
                     f"数出 {facts.get('headings', 0)} 个标题、{facts.get('bullets', 0)} 条列表项、"
                     f"{facts.get('links', 0)} 个外链。")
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
        "category": curated.get("category", f"Awesome精选/{curated.get('group', '')}"),
        "license": record["license_name"],
        "openness": ("受限源码" if record["license_name"] in RESTRICTED_LICENSES
                      else ("开源" if lic_ok else "未核实")),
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
        "notes": ("元数据来自 GitHub 公开搜索接口，许可与可用性以仓库原文为准；未做运行验收。"),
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
        # 列表页的星标读的是顶层 stars 字段；只写在 prepared 里前端看不到
        "stars": record["stars"],
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "awesome_profile": {
            "group": curated.get("group", ""),
            "fit": curated.get("fit", "精选收录"),
            "priority": priority,
            "coverage": curated.get("coverage", ""),
            "maintainer_style": curated.get("maintainer_style", ""),
            "why_curated": curated.get("why_curated", ""),
            "stack": curated.get("stack", ""),
        },
    }


def apply(dry_run: bool, curated_path: str = "", round_override: int = 0) -> int:
    if not PREPARED.exists():
        print("没有 _prepared.json，先跑 --prepare")
        return 1
    curated_file = Path(curated_path) if curated_path else ROOT / "collect" / "awesome_curated.json"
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
        profile = s.get("awesome_profile") or {}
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
    today = datetime.date.today().isoformat()

    added, skipped = [], []
    for full, meta in curated.items():
        record = prepared.get(full)
        if record is None:
            skipped.append((full, "候选池里没有这一条"))
            continue
        if norm_url(record["html_url"]) in existing_repos or norm_url(record["homepage"]) in existing_urls:
            skipped.append((full, "已经收录过"))
            continue
        display = meta.get("name") or record["full_name"]
        if norm_name(display) in existing_names:
            skipped.append((full, "同名已收录"))
            continue
        if record["readme_status"] != 200:
            skipped.append((full, "README 原文直链没探到，不编造"))
            continue
        group = meta.get("group", "")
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
        g = entry["awesome_profile"]["group"]
        groups[g] = groups.get(g, 0) + 1
    print(f"子分类分布：{groups}")
    if not added:
        return 1

    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            print(f"  {entry['name'][:36]:38} | {entry['awesome_profile']['group']:<12} | "
                  f"prio={entry['awesome_profile']['priority']:<4} | {entry['license']:<10} | {entry['repo']}")
        return 0

    software.extend(added)
    catalog["latest_round"] = max(int(catalog.get("latest_round") or 0), round_no)
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「10 Awesome 精选」栏目用 GitHub 公开搜索接口"
            f"按 {len(added)} 个策展型仓库实访 README 与许可原文后补收录，"
            f"按仓库地址、主页地址、归一化名称去重；许可只认许可原文首行认得出的名字，"
            f"认不出的写「未核实」；未安装、部署或运行。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"awesome_projects = {counts['awesome_projects']}，products = {counts['products']}，"
          f"latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--round", type=int, default=0, help="指定写入的轮次编号")
    parser.add_argument("--limit", type=int, default=320)
    parser.add_argument("--star-floor", type=int, default=1500)
    parser.add_argument("--per-group", type=int, default=0, help="每个子分类各留多少条（0 表示不分组）")
    parser.add_argument("--only", default="", help="只准备名单里的仓库（JSON 数组，或定稿文件的键）")
    arguments = parser.parse_args()
    if arguments.prepare:
        return prepare(arguments.limit, arguments.star_floor, arguments.per_group, arguments.only)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.round)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
