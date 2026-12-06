#!/usr/bin/env python3
"""把「游戏模块（着重像素）」交接清单并进 catalog.json 的「14 游戏开发」栏目。

这个脚本只处理 collect/game_pixel_curated_handoff.json 这一份已核验清单，
和 collect/studio_merge.py 走的是两条互不干扰的路：

  * studio_merge.py 处理扫描得到的候选池，要过关键词闸门；
  * 本脚本处理已核验的清单，不再套关键词闸门（清单里的每一条都带来源
    接口返回的星标、许可与证据），但仍然走去重、许可归类、priority 续排
    与计数重算。

硬规矩跟其它栏目一样：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— 仓库地址、许可、星标、证据全部取交接文件的原字段，
    交接文件没写的字段一律不补；
  * 计数全部由本脚本从数据重算，不手填；
  * 非 GitHub 条目的星标按 0 记。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import craft_merge

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
HANDOFF = Path(__file__).resolve().parent / "game_pixel_curated_handoff.json"

PROFILE_FIELD = "game_profile"
CATEGORY = "游戏开发"

# 交接文件的三大类 → 站点游戏栏的既有子分类
CATEGORY_MAP = {
    "游戏/工具与引擎": "工具与引擎",
    "游戏/美术资产": "美术资产",
    "游戏/教程": "教程与路线",
}

# 许可归类：沿用站点既有口径。交接文件里的许可原样透传，
# 只有两类非 SPDX 值需要归一：
#   NOASSERTION —— 来源接口未能断言许可，写「许可待确认」；
#   Web Resource —— 非 GitHub 网页资源，没有仓库许可可言。
LICENSE_LABEL = {
    "NOASSERTION": ("许可待确认", "源码公开 / 许可待确认"),
    "Open Source": ("Open Source", "开源"),
    "Web Resource": ("不适用（网页资源）", "公开网页"),
}
# 站点上认定的开源许可（CC-BY / OFL 亦按站点既有主流口径记「开源」）
OPEN_LICENSES = {
    "MIT", "Apache-2.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0",
    "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0", "Zlib", "Unlicense", "CC0-1.0",
    "BSL-1.0", "OFL-1.1", "CC-BY-4.0",
}


def license_of(raw: str) -> tuple[str, str]:
    raw = (raw or "").strip()
    if raw in LICENSE_LABEL:
        return LICENSE_LABEL[raw]
    if raw in OPEN_LICENSES:
        return raw, "开源"
    if not raw:
        return "许可待确认", "源码公开 / 许可待确认"
    return raw, "源码公开 / 许可待确认"


def numeric_id(record: dict) -> int:
    """取 id 末尾的数字；目录里除 product-N 外还有 software-craft-N 这类 id。"""
    match = re.search(r"(\d+)$", str(record.get("id", "")))
    return int(match.group(1)) if match else 0


def slug_of(record: dict) -> str:
    raw = (record.get("repo") or "").strip()
    if not raw.startswith("https://github.com/"):
        return ""
    parts = raw[len("https://github.com/"):].split("/")
    if len(parts) < 2:
        return ""
    return f"{parts[0]}/{parts[1].removesuffix('.git')}".lower()


def norm_name(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(text or "").lower())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="真正写入 catalog.json")
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    handoff = json.loads(HANDOFF.read_text(encoding="utf-8"))
    items = handoff.get("software") or []
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")

    seen_slug = {slug_of(r) for r in catalog["software"] if slug_of(r)}
    seen_name = {norm_name(r.get("name")) for r in catalog["software"]}
    seen_url = {r.get("url") for r in catalog["software"] if r.get("url")}

    next_id = max(numeric_id(r) for r in catalog["software"]) + 1
    # 同一批里两个栏目共用一轮，否则先合的那栏会被「最近发现」漏掉
    round_no = catalog["latest_round"]
    if not any(r.get("aigc_profile") and r.get("round") == round_no
               for r in catalog["software"]):
        round_no += 1

    # 每个子分类的 priority 接着现有最大值往后
    priority_next: dict[str, int] = {}
    for record in catalog["software"]:
        profile = record.get(PROFILE_FIELD)
        if not profile:
            continue
        group = profile.get("group") or ""
        current = profile.get("priority")
        if isinstance(current, int):
            priority_next[group] = max(priority_next.get(group, 0), current + 1)

    added: list[dict] = []
    skipped = Counter()
    for item in items:
        name = (item.get("name") or "").strip()
        if not name:
            skipped["缺名称"] += 1
            continue
        group = CATEGORY_MAP.get(item.get("category"))
        if not group:
            skipped["未知分类"] += 1
            continue
        repo_slug = (item.get("repo") or "").strip().lower()
        url = (item.get("url") or "").strip()
        # 去重：仓库地址 / 归一化名称 / 主页地址三向命中即算已收录
        if repo_slug and repo_slug in seen_slug:
            skipped["仓库已收录"] += 1
            continue
        if norm_name(name) in seen_name:
            skipped["同名已收录"] += 1
            continue
        if url and url in seen_url:
            skipped["主页已收录"] += 1
            continue

        stars = int(item.get("stars") or 0)
        raw_license = (item.get("license") or "").strip()
        license_label, openness = license_of(raw_license)
        is_github = bool(repo_slug)
        repo_url = f"https://github.com/{repo_slug}" if is_github else ""
        author = (item.get("author") or "").strip()
        subcategory = (item.get("subcategory") or "").strip()
        description = (item.get("description") or "").strip()
        reason = (item.get("reason") or description).strip()
        evidence = (item.get("evidence") or "").strip()
        language = (item.get("language") or "").strip()
        topics = [t for t in (item.get("topics") or []) if t]
        priority = priority_next.get(group, 50)
        priority_next[group] = priority + 1

        record = {
            "id": f"product-{next_id}",
            "source_id": item.get("id") or "",
            "name": name,
            "author": author,
            "repo": repo_url,
            "url": url,
            "category": CATEGORY,
            "license": license_label,
            "openness": openness,
            "license_note": (f"交接清单 game_pixel_curated_handoff.json 于 "
                             f"{item.get('verified_date') or today} 记录来源接口返回的许可字段："
                             f"{raw_license or '（空）'}；本次合并未另行下载许可原文复核。"),
            "reason": reason,
            "description": description,
            "evidence": evidence,
            "evidence_url": item.get("evidence_url") or url,
            "evidence_urls": [item.get("evidence_url") or url],
            "license_url": repo_url or None,
            "verified_date": item.get("verified_date") or today,
            "author_homepage": (f"https://github.com/{repo_slug.split('/')[0]}"
                                if is_github else ""),
            "author_ids": [],
            "bilibili_url": None,
            "stars": stars,
            "status": (f"{evidence}；未安装、未部署或运行。" if evidence
                       else "交接清单收录；未安装、未部署或运行。"),
            "round": round_no,
            "updated_round": round_no,
            "touch_round": round_no,
            "links": [{"name": name, "url": url}] if url else [],
            # 与其它合并脚本一致：新入库条目一律 False（本站其它脚本亦然），
            # 交接清单自己的核验断言写进 notes，不借用这个字段表达
            "catalog_verified": False,
            "notes": (f"来自游戏模块（着重像素）精选交接清单（{handoff.get('generated_at') or today} 生成，"
                      f"{handoff.get('source') or '来源见清单'}）；"
                      f"像素细分「{subcategory}」；"
                      f"交接清单标注 already_in_idea_site={item.get('already_in_idea_site')}、"
                      f"catalog_verified={item.get('catalog_verified')}；"
                      f"未安装、未部署或运行。"),
            "topics": topics,
            "vibe_coded": False,
            PROFILE_FIELD: {
                "group": group,
                "kind": subcategory or group,
                "fit": "优先看" if stars >= 3000 else "按场景选",
                "priority": priority,
                "stars": stars,
                "source": "github" if is_github else "web",
            },
        }
        if language:
            record["language"] = language
        added.append(record)
        next_id += 1
        if repo_slug:
            seen_slug.add(repo_slug)
        seen_name.add(norm_name(name))
        if url:
            seen_url.add(url)

    print(f"候选 {len(items)} → 新增 {len(added)}，跳过 {dict(skipped)}")
    print("子分类分布:", dict(Counter(r[PROFILE_FIELD]["group"] for r in added).most_common()))
    print("像素细分数:", len({r[PROFILE_FIELD]["kind"] for r in added}))
    print("来源分布:", dict(Counter(r[PROFILE_FIELD]["source"] for r in added).most_common()))
    print("许可分布:", dict(Counter(r["license"] for r in added).most_common()))
    print(f"星标合计 {sum(r['stars'] for r in added):,}｜"
          f"非 GitHub 条目 {sum(1 for r in added if r[PROFILE_FIELD]['source'] == 'web')} 条按 0 星记")

    if not arguments.apply:
        for record in added[:12]:
            print(f"  {record['id']} {record['name'][:28]:28} ★{record['stars']:>7} "
                  f"{record[PROFILE_FIELD]['group']} / {record[PROFILE_FIELD]['kind']}")
        return 0

    catalog["software"].extend(added)
    if added:
        method = catalog.get("method") or ""
        catalog["method"] = (method + "\n\n" + (
            f"{today} 新增一轮：把「游戏模块（着重像素）」精选交接清单 "
            f"{len(added)} 条并进「14 游戏开发」栏目，"
            f"按仓库地址、归一化名称与主页地址三向去重；"
            f"许可只认交接清单记录的来源接口返回值，接口未能断言的一律写「许可待确认」；"
            f"星标取清单内的实时核验值，非 GitHub 网页资源按 0 计；"
            f"像素细分写在 game_profile.kind 逐行显示，只增不改，未安装、未部署或运行。"
        )).strip()
    counts = catalog.setdefault("counts", {})
    counts["aigc_projects"] = sum(1 for r in catalog["software"] if r.get("aigc_profile"))
    counts["game_projects"] = sum(1 for r in catalog["software"] if r.get("game_profile"))
    counts.update(craft_merge.recompute_counts(catalog))
    counts["stars_total"] = sum(r.get("stars") or 0 for r in catalog["software"])
    catalog["latest_round"] = round_no
    catalog["updated"] = today
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {len(added)} 条（第 {round_no} 轮），"
          f"游戏 {counts['game_projects']}｜全站 {counts['products']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
