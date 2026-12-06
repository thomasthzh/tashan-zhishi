#!/usr/bin/env python3
"""把「09 网络安全与运维」栏目采集到的候选并进 catalog.json。

硬规矩：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— README 原文直链、许可原文直链都实探到 200 才写进 links，
    探不到就不写；许可只认许可原文首行认得出的名字，认不出写「未核实」；
  * 计数全部由本脚本从数据重算，不手填；
  * priority 在六个子分类里各自续排，接各组现有最大值往后，不打乱别人排好的顺序。

两段式：
  python collect/secops_merge.py --prepare   # 候选过滤 + 回访 README/许可，落 _prepared.json
  python collect/secops_merge.py --apply      # 读 secops_curated.json 写条目 + 重算计数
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
CACHE = ROOT / "collect" / "cache" / "secops"
POOL = CACHE / "_pool.json"
PREPARED = CACHE / "_prepared.json"
CURATED = ROOT / "collect" / "secops_curated.json"
DATA = ROOT / "data" / "catalog.json"
UA = "thzh-idea-catalogue/1.0"

README_NAMES = ("README.md", "readme.md", "README.rst", "README.txt", "README.MD", "Readme.md",
                "README.adoc", "README.markdown", "README", "README.org", "readme.rst",
                "README.markdown", "ReadMe.md", "readme.txt")
LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "LICENCE.md", "COPYING",
                 "COPYING.md", "COPYING.txt", "License", "license", "license.md",
                 "LICENSE-MIT", "LICENSE-APACHE", "LICENSE-ELASTIC", "LICENCE.txt",
                 "LICENSE.rst", "LICENSE-APACHE-2.0.txt", "UNLICENSE", "LICENSE_ISC",
                 "LICENSE.GPL", "COPYRIGHT", "NOTICE", "License.md", "license.MD")
TIMEOUT = 20

GROUPS = ("监控告警与可观测", "漏洞扫描与安全审计", "服务器与容器运维",
          "WAF与边缘防护", "流量分析与Bot识别", "零信任与身份安全")

# 明显是清单/教程/模板而不是「作品」的东西
JUNK_NAME = re.compile(
    r"(^awesome[-_]|curated[-_]?list|cheat[-_]?sheet|checklist|roadmap|interview|"
    r"learning[-_]path|bootcamp|exercise|solution$|answers$|resume$|portfolio[-_]template|"
    r"starter[-_]kit|boilerplate$|awesome$|free-courses|freeCourseCamp)", re.I)
JUNK_TOPIC = re.compile(r"(awesome|curated-list|roadmap|cheatsheet|interview|free-courses)", re.I)
JUNK_DESC = re.compile(
    r"(a (curated |complete |comprehensive )?list of|collection of links|"
    r"roadmap for|cheat ?sheet|notes for learning)", re.I)

# 通用框架本体：本身不是「值得学的安全或运维作品」
# 结尾必须带 $ ：名单里每一项都是「框架原名」，只该挡下名字完全相同的仓库。
# 早先漏了这个锚点，成了前缀匹配，于是 gnmyt/Nexterm（nexterm 以 next 开头）
# 这类正经项目被整片误杀（第 108 轮修）。
GENERIC_NAME = re.compile(
    r"^(react|vue|angular|svelte|next|nuxt|vite|webpack|babel|eslint|prettier|"
    r"typescript|javascript|python|golang|tailwindcss|bootstrap|create-react-app|"
    r"freeCodeCamp|learn-|awesome-|free-programming-books)$", re.I)

# 跟安全与运维沾边的内容词
SEC_KEYWORDS = (
    "security", "secure", "vulnerability", "vuln", "cve", "exploit", "pentest", "pcap",
    "waf", "firewall", "ddos", "bot", "crawler", "fingerprint", "rate-limit", "ratelimit",
    "zero trust", "zero-trust", "iam", "sso", "oidc", "saml", "oauth", "passkey",
    "webauthn", "passwordless", "secret", "vault", "keycloak", "identity", "privilege",
    "mfa", "2fa", "certificate", "tls", "acme", "monitoring", "observability", "alerting",
    "alertmanager", "grafana", "prometheus", "opentelemetry", "apm", "tracing",
    "audit", "sast", "dast", "sca", "sbom", "scanner", "compliance", "encryption",
    "reverse-proxy", "cdn", "edge", "anti-bot", "scraping", "honeypot", "forensics",
    "siem", "threat", "ansible", "terraform", "self-hosted", "homelab",
    "nginx", "traefik", "haproxy", "envoy", "kubernetes", "docker", "backup",
    # 服务器与容器运维这一组补的词：面板、代理、隧道、集群与自托管平台
    "dashboard", "admin panel", "control panel", "server management", "vps", "paas",
    "hosting", "systemd", "caddy", "tunnel", "ssh", "uptime", "status page",
    "load balancer", "proxy manager", "cert manager", "helm", "kustomize", "gitops",
    "argocd", "flux", "cloud native", "file manager", "log viewer", "network monitor",
    "reverse tunnel", "self hosted", "hosting panel", "control plane", "web terminal",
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
    # 散文式声明：许可文件里写的是「GNU General Public License, version 2 or later」，
    # 既不带「Version 2.0」也不带「License, Version」这种排版。
    (re.compile(r"GNU General Public License,?\s*\n?\s*version 2 or later", re.I), "GPL-2.0-or-later"),
    (re.compile(r"GNU General Public License,?\s*\n?\s*version 3 or later", re.I), "GPL-3.0-or-later"),
    (re.compile(r"Mozilla Public License", re.I), "MPL-2.0"),
    (re.compile(r"BSD 3-Clause", re.I), "BSD-3-Clause"),
    (re.compile(r"BSD 2-Clause", re.I), "BSD-2-Clause"),
    (re.compile(r"The Unlicense|This is free and unencumbered software", re.I), "Unlicense"),
    (re.compile(r"Creative Commons Zero", re.I), "CC0-1.0"),
    (re.compile(r"Boost Software License", re.I), "BSL-1.0"),
    (re.compile(r"ISC License", re.I), "ISC"),
    (re.compile(r"Prosperity Public License", re.I), "Prosperity-3.0"),
    (re.compile(r"Hippocratic License", re.I), "Hippocratic-2.1"),
    (re.compile(r"Business Source License", re.I), "BUSL-1.1"),
    (re.compile(r"Server Side Public License", re.I), "SSPL-1.0"),
    (re.compile(r"Attribution-NonCommercial-ShareAlike", re.I), "CC-BY-NC-SA-4.0"),
    (re.compile(r"Attribution-NonCommercial-NoDerivs", re.I), "CC-BY-NC-ND-4.0"),
    (re.compile(r"Attribution-NonCommercial", re.I), "CC-BY-NC-4.0"),
    (re.compile(r"Attribution-ShareAlike", re.I), "CC-BY-SA-4.0"),
    (re.compile(r"Attribution", re.I), "CC-BY-4.0"),
    # 非 OSI 自由许可：识别出来是为了如实标注，而不是写成「开源」
    (re.compile(r"PolyForm[- ]Noncommercial", re.I), "PolyForm-Noncommercial-1.0.0"),
    (re.compile(r"PolyForm[- ]Small Business", re.I), "PolyForm-Small-Business-1.0.0"),
    (re.compile(r"Fair Core License|FCL-1\.0", re.I), "FCL-1.0"),
    (re.compile(r"Do No Harm License", re.I), "Do-No-Harm-License-1.0"),
    # Functional Source License 与 Fair Core License 是两种许可，SPDX 前缀也不同，不能混为一谈
    (re.compile(r"Functional Source License", re.I), "FSL-1.1-ALv2"),
]

# 识别到了但不是 OSI 认定自由许可的，写「受限源码」而不是「开源」
RESTRICTED_LICENSES = {"Hippocratic-2.1", "BUSL-1.1", "SSPL-1.0", "Elastic-2.0",
                       "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0", "CC-BY-NC-4.0",
                       "PolyForm-Noncommercial-1.0.0", "PolyForm-Small-Business-1.0.0",
                       "Do-No-Harm-License-1.0", "FSL-1.1-ALv2"}


def norm_url(url: str) -> str:
    """归一化链接用于查重；查询串必须留着。

    只取 host+path 会把「同一站点、不同文章」当成同一个链接，
    例如 https://example.com/a/?p=1 与 ?p=2 会被算成一条（第 108 轮修，
    与 uimotion_merge.py 同一处缺陷）。
    """
    if not url:
        return ""
    parts = urlsplit(url.strip().lower())
    host = parts.netloc.replace("www.", "")
    query = parts.query
    return host + parts.path.rstrip("/") + (("?" + query) if query else "")


def norm_name(name: str) -> str:
    """归一化名称用于查重：只去掉标点与空白，中文要留着。"""
    return re.sub(r"[\W_]+", "", (name or "").lower(), flags=re.UNICODE)


def sec_score(repo: dict) -> int:
    """内容词命中数：越高说明越贴近「网络安全与运维」这个栏目。"""
    text = " ".join([
        repo.get("name") or "",
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    return sum(1 for keyword in SEC_KEYWORDS if keyword in text)


def fetch_text(url: str, limit: int = 200000, retries: int = 3) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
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


def find_license(full: str, branch: str) -> tuple[str, str, int]:
    for candidate in LICENSE_NAMES:
        url = f"https://raw.githubusercontent.com/{full}/{branch}/{candidate}"
        status, body = fetch_text(url, 60000)
        if status == 200 and body.strip():
            return url, body, status
    return "", "", 0


def identify_license(text: str, spdx: str) -> tuple[str, str]:
    """只认许可原文认得出的名字；认不出就退回 GitHub 元数据，再认不出写「未核实」。"""
    head = text[:1500]
    for pattern, name in LICENSE_PATTERNS:
        if pattern.search(head):
            return name, "按许可原文首行判定"
    spdx = (spdx or "").strip()
    if spdx and spdx != "NOASSERTION":
        return spdx, "GitHub 公开接口给出的 SPDX 许可标识；许可原文首行未识别出标准名字"
    return "未核实", "GitHub 公开接口未给出 SPDX 标识，许可原文首行也未识别出标准名字"


def excerpt(body: str, limit: int = 1400) -> str:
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


def prepare(limit: int, star_floor: int, only_path: str = "") -> int:
    if not POOL.exists():
        print("候选池不存在，先跑 collect/secops_scan.py")
        return 1
    pool = json.loads(POOL.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    # 只准备指定名单里的仓库：名单是 JSON 数组，或定稿文件的键。
    # 「先挑名单、再回访取证」的顺序比靠排序碰运气稳，也省掉整池的回访开销。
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
    seen_names = {norm_name(s.get("name")) for s in software}
    # 仓库全名（owner/name）：判重的硬依据，真重复一律按全名挡下
    seen_repo_full = set()
    for s in software:
        r = (s.get("repo") or "").strip().lower().replace("https://github.com/", "").rstrip("/")
        if r:
            seen_repo_full.add(r)
        for link in (s.get("links") or []):
            u = (link.get("url") or "").lower()
            if "github.com/" in u:
                tail = u.split("github.com/", 1)[1].strip("/").split("/")
                if len(tail) >= 2:
                    seen_repo_full.add(tail[0] + "/" + tail[1])
    # 展示名 -> 仓库 owner：通用名（primitives / ui 这类）同名但 owner 不同就不是同一个东西
    seen_name_owners = {}
    for s in software:
        key = norm_name(s.get("name"))
        owner = str(s.get("author") or "").strip().lower()
        seen_name_owners.setdefault(key, set()).add(owner)

    kept: list[dict] = []
    dropped: dict[str, int] = {}
    for name, repo in pool.items():
        def drop(tag: str) -> None:
            dropped[tag] = dropped.get(tag, 0) + 1
        if only is not None and name not in only:
            continue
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
        if norm_url(repo_url) in seen_repos or norm_url(repo.get("homepage")) in seen_repos:
            drop("仓库已收录"); continue
        if norm_url(repo.get("homepage")) in seen_urls or norm_url(repo_url) in seen_urls:
            drop("链接已收录"); continue
        full_lower = (repo.get("full_name") or "").lower()
        if full_lower in seen_repo_full:
            drop("仓库已收录"); continue
        name_key = norm_name(repo.get("name"))
        owners = seen_name_owners.get(name_key)
        owner_now = (repo.get("full_name") or "").split("/")[0].lower()
        if owners and owner_now in owners:
            drop("同名已收录"); continue
        if not owners and name_key in seen_names:
            drop("同名已收录"); continue
        seen_repos.add(norm_url(repo_url))
        # homepage 可能为空，空串不能进集合：否则后面所有没有主页的仓库都会被
        # norm_url("") == "" 判成「链接已收录」而整批丢掉。
        if norm_url(repo.get("homepage")):
            seen_urls.add(norm_url(repo.get("homepage")))
        seen_names.add(norm_name(repo.get("name")))
        seen_repo_full.add((repo.get("full_name") or "").lower())
        seen_name_owners.setdefault(norm_name(repo.get("name")), set()).add((repo.get("full_name") or "").split("/")[0].lower())
        kept.append(repo)

    kept.sort(key=lambda r: (-sec_score(r), -(r.get("stargazers_count") or 0)))
    kept = kept[:limit] if limit else kept
    print(f"候选池 {len(pool)} → 过滤后 {len(kept)}（丢弃明细：{dropped}）")

    def work(repo: dict) -> dict:
        full = repo["full_name"]
        branch = repo.get("default_branch") or "main"
        readme_url, readme_body, readme_status = find_readme(full, branch)
        lic_url, lic_body, lic_status = find_license(full, branch)
        spdx = ((repo.get("license") or {}).get("spdx_id") or "")
        lic_name, lic_basis = identify_license(lic_body, spdx)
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
    print(f"复用缓存 {len(kept) - len(todo)} 条，本次需实访 {len(todo)} 条", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool_exec:
        records = list(pool_exec.map(work_or_reuse, kept))

    PREPARED.parent.mkdir(parents=True, exist_ok=True)
    PREPARED.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = sum(1 for r in records if r["readme_status"] == 200)
    print(f"回访完成：README 200 的 {ok}/{len(records)}，许可原文可达 "
          f"{sum(1 for r in records if r['license_status'] == 200)}/{len(records)} → {PREPARED}")
    pool_by_name = {r["full_name"]: r for r in pool.values()}
    for r in records:
        raw = pool_by_name.get(r["full_name"], {})
        print(f"  {r['full_name']:46} *{r['stars']:<6} score={sec_score(raw):<3} "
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
    # 开放程度跟着许可名走：名字认出来了（不论来自许可原文首行还是 GitHub 的 SPDX 元数据）
    # 就按许可性质标注；只有名字认不出才写「未核实」。许可原文有没有取到，license_note 里说明。
    if license_value in RESTRICTED_LICENSES:
        openness = "受限源码"
    elif license_value == "未核实":
        openness = "未核实"
    else:
        openness = "开源"
    if curated.get("openness"):
        openness = curated["openness"]
    repo_name = full.split("/")[-1]
    display = curated.get("name") or repo_name
    group = curated["group"]
    kind = curated.get("kind", "开源工具")

    evidence = (
        f"GitHub 公开接口于 {today} 核对：仓库 {full} 存在，"
        f"{record['stars']} 星，最近推送 {record['pushed_at']}，"
        f"公开接口给出的许可标识为 {record['spdx_id'] or '（空）'}。"
    )
    readme_is_raw = record["readme_url"].startswith("https://raw.githubusercontent.com/")
    if readme_is_raw:
        readme_evidence = "README 原文直链可达。"
    elif readme_ok:
        readme_evidence = "README 原文直链未探到，回退到仓库主页。"
    else:
        readme_evidence = "README 原文直链与仓库主页均未探到。"
    evidence += readme_evidence
    evidence += "许可原文直链可达。" if lic_ok else "未探到许可原文直链。"
    evidence += "未安装、部署或运行。"

    status = (
        f"{today} 核对：仓库公开可访问（{record['stars']} 星，最近推送 {record['pushed_at']}）；"
        f"{'README 原文直链可达' if readme_is_raw else ('README 原文直链未探到（退回仓库主页）' if readme_ok else 'README 原文直链与仓库主页均未探到')}、"
        f"{'许可原文直链可达' if lic_ok else '许可原文直链未探到'}；未安装、部署或运行。"
    )

    links = [{"name": "官网或仓库首页", "url": homepage, "identity": True},
             {"name": "GitHub 仓库", "url": record["html_url"], "identity": True},
             {"name": "README 原文" if readme_is_raw else "仓库主页（README 原文直链未探到）",
              "url": record["readme_url"], "identity": False}]
    evidence_urls = [record["readme_url"], record["html_url"]]
    license_url = ""
    if lic_ok:
        # 许可文件可能在子目录里（如 LICENSES/GPL-2.0-or-later.txt），只取最后一段会指错文件
        lic_path = record["license_raw_url"].split(
            f"https://raw.githubusercontent.com/{full}/{record['branch']}/", 1)[-1]
        blob = f"https://github.com/{full}/blob/{record['branch']}/{lic_path}"
        links.append({"name": "完整许可文件", "url": blob, "identity": False})
        evidence_urls.append(record["license_raw_url"])
        license_url = blob

    return {
        "id": f"product-{next_id}",
        "name": display,
        "author": owner,
        "repo": record["html_url"],
        "url": homepage,
        "category": curated.get("category", f"网络安全与运维/{group}"),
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
        # 顶层 stars 是全站约定字段：没有它，新条目要等下一轮星标复刷才补上，
        # 中间这段时间排序与筛选都会把它当成 0 星条目。
        "stars": record["stars"],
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
        "topics": ["网络安全与运维", group, kind],
        "vibe_coded": False,
        "updated_round": round_no,
        "touch_round": round_no,
        "secops_profile": {
            "group": group,
            "kind": kind,
            "fit": curated.get("fit", "精选收录"),
            "priority": priority,
            "capability": curated.get("capability", ""),
            "dashboard_pattern": curated.get("dashboard_pattern", ""),
            "deployment": curated.get("deployment", ""),
            "takeaway": curated.get("takeaway", ""),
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
        1 for s in signals if s.get("cadence") in ("小时级", "每日多次", "每日"))
    counts["signals_with_feed"] = sum(1 for s in signals if s.get("feed_url"))
    counts["signals_manual"] = sum(
        1 for s in signals if s.get("measure_method") == "manual")
    return counts


def apply(dry_run: bool, curated_path: str = "", today: str = "") -> int:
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

    next_priority: dict[str, int] = {}
    for s in software:
        profile = s.get("secops_profile") or {}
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
    today = today or datetime.date.today().isoformat()

    added, skipped = [], []
    for full, meta in curated.items():
        record = prepared.get(full)
        if record is None:
            skipped.append((full, "候选池里没有这一条"))
            continue
        if norm_url(record["html_url"]) in existing_repos or norm_url(record["homepage"]) in existing_urls:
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
        g = entry["secops_profile"]["group"]
        groups[g] = groups.get(g, 0) + 1
    print(f"子分类分布：{groups}")
    if not added:
        return 1

    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            print(f"  {entry['name']:38} | {entry['secops_profile']['group']:<12} | "
                  f"prio={entry['secops_profile']['priority']:<3} | {entry['license']:<10} | "
                  f"{entry['repo']}")
        return 0

    software.extend(added)
    catalog["latest_round"] = round_no
    catalog["updated"] = today
    method = catalog.get("method") or ""
    note = (f"{today} 新增一轮：为「09 网络安全与运维」栏目用 GitHub 公开搜索接口"
            f"按 {len(added)} 个仓库实访回 README 与许可原文后补收录，"
            f"按仓库地址、主页地址、归一化名称去重；许可只认许可原文首行认得出的名字，"
            f"认不出的写「未核实」；未安装、部署或运行。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"secops_projects = {counts['secops_projects']}，"
          f"products = {counts['products']}，latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--limit", type=int, default=320)
    parser.add_argument("--star-floor", type=int, default=60)
    parser.add_argument("--only", default="", help="只准备名单里的仓库（JSON 数组，或定稿文件的键）")
    parser.add_argument("--today", default="", help="核查日期，默认取当天")
    arguments = parser.parse_args()
    if arguments.prepare:
        return prepare(arguments.limit, arguments.star_floor, arguments.only)
    if arguments.apply:
        return apply(arguments.dry_run, arguments.curated, arguments.today)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
