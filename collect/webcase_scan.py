#!/usr/bin/env python3
"""为「08 成熟网站设计案例」栏目采集候选。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/webcase/ 里便于复跑。

这一栏要的是「网站/平台本身怎么做」，所以采集目标分两组：

  --set devport  开发者平台与文档站
  --set sdkdoc   文档工具与 SDK / OpenAPI 生态
  --set aigw     AI API 中转与算力网关（LLM 网关、MCP 与 Agent 网关、本地推理与算力调度）

检索用 topic 与 description 两条腿，因为「文档站」这类项目很少打统一的 topic。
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
CACHE = ROOT / "collect" / "cache" / "webcase"
POOL = CACHE / "_pool.json"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 开发者平台与文档站
DEVPORT_QUERIES = [
    ("devport-docgen", "topic:documentation stars:>400"),
    ("devport-docascode", "topic:docs-as-code stars:>80"),
    ("devport-staticgen", "topic:static-site-generator stars:>2000"),
    ("devport-openapi", "topic:openapi stars:>600"),
    ("devport-swagger", "topic:swagger stars:>600"),
    ("devport-apiportal", "topic:api-management stars:>200"),
    ("devport-apigwdesc", '"api gateway" in:description stars:>800'),
    ("devport-portal", "topic:developer-portal stars:>40"),
    ("devport-devtools", "topic:developer-tools stars:>3000"),
    ("devport-sdk", "topic:sdk stars:>1500"),
    ("devport-docdesc", '"documentation" in:description stars:>1200'),
    ("devport-cmsdesc", '"headless cms" in:description stars:>300'),
    ("devport-b2b", "topic:b2b stars:>60"),
    ("devport-devrel", "topic:developer-relations stars:>30"),
]

# 文档工具与 OpenAPI / SDK 生态
SDKDOC_QUERIES = [
    ("sdkdoc-postman", "topic:postman stars:>200"),
    ("sdkdoc-graphql", "topic:graphql stars:>3000"),
    ("sdkdoc-redoc", "topic:redoc stars:>40"),
    ("sdkdoc-docsify", "docsify in:name"),
    ("sdkdoc-vitepress", "vitepress in:name"),
    ("sdkdoc-nextra", "nextra in:name"),
    ("sdkdoc-docusaurus", "docusaurus in:name"),
    ("sdkdoc-docute", "docute in:name"),
    ("sdkdoc-typedoc", "typedoc in:name"),
    ("sdkdoc-swaggerui", "swagger-ui in:name"),
    ("sdkdoc-apifoxdesc", '"api documentation" in:description stars:>100'),
    ("sdkdoc-oasdiff", "openapi-diff in:name"),
    ("sdkdoc-spectral", "spectral in:name"),
]

# AI API 中转与算力网关：LLM 网关 / 中转站、MCP 与 Agent 网关、本地推理与算力调度
AIGW_QUERIES = [
    ("aigw-topic-llmgw", "topic:llm-gateway stars:>20"),
    ("aigw-topic-aigw", "topic:ai-gateway stars:>20"),
    ("aigw-topic-llmproxy", "topic:llm-proxy stars:>10"),
    ("aigw-topic-llmrouter", "topic:llm-router stars:>10"),
    ("aigw-topic-aiproxy", "topic:ai-proxy stars:>10"),
    ("aigw-topic-modelproxy", "topic:model-proxy stars:>5"),
    ("aigw-topic-llmapigw", "topic:llm-api-gateway stars:>5"),
    ("aigw-topic-genaigw", "topic:genai-gateway stars:>5"),
    ("aigw-topic-oaproxy", "topic:openai-proxy stars:>10"),
    ("aigw-topic-cgptproxy", "topic:chatgpt-proxy stars:>20"),
    ("aigw-topic-oacompat", "topic:openai-compatible stars:>20"),
    ("aigw-topic-oneapi", "topic:one-api stars:>5"),
    ("aigw-topic-a2a", "topic:a2a stars:>20"),
    ("aigw-topic-mcpgw", "topic:mcp-gateway stars:>3"),
    ("aigw-topic-mcpserver", "topic:mcp-server stars:>800"),
    ("aigw-topic-agentgw", "topic:agent-gateway stars:>3"),
    ("aigw-topic-infserver", "topic:inference-server stars:>100"),
    ("aigw-topic-llmserving", "topic:llm-serving stars:>20"),
    ("aigw-topic-llminf", "topic:llm-inference stars:>20"),
    ("aigw-topic-vllm", "topic:vllm stars:>20"),
    ("aigw-topic-sglang", "topic:sglang stars:>20"),
    ("aigw-topic-gguf", "topic:gguf stars:>100"),
    ("aigw-topic-localllm", "topic:local-llm stars:>50"),
    ("aigw-topic-llmops", "topic:llmops stars:>20"),
    ("aigw-desc-llmgw", "\"llm gateway\" in:description stars:>50"),
    ("aigw-desc-aigw", "\"ai gateway\" in:description stars:>50"),
    ("aigw-desc-llmproxy", "\"llm proxy\" in:description stars:>30"),
    ("aigw-desc-oaproxy", "\"openai api proxy\" in:description stars:>20"),
    ("aigw-desc-modelrouter", "\"model router\" in:description stars:>20"),
    ("aigw-desc-llmrouting", "\"llm routing\" in:description stars:>20"),
    ("aigw-desc-semrouter", "\"semantic router\" in:description stars:>10"),
    ("aigw-desc-multiprovider", "\"multiple llm providers\" in:description stars:>20"),
    ("aigw-desc-fallback", "\"fallback\" \"openai-compatible\" in:description stars:>20"),
    ("aigw-desc-loadbalance", "\"load balancing\" \"llm\" in:description stars:>20"),
    ("aigw-desc-tokenrate", "\"token rate limit\" in:description stars:>10"),
    ("aigw-desc-guardrail", "\"llm guardrail\" in:description stars:>20"),
    ("aigw-desc-semcache", "\"semantic cache\" in:description stars:>20"),
    ("aigw-desc-budget", "\"cost\" \"budget\" \"llm\" in:description stars:>20"),
    ("aigw-desc-mcpgw", "\"mcp gateway\" in:description stars:>10"),
    ("aigw-desc-mcpproxy", "\"mcp proxy\" in:description stars:>5"),
    ("aigw-desc-mcprouter", "\"mcp router\" in:description stars:>3"),
    ("aigw-desc-agentgw", "\"agent gateway\" in:description stars:>10"),
    ("aigw-desc-llmserving", "\"llm serving\" in:description stars:>100"),
    ("aigw-desc-infserver", "\"inference server\" in:description stars:>200"),
    ("aigw-desc-oacompat", "\"openai compatible\" \"server\" in:description stars:>50"),
    ("aigw-desc-infendpoint", "\"inference endpoint\" in:description stars:>50"),
    ("aigw-desc-modelserving", "\"model serving\" in:description stars:>50"),
    ("aigw-desc-aiplatform", "\"ai platform\" in:description stars:>200"),
    ("aigw-desc-llmops", "\"llmops\" in:description stars:>50"),
    ("aigw-desc-gpusched", "\"gpu\" \"scheduling\" \"llm\" in:description stars:>50"),
    ("aigw-desc-cloudeploy", "\"llm\" \"deploy\" \"gpu\" in:description stars:>50"),
    ("aigw-desc-zhongzhuan", "\"中转\" in:description stars:>20"),
    ("aigw-desc-zhongzhuanapi", "\"api 中转\" in:description stars:>5"),
    ("aigw-name-llmgw", "llm-gateway in:name"),
    ("aigw-name-aigw", "ai-gateway in:name"),
    ("aigw-name-llmproxy", "llm-proxy in:name"),
    ("aigw-name-llmrouter", "llm-router in:name"),
    ("aigw-name-modelgw", "model-gateway in:name"),
    ("aigw-name-ccrouter", "claude-code-router in:name"),
    ("aigw-name-apiproxy", "api-proxy in:name stars:>100"),
    ("aigw-name-oneapi", "one-api in:name"),
    ("aigw-name-newapi", "new-api in:name"),
    ("aigw-name-llmgwshort", "llmgw in:name"),
    ("aigw-name-llamacpp", "llama.cpp in:name"),
    ("aigw-name-ollama", "ollama in:name"),
    ("aigw-name-mcpgw", "mcp-gateway in:name"),
    ("aigw-name-mcpproxy", "mcp-proxy in:name"),
    ("aigw-name-agentgw", "agent-gateway in:name"),
]
SETS = {
    "devport": DEVPORT_QUERIES,
    "sdkdoc": SDKDOC_QUERIES,
    "aigw": AIGW_QUERIES,
}


def fetch(query: str, per_page: int = 100, pages: int = 1) -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        url = (
            API + "?" + urllib.parse.urlencode({
                "q": query, "sort": "stars", "order": "desc",
                "per_page": per_page, "page": page})
        )
        data = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                           "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(req, timeout=40) as response:
                    data = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as error:
                if error.code in (403, 429):
                    wait = 20 + attempt * 10
                    print(f"  限流，等待 {wait}s 后重试", flush=True)
                    time.sleep(wait)
                    continue
                print(f"  HTTP {error.code}", flush=True)
                data = None
                break
            except Exception as error:
                print(f"  请求异常：{str(error)[:60]}", flush=True)
                time.sleep(5)
        if not data:
            break
        items = data.get("items") or []
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(6.5)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="", help="devport / sdkdoc / aigw / all")
    parser.add_argument("--pages", type=int, default=1)
    arguments = parser.parse_args()

    wanted = list(SETS) if arguments.set in ("", "all") else [arguments.set]
    pool: dict[str, dict] = {}
    if POOL.exists():
        for row in json.loads(POOL.read_text(encoding="utf-8")).values():
            pool[row["full_name"]] = row
    print(f"复用缓存 {len(pool)} 条", flush=True)

    for tag in wanted:
        for name, query in SETS[tag]:
            rows = fetch(query, pages=arguments.pages)
            added = 0
            for row in rows:
                full = row.get("full_name")
                if not full or full in pool:
                    continue
                row["_group_hint"] = tag
                pool[full] = row
                added += 1
            print(f"  {name:20} {query:44} 取回 {len(rows):>3} 新增 {added:>3} 池 {len(pool)}", flush=True)
            POOL.parent.mkdir(parents=True, exist_ok=True)
            # 两个采集任务可能同时在跑：写盘前重新读一次磁盘上的池子再合并，
            # 否则后写的那个任务会把先写的那个任务的增量整块覆盖掉。
            if POOL.exists():
                for row in json.loads(POOL.read_text(encoding="utf-8")).values():
                    pool.setdefault(row["full_name"], row)
            tmp = POOL.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
            tmp.replace(POOL)
            time.sleep(6.6)
    print(f"候选池共 {len(pool)} 条 → {POOL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
