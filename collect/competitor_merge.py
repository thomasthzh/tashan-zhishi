#!/usr/bin/env python3
"""把 collect/competitor_sites.json 并进 catalog.json 的独立 competitors 数组。

竞品是独立顶层数组（仿 signals 的先例），不塞进 software：

  * 竞品站点没有 GitHub 星标，混进作品会把「按星标排序」和 counts.stars_total 搅乱；
  * 独立数组不会虚增 counts.products，「本站收了多少作品」的口径保持不变；
  * 已经在目录里的竞品照样进来，用 already_in_catalog + catalog_ref 交叉引用，
    不去重、不改原条目 —— 这个栏目因此是「谁是我们的竞品、我们收没收」的一把尺子。

硬规矩：
  * 不许编造 —— URL、实访记录、核验等级、运营状态全部取来源文件的原字段，
    来源文件没写的一律不补；
  * 只增不改 —— authors / software / signals 一个字不动；
  * 计数由本脚本从数据重算，不手填。

轮次：沿用 catalog.latest_round，不另起一轮。竞品是新增栏目而非新一轮全站整理，
另起一轮会把其它栏目「最近发现」里的本轮条目全部清空；真实核验日期记在 verified_date。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
SOURCE = Path(__file__).resolve().parent / "competitor_sites.json"

VERIFIED_LEVELS = {"实访首页", "实访首页（服务器侧）", "未实访"}
STATUSES = {"在营", "已宣布停服", "未实访"}

# 逐条透传的字段；来源文件里没写的一律不补
PASSTHROUGH = (
    "name", "url", "kind", "language", "what", "status", "verified_level",
    "evidence", "evidence_url", "already_in_catalog", "catalog_ref",
    "catalog_ref_kind", "notes", "priority", "scale", "scale_basis",
)


def host(value: str) -> str:
    try:
        return (urlparse(value).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="真正写入 catalog.json")
    arguments = parser.parse_args()

    payload = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = payload.get("competitors") or []
    kinds = set(payload.get("kinds") or [])
    verified_on = payload.get("generated_at") or ""

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    by_id = {r["id"]: r
             for key in ("authors", "software", "signals")
             for r in catalog.get(key) or [] if r.get("id")}

    round_no = catalog["latest_round"]
    problems: list[str] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    prepared: list[dict] = []
    ref_host_mismatch: list[str] = []

    for row in rows:
        rid = str(row.get("id") or "")
        url = str(row.get("url") or "")
        if not rid.startswith("competitor-"):
            problems.append(f"{rid or '(空 id)'}：id 必须以 competitor- 开头")
            continue
        if rid in seen_ids:
            problems.append(f"{rid}：id 重复")
            continue
        if urlparse(url).scheme not in ("http", "https") or not host(url):
            problems.append(f"{rid}：URL 不是可回访的 http(s) 地址 —— {url!r}")
            continue
        if url in seen_urls:
            problems.append(f"{rid}：URL 重复 —— {url}")
            continue
        if row.get("kind") not in kinds:
            problems.append(f"{rid}：子分类不在 kinds 清单里 —— {row.get('kind')!r}")
            continue
        if row.get("verified_level") not in VERIFIED_LEVELS:
            problems.append(f"{rid}：核验等级不合法 —— {row.get('verified_level')!r}")
            continue
        if row.get("status") not in STATUSES:
            problems.append(f"{rid}：状态不合法 —— {row.get('status')!r}")
            continue
        if not str(row.get("evidence") or "").strip():
            problems.append(f"{rid}：缺实访记录")
            continue

        ref = row.get("catalog_ref")
        if row.get("already_in_catalog"):
            if not ref or ref not in by_id:
                problems.append(f"{rid}：标了已收录，但 catalog_ref={ref!r} 在目录里找不到")
                continue
            ref_host = host(str(by_id[ref].get("url") or ""))
            if ref_host and host(url) and ref_host != host(url):
                ref_host_mismatch.append(f"{rid} {row.get('name')}：竞品域名 {host(url)} ≠ 引用条目域名 {ref_host}")
        elif ref:
            problems.append(f"{rid}：未标已收录却带了 catalog_ref={ref!r}")
            continue

        record = {"id": rid}
        for field in PASSTHROUGH:
            if field not in row:
                continue
            value = row[field]
            if isinstance(value, str) and not value.strip():
                continue
            record[field] = value
        record["round"] = round_no
        record["updated_round"] = round_no
        record["verified_date"] = verified_on
        prepared.append(record)
        seen_ids.add(rid)
        seen_urls.add(url)

    if problems:
        print(f"校验失败，{len(problems)} 条不合格：")
        for line in problems:
            print("  -", line)
        return 1

    current = catalog.get("competitors") or []
    merged = {r["id"]: r for r in current if r.get("id")}
    added = [r for r in prepared if r["id"] not in merged]
    refreshed = [r for r in prepared if r["id"] in merged]
    for record in prepared:
        merged[record["id"]] = record
    ordered = list(merged.values())

    print(f"来源 {len(rows)} 条 → 合格 {len(prepared)} 条（新增 {len(added)}，原地更新 {len(refreshed)}）")
    print("子分类分布:", dict(Counter(r.get("kind") for r in ordered).most_common()))
    print("核验等级:", dict(Counter(r.get("verified_level") for r in ordered).most_common()))
    print("运营状态:", dict(Counter(r.get("status") for r in ordered).most_common()))
    print("语言:", dict(Counter(r.get("language") for r in ordered).most_common()))
    print("本站已收录:", sum(1 for r in ordered if r.get("already_in_catalog")),
          "｜带体量:", sum(1 for r in ordered if r.get("scale")))
    if ref_host_mismatch:
        print("引用条目域名与竞品域名不一致（人工确认）：")
        for line in ref_host_mismatch:
            print("  -", line)

    if not arguments.apply:
        for record in prepared[:8]:
            print(f"  {record['id']:15} {str(record.get('name'))[:26]:26} "
                  f"{record.get('kind')} / {record.get('verified_level')}")
        print("（未写入；加 --apply 落盘）")
        return 0

    catalog["competitors"] = ordered
    counts = catalog.setdefault("counts", {})
    counts["competitors"] = len(ordered)
    method = catalog.get("method") or ""
    catalog["method"] = (method + "\n\n" + (
        f"{verified_on} 新增「15 竞品网站」栏目：收录 {len(ordered)} 个与本站争夺同一批"
        f"「想发现优质开发者 / 作品 / 工具」用户的站点（工具目录、项目发现、产品发布、"
        f"清单聚合、设计灵感与中文社区）。逐站实访首页，其中 "
        f"{sum(1 for r in ordered if r.get('verified_level') == '实访首页')} 个本机实访、"
        f"{sum(1 for r in ordered if r.get('verified_level') == '实访首页（服务器侧）')} 个由服务器侧读取补验、"
        f"{sum(1 for r in ordered if r.get('verified_level') == '未实访')} 个被反爬拦下未读到首页（如实标注，未编造细节）；"
        f"已在目录里的 {sum(1 for r in ordered if r.get('already_in_catalog'))} 个照收不误，"
        f"用 catalog_ref 交叉引用而不去重、不改原条目；"
        f"竞品独立成数组，不计入作品数与星标口径。"
    )).strip()
    catalog["updated"] = verified_on or catalog["updated"]
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {len(ordered)} 条（第 {round_no} 轮）｜counts.competitors = {counts['competitors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
