#!/usr/bin/env python3
"""把「05 小黑盒来源」栏目采集到的新条目并进 catalog.json。

硬规矩跟其它栏目一样：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— 每个条目都要有真实的小黑盒帖子（标题、作者、板块、日期）与真实仓库地址；
  * 计数全部由本脚本从数据重算，不手填。

两段式：
  python collect/xhh_merge.py --prepare --harvest collect/cache/_xhh55_evidence.json
  python collect/xhh_merge.py --apply --curated xhh_curated_r55.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
CACHE = ROOT / "collect" / "cache"
TODAY = "2026-11-29"

_spec = importlib.util.spec_from_file_location(
    "jiahao_merge", ROOT / "collect" / "jiahao_merge.py")
_jm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_jm)
norm_url = _jm.norm_url
norm_name = _jm.norm_name


def prepare(harvest: str) -> int:
    """把浏览器采集 + GitHub 接口核对的原始结果整成一份可人工定稿的清单。"""
    path = Path(harvest)
    if not path.is_absolute() and not path.exists():
        path = ROOT / "collect" / harvest
    if not path.exists():
        print(f"没有 {path}，无法准备")
        return 1
    rows = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for row in rows:
        if not row.get("resolved"):
            continue
        out.append({
            "repo": row.get("repo"),
            "repo_url": row.get("repo_url"),
            "stars": row.get("stars"),
            "language": row.get("language"),
            "spdx": row.get("spdx"),
            "homepage": row.get("homepage"),
            "description": row.get("description"),
            "pushed_at": row.get("pushed_at"),
            "post_url": row.get("post_url"),
            "post_title": row.get("post_title"),
            "post_date": row.get("date"),
            "post_boards": row.get("boards"),
            "post_author": row.get("author"),
            "post_author_href": row.get("author_href"),
            "stars_claimed": row.get("stars_claimed"),
            "claimed_language": row.get("claimed_language"),
            "claimed_license": row.get("claimed_license"),
            "stars_ratio": row.get("stars_ratio"),
            "readme_url": row.get("readme_url"),
            "readme_status": row.get("readme_status"),
            "readme_excerpt": row.get("readme_excerpt"),
            "license_raw_url": row.get("license_raw_url"),
            "license_status": row.get("license_status"),
            "license_name": row.get("license_name"),
            "license_basis": row.get("license_basis"),
        })
    target = CACHE / "_xhh_prepared.json"
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"准备 {len(out)} 条候选 → {target}")
    for row in out:
        print(f"  {row['repo']:44} ★{row['stars']:<8} {row['license_name']:<14} {row['post_url']}")
    return 0


def apply(curated_path: str, round_override: int = 0, dry_run: bool = False) -> int:
    path = Path(curated_path)
    if not path.is_absolute() and not path.exists():
        path = ROOT / "collect" / curated_path
    if not path.exists():
        print(f"没有 {path}，无法写条目")
        return 1
    curated = json.loads(path.read_text(encoding="utf-8"))
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    software = catalog["software"]

    existing_repos = {norm_url(s.get("repo")) for s in software if s.get("repo")}
    existing_urls = {norm_url(s.get("url")) for s in software if s.get("url")}
    existing_names = {norm_name(s.get("name")) for s in software}

    ids = [int(m.group(1)) for s in software
           for m in [re.match(r"product-([0-9]+)$", str(s.get("id") or ""))] if m]
    next_id = (max(ids) if ids else 0) + 1
    round_no = round_override or (int(catalog.get("latest_round") or 0) + 1)

    added, skipped = [], []
    for full, meta in curated.items():
        repo_url = meta.get("repo") or ""
        if norm_url(repo_url) in existing_repos:
            skipped.append((full, "仓库已收录"))
            continue
        url = meta.get("url") or repo_url
        if norm_url(url) in existing_urls:
            skipped.append((full, "链接已收录"))
            continue
        display = meta.get("name") or full
        if norm_name(display) in existing_names:
            skipped.append((full, "同名已收录"))
            continue
        source = meta.get("xhh_source") or {}
        if not source.get("post_url") or not source.get("post_title"):
            skipped.append((full, "缺小黑盒帖子来源"))
            continue
        entry = dict(meta)
        entry["id"] = f"product-{next_id}"
        entry["round"] = round_no
        entry["updated_round"] = round_no
        entry["touch_round"] = round_no
        entry.setdefault("catalog_verified", False)
        entry.setdefault("vibe_coded", False)
        entry.setdefault("links", [{"name": display, "url": url}])
        added.append(entry)
        existing_repos.add(norm_url(repo_url))
        existing_urls.add(norm_url(url))
        existing_names.add(norm_name(display))
        next_id += 1

    print(f"准备写入 {len(added)} 条，跳过 {len(skipped)} 条")
    for full, why in skipped:
        print(f"  跳过 {full}: {why}")
    if not added:
        return 1
    if dry_run:
        print("--dry-run：不写文件")
        for entry in added:
            print(f'  {entry["name"][:40]:42} | {entry["category"]:<22} | {entry["license"][:26]:<28} | '
                  f'{entry["repo"]}')
        return 0

    software.extend(added)
    catalog["latest_round"] = max(int(catalog.get("latest_round") or 0), round_no)
    catalog["updated"] = TODAY
    method = catalog.get("method") or ""
    note = (f"{TODAY} 新增一轮：为「05 小黑盒来源」栏目补收录 {len(added)} 条，"
            f"每条都实访了小黑盒帖子页（标题、作者、板块、日期）与 GitHub 公开接口"
            f"（仓库、星数、语言、许可标识），README 与许可原文能直链的才写进 links；"
            f"帖子未标注的星数、语言、许可如实写「未标注」；未安装、部署或运行。")
    if note not in method:
        catalog["method"] = (method + "\n\n" + note).strip()
    counts = _jm.recompute_counts(catalog)
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写入 {len(added)} 条 → {DATA}")
    print(f"xhh_projects = {counts['xhh_projects']}，products = {counts['products']}，latest_round = {round_no}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--harvest", default="", help="采集原始结果路径")
    parser.add_argument("--curated", default="", help="定稿文件路径（相对 collect/ 或绝对路径）")
    parser.add_argument("--round", type=int, default=0, help="指定写入的轮次编号（默认取 latest_round + 1）")
    parser.add_argument("--dry-run", action="store_true", help="只预览要写什么，不落盘")
    args = parser.parse_args()
    if args.prepare:
        return prepare(args.harvest)
    if args.apply:
        return apply(args.curated, args.round, args.dry_run)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
