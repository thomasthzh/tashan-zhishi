#!/usr/bin/env python3
"""为「11 成熟软件设计」栏目采集候选：笔记协作与知识软件等五个子分类。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/craft/ 里便于复跑。
检索分两组：
  --set notes  笔记协作与知识软件：本地优先笔记、知识管理、Wiki、大纲、白板、闪卡、协作编辑
  --set tools  桌面效率与开发工具、移动与跨端旗舰应用、系统工具与终端网络、创意影音与设计软件
  --set mobile  移动与跨端旗舰应用：跨端客户端、IM、密码管理器、阅读器、播客、自建服务客户端
  --set sysnet  系统工具与终端网络：终端模拟器与复用器、TUI、文件管理、代理、网络与磁盘监控
  --set desk    桌面效率与开发工具（第 129 轮新增）：数据库客户端、容器与虚拟化桌面、窗口管理、
                办公套件、PDF、OCR、重复文件、启动盘、桌面小部件、电子书、RSS、十六进制编辑器、
                日志查看、键盘改键、输入法、多账号聚合客户端、文件同步、绘图白板、桌面 IM 客户端
所有组都跑用 --set all。
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "craft"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 笔记协作与知识软件
NOTES_QUERIES = [
    ("notes-taking", "topic:note-taking stars:>300"),
    ("notes-pkm", "topic:personal-knowledge-management stars:>80"),
    ("notes-km", "topic:knowledge-management stars:>200"),
    ("notes-wiki", "topic:wiki stars:>400"),
    ("notes-outliner", "topic:outliner stars:>20"),
    ("notes-markdown", "topic:markdown-editor stars:>100"),
    ("notes-readlater", "topic:read-later stars:>40"),
    ("notes-bookmark", "topic:bookmark stars:>40"),
    ("notes-zettel", "topic:zettelkasten stars:>20"),
    ("notes-srs", "topic:spaced-repetition stars:>50"),
    ("notes-flashcards", "topic:flashcards stars:>60"),
    ("notes-whiteboard", "topic:whiteboard stars:>300"),
    ("notes-obsidian", "topic:obsidian stars:>80"),
    ("notes-trilium", "topic:trilium stars:>15"),
    ("notes-anytype", "topic:anytype stars:>15"),
    ("notes-appflowy", "topic:appflowy stars:>20"),
    ("notes-collab-edit", "topic:collaborative-editor stars:>50"),
    ("notes-collab-doc", "topic:collaborative-document stars:>40"),
    ("notes-secondbrain", '"second brain" in:description stars:>40'),
    ("notes-notetaking-desc", '"note taking" in:description stars:>60'),
    ("notes-localfirst", "topic:local-first stars:>150"),
    ("notes-mindmap", "topic:mind-map stars:>150"),
    ("notes-doceditor", "topic:document-editor stars:>60"),
    ("notes-crdt", "topic:crdt stars:>100"),
]

# 桌面效率与开发工具 / 移动与跨端旗舰应用 / 系统工具与终端网络 / 创意影音与设计软件
TOOLS_QUERIES = [
    ("tools-terminal", "topic:terminal stars:>600"),
    ("tools-cli", "topic:cli stars:>1000"),
    ("tools-launcher", "topic:launcher stars:>200"),
    ("tools-filemanager", "topic:file-manager stars:>80"),
    ("tools-taskmanager", "topic:task-manager stars:>80"),
    ("tools-screenshot", "topic:screenshot stars:>200"),
    ("tools-windowmgr", "topic:window-manager stars:>100"),
    ("tools-crossplatform", "topic:cross-platform stars:>400"),
    ("tools-electron", "topic:electron stars:>1000"),
    ("tools-tauri", "topic:tauri stars:>300"),
    ("tools-flutter", "topic:flutter stars:>3000"),
    ("tools-reactnative", "topic:react-native stars:>3000"),
    ("tools-designtool", "topic:design-tool stars:>60"),
    ("tools-audioeditor", "topic:audio-editor stars:>60"),
    ("tools-imageeditor", "topic:image-editor stars:>80"),
    ("tools-videoeditor", "topic:video-editor stars:>80"),
    ("tools-selfhosted", "topic:self-hosted stars:>1200"),
    ("tools-homelab", "topic:homelab stars:>300"),
]

# 移动与跨端旗舰应用：跨端客户端、IM、密码管理器、阅读器、播客、自建服务客户端等
MOBILE_QUERIES = [
    ("mobile-signal", "topic:signal stars:>200"),
    ("mobile-matrix", "topic:matrix stars:>300"),
    ("mobile-mastodon", "topic:mastodon stars:>400"),
    ("mobile-mastodonclient", chr(34) + "mastodon client" + chr(34) + " in:description stars:>80"),
    ("mobile-ios", "topic:ios stars:>900"),
    ("mobile-android", "topic:android stars:>2500"),
    ("mobile-kmp", "topic:kotlin-multiplatform stars:>800"),
    ("mobile-swiftui", "topic:swiftui stars:>1500"),
    ("mobile-expo", "topic:expo stars:>2000"),
    ("mobile-tauri", "topic:tauri stars:>2500"),
    ("mobile-vpn", "topic:vpn stars:>4000"),
    ("mobile-password", "topic:password-manager stars:>700"),
    ("mobile-ebook", "topic:ebook-reader stars:>120"),
    ("mobile-podcast", "topic:podcast stars:>700"),
    ("mobile-rss", "topic:rss stars:>1800"),
    ("mobile-selfhostedapp", "topic:self-hosted-app stars:>120"),
    ("mobile-translate", "topic:translation stars:>900"),
    ("mobile-notes", "topic:notetaking stars:>200"),
]

# 系统工具与终端网络：终端模拟器、复用器、TUI、文件管理、代理、网络与磁盘监控等
SYSNET_QUERIES = [
    ("sys-tmux", "topic:tmux stars:>300"),
    ("sys-termemu", "topic:terminal-emulator stars:>350"),
    ("sys-zellij", "topic:zellij stars:>100"),
    ("sys-filemgr", "topic:file-manager stars:>350"),
    ("sys-cli", "topic:cli stars:>6000"),
    ("sys-shell", "topic:shell stars:>4500"),
    ("sys-ssh", "topic:ssh stars:>2600"),
    ("sys-download", "topic:download-manager stars:>220"),
    ("sys-proxy", "topic:proxy stars:>5500"),
    ("sys-vpn", "topic:vpn stars:>6000"),
    ("sys-netmonitor", "topic:network-monitor stars:>160"),
    ("sys-disk", "topic:disk-usage stars:>160"),
    ("sys-sysadmin", "topic:sysadmin stars:>320"),
    ("sys-monitoring", "topic:monitoring stars:>2200"),
    ("sys-selfhosted", "topic:self-hosted stars:>3500"),
    ("sys-sftp", "topic:sftp stars:>160"),
    ("sys-archiver", "topic:archiver stars:>160"),
    ("sys-clipboard", "topic:clipboard stars:>220"),
    ("sys-httpclient", "topic:http-client stars:>220"),
    ("sys-tui", "topic:tui stars:>450"),
    ("sys-meshvpn", "topic:mesh-vpn stars:>160"),
    ("sys-portforward", "topic:port-forwarding stars:>110"),
    ("sys-homeautomation", "topic:home-automation stars:>2200"),
    ("sys-atuin", "topic:shell-history stars:>200"),
    ("sys-diskusage", "topic:disk-usage stars:>80"),
    ("sys-tmuxconf", "topic:tmux stars:>100"),
    ("sys-vtui", "topic:ncurses stars:>80"),
]

# 桌面效率与开发工具（第 129 轮）：补第 82 轮那批检索没覆盖到的方向。
# 这一组刻意避开终端与编辑器（第 82 轮与系统工具组已扫过），专找数据库客户端、
# 窗口管理、办公套件、PDF、OCR、查重、启动盘、桌面小部件、输入法这类还没进目录的方向。
DESK_QUERIES = [
    ("desk-dbclient", "topic:database-client stars:>150"),
    ("desk-sqlgui", '"SQL client" in:description stars:>150'),
    ("desk-dbide", "topic:database-gui stars:>100"),
    ("desk-sqlite", "topic:sqlite stars:>600"),
    ("desk-container", "topic:container stars:>400"),
    ("desk-podman", "topic:podman stars:>200"),
    ("desk-lima", "topic:lima stars:>80"),
    ("desk-k8sdesk", '"desktop" "kubernetes" in:description stars:>200'),
    ("desk-winmgr", "topic:window-manager stars:>250"),
    ("desk-tiling", "topic:tiling-window-manager stars:>120"),
    ("desk-hyprland", "topic:hyprland stars:>100"),
    ("desk-office", "topic:office-suite stars:>200"),
    ("desk-wordproc", "topic:word-processor stars:>120"),
    ("desk-spreadsheet", "topic:spreadsheet stars:>150"),
    ("desk-pdfeditor", "topic:pdf-editor stars:>150"),
    ("desk-pdfviewer", "topic:pdf-viewer stars:>150"),
    ("desk-pdftool", '"PDF" in:description stars:>500 topic:pdf'),
    ("desk-ocr", "topic:ocr stars:>400"),
    ("desk-ocrdesc", '"OCR" in:description stars:>400'),
    ("desk-dupfiles", "topic:duplicate-files stars:>100"),
    ("desk-dupdesc", '"duplicate file" in:description stars:>150'),
    ("desk-bootusb", "topic:bootable-usb stars:>150"),
    ("desk-usbboot", '"bootable USB" in:description stars:>200'),
    ("desk-widget", "topic:desktop-widget stars:>80"),
    ("desk-rainmeter", "topic:rainmeter stars:>100"),
    ("desk-conky", "topic:conky stars:>100"),
    ("desk-ebook", "topic:ebook-reader stars:>250"),
    ("desk-rssreader", "topic:rss-reader stars:>250"),
    ("desk-hexeditor", "topic:hex-editor stars:>150"),
    ("desk-logviewer", "topic:log-viewer stars:>120"),
    ("desk-mitm", "topic:mitmproxy stars:>150"),
    ("desk-keyremap", "topic:keyboard-remapping stars:>120"),
    ("desk-karabiner", "topic:karabiner stars:>80"),
    ("desk-ime", "topic:input-method stars:>150"),
    ("desk-fcitx", "topic:fcitx stars:>80"),
    ("desk-rime", "topic:rime stars:>80"),
    ("desk-multiaccount", '"multiple accounts" in:description stars:>200'),
    ("desk-allinone", "topic:all-in-one stars:>200"),
    ("desk-filesync", "topic:file-sync stars:>400"),
    ("desk-fileshare", "topic:file-sharing stars:>300"),
    ("desk-diagram", "topic:diagram stars:>400"),
    ("desk-latex", "topic:latex-editor stars:>150"),
    ("desk-ide", "topic:ide stars:>800"),
    ("desk-gnomeext", "topic:gnome-shell-extension stars:>150"),
    ("desk-matrixclient", "topic:matrix-client stars:>100"),
    ("desk-desktopclient", '"desktop client" in:description stars:>300'),
    ("desk-remote", "topic:remote-desktop stars:>300"),
    ("desk-partition", "topic:partition stars:>200"),
    ("desk-sysinfo", "topic:system-info stars:>150"),
    ("desk-clipmgr", "topic:clipboard-manager stars:>150"),
    ("desk-applauncher", "topic:application-launcher stars:>150"),
    ("desk-menubar", "topic:menu-bar stars:>150"),
]


def fetch(query: str, per_page: int = 100, pages: int = 1) -> list[dict]:
    """检索一页 100 条；只在 403/429 时退避重试。"""
    out: list[dict] = []
    for page in range(1, pages + 1):
        params = urllib.parse.urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page}
        )
        request = urllib.request.Request(
            f"{API}?{params}",
            headers={"User-Agent": UA, "Accept": "application/vnd.github+json"},
        )
        payload = None
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    payload = json.load(response)
                break
            except urllib.error.HTTPError as error:
                if error.code in (403, 429) and attempt < 4:
                    wait = 20 * (attempt + 1)
                    print(f"    限流，等待 {wait}s 后重试")
                    time.sleep(wait)
                    continue
                print(f"    HTTP {error.code}，放弃这一条检索")
                break
            except Exception as error:
                wait = 10 * (attempt + 1)
                print(f"    网络异常（{type(error).__name__}），{wait}s 后重试")
                time.sleep(wait)
        if payload is None:
            break
        items = payload.get("items", [])
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(8)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="忽略缓存重新抓取")
    parser.add_argument("--sleep", type=float, default=7.0, help="两次检索之间的间隔秒数")
    parser.add_argument("--set", default="all", choices=["notes", "tools", "mobile", "sysnet", "desk", "all"], help="要跑的检索组")
    parser.add_argument("--per-page", type=int, default=0, help="覆盖每页条数（0=按组默认）")
    parser.add_argument("--pages", type=int, default=0, help="覆盖翻页数（0=按组默认）")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)

    groups = {"notes": NOTES_QUERIES, "tools": TOOLS_QUERIES,
              "mobile": MOBILE_QUERIES, "sysnet": SYSNET_QUERIES,
              "desk": DESK_QUERIES}
    if arguments.set == "all":
        plan = [(label, query, 100, 1) for g in groups.values() for label, query in g]
    else:
        plan = [(label, query, 100, 1) for label, query in groups[arguments.set]]
    if arguments.per_page:
        plan = [(label, query, arguments.per_page, arguments.pages or 1) for label, query, _, _ in plan]
    elif arguments.pages:
        plan = [(label, query, per_page, arguments.pages) for label, query, per_page, _ in plan]

    for label, query, per_page, pages in plan:
        cache_file = CACHE / f"{label}.json"
        if cache_file.exists() and not arguments.refresh:
            items = json.loads(cache_file.read_text(encoding="utf-8"))
            print(f"{label:24} 缓存命中 {len(items)}")
            continue
        print(f"{label:24} 检索中 … {query}")
        items = fetch(query, per_page=per_page, pages=pages)
        cache_file.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        print(f"{label:24} 取得 {len(items)}")
        time.sleep(arguments.sleep)

    # 候选池 = 本栏目缓存 + 其余栏目用同一批公开检索攒下的 GitHub 仓库池（去重后复用）
    all_repos: dict[str, dict] = {}
    cache_root = ROOT / "collect" / "cache"
    for folder in sorted(cache_root.iterdir()):
        if not folder.is_dir():
            continue
        for item in sorted(folder.glob("*.json")):
            if item.name.startswith("_"):
                continue
            try:
                rows = json.loads(item.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if not isinstance(rows, list):
                continue
            for repo in rows:
                if isinstance(repo, dict) and repo.get("full_name"):
                    all_repos[repo["full_name"]] = repo

    out = CACHE / "_pool.json"
    out.write_text(json.dumps(all_repos, ensure_ascii=False), encoding="utf-8")
    print(f"\n候选池 {len(all_repos)} 个仓库 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
