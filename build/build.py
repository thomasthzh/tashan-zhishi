#!/usr/bin/env python3
"""构建「他山之石 · 收藏册」公开版发布包。

支持从分片源（data/meta.json + data/shards/*.json）或整库（data/catalog.json）构建。

产出：
  dist/index.html                在线版页面
  dist/favicon.svg favicon.ico icon.svg apple-touch-icon.png
  dist/style.css review.css
  dist/core.js app.js catalog-data.js
  dist/shards/*.json             15 个按栏目切分的公开数据分片
  dist/catalog.json              合并后的公开总目录 JSON（可选）
  dist/开发者与作品收藏册.html      单文件离线版（样式、脚本与图标全部内联，可选）
  dist/package.json              发布清单（逐文件 sha256 + CSP）
  dist/<发布号>.tar.gz            发布归档（不带 --no-tar 时生成）
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import shutil
import tarfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
ASSETS = ROOT / "assets"
DATA = ROOT / "data"
DIST = ROOT / "dist"

HOST = "idea.thomasthzh.top"
OFFLINE_NAME = "开发者与作品收藏册.html"

STYLES = ("style.css", "review.css")
SOURCE_SCRIPTS = ("core.js", "app.js")
SCRIPTS = ("catalog-data.js",) + SOURCE_SCRIPTS
ICON_FILES = ("favicon.svg", "favicon.ico", "icon.svg", "apple-touch-icon.png")

INLINE_FAVICON_TAG = (
    '  <link rel="icon" href="data:image/svg+xml,'
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='4' fill='%239e2a22'/%3E"
    "%3Cpath d='M8 49 12 31 23 22 34 29 35 43 25 53 13 52Z' fill='%23fefdf8'/%3E"
    "%3Cpath d='M39 6 54 15 56 32 44 47 38 37 39 18Z' fill='%23fefdf8'/%3E"
    '%3C/svg%3E">'
)

SHARD_DIR = "shards"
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


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_text(path: Path, text: str) -> None:
    """统一写 LF：在线版与离线版必须逐字节一致，否则 CSP 哈希对不上。"""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def csp_hash(text: str) -> str:
    digest = base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode()
    return "'sha256-" + digest + "'"


def parsed_text(raw: str) -> str:
    return raw.replace("\r\n", "\n")


def assert_inlinable(text: str, label: str) -> None:
    lowered = text.lower()
    for token in ("</script", "</style"):
        if token in lowered:
            raise SystemExit(f"{label} 含有 {token}，不能直接内联，需要转义")


def load_catalog(data_dir: Path = DATA) -> dict:
    """优先读取 data/catalog.json；若不存在则从 data/meta.json + data/shards/*.json 无损还原。"""
    single = data_dir / "catalog.json"
    if single.is_file():
        return json.loads(single.read_text(encoding="utf-8"))

    meta_path = data_dir / "meta.json"
    shards_dir = data_dir / SHARD_DIR
    if not meta_path.is_file() or not shards_dir.is_dir():
        raise SystemExit(f"找不到目录数据：请提供 {single} 或 {meta_path} + {shards_dir}/")

    catalog = json.loads(meta_path.read_text(encoding="utf-8"))
    catalog["authors"] = json.loads((shards_dir / "authors.json").read_text(encoding="utf-8")).get("authors", [])
    catalog["signals"] = json.loads((shards_dir / "signals.json").read_text(encoding="utf-8")).get("signals", [])
    comp_file = shards_dir / "competitors.json"
    catalog["competitors"] = (
        json.loads(comp_file.read_text(encoding="utf-8")).get("competitors", []) if comp_file.is_file() else []
    )

    seen: set[str] = set()
    software: list[dict] = []
    sw_files = ["software-misc.json"] + [f"software-{v}.json" for v in SHARD_VIEWS]
    for name in sw_files:
        p = shards_dir / name
        if not p.is_file():
            continue
        for item in json.loads(p.read_text(encoding="utf-8")).get("software", []):
            iid = str(item.get("id") or "")
            if iid and iid in seen:
                continue
            if iid:
                seen.add(iid)
            software.append(item)
    catalog["software"] = software
    return catalog


def verify_star_counts(catalog: dict) -> None:
    """构建前的星标计数闸门：校验每条作品/作者均有整数 stars 且总和一致。"""
    software = catalog.get("software") or []
    authors = catalog.get("authors") or []
    counts = catalog.get("counts") or {}

    blank = [r.get("id") for r in software if not isinstance(r.get("stars"), int)]
    blank += [a.get("id") for a in authors if not isinstance(a.get("stars"), int)]
    if blank:
        raise SystemExit(
            "星标校验失败：%d 条条目没有整数 stars 字段（如 %s）。"
            % (len(blank), "、".join(str(x) for x in blank[:5]))
        )

    total = sum(r["stars"] for r in software)
    declared = counts.get("stars_total")
    if declared != total:
        raise SystemExit(
            "星标校验失败：counts.stars_total = %s，作品逐条 stars 求和 = %d，差 %+d。"
            % (declared, total, (declared or 0) - total)
        )

    by_author: dict[str, int] = {}
    for record in software:
        for author_id in record.get("author_ids") or []:
            by_author[author_id] = by_author.get(author_id, 0) + record["stars"]
    wrong = [
        (a.get("id"), a["stars"], by_author.get(a.get("id"), 0))
        for a in authors
        if a["stars"] != by_author.get(a.get("id"), 0)
    ]
    if wrong:
        raise SystemExit(
            "星标校验失败：%d 位作者的 stars 与其名下作品星标之和不一致（如 %s：%s ≠ %s）。"
            % (len(wrong), wrong[0][0], wrong[0][1], wrong[0][2])
        )


def build_offline(index_html: str, styles: dict[str, str], scripts: dict[str, str]) -> str:
    """把在线版折叠成可离线打开的单文件（样式、脚本与图标全部内联）。"""
    html = index_html

    # 离线单文件改回内联 SVG 图标，独立打开也能显示朱红印章 favicon
    html = re.sub(
        r'  <link rel="icon" type="image/svg\+xml" href="favicon\.svg">\n'
        r'  <link rel="icon" href="favicon\.ico" sizes="any">\n'
        r'  <link rel="apple-touch-icon" href="apple-touch-icon\.png">',
        INLINE_FAVICON_TAG,
        html,
        count=1,
    )

    for name, body in styles.items():
        assert_inlinable(body, name)
        tag = f'<link rel="stylesheet" href="{name}">'
        if tag not in html:
            raise SystemExit(f"index.html 里找不到 {tag}")
        html = html.replace(tag, "<style>\n" + body.rstrip("\n") + "\n</style>")

    for name, body in scripts.items():
        assert_inlinable(body, name)
        tag = f'<script defer src="{name}"></script>'
        if tag not in html:
            raise SystemExit(f"index.html 里找不到 {tag}")
        html = html.replace(tag, "")

    inline = "\n" + "".join(
        "<script>\n" + scripts[name].rstrip("\n") + "\n</script>\n" for name in scripts
    )
    if "</body>" not in html:
        raise SystemExit("index.html 缺少 </body>")
    return html.replace("</body>", inline + "</body>")


def build_csp(offline_html: str, frame_ancestors: str = "'self'") -> str:
    """按离线版里真实的内联块推导严格 CSP。"""
    script_hashes = [
        csp_hash(parsed_text(m))
        for m in re.findall(r"<script\b[^>]*>(.*?)</script>", offline_html, re.S)
    ]
    style_hashes = [
        csp_hash(parsed_text(m))
        for m in re.findall(r"<style\b[^>]*>(.*?)</style>", offline_html, re.S)
    ]
    if len(script_hashes) != len(SCRIPTS) or len(style_hashes) != len(STYLES):
        raise SystemExit(
            f"离线版内联块数量不对：脚本 {len(script_hashes)}（应为 {len(SCRIPTS)}）、"
            f"样式 {len(style_hashes)}（应为 {len(STYLES)}）"
        )
    script_src = " ".join(["'self'"] + script_hashes)
    style_src = " ".join(["'self'"] + style_hashes)
    return (
        "default-src 'none'; "
        f"script-src {script_src}; "
        f"style-src {style_src}; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "base-uri 'none'; "
        "form-action 'none'; "
        f"frame-ancestors {frame_ancestors}"
    )


def build_shards(catalog: dict) -> tuple[dict, dict]:
    """按栏目切分数据：返回 {分片名: 载荷} 与 {栏目: 分片列表}。"""
    software = catalog.get("software") or []
    shards: dict[str, dict] = {}
    shards["authors.json"] = {"authors": catalog.get("authors") or []}
    shards["signals.json"] = {"signals": catalog.get("signals") or []}
    shards["competitors.json"] = {"competitors": catalog.get("competitors") or []}
    keys = set(SHARD_VIEWS.values())
    shards["software-misc.json"] = {
        "software": [x for x in software if not any(x.get(k) for k in keys)]
    }
    for view, key in SHARD_VIEWS.items():
        shards[f"software-{view}.json"] = {"software": [x for x in software if x.get(key)]}
    views = {
        "authors": ["authors.json"],
        "signals": ["signals.json"],
        "competitors": ["competitors.json"],
        "favorites": [],
        "software": ["software-misc.json"] + [f"software-{v}.json" for v in SHARD_VIEWS],
    }
    for view in SHARD_VIEWS:
        views[view] = [f"software-{view}.json"]
    return shards, views


def build_index(catalog: dict, views: dict, shards: dict) -> dict:
    """在线版索引：留计数与元数据，条目数组交给分片。"""
    index_payload = {
        k: v
        for k, v in catalog.items()
        if k not in ("authors", "software", "signals", "competitors")
    }
    index_payload["authors"] = []
    index_payload["software"] = []
    index_payload["signals"] = []
    index_payload["competitors"] = []
    index_payload["shards"] = {
        "dir": SHARD_DIR,
        "files": {name: f"{SHARD_DIR}/{name}" for name in sorted(shards)},
        "views": views,
    }
    return index_payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", help="发布号，形如 20261206-xxxxxxxxxxxx；默认按内容生成")
    parser.add_argument("--out", type=Path, default=DIST, help="输出目录")
    parser.add_argument("--no-tar", action="store_true", help="只产出文件，不打 .tar.gz 发布包")
    parser.add_argument("--no-offline", action="store_true", help="跳过生成约 90MB 的单文件离线版与合并 catalog.json（适合 GitHub Pages）")
    parser.add_argument("--frame-ancestors", default="'self'", help="CSP frame-ancestors 指令值")
    arguments = parser.parse_args()

    catalog = load_catalog(DATA)
    verify_star_counts(catalog)

    out: Path = arguments.out
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    index_html = parsed_text((SRC / "index.html").read_text(encoding="utf-8"))
    styles = {name: parsed_text((SRC / name).read_text(encoding="utf-8")) for name in STYLES}
    scripts = {name: "" for name in SCRIPTS}
    for name in SOURCE_SCRIPTS:
        scripts[name] = parsed_text((SRC / name).read_text(encoding="utf-8"))

    shards, shard_views = build_shards(catalog)
    index_payload = build_index(catalog, shard_views, shards)
    index_js = "window.CATALOG = " + json.dumps(index_payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    index_js = index_js.replace("</", "<\\/")
    scripts["catalog-data.js"] = index_js

    # 在线静态文件 + 图标套件
    write_text(out / "index.html", index_html)
    for name in STYLES:
        write_text(out / name, styles[name])
    for name in SCRIPTS:
        write_text(out / name, scripts[name])
    copied_icons: list[str] = []
    for icon_name in ICON_FILES:
        src_icon = ASSETS / icon_name
        if src_icon.is_file():
            shutil.copy2(src_icon, out / icon_name)
            copied_icons.append(icon_name)

    (out / SHARD_DIR).mkdir(parents=True, exist_ok=True)
    for name, payload in shards.items():
        write_text(out / SHARD_DIR / name, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))

    release_files = ["index.html"] + list(STYLES) + list(SCRIPTS) + copied_icons
    if not arguments.no_offline:
        catalog_js = "window.CATALOG = " + json.dumps(catalog, ensure_ascii=False, separators=(",", ":")) + ";\n"
        catalog_js = catalog_js.replace("</", "<\\/")
        offline_scripts = dict(scripts)
        offline_scripts["catalog-data.js"] = catalog_js
        offline_html = build_offline(index_html, styles, offline_scripts)
        csp = build_csp(offline_html, frame_ancestors=arguments.frame_ancestors)
        write_text(out / "catalog.json", json.dumps(catalog, ensure_ascii=False, separators=(",", ":")))
        write_text(out / OFFLINE_NAME, offline_html)
        release_files += ["catalog.json", OFFLINE_NAME]
    else:
        offline_stub = build_offline(index_html, styles, scripts)
        csp = build_csp(offline_stub, frame_ancestors=arguments.frame_ancestors)

    release_files += [f"{SHARD_DIR}/{name}" for name in sorted(shards)]
    files = {name: sha256((out / name).read_bytes()) for name in release_files}

    digest = hashlib.sha256("".join(files[name] for name in release_files).encode()).hexdigest()
    release = arguments.release or (datetime.now().strftime("%Y%m%d") + "-" + digest[:12])

    archive = out / f"{release}.tar.gz"
    if not arguments.no_tar:
        with tarfile.open(archive, "w:gz") as bundle:
            for name in release_files:
                info = bundle.gettarinfo(str(out / name), arcname=name)
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                info.mtime = 0
                with (out / name).open("rb") as handle:
                    bundle.addfile(info, handle)

    manifest = {
        "host": HOST,
        "release": release,
        "sha256": sha256(archive.read_bytes()) if archive.exists() else "",
        "files": files,
        "csp": csp,
    }
    write_text(out / "package.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    print(
        json.dumps(
            {
                "release": release,
                "out": str(out),
                "archive": str(archive) if archive.exists() else None,
                "file_count": len(release_files),
                "csp": csp,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
