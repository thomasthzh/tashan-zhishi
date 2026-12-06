#!/usr/bin/env python3
"""从 awesome 清单里挖候选仓库：GitHub 短语匹配搜不到、但被人精选过的优质项目。

为什么需要这条通道：
    检索式是「短语匹配」，写得越窄越准、写得越宽越糊。第 115 轮把薄桶的
    星标区间铺满之后，GitHub 搜索能翻到的中段长尾基本见底了。
    但 awesome 清单是另一片矿：清单作者已经人工筛过一遍，
    链接后面的文案与所在小节标题往往直接说明它是干什么的，
    正好可以拿来当子分类的粗筛信号。

产出：cache/studio/<module>_pool_awesome.json，形状与扫描池一致，
      由 studio_regroup.py 继续走同一套闸门与写盘流程。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collect"))

import studio_gates  # noqa: E402
import studio_scan  # noqa: E402

CACHE = ROOT / "collect" / "cache" / "studio"
DATA = ROOT / "data" / "catalog.json"
API = "https://api.github.com"
UA = "studio-awesome-mine/116"

# 找清单用的检索式：只按名字找 awesome 开头��仓库，题材词各带一个。
LIST_QUERIES = [
    "awesome aigc in:name",
    "awesome ai video in:name",
    "awesome ai art in:name",
    "awesome voice in:name",
    "awesome diffusion in:name",
    "awesome comfyui in:name",
    "awesome game dev in:name",
    "awesome gamedev in:name",
    "awesome godot in:name",
    "awesome unity in:name",
    "awesome indie game in:name",
    "awesome game engine in:name",
    "awesome sprite in:name",
    "awesome 3d asset in:name",
    "awesome subtitle in:name",
    "awesome caption in:name",
    "awesome tts in:name",
    "awesome storyboard in:name",
    "awesome short video in:name",
    "awesome lip sync in:name",
    "awesome level design in:name",
    "awesome game asset in:name",
    "awesome game mod in:name",
    "awesome game marketing in:name",
    "awesome game performance in:name",
    "awesome video editing in:name",
    "awesome motion graphics in:name",
    "awesome ai agent in:name",
    "awesome generative art in:name",
    "awesome avatar in:name",
    "awesome ai film in:name",
    "awesome llm cost in:name",
    "awesome game asset pack in:name",
    "awesome shader in:name",
    "awesome pixel art in:name",
    "awesome itch.io in:name",
    "awesome steam in:name",
]

LIST_HINT = re.compile(
    r"aigc|ai[-_ ]?art|ai[-_ ]?video|ai[-_ ]?music|generative|diffusion|comfyui|stable[-_ ]?diffusion|"
    r"voice|speech|tts|avatar|talking|face|deepfake|image[-_ ]?gen|text[-_ ]?to[-_ ]?video|"
    r"video[-_ ]?gen|llm|prompt|agent|game|gameplay|gamedev|godot|unity|unreal|steam|itch|"
    r"sprite|pixel|3d[-_ ]?asset|level|shader|indie",
    re.IGNORECASE)

REPO_LINK = re.compile(r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
HEADING = re.compile(r"^#{1,4}\s+(.*)$")


def gh_token() -> str:
    proc = subprocess.run(["gh", "auth", "token"], capture_output=True, timeout=60)
    if proc.returncode:
        return ""
    return proc.stdout.decode("utf-8", "replace").strip()


def api_get(token: str, path: str, timeout: int = 45):
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"bearer {token}"
    request = urllib.request.Request(API + path, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            headers_out = error.headers or {}
            reset = headers_out.get("x-ratelimit-reset")
            if reset:
                try:
                    wait = max(1.0, float(reset) - time.time() + 2.0)
                    time.sleep(min(wait, 120.0))
                except ValueError:
                    time.sleep(10.0)
            else:
                time.sleep(5.0)
            return None
        return None
    except Exception:
        return None


def raw_readme(owner: str, repo: str, timeout: int = 45) -> str:
    for branch in ("HEAD", "main", "master"):
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/README.md"
        request = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError:
            continue
        except Exception:
            continue
    return ""


def search_lists(token: str, query: str) -> list[str]:
    url = API + "/search/repositories?" + urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": 30})
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return []
    out = []
    for item in payload.get("items") or []:
        full = item.get("full_name") or ""
        if full and not item.get("fork"):
            out.append(full)
    return out


def catalog_known(catalog: dict) -> tuple[set[str], set[str]]:
    known_repo: set[str] = set()
    known_name: set[str] = set()
    non_word = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
    for record in catalog["software"]:
        repo = (record.get("repo") or "")
        if repo.startswith("https://github.com/"):
            parts = repo[len("https://github.com/"):].split("/")
            if len(parts) >= 2:
                known_repo.add(f"{parts[0]}/{parts[1].removesuffix('.git')}".lower())
        known_name.add(non_word.sub("", str(record.get("name", "")).lower()))
        for link in record.get("links") or []:
            url = link.get("url") or ""
            match = REPO_LINK.search(url)
            if match:
                known_repo.add(f"{match.group(1)}/{match.group(2)}".lower())
    return known_repo, known_name

def extract_links(text: str) -> list[tuple[str, str, str, str]]:
    """从 README 里抽出 (owner/repo, 链接文案, 所在小节标题, 段落上下文)。

    第 117 轮起多带一段上下文：清单里很多条目只在描述句里点明用途，
    只看链接文案与小节标题会漏掉一大半。
    """
    out = []
    heading = ""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = HEADING.match(line.strip())
        if match:
            heading = match.group(1).strip()
            continue
        if "github.com" not in line:
            continue
        # 取链接文案：markdown 行内链接的第一个 [..]，取不到就用整行
        label = ""
        bracket = re.search(r"\[([^\]]{2,120})\]", line)
        if bracket:
            label = bracket.group(1)
        # 段落上下文：前后各两行非空文本
        around = []
        for offset in (-2, -1, 1, 2):
            j = index + offset
            if 0 <= j < len(lines):
                near = lines[j].strip()
                if near and not near.startswith("#"):
                    around.append(near[:200])
        for hit in REPO_LINK.finditer(line):
            owner, repo = hit.group(1), hit.group(2)
            if repo.endswith(".git"):
                repo = repo[:-4]
            if owner in ("sponsors", "features", "topics", "orgs", "apps", "marketplace"):
                continue
            out.append((f"{owner}/{repo}", label or line.strip()[:200], heading, " ".join(around)))
    return out


def group_scores(module: str, context: str) -> dict[str, int]:
    signals = studio_gates.SIGNAL_EN.get(module) or {}
    text = context.lower()
    scores: dict[str, int] = {}
    for group, terms in signals.items():
        score = 0
        for term in terms:
            needle = term.lower()
            if len(needle) <= 3:
                if re.search(r"\b" + re.escape(needle) + r"\b", text):
                    score += 1
            elif needle in text:
                score += 1
        if score:
            scores[group] = score
    return scores


def module_hit(module: str, context: str) -> bool:
    text = context.lower()
    for term in studio_gates.CONTEXT.get(module) or []:
        needle = term.lower()
        if len(needle) <= 3:
            if re.search(r"\b" + re.escape(needle) + r"\b", text):
                return True
        elif needle in text:
            return True
    return False




# 第 117 轮：连着几轮都收得最少的子分类，挖掘时优先给它们排位
THIN_GROUPS = {
    "aigc": {"成本与开支平衡", "短视频创作", "真人质感", "字幕与转写", "图生视频",
              "配音与语音合成", "语音克隆", "稳定输出策略", "低成本高质量视频生成",
              "电影与影视创作", "Skill 与 Agent Harness"},
    "games": {"发行与商业化", "性能与优化", "玩法与关卡", "AI 与游戏开发",
               "模组与插件", "教程与路线", "美术资产"},
}


def best_group(module: str, context: str) -> str:
    scores = group_scores(module, context)
    if not scores:
        return ""
    return max(scores, key=lambda g: scores[g])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", default="both", choices=["aigc", "games", "both"])
    parser.add_argument("--limit", type=int, default=1400, help="最多查多少个仓库的元数据")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--min-score", type=int, default=1,
                    help="粗筛时至少要命中几个子分类特征词")
    arguments = parser.parse_args()

    token = gh_token()
    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    known_repo, _ = catalog_known(catalog)

    # 1) 清单来源：目录里已有的 awesome 仓库 + 按题材再搜一轮
    lists: set[str] = set()
    for record in catalog["software"]:
        repo = record.get("repo") or ""
        name = str(record.get("name") or "")
        if not repo.startswith("https://github.com/"):
            continue
        parts = repo[len("https://github.com/"):].split("/")
        if len(parts) < 2:
            continue
        full = f"{parts[0]}/{parts[1].removesuffix('.git')}"
        blob = f"{full} {name} {record.get('description') or ''}"
        if "awesome" in blob.lower() and LIST_HINT.search(blob):
            lists.add(full)
    print(f"目录里的题材相关 awesome 清单：{len(lists)}", flush=True)

    for query in LIST_QUERIES:
        found = search_lists(token, query)
        lists.update(found)
        print(f"  {query} → {len(found)}", flush=True)
        time.sleep(2.2)

    print(f"清单合计 {len(lists)}，开始抓 README", flush=True)

    def fetch_list(full: str) -> tuple[str, str]:
        owner, _, repo = full.partition("/")
        return full, raw_readme(owner, repo)

    links: dict[str, tuple[str, str]] = {}
    with ThreadPoolExecutor(max_workers=arguments.workers) as pool:
        for full, text in pool.map(fetch_list, sorted(lists)):
            if not text:
                continue
            for repo_full, label, heading, para in extract_links(text):
                if repo_full.lower() in known_repo:
                    continue
                if repo_full.lower() in {x.lower() for x in lists}:
                    continue
                context = " ".join([repo_full, label, heading, para])
                key = repo_full.lower()
                old = links.get(key)
                if old is None or len(context) > len(old[0]):
                    links[key] = (context, repo_full)
    print(f"从清单里抽出 {len(links)} 个未收录仓库链接", flush=True)

    # 2) 粗筛：链接文案 + 小节标题能不能落到某个子分类
    candidates: dict[str, dict] = {}
    for key, (context, repo_full) in links.items():
        aigc_scores = group_scores("aigc", context)
        game_scores = group_scores("games", context)
        aigc_ok = bool(aigc_scores) and module_hit("aigc", context)
        game_ok = bool(game_scores) and module_hit("games", context)
        top = max(list(aigc_scores.values()) + list(game_scores.values()) or [0])
        if top < arguments.min_score:
            continue
        if not aigc_ok and not game_ok:
            continue
        candidates[key] = {
            "full": repo_full,
            "context": context,
            "aigc": aigc_ok,
            "games": game_ok,
            "score": max(list(aigc_scores.values()) + list(game_scores.values()) or [0]),
        }
    print(f"粗筛后 {len(candidates)} 个候选", flush=True)

    # 3) 查元数据（星标、许可、fork、归档、topics、描述）
    # 薄桶优先：这几桶连着几轮都收得最少，先查它们的候选
    def priority(kv):
        info = kv[1]
        thin = any(info.get(m) and best_group(m, info["context"]) in THIN_GROUPS[m]
                    for m in ("aigc", "games"))
        return (1 if thin else 0, info["score"])
    ordered = sorted(candidates.items(), key=priority, reverse=True)[: arguments.limit]
    print(f"查元数据 {len(ordered)} 个", flush=True)

    def meta(item):
        key, info = item
        payload = api_get(token, "/repos/" + info["full"])
        return key, info, payload

    done = []
    with ThreadPoolExecutor(max_workers=arguments.workers) as pool:
        for key, info, payload in pool.map(meta, ordered):
            if not payload:
                continue
            info = dict(info)
            info["repo"] = payload
            done.append(info)
    print(f"拿到元数据 {len(done)} 个", flush=True)

    # 4) 按子分类下限过滤，写成与扫描池同形状的候选
    for module in ("aigc", "games"):
        items = []
        floors = {group: int((studio_scan.MODULES[module].get(group) or {}).get("min_stars") or 30)
                  for group in studio_scan.MODULES[module]}
        for info in done:
            if not info.get(module):
                continue
            payload = info["repo"]
            if payload.get("fork") or payload.get("archived"):
                continue
            stars = payload.get("stargazers_count") or 0
            scores = group_scores(module, info["context"])
            if not scores:
                continue
            best = max(scores, key=lambda g: scores[g])
            floor = floors.get(best, 30)
            if stars < floor:
                continue
            items.append({"kind": "github", "group": best, "repo": payload})
        out = CACHE / f"{module}_pool_awesome.json"
        out.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{module}] 写入 {len(items)} 条候选 → {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
