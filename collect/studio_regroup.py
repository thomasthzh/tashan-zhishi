#!/usr/bin/env python3
"""跨子分类重归属：把候选池里「原分组不过、别的分组能过」的条目挂到真正合适的子分类。

为什么需要这一步：
    扫描时一条候选只带一个分组标签（命中哪条检索式就算哪一组）。
    但闸门是多维的，条目常常是「这一组不过、那一组刚好合适」——
    比如 ComfyUI 的 AnimateDiff 节点本质是图生视频，撞上了静态出图的检索式。
    这些条目如果直接丢掉，稀薄子分类就永远补不上。

怎么定归属：
    1. 先用 studio_gates 的多维闸门筛出「这条可能属于哪几个子分类」；
    2. 再要求目标子分类的特征词真的出现在仓库名 / topics（强证据）或描述（弱证据）里，
       否则不搬——闸门只管「像不像」，特征词才管「是不是这一类」；
    3. 证据同样强时，优先挂到当前条目最少的稀薄子分类；
    4. studio_gates.FORCE_GROUP 里的人工定档优先级最高（在 studio_merge 里生效）。

只增不改：本步骤只改候选池里的分组标签，不写 catalog.json。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collect"))

import studio_gates  # noqa: E402
import studio_scan  # noqa: E402

CACHE = ROOT / "collect" / "cache" / "studio"
DATA = ROOT / "data" / "catalog.json"
PROFILE_FIELD = {"aigc": "aigc_profile", "games": "game_profile"}
NON_WORD = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")


def hit(signal: str, text: str) -> bool:
    """短词按词边界匹配，长词按子串匹配。"""
    s = signal.lower()
    t = text.lower()
    if re.fullmatch(r"[a-z0-9 ]{1,4}", s):
        return bool(re.search(r"\b" + re.escape(s) + r"\b", t))
    return s in t


def score_group(group: str, signals: list[str], name_text: str, desc_text: str) -> int:
    """2 = 名字或 topics 命中；1 = 只有描述命中；0 = 没有命中。"""
    if any(hit(s, name_text) for s in signals):
        return 2
    if any(hit(s, desc_text) for s in signals):
        return 1
    return 0


def passes_github(module: str, group: str, blob: str, stars: int, min_stars: int) -> bool:
    # 稀薄子分类可以单独调低星标下限：全局下限只是兜底，子分类自己写下的下限说了算。
    spec = studio_scan.MODULES[module].get(group) or {}
    floor = int(spec.get("min_stars") or min_stars)
    if stars < floor:
        return False
    keys = spec.get("keywords") or []
    if keys and not any(studio_gates.matches(k, blob) for k in keys):
        return False
    context = studio_gates.CONTEXT.get(module) or []
    if context and not any(studio_gates.matches(c, blob) for c in context):
        return False
    must = (studio_gates.GATES.get(module) or {}).get(group, {}).get("must") or []
    if must and not all(any(studio_gates.matches(t, blob) for t in dim) for dim in must):
        return False
    if module == "games" and studio_gates.GAME_DOMAIN:
        if not any(studio_gates.matches(t, blob) for t in studio_gates.GAME_DOMAIN):
            return False
    if any(studio_gates.matches(t, blob) for t in studio_gates.NEGATIVE):
        return False
    return True


def passes_bili(module: str, group: str, plain: str) -> bool:
    zh_terms = (studio_gates.GATES.get(module) or {}).get(group, {}).get("zh") or []
    if zh_terms and not any(term in plain for term in zh_terms):
        return False
    context = studio_gates.ZH_CONTEXT.get(module) or []
    if context and not any(term in plain for term in context):
        return False
    if any(studio_gates.matches(t, plain.lower()) for t in studio_gates.NEGATIVE):
        return False
    return True


def regroup(module: str, catalog: dict, min_stars: int) -> tuple[list[dict], Counter]:
    # 扫描池 + awesome 清单挖掘池：两条通道的候选走同一套闸门。
    pool: list[dict] = []
    _seen_pool: set[str] = set()
    for _file in (CACHE / f"{module}_pool.json", CACHE / f"{module}_pool_awesome.json"):
        if not _file.exists():
            continue
        for _item in json.loads(_file.read_text(encoding="utf-8")):
            if _item.get("kind") != "github":
                pool.append(_item)
                continue
            _full = ((_item.get("repo") or {}).get("full_name") or "").lower()
            _key = _full or repr(sorted(_item.keys())) + repr(_item.get("group"))
            if _key in _seen_pool:
                continue
            _seen_pool.add(_key)
            pool.append(_item)
    groups = list(studio_scan.MODULES[module].keys())
    signals_en = studio_gates.SIGNAL_EN.get(module) or {}
    signals_zh = studio_gates.SIGNAL_ZH.get(module) or {}
    forced = studio_gates.FORCE_GROUP.get(module) or {}
    name_allow = studio_gates.NAME_ALLOW

    seen_repo = set()
    seen_name = set()
    seen_bvid = set()
    for record in catalog["software"]:
        repo = (record.get("repo") or "")
        if repo.startswith("https://github.com/"):
            parts = repo[len("https://github.com/"):].split("/")
            if len(parts) >= 2:
                seen_repo.add(f"{parts[0]}/{parts[1].removesuffix('.git')}".lower())
        seen_name.add(NON_WORD.sub("", str(record.get("name", "")).lower()))
        for link in record.get("links") or []:
            match = re.search(r"bilibili\.com/video/([A-Za-z0-9]+)", link.get("url") or "")
            if match:
                seen_bvid.add(match.group(1))

    counts = Counter()
    for record in catalog["software"]:
        profile = record.get(PROFILE_FIELD[module])
        if profile:
            counts[profile.get("group") or ""] += 1
    thin_order = sorted(groups, key=lambda g: counts.get(g, 0))

    assigned: list[dict] = []
    stats = Counter()
    for item in pool:
        group = item.get("group") or ""
        if item.get("kind") == "github":
            repo = item.get("repo") or {}
            full = (repo.get("full_name") or "")
            if full.lower() in seen_repo:
                continue
            name = repo.get("name") or ""
            # 同名不同项目：写进 studio_gates.NAME_ALLOW 的仓库允许与目录里
            # 那条同名条目并存，其余照旧按重名挡掉。
            if (NON_WORD.sub("", name.lower()) in seen_name
                    and full.lower() not in name_allow):
                continue
            # 人工定档优先：定档是人工逐条看过之后拍板的归属，
            # 不该再被自动闸门和特征词挡在门外——那些条目会在这里被丢掉，
            # 定档等于白写。多维 must、栏目主题与反向信号在 studio_merge 里照常检查。
            pinned = forced.get(full.lower())
            if pinned:
                moved = dict(item)
                moved["group"] = pinned
                assigned.append(moved)
                stats["人工定档"] += 1
                continue
            description = (repo.get("description") or "").strip()
            topics = " ".join(repo.get("topics") or [])
            blob = " ".join([name, description, topics]).lower()
            stars = repo.get("stargazers_count") or 0
            if passes_github(module, group, blob, stars, min_stars):
                assigned.append(item)
                stats["原分组保留"] += 1
                continue
            best = None
            for candidate in groups:
                if not passes_github(module, candidate, blob, stars, min_stars):
                    continue
                score = score_group(candidate, signals_en.get(candidate) or [],
                                    f"{name} {topics}", description)
                if score == 0:
                    continue
                key = (score, -counts.get(candidate, 0))
                if best is None or key > best[0]:
                    best = (key, candidate)
            if best is None:
                stats["无归属"] += 1
                continue
            moved = dict(item)
            moved["group"] = best[1]
            assigned.append(moved)
            stats["重归属"] += 1
        else:
            bvid = item.get("bvid")
            if not bvid or bvid in seen_bvid:
                continue
            plain = re.sub(r"<[^>]+>", "", (item.get("title") or "")).strip()
            if passes_bili(module, group, plain):
                assigned.append(item)
                stats["原分组保留"] += 1
                continue
            best = None
            for candidate in groups:
                if not passes_bili(module, candidate, plain):
                    continue
                score = score_group(candidate, signals_zh.get(candidate) or [], plain, "")
                if score == 0:
                    continue
                key = (score, -counts.get(candidate, 0))
                if best is None or key > best[0]:
                    best = (key, candidate)
            if best is None:
                stats["无归属"] += 1
                continue
            moved = dict(item)
            moved["group"] = best[1]
            assigned.append(moved)
            stats["重归属"] += 1
    return assigned, stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True, choices=["aigc", "games", "both"])
    parser.add_argument("--min-stars", type=int, default=150)
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    modules = ["aigc", "games"] if arguments.module == "both" else [arguments.module]
    for module in modules:
        assigned, stats = regroup(module, catalog, arguments.min_stars)
        out = CACHE / f"{module}_pool_regroup.json"
        out.write_text(json.dumps(assigned, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{module}] 候选 {len(json.loads((CACHE / f'{module}_pool.json').read_text(encoding='utf-8')))}"
              f" → 可合并 {len(assigned)}｜{dict(stats)}")
        print(f"  子分类分布: {dict(Counter(i.get('group') for i in assigned).most_common())}")
        print(f"  写入 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
