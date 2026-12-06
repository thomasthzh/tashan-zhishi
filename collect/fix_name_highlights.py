#!/usr/bin/env python3
"""修掉条目名里残留的 B 站检索高亮标签。

起因：B 站公开检索接口会把命中的关键词包成 <em class="keyword">…</em>，
早期版本合并时直接把带标签的标题写进了 name 字段，于是站点上
946 条 B 站条目的名字会显示成「…炸穿<em class="keyword">AI</em>漫剧圈！」
（前端 mark() 会转义，标签是可见的字面量）。

只做一件事：把 name 与 links[].name 里的 <em class="keyword"> 与 </em> 去掉，
不动条目数量、顺序、归属与其它任何字段。
默认只预览，带 --apply 才写盘。
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "catalog.json"
COLUMNS = ("aigc_profile", "game_profile")
TAG = re.compile(r"</?em[^>]*>")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="真正写回 catalog.json")
    arguments = parser.parse_args()

    catalog = json.loads(DATA.read_text(encoding="utf-8"))
    touched = 0
    for record in catalog["software"]:
        if not any(record.get(column) for column in COLUMNS):
            continue
        name = record.get("name") or ""
        if not TAG.search(name):
            continue
        record["name"] = TAG.sub("", name)
        for link in record.get("links") or []:
            link_name = link.get("name") or ""
            if TAG.search(link_name):
                link["name"] = TAG.sub("", link_name)
        touched += 1

    print(f"名字带高亮标签的条目：{touched} 条")
    if not touched:
        return 0
    if not arguments.apply:
        for record in catalog["software"][:0]:
            pass
        print("（预览模式，加 --apply 才写盘）")
        return 0
    # 与 studio_merge.py 保持同样的落盘格式，避免整份目录出现格式差异
    DATA.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"已写回 {DATA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
