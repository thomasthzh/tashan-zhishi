
#!/usr/bin/env python3
"""为「04 学习资料」栏采集候选：编码与解码子分类。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/learning/ 里便于复跑。
检索分四组：
  --set codec  序列化格式、压缩、二进制格式
  --set media  图像 / 视频 / 音频编解码与容器格式
  --set text   字符编码、Unicode、字体与文本格式
  --set crypto 哈希、密码学原语、证书与 TLS
所有组都跑用 --set all。
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "learning"
POOL = CACHE / "_pool.json"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"
# 本机装了代理会把 api.github.com 掐断，检索必须直连
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

Q = chr(34)


def phrase(text: str) -> str:
    """把带引号的短语拼成检索式，避免源码里出现嵌套引号。"""
    return Q + text + Q


CODEC_QUERIES = [
    ("codec-topic", "topic:codec stars:>60"),
    ("compression", "topic:compression stars:>150"),
    ("compress-lib", "topic:compress stars:>80"),
    ("serializer", "topic:serializer stars:>150"),
    ("serialization", "topic:serialization stars:>250"),
    ("protobuf", "topic:protobuf stars:>400"),
    ("msgpack", "topic:msgpack stars:>60"),
    ("cbor", "topic:cbor stars:>40"),
    ("flatbuffers", "topic:flatbuffers stars:>40"),
    ("avro", "topic:avro stars:>60"),
    ("thrift", "topic:thrift stars:>80"),
    ("parquet", "topic:parquet stars:>120"),
    ("arrow", "topic:apache-arrow stars:>80"),
    ("bson", "topic:bson stars:>40"),
    ("codec-desc", phrase("codec library") + " in:description stars:>120"),
    ("serialization-format", phrase("serialization format") + " in:description stars:>100"),
    ("binary-format", phrase("binary format") + " in:description stars:>150"),
    ("hexeditor", "topic:hex-editor stars:>80"),
    ("json-lib", "topic:json stars:>800"),
    ("yaml-lib", "topic:yaml stars:>400"),
    ("toml-lib", "topic:toml stars:>150"),
    ("xml-lib", "topic:xml stars:>300"),
]

MEDIA_QUERIES = [
    ("video-codec", "topic:video-codec stars:>40"),
    ("audio-codec", "topic:audio-codec stars:>40"),
    ("image-codec", "topic:image-codec stars:>40"),
    ("encoder", "topic:encoder stars:>120"),
    ("decoder", "topic:decoder stars:>100"),
    ("encoding", "topic:encoding stars:>150"),
    ("image-compression", "topic:image-compression stars:>100"),
    ("lossless", "topic:lossless-compression stars:>40"),
    ("ffmpeg-topic", "topic:ffmpeg stars:>400"),
    ("libav", "topic:libav stars:>60"),
    ("subtitle", "topic:subtitle stars:>150"),
    ("exif", "topic:exif stars:>80"),
    ("media-format", phrase("media format") + " in:description stars:>150"),
    ("container-format", phrase("container format") + " in:description stars:>120"),
    ("av1", "topic:av1 stars:>40"),
    ("hevc", "topic:hevc stars:>60"),
    ("webp", "topic:webp stars:>40"),
    ("avif", "topic:avif stars:>40"),
    ("jpegxl", "topic:jpeg-xl stars:>40"),
    ("multimedia", "topic:multimedia stars:>200"),
]

TEXT_QUERIES = [
    ("unicode", "topic:unicode stars:>200"),
    ("charset", "topic:charset stars:>60"),
    ("utf8", "topic:utf8 stars:>80"),
    ("font", "topic:font stars:>300"),
    ("fonttools", "topic:fonttools stars:>20"),
    ("opentype", "topic:opentype stars:>40"),
    ("text-encoding", phrase("text encoding") + " in:description stars:>80"),
    ("parser-combinator", "topic:parser-combinator stars:>150"),
    ("grammar", "topic:parser stars:>400"),
]

CRYPTO_QUERIES = [
    ("hash", "topic:hash stars:>200"),
    ("hashing", "topic:hashing stars:>150"),
    ("cryptography", "topic:cryptography stars:>1200"),
    ("crypto-lib", "topic:crypto-library stars:>100"),
    ("asn1", "topic:asn1 stars:>40"),
    ("x509", "topic:x509 stars:>60"),
    ("tls", "topic:tls stars:>400"),
    ("cipher", "topic:cipher stars:>80"),
    ("signature", "topic:digital-signature stars:>60"),
]

GROUPS = {
    "codec": CODEC_QUERIES,
    "media": MEDIA_QUERIES,
    "text": TEXT_QUERIES,
    "crypto": CRYPTO_QUERIES,
}


def fetch(query: str, per_page: int = 50, pages: int = 2) -> list[dict]:
    """检索一页 50 条、按需翻页；只在 403/429 时退避重试。"""
    out: list[dict] = []
    for page in range(1, pages + 1):
        params = urllib.parse.urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page}
        )
        headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(f"{API}?{params}", headers=headers)
        payload = None
        for attempt in range(5):
            try:
                with OPENER.open(request, timeout=45) as response:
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
        time.sleep(6)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="all", choices=list(GROUPS) + ["all"], help="要跑的检索组")
    parser.add_argument("--refresh", action="store_true", help="忽略缓存重新抓取")
    parser.add_argument("--sleep", type=float, default=7.0, help="两次检索之间的间隔秒数")
    parser.add_argument("--per-page", type=int, default=0, help="覆盖每页条数（0=按组默认）")
    parser.add_argument("--pages", type=int, default=0, help="覆盖翻页数（0=按组默认）")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)
    pool: dict = {}
    if POOL.exists() and not arguments.refresh:
        pool = json.loads(POOL.read_text(encoding="utf-8"))

    plan: list[tuple[str, str, int, int]] = []
    names = list(GROUPS) if arguments.set == "all" else [arguments.set]
    for name in names:
        for label, query in GROUPS[name]:
            plan.append((label, query, arguments.per_page or 50, arguments.pages or 2))

    before = len(pool)
    for index, (label, query, per_page, pages) in enumerate(plan, 1):
        print(f"[{index}/{len(plan)}] {label}: {query}")
        found = fetch(query, per_page, pages)
        added = 0
        for repo in found:
            full = repo.get("full_name")
            if not full or full in pool:
                continue
            pool[full] = repo
            added += 1
        print(f"    命中 {len(found)} 条，新增入池 {added} 条（池内共 {len(pool)}）")
        if index < len(plan):
            time.sleep(arguments.sleep)

    POOL.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
    print(f"候选池 {before} → {len(pool)} → {POOL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
