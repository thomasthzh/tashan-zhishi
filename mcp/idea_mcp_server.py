#!/usr/bin/env python3
"""Standard Read-Only MCP Server for 「他山之石」(https://idea.thomasthzh.top/).

Supports:
  - Streamable HTTP transport (POST/GET/DELETE /mcp + GET /.well-known/mcp.json)
  - Stdio transport (--stdio)

Data Sources (auto-discovered in order):
  1. Explicit --catalog path or IDEA_CATALOG_PATH env var (file or data dir)
  2. Local repository sharded catalog: data/meta.json + data/shards/*.json
  3. Local repository single file: data/catalog.json

Read-only, zero external Python dependencies (pure stdlib).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SERVER_NAME = "tashan-zhishi-mcp"
SERVER_VERSION = "1.1.0"
PROTOCOL_VERSION = "2025-03-26"
SUPPORTED_PROTOCOLS = {"2025-03-26", "2024-11-05"}
SITE_ORIGIN = "https://idea.thomasthzh.top"

SHARD_VIEWS = {
    "agents": "agent_profile",
    "learning": "learning_profile",
    "xhh": "xhh_source",
    "ui-motion": "ui_motion_profile",
    "web-cases": "web_case_profile",
    "secops": "secops_profile",
    "awesome": "awesome_profile",
    "software-craft": "software_craft_profile",
    "aigc": "aigc_profile",
    "games": "game_profile",
    "jiahao-craft": "jiahao_craft_profile",
}

# Exact parity with src/core.js (15 public modules)
PUBLIC_MODULES: dict[str, dict[str, Any]] = {
    "authors": {
        "title": "01 开发者",
        "desc": "值得关注与研究的开发者、独立创作者与技术工作室。",
        "filters": [
            ["all", "全部作者"], ["chinese", "中文圈"], ["ai", "AI 实践"],
            ["bilibili", "B 站作者"], ["multi", "多个作品"], ["latest", "最近发现"],
        ],
    },
    "software": {
        "title": "02 作品与仓库",
        "desc": "独立产品、实用程序、学习资料与开源仓库总索引。",
        "filters": [
            ["all", "全部作品"], ["repo", "有源码"], ["open", "已核实开源"],
            ["vibe", "Vibe 编程"], ["new", "最近发现与更新"],
        ],
    },
    "agents": {
        "title": "03 Agent 专题",
        "desc": "AI Agent 执行框架、创作工作室与自动化平台。",
        "filters": [
            ["all", "全部 Agent"], ["media", "图片与视频"], ["studio", "类似 MiniMax Design"],
            ["strong", "优先看"], ["selfhost", "可自托管"], ["通用执行", "通用执行"],
            ["业务自动化", "业务自动化"], ["运行平台", "运行平台"], ["开发框架", "开发框架"],
            ["邻近方向", "邻近方向"],
        ],
    },
    "learning": {
        "title": "04 学习资料",
        "desc": "体系化计算机与系统工程学习资料、官方文档、标准规范与深度技术文章。",
        "filters": [
            ["all", "全部资料"], ["体系结构与硬件", "体系结构与硬件"], ["网络与协议", "网络与协议"],
            ["安全与攻防", "安全与攻防"], ["编程语言与编译", "编程语言与编译"], ["系统与内核", "系统与内核"],
            ["软件工程", "软件工程"], ["算法与数据结构", "算法与数据结构"], ["数据库与分布式", "数据库与分布式"],
            ["编码与解码", "编码与解码"], ["Agent 与智能体", "Agent 与智能体"], ["知识体系与课程", "知识体系与课程"],
            ["new", "最近发现"],
        ],
    },
    "xhh": {
        "title": "05 小黑盒来源",
        "desc": "从小黑盒收藏与博主推荐中精选的开源项目。",
        "filters": [
            ["all", "全部来源"], ["favourite", "我的收藏"], ["blogger", "博主推荐"],
            ["体系结构与硬件", "体系结构与硬件"], ["网络与协议", "网络与协议"], ["安全与攻防", "安全与攻防"],
            ["编程语言与编译", "编程语言与编译"], ["系统与内核", "系统与内核"], ["软件工程", "软件工程"],
            ["算法与数据结构", "算法与数据结构"], ["数据库与分布式", "数据库与分布式"], ["编码与解码", "编码与解码"],
            ["Agent 与智能体", "Agent 与智能体"], ["知识体系与课程", "知识体系与课程"], ["new", "最近发现"],
        ],
    },
    "signals": {
        "title": "06 信息差平准",
        "desc": "高频更新的 AI 资讯源、官方发布源、价格雷达与社区热榜。",
        "filters": [
            ["all", "全部信源"], ["fast", "每日以上"], ["zh", "中文源"], ["feed", "有订阅源"],
            ["AI 日报 / 聚合", "AI 日报"], ["官方发布源", "官方发布"], ["价格 / 成本情报", "价格情报"],
            ["基础设施 / 价格雷达", "基础设施雷达"], ["工具目录 / 排行", "工具目录"],
            ["社区 / 热榜", "社区热榜"], ["模型发布 / Changelog", "模型 Changelog"], ["优惠 / 折扣情报", "优惠情报"],
            ["漏洞 / 安全情报", "漏洞安全"], ["论文 / 研究速递", "论文速递"], ["榜单 / 评测", "榜单评测"],
            ["数据集 / 模型库", "数据集模型库"], ["域名 / 证书情报", "域名证书"],
        ],
    },
    "ui-motion": {
        "title": "07 UI与动效学习",
        "desc": "动效引擎、无样式组件、交互范本与设计系统学习索引。",
        "filters": [
            ["all", "全部收录"], ["strong", "优先精读"], ["交互案例与灵感", "交互案例与灵感"],
            ["动效库与引擎", "动效库与引擎"], ["组件与微交互", "组件与微交互"],
            ["系统教程与指南", "系统教程与指南"], ["设计系统与工具", "设计系统与工具"], ["open", "开源可学源码"],
        ],
    },
    "web-cases": {
        "title": "08 成熟网站设计案例",
        "desc": "现代商业产品官网、SaaS 管理台、AI 网关与经营模式拆解。",
        "filters": [
            ["all", "全部案例"], ["strong", "标杆必读"], ["审美", "审美"], ["交互", "交互"],
            ["管理", "管理"], ["布局", "布局"], ["AI API中转与算力网关", "AI中转与网关"],
            ["SaaS管理后台与控制台", "SaaS管理台"], ["前卫官网与营销着陆页", "前卫官网"],
            ["开源设计系统与后台模板", "开源模板/组件"], ["成熟商业产品与经营模式", "商业产品与经营"],
            ["开发者平台与文档站", "开发者平台"], ["open", "开源可学源码"],
        ],
    },
    "secops": {
        "title": "09 网络安全与运维",
        "desc": "WAF、Bot 流量识别、监控告警、安全审计、零信任与运维面板。",
        "filters": [
            ["all", "全部收录"], ["strong", "标杆必读"], ["WAF与边缘防护", "WAF与防护"],
            ["流量分析与Bot识别", "流量与Bot"], ["监控告警与可观测", "监控可观测"],
            ["漏洞扫描与安全审计", "安全审计"], ["服务器与容器运维", "运维面板"],
            ["零信任与身份安全", "零信任IAM"], ["open", "开源可学源码"],
        ],
    },
    "awesome": {
        "title": "10 Awesome 精选",
        "desc": "全球社区人工审核、高信噪比、持续维护的 Awesome 知识图谱。",
        "filters": [
            ["all", "全部清单"], ["strong", "镇馆必藏"], ["编程语言与系统", "语言与系统"],
            ["AI与大模型", "AI与大模型"], ["前端与设计交互", "前端与设计"],
            ["后端与架构数据", "后端与架构"], ["安全运维与云原生", "安全与运维"],
            ["工具效率与独立开发", "效率与独立开发"],
        ],
    },
    "software-craft": {
        "title": "11 成熟软件设计",
        "desc": "桌面端、移动端与跨端旗舰软件的 UI/设计/功能/管理/架构五维解剖。",
        "filters": [
            ["all", "全部软件"], ["strong", "殿堂标杆"], ["UI", "UI"], ["设计", "设计"],
            ["功能", "功能"], ["管理", "管理"], ["前后端设计", "前后端设计"],
            ["桌面效率与开发工具", "开发与效率"], ["创意影音与设计软件", "创意与影音"],
            ["笔记协作与知识软件", "笔记与协作"], ["系统工具与终端网络", "系统与终端"],
            ["移动与跨端旗舰应用", "移动与跨端"], ["open", "开源可学源码"],
        ],
    },
    "jiahao-craft": {
        "title": "12 炫酷嘉豪交互设计",
        "desc": "WebGL/WebGPU Shader 渲染、物理微交互、CSS/矢量动效、标杆创意官网与音画实验。",
        "filters": [
            ["all", "全部精选"], ["strong", "嘉豪必看"], ["WebGL与Shader渲染", "WebGL与Shader"],
            ["微交互与物理动效", "微交互与物理"], ["CSS与矢量动效", "CSS与矢量"],
            ["标杆创意官网", "标杆官网"], ["空间与音画实验", "空间与音画"],
            ["创意组件与游乐场", "创意组件"], ["open", "开源可学源码"],
        ],
    },
    "aigc": {
        "title": "13 AIGC 创作",
        "desc": "AI 图像生成、短视频与影视创作、语音合成/克隆、字幕剪辑与成本平衡实践。",
        "filters": [
            ["all", "全部收录"], ["strong", "优先看"], ["new", "最近发现"],
            ["AI 图片生成", "图片生成"], ["短视频创作", "短视频"], ["电影与影视创作", "电影影视"],
            ["字幕与转写", "字幕转写"], ["剪辑与自动成片", "剪辑成片"], ["配音与语音合成", "配音合成"],
            ["语音克隆", "语音克隆"], ["图生视频", "图生视频"], ["成本与开支平衡", "成本平衡"],
            ["稳定输出策略", "稳定输出"], ["真人质感", "真人质感"],
            ["低成本高质量视频生成", "低价高质量视频"], ["Skill 与 Agent Harness", "Skill 与 Harness"],
            ["open", "开源可学源码"],
        ],
    },
    "games": {
        "title": "14 游戏开发",
        "desc": "游戏引擎、教程路线、美术资产、玩法关卡、模组插件、性能优化与 AI 游戏开发。",
        "filters": [
            ["all", "全部收录"], ["strong", "优先看"], ["new", "最近发现"],
            ["工具与引擎", "工具与引擎"], ["教程与路线", "教程路线"], ["美术资产", "美术资产"],
            ["玩法与关卡", "玩法关卡"], ["模组与插件", "模组插件"], ["性能与优化", "性能优化"],
            ["发行与商业化", "发行与商业化"], ["AI 与游戏开发", "AI 与游戏"], ["open", "开源可学源码"],
        ],
    },
    "competitors": {
        "title": "15 竞品网站",
        "desc": "同领域开发者发现、AI 工具导航、开源榜单与设计灵感站点观察。",
        "filters": [
            ["all", "全部竞品"], ["new", "最近发现"], ["zh", "中文站"], ["en", "英文站"],
            ["already", "本站已收录"], ["unverified", "未实访"],
            ["AI 工具目录（海外）", "海外 AI 目录"], ["AI 工具导航（中文）", "中文 AI 导航"],
            ["AI 榜单与对比", "AI 榜单"], ["GitHub 与开源发现", "GitHub 与开源"],
            ["产品发布与发现", "产品发布"], ["清单聚合与导航", "清单聚合"],
            ["设计灵感与案例库", "设计灵感"], ["中文社区与独立开发", "中文社区"],
        ],
    },
}


def norm_url(value: Any) -> str:
    if not value:
        return ""
    s = str(value).strip().lower()
    if not re.match(r"^https?://", s):
        return ""
    return re.sub(r"^https?://(www\.)?", "", s).rstrip("/")


def flatten_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj.lower()
    if isinstance(obj, list):
        return " ".join(flatten_text(x) for x in obj)
    if isinstance(obj, dict):
        return " ".join(flatten_text(v) for v in obj.values())
    return ""


def discover_catalog_source(explicit_path: str | None = None) -> tuple[str, Path]:
    """Return ('file', catalog.json) or ('shards', data_dir)."""
    repo_data = Path(__file__).resolve().parent.parent / "data"
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path = os.environ.get("IDEA_CATALOG_PATH")
    if env_path:
        candidates.append(Path(env_path))
    candidates.append(repo_data / "catalog.json")
    candidates.append(repo_data)

    for cand in candidates:
        if cand.is_file():
            return ("file", cand)
        if cand.is_dir():
            if (cand / "meta.json").is_file() and (cand / "shards").is_dir():
                return ("shards", cand)
            if (cand / "catalog.json").is_file():
                return ("file", cand / "catalog.json")

    raise FileNotFoundError("Cannot locate public catalog (data/meta.json + data/shards/ or catalog.json)")


def load_catalog_source(kind: str, path: Path) -> tuple[dict[str, Any], float]:
    if kind == "file":
        return json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime

    meta_p = path / "meta.json"
    shards_dir = path / "shards"
    mtimes = [meta_p.stat().st_mtime]
    raw = json.loads(meta_p.read_text(encoding="utf-8"))

    def read_shard(name: str, key: str) -> list[dict[str, Any]]:
        sp = shards_dir / name
        if not sp.is_file():
            return []
        mtimes.append(sp.stat().st_mtime)
        return json.loads(sp.read_text(encoding="utf-8")).get(key, [])

    raw["authors"] = read_shard("authors.json", "authors")
    raw["signals"] = read_shard("signals.json", "signals")
    raw["competitors"] = read_shard("competitors.json", "competitors")

    seen: set[str] = set()
    software: list[dict[str, Any]] = []
    for name in ["software-misc.json"] + [f"software-{v}.json" for v in SHARD_VIEWS]:
        for item in read_shard(name, "software"):
            iid = str(item.get("id") or "")
            if iid and iid in seen:
                continue
            if iid:
                seen.add(iid)
            software.append(item)
    raw["software"] = software
    return raw, max(mtimes)


class PublicCatalogStore:
    """Thread-safe, auto-reloading in-memory index of the public catalog."""

    def __init__(self, explicit_path: str | None = None, check_interval: float = 45.0):
        self.explicit_path = explicit_path
        self.check_interval = check_interval
        self._lock = threading.RLock()
        self._last_check = 0.0
        self._loaded_path: Path | None = None
        self._loaded_mtime: float = 0.0

        self.data: dict[str, Any] = {}
        self.authors: list[dict[str, Any]] = []
        self.software: list[dict[str, Any]] = []
        self.signals: list[dict[str, Any]] = []
        self.competitors: list[dict[str, Any]] = []
        self.by_id: dict[str, tuple[str, dict[str, Any]]] = {}
        self.by_url: dict[str, tuple[str, dict[str, Any]]] = {}
        self.search_index: dict[str, str] = {}
        self._reload_if_needed(force=True)

    def _reload_if_needed(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._last_check) < self.check_interval:
            return
        with self._lock:
            now = time.monotonic()
            if not force and (now - self._last_check) < self.check_interval:
                return
            self._last_check = now
            kind, path = discover_catalog_source(self.explicit_path)
            if kind == "file":
                mtime = path.stat().st_mtime
            else:
                mfiles = [path / "meta.json"] + list((path / "shards").glob("*.json"))
                mtime = max(p.stat().st_mtime for p in mfiles if p.is_file())
            if self._loaded_path == path and self._loaded_mtime == mtime:
                return

            raw, mtime = load_catalog_source(kind, path)
            authors = raw.get("authors", [])
            software = raw.get("software", [])
            signals = raw.get("signals", [])
            competitors = raw.get("competitors", [])

            by_id: dict[str, tuple[str, dict[str, Any]]] = {}
            by_url: dict[str, tuple[str, dict[str, Any]]] = {}
            s_idx: dict[str, str] = {}

            for rkind, rows in (
                ("authors", authors),
                ("software", software),
                ("signals", signals),
                ("competitors", competitors),
            ):
                for item in rows:
                    iid = str(item.get("id") or "")
                    if iid:
                        by_id[iid] = (rkind, item)
                        s_idx[iid] = flatten_text(item)
                    for k in ("url", "repo", "homepage"):
                        nu = norm_url(item.get(k))
                        if nu and nu not in by_url:
                            by_url[nu] = (rkind, item)

            self.data = raw
            self.authors = authors
            self.software = software
            self.signals = signals
            self.competitors = competitors
            self.by_id = by_id
            self.by_url = by_url
            self.search_index = s_idx
            self._loaded_path = path
            self._loaded_mtime = mtime

    def matches(self, x: dict[str, Any], view: str, f: str) -> bool:
        latest = self.data.get("latest_round")
        latest_au = self.data.get("latest_author_round", latest)
        if view == "authors":
            return (
                f == "all"
                or (f == "chinese" and bool(x.get("chinese")))
                or (f == "ai" and bool(x.get("ai")))
                or (f == "bilibili" and bool(x.get("bilibili_url")))
                or (f == "multi" and bool(x.get("multi")))
                or (f == "latest" and x.get("round") == latest_au)
            )
        if view == "software":
            return (
                f == "all"
                or (f == "repo" and bool(x.get("repo")))
                or (f == "open" and x.get("openness") == "开源")
                or (f == "vibe" and bool(x.get("vibe_coded")))
                or (f == "new" and (x.get("round") == latest or x.get("updated_round") == latest))
            )
        if view == "agents":
            ap = x.get("agent_profile")
            return bool(ap) and (
                f == "all"
                or (f == "media" and bool(ap.get("media")))
                or (f == "studio" and bool(ap.get("studio")))
                or (f == "strong" and ap.get("fit") == "优先看")
                or (f == "selfhost" and bool(ap.get("self_host")))
                or f == ap.get("group")
            )
        if view == "learning":
            lp = x.get("learning_profile")
            return bool(lp) and (
                f == "all"
                or (f == "new" and (x.get("round") == latest or x.get("updated_round") == latest))
                or f == lp.get("group")
            )
        if view == "xhh":
            xs = x.get("xhh_source")
            lp = x.get("learning_profile") or {}
            return bool(xs) and (
                f == "all"
                or (f == "favourite" and xs.get("from_favourite") is True)
                or (f == "blogger" and xs.get("from_favourite") is not True)
                or (f == "new" and (x.get("round") == latest or x.get("updated_round") == latest))
                or f == lp.get("group")
            )
        if view == "signals":
            return (
                f == "all"
                or (f == "fast" and x.get("cadence") in ("小时级", "每日多次", "每日"))
                or (f == "zh" and x.get("language") == "中文")
                or (f == "feed" and bool(x.get("feed_url")))
                or f == x.get("kind")
            )
        if view == "ui-motion":
            up = x.get("ui_motion_profile")
            return bool(up) and (
                f == "all"
                or (f == "strong" and up.get("fit") == "优先精读")
                or (f == "open" and x.get("openness") == "开源")
                or f == up.get("group")
            )
        if view == "web-cases":
            wp = x.get("web_case_profile")
            return bool(wp) and (
                f == "all"
                or (f == "strong" and wp.get("fit") == "标杆必读")
                or (f == "open" and x.get("openness") == "开源")
                or (f in ("审美", "交互", "管理", "布局") and f in (wp.get("dimensions") or []))
                or f == wp.get("group")
            )
        if view == "secops":
            sp = x.get("secops_profile")
            return bool(sp) and (
                f == "all"
                or (f == "strong" and sp.get("fit") == "标杆必读")
                or (f == "open" and x.get("openness") == "开源")
                or f == sp.get("group")
            )
        if view == "awesome":
            aw = x.get("awesome_profile")
            return bool(aw) and (
                f == "all"
                or (f == "strong" and aw.get("fit") == "镇馆必藏")
                or f == aw.get("group")
            )
        if view == "software-craft":
            sc = x.get("software_craft_profile")
            return bool(sc) and (
                f == "all"
                or (f == "strong" and sc.get("fit") == "殿堂标杆")
                or (f == "open" and x.get("openness") == "开源")
                or (f in ("UI", "设计", "功能", "管理", "前后端设计") and f in (sc.get("dimensions") or []))
                or f == sc.get("group")
            )
        if view == "jiahao-craft":
            jh = x.get("jiahao_craft_profile")
            return bool(jh) and (
                f == "all"
                or (f == "strong" and jh.get("fit") == "嘉豪必看")
                or (f == "open" and x.get("openness") == "开源")
                or f == jh.get("group")
            )
        if view == "aigc":
            ag = x.get("aigc_profile")
            return bool(ag) and (
                f == "all"
                or (f == "strong" and ag.get("fit") == "优先看")
                or (f == "open" and x.get("openness") == "开源")
                or (f == "new" and (x.get("round") == latest or x.get("updated_round") == latest))
                or f == ag.get("group")
            )
        if view == "games":
            gp = x.get("game_profile")
            return bool(gp) and (
                f == "all"
                or (f == "strong" and gp.get("fit") == "优先看")
                or (f == "open" and x.get("openness") == "开源")
                or (f == "new" and (x.get("round") == latest or x.get("updated_round") == latest))
                or f == gp.get("group")
            )
        if view == "competitors":
            return (
                f == "all"
                or (f == "new" and x.get("round") == latest)
                or (f == "zh" and x.get("language") == "中文")
                or (f == "en" and x.get("language") == "英文")
                or (f == "already" and bool(x.get("already_in_catalog")))
                or (f == "unverified" and x.get("verified_level") == "未实访")
                or f == x.get("kind")
            )
        return False

    def _source_for_view(self, view: str) -> list[dict[str, Any]]:
        if view == "authors":
            return self.authors
        if view == "signals":
            return self.signals
        if view == "competitors":
            return self.competitors
        return self.software

    def _sort_key(self, item: dict[str, Any], view: str, filt: str, sort: str) -> Any:
        name = str(item.get("name") or "").lower()
        date_k = str(item.get("verified_date") or item.get("latest_at") or "")
        if sort == "name":
            return (name,)
        if sort == "stars":
            return (-(item.get("stars") or 0), name)
        if sort == "newest":
            return (-(item.get("updated_round") or item.get("round") or 0), tuple(-ord(c) for c in date_k), name)
        if sort == "oldest":
            return (item.get("round") or item.get("updated_round") or 0, date_k, name)
        if view == "agents":
            ap = item.get("agent_profile") or {}
            if filt == "studio" and isinstance(ap.get("studio"), dict):
                return (ap["studio"].get("rank", 100), name)
            return (ap.get("priority", 100), name)
        if view == "signals":
            return (-(item.get("active_days_30d") or 0), name)
        if view == "competitors":
            return (item.get("priority", 100), name)
        profile_map = {
            "learning": "learning_profile",
            "xhh": "learning_profile",
            "ui-motion": "ui_motion_profile",
            "web-cases": "web_case_profile",
            "secops": "secops_profile",
            "awesome": "awesome_profile",
            "software-craft": "software_craft_profile",
            "jiahao-craft": "jiahao_craft_profile",
            "aigc": "aigc_profile",
            "games": "game_profile",
        }
        pk = profile_map.get(view)
        if pk:
            prof = item.get(pk) or {}
            return (prof.get("priority", 100), name)
        return (item.get("rank", 80), name)

    def summarize_item(self, item: dict[str, Any], view: str) -> dict[str, Any]:
        iid = item.get("id", "")
        route_view = view if view in PUBLIC_MODULES else (
            "authors" if iid.startswith("author-") else (
                "signals" if iid.startswith("signal-") else (
                    "competitors" if iid.startswith("competitor-") else "software"
                )
            )
        )
        out: dict[str, Any] = {
            "id": iid,
            "name": item.get("name", ""),
            "url": item.get("url", ""),
            "site_link": f"{SITE_ORIGIN}/#{route_view}?detail={urllib.parse.quote(str(iid))}",
        }
        for field in ("repo", "author", "category", "kind", "license", "openness", "cadence", "verified_date", "stars"):
            if item.get(field) not in (None, ""):
                out[field] = item[field]
        desc = item.get("description") or item.get("reason") or item.get("note") or ""
        if desc:
            out["description"] = str(desc)[:280]

        for pk in (
            "jiahao_craft_profile", "software_craft_profile", "web_case_profile",
            "ui_motion_profile", "secops_profile", "awesome_profile",
            "aigc_profile", "game_profile", "agent_profile", "learning_profile",
        ):
            prof = item.get(pk)
            if isinstance(prof, dict):
                out[pk.replace("_profile", "")] = {
                    k: prof[k] for k in ("group", "fit", "kind", "highlight", "stack", "platform") if k in prof
                }
                break
        return out

    def get_overview(self) -> dict[str, Any]:
        self._reload_if_needed()
        modules = []
        for key, meta in PUBLIC_MODULES.items():
            if key == "authors":
                n = len(self.authors)
            elif key == "software":
                n = len(self.software)
            elif key == "signals":
                n = len(self.signals)
            elif key == "competitors":
                n = len(self.competitors)
            else:
                n = sum(1 for x in self.software if self.matches(x, key, "all"))
            modules.append({
                "view": key,
                "title": meta["title"],
                "description": meta["desc"],
                "count": n,
                "url": f"{SITE_ORIGIN}/#{key}",
            })
        return {
            "site": SITE_ORIGIN,
            "title": self.data.get("title", "他山之石，可以攻玉 · 开发者与作品收藏册"),
            "updated": self.data.get("updated"),
            "latest_round": self.data.get("latest_round"),
            "total_public_entries": len(self.authors) + len(self.software) + len(self.signals) + len(self.competitors),
            "modules": modules,
            "counts_summary": {
                "authors": len(self.authors),
                "software": len(self.software),
                "signals": len(self.signals),
                "competitors": len(self.competitors),
            },
        }

    def list_filters(self, view: str) -> dict[str, Any]:
        self._reload_if_needed()
        if view not in PUBLIC_MODULES:
            raise ValueError(f"Unknown public module '{view}'. Valid modules: {', '.join(PUBLIC_MODULES)}")
        src = self._source_for_view(view)
        facets = []
        for fval, label in PUBLIC_MODULES[view]["filters"]:
            cnt = sum(1 for x in src if self.matches(x, view, fval))
            facets.append({"filter": fval, "label": label, "count": cnt})
        return {
            "view": view,
            "title": PUBLIC_MODULES[view]["title"],
            "description": PUBLIC_MODULES[view]["desc"],
            "filters": facets,
        }

    def search(
        self,
        view: str = "all",
        query: str = "",
        filt: str = "all",
        sort: str = "newest",
        limit: int = 15,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._reload_if_needed()
        v = (view or "all").strip().lower()
        if v != "all" and v not in PUBLIC_MODULES:
            raise ValueError(f"Unknown module '{v}'. Valid: all, {', '.join(PUBLIC_MODULES)}")
        limit = max(1, min(50, int(limit or 15)))
        offset = max(0, int(offset or 0))
        terms = [t for t in str(query or "").strip().lower().split() if t]

        if v == "all":
            matched: list[tuple[str, dict[str, Any]]] = []
            for kind, rows in (
                ("authors", self.authors),
                ("software", self.software),
                ("signals", self.signals),
                ("competitors", self.competitors),
            ):
                for item in rows:
                    blob = self.search_index.get(item.get("id", ""), "")
                    if all(t in blob for t in terms):
                        matched.append((kind, item))
            if sort == "name":
                matched.sort(key=lambda pair: str(pair[1].get("name") or "").lower())
            elif sort == "stars":
                matched.sort(key=lambda pair: (-(pair[1].get("stars") or 0), str(pair[1].get("name") or "").lower()))
            elif sort == "newest":
                matched.sort(key=lambda pair: (-(pair[1].get("updated_round") or pair[1].get("round") or 0), str(pair[1].get("name") or "").lower()))
            else:
                matched.sort(key=lambda pair: (pair[1].get("rank", 80), str(pair[1].get("name") or "").lower()))
            total = len(matched)
            page = matched[offset : offset + limit]
            return {
                "view": "all",
                "query": query,
                "total": total,
                "offset": offset,
                "limit": limit,
                "items": [self.summarize_item(it, k) for k, it in page],
            }

        src = self._source_for_view(v)
        rows = [
            x for x in src
            if self.matches(x, v, filt or "all")
            and all(t in self.search_index.get(x.get("id", ""), "") for t in terms)
        ]
        rows.sort(key=lambda x: self._sort_key(x, v, filt or "all", sort or "recommended"))
        total = len(rows)
        page = rows[offset : offset + limit]
        return {
            "view": v,
            "filter": filt or "all",
            "query": query,
            "sort": sort or "recommended",
            "total": total,
            "offset": offset,
            "limit": limit,
            "items": [self.summarize_item(x, v) for x in page],
        }

    def get_detail(self, item_id: str = "", url: str = "") -> dict[str, Any]:
        self._reload_if_needed()
        raw_id = str(item_id or "").strip()
        raw_url = str(url or "").strip()
        hit = None
        if raw_id and raw_id in self.by_id:
            hit = self.by_id[raw_id]
        elif raw_url:
            nu = norm_url(raw_url)
            if nu in self.by_url:
                hit = self.by_url[nu]
        if not hit:
            raise KeyError(f"Public item not found for id='{raw_id}' url='{raw_url}'")
        kind, item = hit
        return {
            "kind": kind,
            "site_link": f"{SITE_ORIGIN}/#{kind}?detail={urllib.parse.quote(str(item.get('id', '')))}",
            "item": item,
        }

    def get_latest(self, view: str = "all", limit: int = 20) -> dict[str, Any]:
        self._reload_if_needed()
        v = (view or "all").strip().lower()
        limit = max(1, min(50, int(limit or 20)))
        latest = self.data.get("latest_round")
        if v == "all":
            res = []
            for kind, rows in (
                ("authors", self.authors),
                ("software", self.software),
                ("signals", self.signals),
                ("competitors", self.competitors),
            ):
                for x in rows:
                    if x.get("round") == latest or x.get("updated_round") == latest:
                        res.append((kind, x))
            return {
                "latest_round": latest,
                "updated": self.data.get("updated"),
                "total": len(res),
                "items": [self.summarize_item(x, k) for k, x in res[:limit]],
            }
        if v not in PUBLIC_MODULES:
            raise ValueError(f"Unknown module '{v}'")
        src = self._source_for_view(v)
        rows = [
            x for x in src
            if self.matches(x, v, "all") and (x.get("round") == latest or x.get("updated_round") == latest)
        ]
        return {
            "view": v,
            "latest_round": latest,
            "updated": self.data.get("updated"),
            "total": len(rows),
            "items": [self.summarize_item(x, v) for x in rows[:limit]],
        }


TOOLS_SCHEMA = [
    {
        "name": "get_catalog_overview",
        "description": "Get an overview of the 他山之石 public catalog including update date, latest round, and entry counts across all 15 public modules.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "search_catalog",
        "description": "Search and filter public developers, open-source software, AI agents, learning resources, signals, AIGC, game dev, and craft showcases.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {
                    "type": "string",
                    "description": "Public module: 'all' or one of: " + ", ".join(PUBLIC_MODULES.keys()),
                    "default": "all",
                },
                "query": {"type": "string", "description": "Space-separated search keywords.", "default": ""},
                "filter": {"type": "string", "description": "Optional facet filter key.", "default": "all"},
                "sort": {"type": "string", "enum": ["newest", "oldest", "name", "recommended", "stars"], "default": "newest"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 15},
                "offset": {"type": "integer", "minimum": 0, "default": 0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_item_detail",
        "description": "Fetch the complete public dossier for a specific item by its catalog id or exact URL.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Catalog item ID (e.g. 'product-14389', 'author-12')."},
                "url": {"type": "string", "description": "Exact item URL (optional alternative to id)."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_module_filters",
        "description": "List all available facet filters and live entry counts for one of the 15 public modules.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {
                    "type": "string",
                    "enum": list(PUBLIC_MODULES.keys()),
                    "description": "Public module identifier.",
                }
            },
            "required": ["view"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_latest_additions",
        "description": "Get the newest public developers, works, or resources added or updated in the latest catalog round.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "default": "all", "description": "'all' or any public module key."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "additionalProperties": False,
        },
    },
]

PROMPTS_LIST = [
    {
        "name": "explore_topic",
        "description": "Research a technical or design topic across the 15 public modules.",
        "arguments": [{"name": "topic", "description": "Topic or keyword to explore (e.g. WebGPU, Rust, Agent, AIGC).", "required": True}],
    },
    {
        "name": "find_benchmarks",
        "description": "Find top benchmark products, interactive sites, or software teardowns in a specific module.",
        "arguments": [{"name": "module", "description": "Public module (e.g. jiahao-craft, web-cases, software-craft, ui-motion).", "required": True}],
    },
]


class MCPDispatcher:
    def __init__(self, store: PublicCatalogStore):
        self.store = store

    def handle_message(self, msg: Any) -> dict[str, Any] | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return self._err(None, -32600, "Invalid JSON-RPC 2.0 request")
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if mid is None and isinstance(method, str) and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                req_ver = params.get("protocolVersion")
                ver = req_ver if req_ver in SUPPORTED_PROTOCOLS else PROTOCOL_VERSION
                return self._ok(mid, {
                    "protocolVersion": ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    "instructions": (
                        "Public read-only MCP server for 他山之石 (https://idea.thomasthzh.top/). "
                        "Covers all 15 public modules."
                    ),
                })
            if method == "ping":
                return self._ok(mid, {})
            if method == "tools/list":
                return self._ok(mid, {"tools": TOOLS_SCHEMA})
            if method == "tools/call":
                return self._ok(mid, self._call_tool(params))
            if method == "resources/list":
                resources = [
                    {
                        "uri": "idea://overview",
                        "name": "Catalog Overview",
                        "description": "Summary of all 15 public modules and entry counts",
                        "mimeType": "application/json",
                    }
                ]
                for key, meta in PUBLIC_MODULES.items():
                    resources.append({
                        "uri": f"idea://module/{key}",
                        "name": meta["title"],
                        "description": meta["desc"],
                        "mimeType": "application/json",
                    })
                return self._ok(mid, {"resources": resources})
            if method == "resources/templates/list":
                return self._ok(mid, {
                    "resourceTemplates": [
                        {
                            "uriTemplate": "idea://module/{view}",
                            "name": "Public Module Snapshot",
                            "description": "Top curated items and filters for any public module.",
                            "mimeType": "application/json",
                        },
                        {
                            "uriTemplate": "idea://item/{id}",
                            "name": "Public Item Dossier",
                            "description": "Full JSON dossier for a public item ID.",
                            "mimeType": "application/json",
                        },
                    ]
                })
            if method == "resources/read":
                return self._ok(mid, self._read_resource(params))
            if method == "prompts/list":
                return self._ok(mid, {"prompts": PROMPTS_LIST})
            if method == "prompts/get":
                return self._ok(mid, self._get_prompt(params))
            return self._err(mid, -32601, f"Method not found: {method}")
        except (ValueError, KeyError) as exc:
            return self._err(mid, -32602, str(exc))
        except Exception as exc:
            return self._err(mid, -32603, f"Internal error: {exc}")

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if name == "get_catalog_overview":
                res = self.store.get_overview()
            elif name == "search_catalog":
                res = self.store.search(
                    view=args.get("view", "all"),
                    query=args.get("query", ""),
                    filt=args.get("filter", "all"),
                    sort=args.get("sort", "recommended"),
                    limit=args.get("limit", 15),
                    offset=args.get("offset", 0),
                )
            elif name == "get_item_detail":
                res = self.store.get_detail(item_id=args.get("id", ""), url=args.get("url", ""))
            elif name == "list_module_filters":
                res = self.store.list_filters(view=args.get("view", ""))
            elif name == "get_latest_additions":
                res = self.store.get_latest(view=args.get("view", "all"), limit=args.get("limit", 20))
            else:
                return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
            return {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}],
                "structuredContent": res,
                "isError": False,
            }
        except (ValueError, KeyError) as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}

    def _read_resource(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if uri == "idea://overview":
            payload = self.store.get_overview()
        elif uri.startswith("idea://module/"):
            view = uri[len("idea://module/") :].strip("/")
            payload = {
                "filters": self.store.list_filters(view),
                "top_items": self.store.search(view=view, limit=25),
            }
        elif uri.startswith("idea://item/"):
            iid = uri[len("idea://item/") :].strip("/")
            payload = self.store.get_detail(item_id=iid)
        else:
            raise ValueError(f"Unknown resource URI: {uri}")
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(payload, ensure_ascii=False, indent=2),
                }
            ]
        }

    def _get_prompt(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "explore_topic":
            topic = str(args.get("topic") or "").strip() or "WebGL"
            return {
                "description": f"Explore '{topic}' in 他山之石",
                "messages": [{
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": f"Use search_catalog and get_item_detail to survey the best developers, open-source projects, and learning resources related to '{topic}', then summarize key takeaways with links.",
                    },
                }],
            }
        if name == "find_benchmarks":
            mod = str(args.get("module") or "jiahao-craft").strip()
            return {
                "description": f"Top benchmarks in module '{mod}'",
                "messages": [{
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": f"Call list_module_filters(view='{mod}') and search_catalog(view='{mod}', filter='strong', limit=15) to present the top benchmark entries with their highlights and URLs.",
                    },
                }],
            }
        raise ValueError(f"Unknown prompt: {name}")

    @staticmethod
    def _ok(mid: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def make_http_handler(dispatcher: MCPDispatcher):
    class MCPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[tashan-zhishi-mcp] {self.address_string()} - {fmt % args}\n")

        def _cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept, MCP-Protocol-Version, Mcp-Session-Id")
            self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id, MCP-Protocol-Version")

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_DELETE(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
            if path in ("/mcp", "/.well-known/mcp.json", "/health"):
                ov = dispatcher.store.get_overview()
                self._send_json(HTTPStatus.OK, {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                    "protocolVersion": PROTOCOL_VERSION,
                    "transport": "streamable-http",
                    "endpoint": f"{SITE_ORIGIN}/mcp",
                    "publicOnly": True,
                    "updated": ov["updated"],
                    "totalPublicEntries": ov["total_public_entries"],
                    "tools": [t["name"] for t in TOOLS_SCHEMA],
                })
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not Found"})

        def do_HEAD(self) -> None:
            self.send_response(HTTPStatus.OK)
            self._cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self) -> None:
            path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
            if path != "/mcp":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not Found"})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > 262144:
                    self._send_json(HTTPStatus.BAD_REQUEST, dispatcher._err(None, -32600, "Invalid Content-Length"))
                    return
                raw = self.rfile.read(length).decode("utf-8")
                payload = json.loads(raw)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, dispatcher._err(None, -32700, f"Parse error: {exc}"))
                return

            if isinstance(payload, list):
                if not payload:
                    self._send_json(HTTPStatus.BAD_REQUEST, dispatcher._err(None, -32600, "Empty batch"))
                    return
                responses = [r for r in (dispatcher.handle_message(m) for m in payload) if r is not None]
                if not responses:
                    self.send_response(HTTPStatus.ACCEPTED)
                    self._cors_headers()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(HTTPStatus.OK, responses)
                return

            resp = dispatcher.handle_message(payload)
            if resp is None:
                self.send_response(HTTPStatus.ACCEPTED)
                self._cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send_json(HTTPStatus.OK, resp)

    return MCPHandler


def run_stdio(dispatcher: MCPDispatcher) -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except Exception as exc:
            sys.stdout.write(json.dumps(dispatcher._err(None, -32700, f"Parse error: {exc}"), ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        resp = dispatcher.handle_message(payload)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdio", action="store_true", help="Run over stdio instead of Streamable HTTP")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=18760, help="HTTP bind port (default: 18760)")
    parser.add_argument("--catalog", help="Explicit path to public catalog.json or data/ directory")
    args = parser.parse_args()

    store = PublicCatalogStore(explicit_path=args.catalog)
    dispatcher = MCPDispatcher(store)

    if args.stdio:
        return run_stdio(dispatcher)

    server = ThreadingHTTPServer((args.host, args.port), make_http_handler(dispatcher))
    sys.stderr.write(
        f"[tashan-zhishi-mcp] listening on http://{args.host}:{args.port}/mcp "
        f"(source={store._loaded_path}, entries={len(store.authors)+len(store.software)+len(store.signals)+len(store.competitors)})\n"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
