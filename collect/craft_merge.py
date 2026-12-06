#!/usr/bin/env python3
"""把「11 成熟软件设计」栏目采集到的候选并进 catalog.json。

硬规矩：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— README 原文直链、许可原文直链都实探到 200 才写进 links，
    探不到就不写；许可只认许可原文首行认得出的名字，认不出写「未核实」；
  * 计数全部由本脚本从数据重算，不手填。

两段式：
  python collect/craft_merge.py --prepare   # 候选过滤 + 回访 README/许可，落 _prepared.json
  python collect/craft_merge.py --apply      # 读 craft_curated.json 写条目 + 重算计数
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "craft"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
CURATED = ROOT / "collect" / "craft_curated.json"
DATA = ROOT / "data" / "catalog.json"
UA = "thzh-idea-catalogue/1.0"

README_NAMES = ("README.md", "readme.md", "README.rst", "README.txt", "README.MD", "Readme.md",
                "README.adoc", "README.markdown", "README.org", "README")
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "LICENCE.md", "COPYING",
                 "COPYING.md", "COPYING.txt", "License", "license", "license.md",
                 "LICENSE-MIT", "LICENSE-APACHE", "LICENSE-ELASTIC",
                 # 许可文件名的大小写与后缀变体：探不到会被误记成「未核实」
                 "license.txt", "License.txt", "licence.txt", "License.md", "LICENCE.md",
                 "License.rst", "LICENSE.rst", "licence", "Licence", "COPYING.txt",
                 "LICENSE-APACHE-2.0.txt", "UNLICENSE", "UNLICENSE.md",
                 # 又一批真实存在的许可文件名：漏了就会被误记成「未核实」
                 "GPLv3.txt", "GPL-3.0.txt", "GPLv2.txt", "LGPLv3.txt", "LGPL-3.0.txt",
                 "LGPLv2.txt", "LGPL-2.1.txt", "AGPLv3.txt", "COPYING.LESSER",
                 "COPYING.LIB", "COPYING3", "COPYING2", "LICENSE.GPL3", "LICENSE.GPL2",
                 "LICENSE.APACHE2", "License-Apache-2.0.txt", "LICENSE.APACHE")
TIMEOUT = 20

# 栏目内部再分成这五个子分类，priority 在每个子分类里各自从 1 排起
GROUPS = ("笔记协作与知识软件", "桌面效率与开发工具", "移动与跨端旗舰应用",
          "系统工具与终端网络", "创意影音与设计软件")

# fit 只有这三个取值，别写别的
FITS = ("殿堂标杆", "精选收录", "高阶精选")

# 明显是清单/教程/模板而不是「作品」的东西
JUNK_NAME = re.compile(
    r"(^awesome[-_]|curated[-_]?list|cheat[-_]?sheet|checklist|roadmap|interview|"
    r"learning[-_]path|bootcamp|exercise|solution$|answers$|resume$|portfolio[-_]template|"
    r"starter[-_]kit|boilerplate$|awesome$|free-courses|freeCourseCamp)", re.I)
JUNK_TOPIC = re.compile(r"(awesome|curated-list|roadmap|cheatsheet|interview|free-courses)", re.I)
JUNK_DESC = re.compile(
    r"(a (curated |complete |comprehensive )?list of|collection of links|"
    r"roadmap for|cheat ?sheet|notes for learning)", re.I)

# 通用框架本体：本身不是「值得学的软件作品」。
# 必须按「整个名字就是框架名」匹配，不能用前缀 —— 前缀会把 slate、outline 这类正经作品误杀。
GENERIC_NAME = re.compile(
    r"^(react|vue|angular|svelte|next|nuxt|vite|webpack|babel|eslint|prettier|"
    r"typescript|javascript|python|golang|tailwindcss|bootstrap|create-react-app|"
    r"freeCodeCamp|learn-|awesome-|free-programming-books|electron-builder)$", re.I)

# 跟笔记协作、知识软件沾边的内容词，用来把真正相关的候选排到前面
CRAFT_KEYWORDS = (
    "note", "notes", "notebook", "knowledge", "wiki", "markdown", "outliner", "outline",
    "zettelkasten", "pkm", "second brain", "obsidian", "logseq", "joplin", "zettlr",
    "affine", "appflowy", "anytype", "trilium", "notion", "evernote", "bear", "ulysses",
    "draft", "write", "writing", "editor", "document", "docs", "memo", "diary", "journal",
    "flashcard", "spaced repetition", "anki", "bookmark", "read-later", "reader",
    "whiteboard", "mind map", "mindmap", "canvas", "crm", "collaborative", "collaboration",
    "syncthing", "sync", "local-first", "crdt", "outline", "blocks", "graph",
    "anki", "ankiweb", "papers", "bibliography", "citation", "research", "study",
    # 移动与跨端旗舰应用
    "android", "ios", "iphone", "ipad", "mobile", "cross-platform", "cross platform",
    "flutter", "react native", "react-native", "kotlin multiplatform", "swiftui", "expo",
    "tauri", "capacitor", "messaging", "chat client", "mastodon", "matrix", "signal",
    "telegram", "password manager", "vault", "rss", "podcast", "reader", "ebook",
    "app client", "vpn client", "sync client",
    # 系统工具与终端网络
    "terminal", "tui", "shell", "cli", "tmux", "multiplexer", "ssh", "sftp", "ftp",
    "file manager", "download manager", "archiver", "clipboard", "proxy", "vpn", "tunnel",
    "network monitor", "system monitor", "disk usage", "process monitor", "packet",
    "http client", "port forwarding", "mesh vpn", "self-hosted", "sysadmin",
)

LICENSE_PATTERNS = [
    (re.compile(r"MIT License|Permission is hereby granted, free of charge", re.I), "MIT"),
    (re.compile(r"Aklivity Community License", re.I), "Aklivity Community License（部分组件 Apache-2.0）"),
    (re.compile(r"Apache License,?\s*\n?\s*Version 2\.0", re.I), "Apache-2.0"),
    (re.compile(r"Elastic License 2\.0", re.I), "Elastic-2.0"),
    (re.compile(r"GNU AFFERO GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "AGPL-3.0"),
    (re.compile(r"GNU LESSER GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "LGPL-3.0"),
    (re.compile(r"GNU LESSER GENERAL PUBLIC LICENSE\s*\n?\s*Version 2\.?1", re.I), "LGPL-2.1"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 3", re.I), "GPL-3.0"),
    (re.compile(r"GNU GENERAL PUBLIC LICENSE\s*\n?\s*Version 2", re.I), "GPL-2.0"),
    # MediaWiki 的 COPYING 用的是散文式声明：「GNU General Public License,
    # version 2 or later」，既不带「Version 2.0」也不带「License, Version」。
    (re.compile(r"GNU General Public License,?\s*\n?\s*version 2 or later", re.I), "GPL-2.0-or-later"),
    (re.compile(r"GNU General Public License,?\s*\n?\s*version 3 or later", re.I), "GPL-3.0-or-later"),
    (re.compile(r"Mozilla Public License", re.I), "MPL-2.0"),
    (re.compile(r"BSD 3-Clause", re.I), "BSD-3-Clause"),
    (re.compile(r"BSD 2-Clause", re.I), "BSD-2-Clause"),
    # 有些项目只放 BSD 三条款正文、不写「BSD 3-Clause」字样（Aegisub 就是这样）。
    # 必须同时命中「再分发条款」和「不得用其名背书」这条，才算三条款；
    # 少第三条款的是两条款，不能混。
    (re.compile(r"Redistribution and use in source and binary forms, with or without\s+"
                r"modification, are permitted provided that the following conditions are met", re.I)
     and re.compile(r"may be used to endorse or promote products derived from this software", re.I),
     "BSD-3-Clause"),
    (re.compile(r"The Unlicense|This is free and unencumbered software", re.I), "Unlicense"),
    (re.compile(r"Creative Commons Zero", re.I), "CC0-1.0"),
    (re.compile(r"Boost Software License", re.I), "BSL-1.0"),
    (re.compile(r"ISC License", re.I), "ISC"),
    (re.compile(r"Prosperity Public License", re.I), "Prosperity-3.0"),
    (re.compile(r"Hippocratic License", re.I), "Hippocratic-2.1"),
    (re.compile(r"Business Source License", re.I), "BUSL-1.1"),
    (re.compile(r"Server Side Public License", re.I), "SSPL-1.0"),
    # 专有授权：源码公开但明确禁止复制与分发。这类仓库不能记成开源，
    # 认不出标准名时要落到 LicenseRef-Proprietary + 闭源。
    (re.compile(r"Proprietary and Confidential|"
                r"confidential and proprietary property", re.I),
     "LicenseRef-Proprietary"),
    (re.compile(r"Attribution-NonCommercial-ShareAlike", re.I), "CC-BY-NC-SA-4.0"),
    (re.compile(r"Attribution-NonCommercial-NoDerivs", re.I), "CC-BY-NC-ND-4.0"),
    (re.compile(r"Attribution-NonCommercial", re.I), "CC-BY-NC-4.0"),
    (re.compile(r"Attribution-ShareAlike", re.I), "CC-BY-SA-4.0"),
    (re.compile(r"Attribution", re.I), "CC-BY-4.0"),
    # 非 OSI 自由许可：识别出来是为了如实标注，而不是写成「开源」
    (re.compile(r"PolyForm[- ]Noncommercial", re.I), "PolyForm-Noncommercial-1.0.0"),
    (re.compile(r"PolyForm[- ]Shield", re.I), "PolyForm-Shield-1.0.0"),
    (re.compile(r"PolyForm[- ]Small Business", re.I), "PolyForm-Small-Business-1.0.0"),
    (re.compile(r"Fair Core License|FCL-1\.0", re.I), "FCL-1.0"),
    (re.compile(r"Do No Harm License", re.I), "Do-No-Harm-License-1.0"),
]

# 识别到了但不是 OSI 认定自由许可的，写「受限源码」而不是「开源」
RESTRICTED_LICENSES = {"Hippocratic-2.1", "BUSL-1.1", "SSPL-1.0", "Elastic-2.0",
                       "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0", "CC-BY-NC-4.0",
                       "PolyForm-Noncommercial-1.0.0", "PolyForm-Small-Business-1.0.0", "PolyForm-Shield-1.0.0",
                       "Do-No-Harm-License-1.0"}

# 专有授权：源码公开但不允许自由使用，按站内既有口径记「闭源」。
CLOSED_LICENSES = {"LicenseRef-Proprietary"}


def norm_url(url: str) -> str:
    """归一化链接用于查重。

    必须保留 query：应用商店链接（Google Play / App Store）的区别全在
    ?id=... 或 /app/... 上，只留 host+path 会把所有商店条目误判成同一个链接，
    从而误杀大量应用型候选。
    """
    if not url:
        return ""
    parts = urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    path = parts.path.rstrip("/")
    query = parts.query
    if query:
        return host + path + "?" + query
    return host + path


def norm_name(name: str) -> str:
    """归一化名称用于查重：只去掉标点与空白，中文要留着。"""
    return re.sub(r"[\W_]+", "", (name or "").lower(), flags=re.UNICODE)


def craft_score(repo: dict) -> int:
    """内容词命中数：越高说明越贴近「笔记协作与知识软件」这个子分类。"""
    text = " ".join([
        repo.get("name") or "",
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    return sum(1 for keyword in CRAFT_KEYWORDS if keyword in text)


# 抓直链正文必须直连：本机 HTTP_PROXY/HTTPS_PROXY/ALL_PROXY 指向本地代理 127.0.0.1:7897，
# 走代理抓 raw.githubusercontent.com 会在 TLS 握手阶段被掐断（21.8 秒后 UNEXPECTED_EOF），
# 把本来可读的 README 与许可原文误判成「探不到」。同 awesome_merge.py 的处理。
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_text(url: str, limit: int = 200000, retries: int = 3) -> tuple[int, str]:
    """抓直链正文。SSL 抖动偶发，失败重试几次再放弃，
    否则会把可读的 README/许可误判成探不到。"""
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(retries):
        try:
            with _DIRECT_OPENER.open(request, timeout=TIMEOUT) as response:
                data = response.read(limit)
                return response.status, data.decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, ""
        except Exception:
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
    return 0, ""


# 单仓 monorepo 的根 README 常常只有一行子包指引，例如 "./library/README.md"。
# 这类内容对读者没用，要顺着指针再取一次真正的 README。
MONOREPO_README_POINTER = re.compile(r"^[\w\-./]*README\.md$", re.I)


def find_readme(full: str, branch: str) -> tuple[str, str, int]:
    for candidate in README_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        status, body = fetch_text(url)
        if status == 200 and body.strip():
            pointer = body.strip()
            if MONOREPO_README_POINTER.match(pointer):
                sub = pointer.lstrip("./")
                sub_url = f"https://raw.githubusercontent.com/{full}/{branch}/{sub}"
                sub_status, sub_body = fetch_text(sub_url)
                if sub_status == 200 and sub_body.strip():
                    return sub_url, sub_body, sub_status
            return url, body, status
    repo_url = f"https://github.com/{full}"
    status, body = fetch_text(repo_url)
    return repo_url, body, status


# 不少项目（尤其 KDE 系）的 LICENSE 文件只是一行指针，指向真正的许可正文文件。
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
    """只认许可原文认得出的名字；认不出就退回 GitHub 元数据，再认不出写「未核实」。"""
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


def excerpt(body: str, limit: int = 1400) -> str:
    """把 README 压成一段可读摘录：去掉徽章行、HTML 标签与目录。"""
    lines = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("<", "![", "[![", "|", "---", "***")):
            continue
        if re.match(r"^\[!\[", line):
            continue
        if re.match(r"^#{1,6}\s*$", line):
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


def prepare(limit: int, star_floor: int, only_file: str = "") -> int:
    if not POOL.exists():
        print("候选池不存在，先跑 collect/craft_scan.py")
        return 1
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    seen_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
    seen_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    seen_names = {norm_name(s.get("name")) for s in software}

    kept: list[dict] = []
    dropped: dict[str, int] = {}
    for name, repo in pool.items():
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
        if not (repo.get("description") or "").strip():
            drop("无描述"); continue
        if JUNK_NAME.search(repo.get("name") or "") or any(
                JUNK_TOPIC.search(t) for t in (repo.get("topics") or [])) \
                or JUNK_DESC.search(repo.get("description") or ""):
            drop("清单/教程/模板"); continue
        if GENERIC_NAME.search(repo.get("name") or ""):
            drop("通用框架本体"); continue
        repo_url = repo.get("html_url") or ""
        home_url = norm_url(repo.get("homepage"))
        if norm_url(repo_url) in seen_repos or (home_url and home_url in seen_repos):
            drop("仓库已收录"); continue
        if (home_url and home_url in seen_urls) or norm_url(repo_url) in seen_urls:
            drop("链接已收录"); continue
        # 同名判重只跟站点已有条目比，不跟候选池里的其它候选比：
        # 否则池里先出现的同名候选会把后来的真正候选误判成「同名已收录」。
        if norm_name(repo.get("name")) in seen_names:
            drop("同名已收录"); continue
        seen_repos.add(norm_url(repo_url))
        # 没有主页的仓库不要把空串塞进已收录集合，否则后面的无主页仓库会被整片误判成「链接已收录」
        if home_url:
            seen_urls.add(home_url)
        kept.append(repo)

    # --only：只回访指定清单里的仓库。用来补那些 craft_score 偏低、排序时进不了前 N 的候选，
    # 避免为了几条好仓库把整池都拉下来重访一遍。
    if only_file:
        wanted = {ln.strip() for ln in Path(only_file).read_text(encoding="utf-8").splitlines() if ln.strip()}
        kept = [r for r in kept if r["full_name"] in wanted]
        missing = wanted - {r["full_name"] for r in kept}
        if missing:
            print(f"清单里有 {len(missing)} 条不在候选池：{sorted(missing)[:10]}")
    kept.sort(key=lambda r: (-craft_score(r), -(r.get("stargazers_count") or 0)))
    kept = kept[:limit] if not only_file else kept
    print(f"候选池 {len(pool)} → 过滤后 {len(kept)}（丢弃明细：{dropped}）")

    def work(repo: dict) -> dict:
        full = repo["full_name"]
        branch = repo.get("default_branch") or "main"
        readme_url, readme_body, readme_status = find_readme(full, branch)
        lic_url, lic_body, lic_status, lic_hint = find_license(full, branch)
        spdx = ((repo.get("license") or {}).get("spdx_id") or "")
        lic_name, lic_basis = identify_license(lic_body, spdx, lic_hint)
        return {
            "full_name": full,
            "html_url": repo.get("html_url") or f"https://github.com/{full}",
            "homepage": repo.get("homepage") or "",
            "description": repo.get("description") or "",
            "topics": repo.get("topics") or [],
            "stars": repo.get("stargazers_count") or 0,
            "language": repo.get("language") or "",
            "pushed_at": (repo.get("pushed_at") or "")[:10],
            "branch": branch,
            "owner": (repo.get("owner") or {}).get("login") or full.split("/")[0],
            "spdx_id": spdx,
            "readme_url": readme_url,
            "readme_status": readme_status,
            "readme_excerpt": excerpt(readme_body) if readme_status == 200 else "",
            "license_raw_url": lic_url,
            "license_status": lic_status,
            "license_name": lic_name,
            "license_basis": lic_basis,
        }

    # 已经抓过的候选直接复用，避免重复请求
    cached: dict[str, dict] = {}
    if PREPARED.exists():
        for row in json.loads(PREPARED.read_text(encoding="utf-8")):
            cached[row["full_name"]] = row

    def work_or_reuse(repo: dict) -> dict:
        old = cached.get(repo["full_name"])
        if old and old.get("html_url") == (repo.get("html_url") or f"https://github.com/{repo['full_name']}"):
            return old
        return work(repo)

    todo = [r for r in kept if r["full_name"] not in cached]
    print(f"复用缓存 {len(kept) - len(todo)} 条，本次需实访 {len(todo)} 条")
    with ThreadPoolExecutor(max_workers=8) as pool_exec:
        records = list(pool_exec.map(work_or_reuse, kept))

    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    # 合并写回而不是整份覆盖：用 --only 补几条时不能把之前回访好的那几百条冲掉
    merged = dict(cached)
    for record in records:
        merged[record["full_name"]] = record
    PREPARED.write_text(json.dumps(list(merged.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in records if r["readme_status"] == 200)
    print(f"回访完成：README 200 的 {ok}/{len(records)}，许可原文可达 "
          f"{sum(1 for r in records if r['license_status'] == 200)}/{len(records)} → {PREPARED}")
    pool_by_name = {r["full_name"]: r for r in pool.values()}
    for r in records:
        raw = pool_by_name.get(r["full_name"], {})
        print(f"  {r['full_name']:46} *{r['stars']:<6} score={craft_score(raw):<3} "
              f"{r['license_name']:<12} lic={r['license_status']} | {r['description'][:100]}")
    return 0


def build_entry(record: dict, curated: dict, next_id: int, round_no: int, today: str,
                priority: int) -> dict:
    full = record["full_name"]
    owner = record["owner"]
    homepage = record["homepage"] or record["html_url"]
    readme_ok = record["readme_status"] == 200
    lic_ok = record["license_status"] == 200
    license_value = record["license_name"]
    # 开放程度跟着许可名走：名字认出来了（无论来自许可原文首行还是 GitHub 的 SPDX 元数据），
    # 就按许可性质标注；只有名字认不出才写「未核实」。许可原文是否取到，已在 license_note 里说明。
    if license_value in CLOSED_LICENSES:
        openness = "闭源"
    elif license_value in RESTRICTED_LICENSES:
        openness = "受限源码"
    elif license_value == "未核实":
        openness = "未核实"
    else:
        openness = "开源"
    # 定稿文件可以显式覆盖开放程度（例如社区许可写「源码公开」）
    if curated.get("openness"):
        openness = curated["openness"]
    repo_name = full.split("/")[-1]
    display = curated.get("name") or repo_name
    group = curated["group"]
    fit = curated.get("fit", "精选收录")
    if fit not in FITS:
        raise SystemExit(f"{full}: fit 只能是 {FITS} 之一，写成了 {fit}")

    evidence = (
        f"GitHub 公开接口于 {today} 核对：仓库 {full} 存在，"
        f"{record['stars']} 星，最近推送 {record['pushed_at']}，"
        f"公开接口给出的许可标识为 {record['spdx_id'] or '（空）'}。"
    )
    if readme_ok:
        if "raw.githubusercontent.com" in record["readme_url"]:
            evidence += "README 原文直链可达。"
        else:
            evidence += "该仓库没有可直链的 README 文件，已退回仓库页。"
    else:
        evidence += "README 原文直链未探到，已退回仓库页。"
    evidence += "许可原文直链可达。" if lic_ok else "未探到许可原文直链。"
    evidence += "未安装、部署或运行。"

    if readme_ok and "raw.githubusercontent.com" in record["readme_url"]:
        readme_note = "README 原文直链可达"
    elif readme_ok:
        readme_note = "该仓库无可直链的 README 文件，已退回仓库页"
    else:
        readme_note = "README 直链未探到（退回仓库页）"
    status = (
        f"{today} 核对：仓库公开可访问（{record['stars']} 星，最近推送 {record['pushed_at']}）；"
        f"{readme_note}、"
        f"{'许可原文直链可达' if lic_ok else '许可原文直链未探到'}；未安装、部署或运行。"
    )

    links = [{"name": "官网或仓库首页", "url": homepage, "identity": True},
             {"name": "GitHub 仓库", "url": record["html_url"], "identity": True},
             {"name": "README 原文", "url": record["readme_url"], "identity": False}]
    evidence_urls = [record["readme_url"], record["html_url"]]
    license_url = ""
    if lic_ok:
        blob = (f"https://github.com/{full}/blob/{record['branch']}/"
                + record["license_raw_url"].rsplit("/", 1)[-1])
        links.append({"name": "完整许可文件", "url": blob, "identity": False})
        evidence_urls.append(record["license_raw_url"])
        license_url = blob

    dimensions = curated.get("dimensions") or ["功能"]
    if isinstance(dimensions, str):
        dimensions = [dimensions]
    topics = list(curated.get("topics") or [])
    if not topics:
        topics = ["成熟软件设计", group] + list(dimensions)

    return {
        "id": f"product-{next_id}",
        "name": display,
        "author": owner,
        "repo": record["html_url"],
        "url": homepage,
        # 前端列表的星标渲染读顶层 stars，缺了这一项新条目就不会显示星数
        "stars": record["stars"],
        "category": curated.get("category", group),
        "license": license_value,
        "openness": openness,
        "evidence": evidence,
        "evidence_url": record["readme_url"],
        "evidence_urls": evidence_urls,
        "verified_date": today,
        "author_homepage": f"https://github.com/{owner}",
        "bilibili_url": None,
        "author_ids": [],
        "description": curated.get("description", ""),
        "reason": curated.get("reason", ""),
        "status": status,
        "round": round_no,
        "links": links,
        "catalog_verified": False,
        "notes": (f"GitHub 星标 {record['stars']}（{today} 核）；默认分支 {record['branch']}；"
                  f"{'许可原文：' + record['license_name'] + '（' + record['license_basis'] + '）' if lic_ok else '许可原文未探到，许可字段记为「未核实」'}。"),
        "license_url": license_url,
        "license_note": (f"许可原文取自 {record['html_url']} 的 {record['branch']} 分支许可文件；"
                         f"判定依据：{record['license_basis']}；核查日期 {today}。"
                         if lic_ok else
                         f"{today} 未探到可直链的许可原文文件，许可字段写「{license_value}」，未核实。"),
        "topics": topics,
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "software_craft_profile": {
            "group": group,
            "platform": curated.get("platform", ""),
            "dimensions": dimensions,
            "fit": fit,
            "priority": priority,
            "ui_craft": curated.get("ui_craft", ""),
            "design_philosophy": curated.get("design_philosophy", ""),
            "feature_loop": curated.get("feature_loop", ""),
            "management_pattern": curated.get("management_pattern", ""),
            "architecture": curated.get("architecture", ""),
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
        1 for s in signals if s.get("cadence") in ("小时级", "每日", "每日多次"))
    counts["signals_with_feed"] = sum(1 for s in signals if s.get("feed_url"))
    counts["signals_manual"] = sum(
        1 for s in signals if s.get("measure_method") == "manual")
    return counts


def apply(dry_run: bool, curated_path: str = "", today_arg: str = "") -> int:
    if not PREPARED.exists():
        print("没有 _prepared.json，先跑 --prepare")
        return 1
    curated_file = CURATED
    if curated_path:
        candidate = Path(curated_path)
        if not candidate.is_absolute() and not candidate.exists():
            candidate = ROOT / "collect" / curated_path
        curated_file = candidate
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

    # priority 在每个子分类里各自从 1 排起，新条目接着各自区间的末尾往后排
    next_priority: dict[str, int] = {}
    for s in software:
        profile = s.get("software_craft_profile") or {}
        group = profile.get("group")
        if not group:
            continue
        value = profile.get("priority")
        if isinstance(value, int) and value >= next_priority.get(group, 0):
            next_priority[group] = value

    ids = [int(m.group(1)) for s in software
           for m in [re.match(r"product-(\d+)$", str(s.get("id") or ""))] if m]
    next_id = (max(ids) if ids else 0) + 1
    round_no = int(catalog.get("latest_round") or 0) + 1
    today = today_arg or datetime.date.today().isoformat()

    added, skipped = [], []
    for full, meta in curated.items():
        record = prepared.get(full)
        if record is None:
            skipped.append((full, "候选池里没有这一条"))
            continue
        record_home = norm_url(record["homepage"])
        if norm_url(record["html_url"]) in existing_repos or (record_home and record_home in existing_urls):
            skipped.append((full, "已经收录过"))
            continue
        display = meta.get("name") or full.split("/")[-1]
        if norm_name(display) in existing_names:
            skipped.append((full, "同名已收录"))
            continue
        if record["readme_status"] != 200:
            skipped.append((full, "README 原文直链没探到，不编造"))
            continue
        group = meta.get("group", "")
        if group not in GROUPS:
            skipped.append((full, f"group 不在栏目子分类里：{group}"))
            continue
        next_priority[group] = next_priority.get(group, 0) + 1
        entry = build_entry(record, meta, next_id, round_no, today, next_priority[group])
        added.append(entry)
        existing_repos.add(norm_url(entry["repo"]))
        if norm_url(entry["url"]):
            existing_urls.add(norm_url(entry["url"]))
        existing_names.add(norm_name(entry["name"]))
        next_id += 1

    print(f"准备写入 {len(added)} 条，跳过 {len(skipped)} 条")
    for full, why in skipped:
        print(f"  跳过 {full}: {why}")
    groups: dict[str, int] = {}
    for entry in added:
        g = entry["software_craft_profile"]["group"]
        groups[g] = groups.get(g, 0) + 1
    print(f"子分类分布：{groups}")
    if not added:
        return 1

    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            p = entry["software_craft_profile"]
            print(f"  {entry['name']:40} | {p['group']:<10} | prio={p['priority']:<3} | "
                  f"{p['fit']:<6} | {entry['license']:<10} | {entry['repo']}")
        return 0

    software.extend(added)
    catalog["latest_round"] = round_no
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「11 成熟软件设计」栏目用 GitHub 公开搜索接口"
            f"按 {len(added)} 个仓库实访回 README 与许可原文后补收录，"
            f"按仓库地址、主页地址、归一化名称去重；许可只认许可原文首行认得出的名字，"
            f"认不出的写「未核实」；未安装、部署或运行。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"software_craft_projects = {counts['software_craft_projects']}，"
          f"products = {counts['products']}，latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="过滤候选并回访 README 与许可")
    parser.add_argument("--apply", action="store_true", help="写入条目并重算计数")
    parser.add_argument("--dry-run", action="store_true", help="只看会写什么")
    parser.add_argument("--limit", type=int, default=260, help="prepare 阶段最多准备多少个候选")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--star-floor", type=int, default=60, help="最低星标")
    parser.add_argument("--only", default="", help="prepare 阶段只回访清单文件里的仓库（每行一个 full_name）")
    parser.add_argument("--today", default="", help="核查日期，默认取当天")
    arguments = parser.parse_args()
    if arguments.prepare:
        only = arguments.only
        if only and not Path(only).is_absolute():
            only = str(ROOT / "collect" / only)
        return prepare(arguments.limit, arguments.star_floor, only)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.today)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
