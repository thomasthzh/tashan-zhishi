#!/usr/bin/env python3
"""把「AIGC 创作」与「游戏开发」两个新栏目采集到的候选并进 catalog.json。

硬规矩跟其它栏目一样：
  * 只增不改 —— 现有条目一个字不动，新条目追加在 software 末尾；
  * 不许编造 —— 仓库地址、许可字段都取 GitHub 接口的真实返回；
    B 站条目只写检索接口确实返回的标题、作者、播放量与发布时间；
  * 计数全部由本脚本从数据重算，不手填；
  * 星标直接用 GitHub 接口的 stargazers_count；非 GitHub 条目按 0 记；
  * priority 在各子分类里各自续排，接各组现有最大值往后。
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import craft_merge
import studio_gates
import studio_scan

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "studio"
DATA = ROOT / "data" / "catalog.json"

PROFILE_FIELD = {"aigc": "aigc_profile", "games": "game_profile"}
CATEGORY = {
    "aigc": "AIGC 创作",
    "games": "游戏开发",
}
# GitHub 的 homepage 经常填成一段演示视频、一个播放列表，或者干脆是作者的
# YouTube / B 站频道页——这类地址都不是工具本体，收录时要改指仓库地址。
# （频道页同样不行：点进去只看到作者的一堆视频，拿不到这个仓库的东西。）
VIDEO_LANDING = re.compile(
    r"(youtube\.com/watch\?v=|youtu\.be/|youtube\.com/playlist\?list="
    r"|youtube\.com/@[^/?#]+|youtube\.com/channel/|youtube\.com/c/|youtube\.com/user/"
    r"|bilibili\.com/video/|space\.bilibili\.com/\d+"
    # 社交主页同样不是工具本体：读者点进去只看到作者的一堆帖子，
    # 拿不到这个仓库的东西，落到仓库地址才是这条条目的落点。
    r"|instagram\.com/[^/?#]+|x\.com/[^/?#]+|twitter\.com/[^/?#]+|ko-fi\.com/[^/?#]+"
    # 推广页与分享链接同理：Gumroad 是作者的小店，Coze 分享页是一条 Bot 链接，
    # 读者点进去拿不到这个仓库的东西。
    r"|gumroad\.com(/[^/?#]+)?|coze\.cn/s/[^/?#]+)",
    re.IGNORECASE,
)

RESTRICTED = {
    "Hippocratic-2.1", "BUSL-1.1", "SSPL-1.0", "Elastic-2.0",
    "CC-BY-NC-SA-4.0", "CC-BY-NC-ND-4.0", "CC-BY-NC-4.0", "CC-BY-SA-4.0", "CC-BY-4.0",
}


def spdx_label(spdx: str | None) -> tuple[str, str]:
    if not spdx or spdx in ("NOASSERTION", "null"):
        return "许可待确认", "源码公开 / 许可待确认"
    if spdx in RESTRICTED:
        return spdx, "受限 / 不可自由商用"
    if spdx.startswith(("MIT", "Apache", "BSD", "ISC", "MPL", "GPL", "LGPL", "AGPL",
                        "Unlicense", "CC0", "EPL", "Artistic", "Zlib", "0BSD",
                        "BSL-1.0", "Python-2.0", "PostgreSQL")):
        return spdx, "开源"
    return spdx, "源码公开 / 许可待确认"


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True, choices=["aigc", "games"])
    parser.add_argument("--pool", default="")
    parser.add_argument("--min-stars", type=int, default=150)
    parser.add_argument("--apply", action="store_true", help="真正写入 catalog.json")
    parser.add_argument("--dump", default="", help="把本轮会收进来的条目写成 TSV，供人工复核")
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    profile_field = PROFILE_FIELD[arguments.module]
    pool_path = Path(arguments.pool) if arguments.pool else CACHE / f"{arguments.module}_pool.json"
    pool = json.loads(pool_path.read_text(encoding="utf-8")) if pool_path.exists() else []

    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    seen_repo = {slug_of(r) for r in catalog["software"] if slug_of(r)}
    seen_name = {re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(r.get("name", "")).lower())
                 for r in catalog["software"]}
    seen_bili = {r.get("bilibili_url") for r in catalog["software"] if r.get("bilibili_url")}
    # 已被占用的 URL：新条目的 URL 不能和既有条目撞车。
    # GitHub 的 homepage 是项目官网，同一官网被几个仓库共用很常见
    # （Wan2.1 与 Wan2.2 的 homepage 都是 wan.video），
    # 撞上了目录里就会出现两条 URL 一模一样的条目，点进去还是同一个页面。
    used_urls = set()
    for record in catalog["software"]:
        if record.get("url"):
            used_urls.add(record["url"])
        for link in record.get("links") or []:
            if link.get("url"):
                used_urls.add(link["url"])
    seen_bvid = set()
    for record in catalog["software"]:
        for link in record.get("links") or []:
            match = re.search(r"bilibili\.com/video/([A-Za-z0-9]+)", link.get("url") or "")
            if match:
                seen_bvid.add(match.group(1))

    next_id = max(numeric_id(r) for r in catalog["software"]) + 1
    # 同一批里两个栏目共用一轮，否则先合的那栏会被「最近发现」漏掉
    sibling = "game_profile" if arguments.module == "aigc" else "aigc_profile"
    # 轮次：同一批里两个栏目共用一轮，否则先合的那栏会被「最近发现」漏掉。
    # 要看两栏在当前轮次上的状态，光看 sibling 不够——
    # 连续两批都往同一批栏目里合时，sibling 一直有当前轮次的条目，
    # 旧写法会让两批挤在同一轮，「本轮新增」角标就分不清了。
    #   两栏都有 → 上一批已经合完，这一批是新的一轮，+1；
    #   两栏都没有 → 当前轮次属于别的栏目，这一批另起一轮，+1；
    #   恰好一栏有 → 这批还没合完（先合的那栏），沿用当前轮次。
    round_no = catalog["latest_round"]
    own_at_round = any(r.get(profile_field) and r.get("round") == round_no
                       for r in catalog["software"])
    sibling_at_round = any(r.get(sibling) and r.get("round") == round_no
                            for r in catalog["software"])
    if own_at_round == sibling_at_round:
        round_no += 1

    # 每个子分类的 priority 接着现有最大值往后
    priority_next: dict[str, int] = {}
    for record in catalog["software"]:
        profile = record.get(profile_field)
        if not profile:
            continue
        group = profile.get("group") or ""
        current = profile.get("priority")
        if isinstance(current, int):
            priority_next[group] = max(priority_next.get(group, 0), current + 1)

    added: list[dict] = []
    skipped = Counter()
    forced = studio_gates.FORCE_GROUP.get(arguments.module) or {}
    forced_zh = studio_gates.FORCE_GROUP_ZH.get(arguments.module) or {}
    exclude_zh = studio_gates.EXCLUDE_ZH.get(arguments.module) or []
    # 按栏目分开的排除表：同一条仓库可能在一个栏目里要收、另一个栏目里不收
    # （例如 keijiro/AICommand 是 Unity 里的 AI 集成，游戏栏要收、AIGC 栏不收）。
    exclude_mod = studio_gates.EXCLUDE_BY_MODULE.get(arguments.module) or {}
    for item in pool:
        group = item.get("group") or ""
        if item.get("kind") == "github":
            repo = item.get("repo") or {}
            full = (repo.get("full_name") or "")
            if not full:
                skipped["缺仓库名"] += 1
                continue
            if full.lower() in seen_repo:
                skipped["仓库已收录"] += 1
                continue
            name = repo.get("name") or full
            # 人工定档：自动归类容易把条目挂错子分类（例如 ComfyUI 的
            # AnimateDiff 节点其实是图生视频，不是静态出图），这里直接钉死。
            # 定档只决定归属，关键词与多维闸门仍然照常检查。
            forced_group = bool(forced.get(full.lower()))
            if forced_group:
                target = forced[full.lower()]
                # 定档到本栏目并不存在的子分类时按原分组走，
                # 免得条目落到前台没有归属的分组里。
                if target in (studio_scan.MODULES.get(arguments.module) or {}):
                    group = target
                    item = dict(item)
                    item["group"] = group
                else:
                    skipped["定档分组不存在"] += 1
                    forced_group = False
            key = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", name.lower())
            # 同名不同项目：目录里本来就有一百多组同名条目，同名不等于同一个项目。
            # 少数落在最稀薄子分类里的仓库写进了 studio_gates.NAME_ALLOW，
            # 只有写进名单的才允许与那条同名条目并存。
            if key in seen_name and full.lower() not in studio_gates.NAME_ALLOW:
                skipped["同名已收录"] += 1
                continue
            stars = repo.get("stargazers_count") or 0
            description = (repo.get("description") or "").strip()
            # 稀薄子分类可以单独调低星标下限：全局下限只是兜底，子分类自己写下的下限说了算。
            group_spec = studio_scan.MODULES[arguments.module].get(group) or {}
            floor = int(group_spec.get("min_stars") or arguments.min_stars)
            if stars < floor:
                skipped["星标不足"] += 1
                continue
            # 子分类关键词把关：标题、简介、topics 至少命中一个，才算真落在这一类
            keys = group_spec.get("keywords") or []
            blob = " ".join([name, description, " ".join(repo.get("topics") or [])]).lower()
            # 人工定档的条目不再受检索关键词限制：定档是人看过之后的选择，
            # 但多维 must 闸门、栏目主题闸门与反向信号照常检查。
            if keys and not forced_group and not any(studio_gates.matches(k, blob) for k in keys):
                skipped["不属本子分类"] += 1
                continue
            # 栏目主题闸门：AIGC 栏必须真的与 AI 生成相关，游戏栏必须真的与游戏相关
            context = studio_gates.CONTEXT.get(arguments.module) or []
            if context and not any(studio_gates.matches(c, blob) for c in context):
                skipped["不属本栏目主题"] += 1
                continue
            # 子分类硬性要求：分维度判定，每一维都得命中。
            # 单维判定会把 crypto 交易 CLI（token price）当成 AI 成本条目。
            must = (studio_gates.GATES.get(arguments.module) or {}).get(group, {}).get("must") or []
            if must and not all(any(studio_gates.matches(term, blob) for term in dimension)
                                for dimension in must):
                skipped["不满足子分类要求"] += 1
                continue
            # 游戏栏额外一道：必须真的在做游戏。
            # 美术与性能两个子分类的关键词（model / texture / mesh / optimi）
            # 本身是通用图形词，3d-tiles、gazebo_models、astc-encoder 这类
            # 非游戏项目也会命中，加这道维度才挡得住。
            if arguments.module == "games" and studio_gates.GAME_DOMAIN:
                if not any(studio_gates.matches(term, blob) for term in studio_gates.GAME_DOMAIN):
                    skipped["非游戏项目"] += 1
                    continue
            # 反向信号：命中即不是创作工具（下载器、去广告脚本、反代、破解工具等）。
            # 这类条目描述里同样带 video / tiktok / image 这些词，正向闸门拦不住。
            if any(studio_gates.matches(term, blob) for term in studio_gates.NEGATIVE):
                skipped["非创作工具"] += 1
                continue
            # 人工确认要排除的条目：命中了闸门但实际与子分类无关
            if full.lower() in studio_gates.EXCLUDE or full.lower() in exclude_mod:
                skipped["人工排除"] += 1
                continue
            seen_repo.add(full.lower())
            seen_name.add(key)
            spdx = (repo.get("license") or {}).get("spdx_id")
            license_label, openness = spdx_label(spdx)
            repo_url = repo.get("html_url") or f"https://github.com/{full}"
            home = (repo.get("homepage") or "").strip() or repo_url
            # GitHub 的 homepage 字段常常是裸域名（"amanu.me"），
            # 不补协议的话前端 safeURL 会直接判为非法链接。
            if home and not home.startswith(("http://", "https://")):
                home = "https://" + home.lstrip("/")
            # homepage 与既有条目撞车时改指仓库地址：
            # 同一个官网已经被别的仓库用过，这条就落到自己的仓库页。
            if home in used_urls:
                home = repo_url
            # homepage 是单条视频或播放列表时同样改指仓库地址：
            # 这类链接指向的是一段演示视频，不是工具本体，读者点进去
            # 拿不到可回访的仓库内容。仓库地址才是这条条目的落点。
            if VIDEO_LANDING.search(home):
                home = repo_url
            used_urls.add(home)
            priority = priority_next.get(group, 50)
            priority_next[group] = priority + 1
            added.append({
                "id": f"product-{next_id}",
                "name": name,
                "author": (repo.get("owner") or {}).get("login") or "",
                "repo": repo_url,
                "url": home,
                "category": CATEGORY[arguments.module],
                "license": license_label,
                "openness": openness,
                "reason": description,
                "description": description,
                "evidence": (f"GitHub 公开搜索接口于 {today} 返回：{full}，"
                             f"{stars:,} 星，最近推送 {(repo.get('pushed_at') or '')[:10]}，"
                             f"许可字段 {spdx or '未检出'}；未安装、未跑通。"),
                "evidence_url": repo_url,
                "evidence_urls": [repo_url],
                "license_url": repo_url if spdx else None,
                "verified_date": today,
                "author_homepage": (repo.get("owner") or {}).get("html_url"),
                "author_ids": [],
                "bilibili_url": None,
                "stars": stars,
                "status": (f"GitHub 公开搜索接口于 {today} 核对：仓库可访问，{stars:,} 星，"
                           f"最近推送 {(repo.get('pushed_at') or '')[:10]}；未安装、部署或运行。"),
                "round": round_no,
                "links": [{"name": name, "url": repo_url}],
                "catalog_verified": False,
                "notes": "元数据来自 GitHub 公开搜索接口的实时返回；许可与可用性以仓库原文为准，未做运行验收。",
                profile_field: {
                    "group": group,
                    "kind": group,
                    "fit": "优先看" if stars >= 3000 else "按场景选",
                    "priority": priority,
                    "stars": stars,
                    "source": "github",
                },
            })
            next_id += 1
        else:
            bvid = item.get("bvid")
            if not bvid or bvid in seen_bvid:
                skipped["B站视频已收录"] += 1
                continue
            seen_bvid.add(bvid)
            title = (item.get("title") or "").strip()
            if not title:
                skipped["缺标题"] += 1
                continue
            # B 站标题闸门：检索接口会把命中词用 <em class="keyword"> 标出来，
            # 但标题里没有标记的条目也要按子分类主题词判断一次，
            # 否则「总裁秘书的特定工装」这种蹭词结果会混进 AI 图片生成。
            plain = re.sub(r"<[^>]+>", "", title)
            # B 站标题的人工排除与人工定档
            if any(bad in plain for bad in exclude_zh):
                skipped["人工排除"] += 1
                continue
            forced_zh_hit = False
            for marker, target in forced_zh.items():
                if marker in plain:
                    group = target
                    item = dict(item)
                    item["group"] = group
                    forced_zh_hit = True
                    break
            zh_terms = (studio_gates.GATES.get(arguments.module) or {}).get(group, {}).get("zh") or []
            if zh_terms and not forced_zh_hit and not any(term in plain for term in zh_terms):
                skipped["标题不属本子分类"] += 1
                continue
            context_zh = studio_gates.ZH_CONTEXT.get(arguments.module) or []
            if context_zh and not any(term in plain for term in context_zh):
                skipped["标题不属本栏目主题"] += 1
                continue
            # 反向信号同样适用于 B 站：下载器与去广告类标题不是创作教程。
            if any(studio_gates.matches(term, plain.lower()) for term in studio_gates.NEGATIVE):
                skipped["非创作工具"] += 1
                continue
            mid = item.get("mid")
            video_url = f"https://www.bilibili.com/video/{bvid}"
            space = f"https://space.bilibili.com/{mid}" if mid else None
            if space and space in seen_bili:
                skipped["B站作者已收录"] += 1
                continue
            # 收下之后要把作者登记回去：否则同一批次里同一个作者能被收进多条，
            # 一个人刷十条就能占满一个子分类。
            if space:
                seen_bili.add(space)
            views = item.get("view") or 0
            pub = item.get("pubdate")
            pub_day = ""
            if isinstance(pub, int) and pub > 0:
                pub_day = datetime.fromtimestamp(pub, tz=timezone.utc).strftime("%Y-%m-%d")
            priority = priority_next.get(group, 50)
            priority_next[group] = priority + 1
            added.append({
                "id": f"product-{next_id}",
                "name": plain,
                "author": item.get("author") or "",
                "repo": "",
                "url": video_url,
                "category": CATEGORY[arguments.module],
                "license": "不适用（视频内容）",
                "openness": "公开视频",
                "reason": f"B 站公开检索接口返回：播放 {views:,}，作者 {item.get('author') or '未知'}。",
                "description": "",
                "evidence": (f"B 站公开检索接口于 {today} 返回：{video_url}，"
                             f"播放 {views:,}，点赞 {item.get('like') or 0:,}"
                             + (f"，发布于 {pub_day}" if pub_day else "") + "。"),
                "evidence_url": video_url,
                "evidence_urls": [video_url],
                "verified_date": today,
                "author_homepage": space,
                "author_ids": [],
                "bilibili_url": space,
                "stars": 0,
                "status": (f"B 站公开检索接口于 {today} 核对：条目存在，播放 {views:,}"
                           + (f"，发布于 {pub_day}" if pub_day else "") + "；未观看内容。"),
                "round": round_no,
                "links": [{"name": plain, "url": video_url}],
                "catalog_verified": False,
                "notes": "条目来自 B 站公开检索接口的真实返回，未观看视频内容，未做二次核验。",
                profile_field: {
                    "group": group,
                    "kind": group,
                    "fit": "按场景选",
                    "priority": priority,
                    "stars": 0,
                    "views": views,
                    "source": "bilibili",
                },
            })
            next_id += 1

    print(f"[{arguments.module}] 候选 {len(pool)} → 新增 {len(added)}，跳过 {dict(skipped)}")
    print("子分类分布:", dict(Counter(r[profile_field]["group"] for r in added).most_common()))
    print("来源分布:", dict(Counter(r[profile_field]["source"] for r in added).most_common()))

    if arguments.dump:
        dump_path = Path(arguments.dump)
        dump_path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["id\tgroup\tsource\tstars\tname\turl"]
        for record in added:
            lines.append("\t".join([
                record["id"], record[profile_field]["group"],
                record[profile_field].get("source", ""), str(record.get("stars") or 0),
                record["name"].replace("\t", " "), record.get("url", ""),
            ]))
        dump_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"已写出复核清单 {dump_path}（{len(added)} 条）")

    if not arguments.apply:
        for record in added[:12]:
            print(f"  {record['id']} {record['name'][:30]:30} ★{record['stars']:>7} "
                  f"{record[profile_field]['group']}")
        return 0

    catalog["software"].extend(added)
    # 本轮确实收进来的才写方法说明；空跑不写，免得留下「补收录 0 条」的流水账
    if added:
        method = catalog.get("method") or ""
        label = "13 AIGC 创作" if arguments.module == "aigc" else "14 游戏开发"
        catalog["method"] = (method + "\n\n" + (
            f"{today} 新增一轮：为「{label}」栏目用 GitHub 公开搜索接口与 B 站公开检索接口补收录 "
            f"{len(added)} 条，按仓库地址、归一化名称与 B 站 bvid 去重；"
            f"许可只认 GitHub 接口返回的 spdx_id，接口没给的一律写「许可待确认」；"
            f"星标取接口返回的 stargazers_count，非 GitHub 条目按 0 计；"
            f"子分类归属经多维闸门判定，只增不改，未安装、未部署或运行。"
        )).strip()
    counts = catalog.setdefault("counts", {})
    counts["aigc_projects"] = sum(1 for r in catalog["software"] if r.get("aigc_profile"))
    counts["game_projects"] = sum(1 for r in catalog["software"] if r.get("game_profile"))
    # 其它计数（products / software / open_source / public_repositories …）跟着一起重算，
    # 不然新增条目会让这些数字停在旧值上。
    counts.update(craft_merge.recompute_counts(catalog))
    # 星标合计跟作品星数保持一致（fetch_stars.py 用的是同一个口径）
    counts["stars_total"] = sum(r.get("stars") or 0 for r in catalog["software"])
    catalog["latest_round"] = round_no
    catalog["updated"] = today
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {len(added)} 条（第 {round_no} 轮），"
          f"AIGC {counts['aigc_projects']}｜游戏 {counts['game_projects']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
