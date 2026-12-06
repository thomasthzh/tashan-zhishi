#!/usr/bin/env python3
"""实访「竞品网站」候选：记录可达性、页面标题、站点自述与规模说法。

只记录本次实访真实看到的东西：状态码、最终地址、<title>、meta description、
正文里的规模数字，以及是否被反爬挡住。抓不到的一律写清楚，不猜。
"""
from __future__ import annotations

import gzip
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TARGETS = HERE / "competitor_probe_targets.json"
OUT = ROOT / "collect" / "cache" / "competitors" / "_probe.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
BLOCK_MARKERS = (
    "just a moment", "enable javascript and cookies", "captcha", "attention required",
    "access denied", "are you a robot", "verifying you are human", "请开启 javascript",
    "抱歉，您访问的页面不存在", "403 forbidden",
)
SCALE_RE = re.compile(
    r"\d[\d,\.]*\s*(?:\+|k|K|万)?\s*(?:款|个|条|项|站|工具|产品|项目|仓库|AI\s*工具|"
    r"tools|AI tools|products|repositories|projects|apps|resources|listings|startups|"
    r"websites|directories)", re.I)


def strip_tags(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = html.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", html).strip()


def probe(item: dict) -> dict:
    url = item["url"]
    record = {"name": item["name"], "url": url, "kind": item["kind"],
              "status": None, "final_url": None, "title": "", "description": "",
              "h1": "", "text_head": "", "scales": [], "blocked": False,
              "error": "", "bytes": 0}
    try:
        request = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        context = ssl.create_default_context()
        with urllib.request.urlopen(request, timeout=30, context=context) as response:
            record["status"] = response.status
            record["final_url"] = response.geturl()
            raw = response.read(1_500_000)
            record["bytes"] = len(raw)
            if "gzip" in (response.headers.get("Content-Encoding") or "").lower():
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            charset = response.headers.get_content_charset() or "utf-8"
            html = raw.decode(charset, "ignore")
    except urllib.error.HTTPError as error:
        record["status"] = error.code
        record["error"] = f"HTTPError {error.code}"
        html = ""
        try:
            html = error.read(200_000).decode("utf-8", "ignore")
        except Exception:
            pass
    except Exception as error:  # 超时、证书、DNS、连接重置
        record["error"] = f"{type(error).__name__}: {error}"[:160]
        html = ""

    if html:
        low = html.lower()
        record["blocked"] = any(marker in low for marker in BLOCK_MARKERS)
        title = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
        record["title"] = re.sub(r"\s+", " ", strip_tags(title.group(1))).strip()[:160] if title else ""
        meta = re.search(
            r"""(?is)<meta[^>]+name=["']description["'][^>]+content=["'](.*?)["']""", html)
        if not meta:
            meta = re.search(
                r"""(?is)<meta[^>]+content=["'](.*?)["'][^>]+name=["']description["']""", html)
        record["description"] = re.sub(r"\s+", " ", meta.group(1)).strip()[:400] if meta else ""
        h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", html)
        record["h1"] = re.sub(r"\s+", " ", strip_tags(h1.group(1))).strip()[:160] if h1 else ""
        text = strip_tags(html)
        record["text_head"] = text[:400]
        found = [m.strip() for m in SCALE_RE.findall(text[:120_000])]
        seen, scales = set(), []
        for value in found:
            key = value.lower()
            if key not in seen:
                seen.add(key)
                scales.append(value)
            if len(scales) >= 6:
                break
        record["scales"] = scales
    return record


def main() -> int:
    payload = json.loads(TARGETS.read_text(encoding="utf-8"))
    targets = payload["targets"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(probe, targets))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    ok = sum(1 for r in results if r["status"] == 200 and not r["blocked"])
    print(f"候选 {len(results)}｜HTTP 200 且未被反爬 {ok}｜被拦 {sum(1 for r in results if r['blocked'])}"
          f"｜失败 {sum(1 for r in results if r['status'] is None)}")
    for r in results:
        flag = "BLOCK" if r["blocked"] else ("OK" if r["status"] == 200 else "FAIL")
        scales = " / ".join(r["scales"][:3])
        print(f"[{flag:5}] {r['status'] or '--':>4} {r['name'][:24]:24} | {r['title'][:44]:44} | {scales[:60]}"
              + (f" | {r['error'][:40]}" if r["error"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
