#!/usr/bin/env python3
"""为「07 UI与动效学习」栏目采集候选：动效引擎、组件微交互、设计系统工具、系统教程与交互案例。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/uimotion/ 里便于复跑。
检索分三组：
  --set engine   动效库与引擎、组件与微交互
  --set design  设计系统与工具、交互案例与灵感
  --set guide   系统教程与指南、无障碍与前端规范
  --set guide2  系统教程与指南第二轮扩池：可学习的文档、课程、规范与知识库（第 60 轮新增）
  --set framework 框架生态、弹层浮层、表单交互与动效性能基准
  --set case    交互案例与灵感：创意效果集、动画画廊、交互小实验（第 66 轮新增）
  --set case2   交互案例与灵感第二轮扩池：获奖站点合集、滚动叙事、音频可视化、动感排印、SVG 动画、物理流体（第 107 轮新增）
  --set design2 设计系统与工具第二轮：令牌流水线、无障碍检测、视觉回归、图标配色字体工具、Figma 插件、CSS-in-JS、成体系设计系统
六组都跑用 --set all。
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
CACHE = ROOT / "collect" / "cache" / "uimotion"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 动效库与引擎 / 组件与微交互
ENGINE_QUERIES = [
    ("engine-animation", "topic:animation stars:>400"),
    ("engine-animlib", "topic:animation-library stars:>25"),
    ("engine-motion", "topic:motion stars:>150"),
    ("engine-svganim", "topic:svg-animation stars:>60"),
    ("engine-lottie", "topic:lottie stars:>300"),
    ("engine-rive", "topic:rive stars:>80"),
    ("engine-scrollanim", "topic:scroll-animation stars:>80"),
    ("engine-gesture", "topic:gesture stars:>120"),
    ("engine-spring", "topic:spring-animation stars:>25"),
    ("engine-keyframe", "topic:keyframe stars:>40"),
    ("engine-canvas", "topic:canvas stars:>700"),
    ("engine-desc", '"animation engine" in:description stars:>50'),
    ("engine-motiondesc", '"motion library" in:description stars:>50'),
    ("engine-cssanim", "topic:css-animation stars:>180"),
    ("engine-swiftui", "topic:swiftui stars:>900"),
    ("engine-flutteranim", "topic:flutter-animation stars:>30"),
]

# 设计系统与工具 / 交互案例与灵感
DESIGN_QUERIES = [
    ("design-system", "topic:design-system stars:>400"),
    ("design-tokens", "topic:design-tokens stars:>150"),
    ("design-headless", "topic:headless-ui stars:>80"),
    ("design-complib", "topic:component-library stars:>700"),
    ("design-uicomps", "topic:ui-components stars:>150"),
    ("design-uikit", "topic:ui-kit stars:>700"),
    ("design-tailwind", "topic:tailwindcss stars:>3000"),
    ("design-tailwind2", "topic:tailwind stars:>700"),
    ("design-storybook", "topic:storybook stars:>700"),
    ("design-sbaddon", "topic:storybook-addons stars:>40"),
    ("design-figma", "topic:figma stars:>250"),
    ("design-figmaplugin", "topic:figma-plugin stars:>80"),
    ("design-cssframework", "topic:css-framework stars:>900"),
    ("design-desc", '"design system" in:description stars:>120'),
    ("design-uikitdesc", '"ui kit" in:description stars:>120'),
    ("design-tokens2", "topic:design-token stars:>60"),
    ("design-iconify", "topic:design-system-icons stars:>20"),
]

# 框架生态 / 弹层浮层 / 表单 / 动效性能基准（第四组）
FRAMEWORK_QUERIES = [
    ("fw-vue", "topic:vue stars:>1500"),
    ("fw-vue2", "topic:vuejs stars:>600"),
    ("fw-vuecomp", "topic:vue-component stars:>150"),
    ("fw-nuxt", "topic:nuxt stars:>400"),
    ("fw-svelte", "topic:svelte stars:>700"),
    ("fw-solid", "topic:solidjs stars:>150"),
    ("fw-angular", "topic:angular stars:>1200"),
    ("fw-angularcomp", "topic:angular-component stars:>80"),
    ("fw-qwik", "topic:qwik stars:>100"),
    ("fw-preact", "topic:preact stars:>300"),
    ("fw-lit", "topic:web-components stars:>800"),
    ("fw-stencil", "topic:stencil stars:>300"),
    ("fw-reactnative", "topic:react-native stars:>3000"),
    ("fw-headless", "topic:headless stars:>120"),
    ("fw-crossframework", "topic:cross-framework stars:>60"),
    ("fw-popover", "topic:popover stars:>150"),
    ("fw-tooltip", "topic:tooltip stars:>200"),
    ("fw-modal", "topic:modal stars:>250"),
    ("fw-drawer", "topic:drawer stars:>200"),
    ("fw-dropdown", "topic:dropdown stars:>250"),
    ("fw-menu", "topic:menu-component stars:>120"),
    ("fw-formvalidation", "topic:form-validation stars:>150"),
    ("fw-formlibrary", "topic:form-library stars:>150"),
    ("fw-inputcomp", "topic:input-component stars:>200"),
    ("fw-60fps", "topic:60fps stars:>40"),
    ("fw-webperf", "topic:web-performance stars:>600"),
    ("fw-perftool", "topic:performance-tool stars:>200"),
    ("fw-transition", "topic:transition stars:>500"),
    ("fw-viewtransition", "topic:view-transitions stars:>60"),
    ("fw-scrolltrigger", "topic:scroll-trigger stars:>100"),
    ("fw-parallax", "topic:parallax stars:>250"),
    ("fw-hover", "topic:hover-effect stars:>300"),
    ("fw-cursor", "topic:cursor stars:>400"),
    ("fw-magnetic", "topic:magnetic-button stars:>30"),
    ("fw-textanim", "topic:text-animation stars:>400"),
    ("fw-counter", "topic:counter-animation stars:>40"),
    ("fw-marquee", "topic:marquee stars:>150"),
    ("fw-tabs", "topic:tabs-component stars:>120"),
    ("fw-accordion", "topic:accordion stars:>200"),
    ("fw-virtual", "topic:virtual-list stars:>400"),
    ("fw-skeleton", "topic:skeleton-screen stars:>200"),
]

# 系统教程与指南 / 交互案例与灵感
GUIDE_QUERIES = [
    ("guide-a11y", "topic:accessibility stars:>1500"),
    ("guide-wcag", "topic:wcag stars:>100"),
    ("guide-webdesign", "topic:web-design stars:>300"),
    ("guide-frontend", "topic:frontend-development stars:>3000"),
    ("guide-webdev", "topic:web-development stars:>2000"),
    ("guide-a11ydesc", '"accessibility" in:description stars:>400'),
    ("guide-inspiration", '"ui inspiration" in:description stars:>30'),
    ("guide-uinsp", "topic:ui-inspiration stars:>15"),
    ("guide-showcase", "topic:showcase stars:>250"),
    ("guide-landing", "topic:landing-page stars:>700"),
    ("guide-usability", "topic:usability stars:>120"),
    ("guide-ux", "topic:ux-design stars:>180"),
    ("guide-interaction", "topic:interaction-design stars:>30"),
    ("guide-frontenddesign", "topic:frontend-design stars:>120"),
    ("guide-guidelines", "topic:design-guidelines stars:>40"),
    ("guide-styleguide", "topic:style-guide stars:>300"),
    ("guide-handbook", "topic:handbook stars:>400"),
    ("guide-pattern", '"design pattern" in:description stars:>250'),
]

# 系统教程与指南 · 第二轮扩池（第 60 轮新增 16 条检索式）
# 这一组收的是「可学习的文档、课程、规范与知识库」：无障碍工具与知识库、
# Web 标准与浏览器 API、系统教程与课程、版式排印与布局方法、性能度量。
GUIDE2_QUERIES = [
    ("guide2-a11ytool", "topic:accessibility-tool stars:>60"),
    ("guide2-aria", "topic:aria stars:>80"),
    ("guide2-sr", "topic:screen-reader stars:>30"),
    ("guide2-inclusive", "topic:inclusive-design stars:>20"),
    ("guide2-whatwg", "topic:whatwg stars:>100"),
    ("guide2-w3c", "topic:w3c stars:>100"),
    ("guide2-tutorial", "topic:tutorial stars:>800"),
    ("guide2-course", "topic:course stars:>300"),
    ("guide2-learning", "topic:learning stars:>1500"),
    ("guide2-guide", "topic:guide stars:>600"),
    ("guide2-typography", "topic:typography stars:>400"),
    ("guide2-color", "topic:color-theory stars:>40"),
    ("guide2-layout", "topic:layout stars:>400"),
    ("guide2-motiondesign", "topic:motion-design stars:>60"),
    ("guide2-webperf", "topic:web-performance stars:>300"),
    ("guide2-designguide", "topic:design-guide stars:>100"),
]



# 交互案例与灵感（第 66 轮新增）
# 这一组专攻「可拆解的交互案例」这类东西：创意前端效果集、动画画廊、
# 光标/悬停/滚动/文本动画的作品集、交互原型与玩法小实验。
# 原来的 design / guide 组用的是 topic:design-system、topic:ux-design 这类通用词，
# 搜出来的多半是组件库与设计系统本身（属于其它子分类），把「案例」整类漏掉了。
CASE_QUERIES = [
    ("case-codrops", '"codrops" stars:>20'),
    ("case-effects", '"effects" in:name stars:>40'),
    ("case-animations", '"animations" in:name stars:>40'),
    ("case-gallery", '"gallery" in:name stars:>40'),
    ("case-showcase", '"showcase" in:name stars:>60'),
    ("case-collection", '"collection" in:name stars:>60'),
    ("case-playground", '"playground" in:name stars:>80'),
    ("case-codepen", '"codepen" in:description stars:>40'),
    ("case-inspiration", '"inspiration" in:description stars:>50'),
    ("case-gallerydesc", '"gallery" in:description stars:>60'),
    ("case-demo", '"demo" in:description "animation" stars:>40'),
    ("case-cursor", '"cursor" in:description stars:>80'),
    ("case-hoverfx", '"hover effect" in:description stars:>30'),
    ("case-textfx", '"text animation" in:description stars:>30'),
    ("case-scrollfx", '"scroll animation" in:description stars:>30'),
    ("case-microint", '"micro-interaction" in:description stars:>20'),
    ("case-transitions", '"page transition" in:description stars:>30'),
    ("case-magnetic", '"magnetic" in:description "button" stars:>20'),
    ("case-splittxt", '"split text" in:description stars:>20'),
    ("case-cursorfx", '"custom cursor" in:description stars:>40'),
    ("case-tilt", '"tilt" in:description "3d" stars:>20'),
    ("case-glsl", '"glsl" in:description "shader" stars:>40'),
    ("case-webgl-demo", '"webgl" in:description "demo" stars:>60'),
    ("case-canvasart", '"canvas" in:description "generative" stars:>40'),
    ("case-particle", '"particle" in:description stars:>40'),
    ("case-shader", '"shader" in:description stars:>80'),
    ("case-playground2", '"playground" in:description stars:>60'),
    ("case-lab", '"lab" in:name stars:>80'),
    ("case-experiment", '"experiment" in:name stars:>60'),
    ("case-toy", '"toys" in:name stars:>20'),
    ("case-sandbox", '"sandbox" in:name stars:>80'),
    ("case-prototype", '"prototype" in:description stars:>60'),
    ("case-recreation", '"recreation" in:description stars:>15'),
    ("case-clone", '"clone" in:description stars:>60'),
    ("case-remake", '"remake" in:description stars:>30'),
    ("case-microinteraction", '"microinteraction" in:description stars:>15'),
    ("case-ui-gallery", '"ui" in:name "gallery" stars:>15'),
    ("case-animgallery", '"animation" in:name "collection" stars:>20'),
    ("case-webdesign", '"web design" in:description stars:>200'),
    ("case-aweesome", '"awesome" in:description "animation" stars:>30'),
    ("case-cssplay", '"css" in:description "playground" stars:>20'),
    ("case-svg-anim", '"svg" in:description "animated" stars:>40'),
    ("case-icon-anim", '"animated icons" in:description stars:>20'),
    ("case-3dweb", '"3d" in:description "web" stars:>100'),
    ("case-dashboard-ui", '"dashboard" in:name "ui" stars:>60'),
]


# 交互案例与灵感 · 第二轮扩池（第 107 轮新增）
# 这一组补的是首轮 case 检索漏掉的几片：获奖级创意站点合集、滚动叙事与视差、
# 音频可视化、动感排印、SVG 动画与滤镜、物理与流体演示、Lottie/Rive 动画稿，
# 以及中文创作者整理的前端效果案例集。
CASE2_QUERIES = [
    ("c2-awwwards", '"awwwards" in:description stars:>10'),
    ("c2-awwwards-name", '"awwwards" in:name stars:>8'),
    ("c2-webflow-clone", '"webflow" in:description "clone" stars:>8'),
    ("c2-smoothscroll", '"smooth scroll" in:description stars:>60'),
    ("c2-scrollreveal", '"scroll reveal" in:description stars:>40'),
    ("c2-scrollytelling", '"scrollytelling" in:description stars:>12'),
    ("c2-scrollstory", '"scroll driven" in:description stars:>25'),
    ("c2-audioviz", '"audio visualizer" in:description stars:>80'),
    ("c2-waveform", '"waveform" in:description "canvas" stars:>40'),
    ("c2-kinetic", '"kinetic typography" in:description stars:>12'),
    ("c2-svganim", '"svg animation" in:description stars:>80'),
    ("c2-svgeditor", '"svg" in:name "editor" stars:>60'),
    ("c2-svgfilters", '"svg filters" in:description stars:>25'),
    ("c2-lottie", 'topic:lottie-animation stars:>60'),
    ("c2-rive", 'topic:rive stars:>40'),
    ("c2-interactivedemo", '"interactive demo" in:description stars:>80'),
    ("c2-explainer", '"explainer" in:description stars:>25'),
    ("c2-dataviz", '"data visualization" in:description "animation" stars:>60'),
    ("c2-physics", 'topic:physics-engine stars:>250'),
    ("c2-liquid", '"liquid" in:description stars:>35'),
    ("c2-metaball", '"metaball" in:description stars:>25'),
    ("c2-textreveal", '"text reveal" in:description stars:>25'),
    ("c2-glitch", '"glitch" in:description stars:>40'),
    ("c2-retrocanvas", '"retro" in:description "canvas" stars:>25'),
    ("c2-zh-css", 'CSS 动画 in:description stars:>80'),
    ("c2-zh-case", '前端 效果 案例 in:description stars:>25'),
    ("c2-zh-animate", '动画 效果 in:description stars:>40'),
    ("c2-gsap", 'topic:gsap stars:>100'),
    ("c2-lenis", 'topic:lenis stars:>8'),
    ("c2-babylon", 'topic:babylonjs stars:>80'),
    ("c2-pixi", 'topic:pixijs stars:>150'),
    ("c2-canvas2d", 'topic:canvas-2d stars:>40'),
    ("c2-particlesys", '"particle system" in:description stars:>50'),
    ("c2-confetti", '"confetti" in:description stars:>25'),
    ("c2-cursor-topic", 'topic:custom-cursor stars:>25'),
    ("c2-microinteractions", 'topic:micro-interactions stars:>15'),
    ("c2-inspiration", 'topic:inspiration stars:>35'),
    ("c2-uigallery", '"ui gallery" in:description stars:>15'),
    ("c2-creativecoding", '"creative coding" in:description stars:>60'),
    ("c2-generative-topic", 'topic:generative-art stars:>150'),
    ("c2-webgl-topic", 'topic:webgl stars:>250'),
    ("c2-threejs", 'topic:threejs stars:>400'),
    ("c2-svg-topic", 'topic:svg-animation stars:>60'),
    ("c2-motion-topic", 'topic:motion-design stars:>80'),
    ("c2-micro-topic", 'topic:microinteraction stars:>15'),
    ("c2-gamedev-ui", 'topic:ui-effects stars:>20'),
    ("c2-portfolio3d", '"portfolio" in:description "three.js" stars:>60'),
    ("c2-codepen-clone", '"codepen" in:name stars:>30'),
    ("c2-varfont", '"variable font" in:description stars:>20'),
]


# 设计系统与工具第二轮扩池（第 75 轮新增）
# 这一组专攻「设计系统与工具」里此前整片没被扫到的方向：设计令牌流水线、
# 无障碍与对比度检测、视觉回归与组件文档、图标与配色字体工具、Figma 插件与变量、
# CSS-in-JS 与原子化样式引擎、以及各家成体系的设计系统本身。
DESIGN2_QUERIES = [
    ("d2-a11ytest", '"accessibility testing" in:description stars:>80'),
    ("d2-axe", '"axe-core" in:description stars:>15'),
    ("d2-pa11y", '"pa11y" in:name stars:>15'),
    ("d2-contrast", '"color contrast" in:description stars:>30'),
    ("d2-colorjs", '"color space" in:description stars:>40'),
    ("d2-chroma", '"color manipulation" in:description stars:>20'),
    ("d2-culori", '"color" in:name "manipulation" stars:>20'),
    ("d2-iconify", '"iconify" in:name stars:>15'),
    ("d2-iconset", '"icon set" in:description stars:>40'),
    ("d2-phosphor", '"phosphor" in:name stars:>15'),
    ("d2-tabler", '"tabler" in:name stars:>20'),
    ("d2-simpleicons", '"simple-icons" in:name stars:>30'),
    ("d2-remixicon", '"remix" in:name "icon" stars:>20'),
    ("d2-iconpark", '"icon" in:name "park" stars:>20'),
    ("d2-radixicon", '"radix" in:name "icon" stars:>15'),
    ("d2-tokenstudio", '"tokens studio" in:description stars:>15'),
    ("d2-figmatokens", '"figma" in:name "token" stars:>25'),
    ("d2-tokenpipe", '"design tokens" in:description stars:>100'),
    ("d2-tokenfmt", '"design token" in:description stars:>40'),
    ("d2-visreg", '"visual regression" in:description stars:>30'),
    ("d2-backstop", '"backstop" in:name stars:>15'),
    ("d2-chromatic", '"chromatic" in:name stars:>15'),
    ("d2-docgen", '"documentation generator" in:description stars:>60'),
    ("d2-styleguidist", '"style guide" in:description stars:>30'),
    ("d2-docusaurus", 'topic:docusaurus stars:>150'),
    ("d2-typedoc", '"documentation" in:description "typescript" stars:>120'),
    ("d2-unocss", '"unocss" in:name stars:>25'),
    ("d2-vanilla", '"vanilla-extract" in:name stars:>25'),
    ("d2-twind", '"twind" in:name stars:>12'),
    ("d2-styled", 'topic:styled-components stars:>250'),
    ("d2-emotion", 'topic:emotion stars:>250'),
    ("d2-fontsource", '"fontsource" in:name stars:>12'),
    ("d2-typeface", '"variable font" in:description stars:>25'),
    ("d2-capsize", '"capsize" in:name stars:>10'),
    ("d2-typescale", '"type scale" in:description stars:>20'),
    ("d2-figds", '"figma" in:description "design system" stars:>25'),
    ("d2-figmaapi", '"figma api" in:description stars:>25'),
    ("d2-figvar", '"figma" in:name "variable" stars:>15'),
    ("d2-stylelint", '"stylelint" in:name stars:>150'),
    ("d2-darkmode", '"dark mode" in:description stars:>150'),
    ("d2-nextthemes", '"next-themes" in:name stars:>12'),
    ("d2-shadcnreg", '"shadcn" in:description stars:>60'),
    ("d2-antd", 'topic:ant-design stars:>200'),
    ("d2-mantine", '"mantine" in:name stars:>20'),
    ("d2-chakra", '"chakra" in:name stars:>25'),
    ("d2-fluent", 'topic:fluentui stars:>80'),
    ("d2-mui", 'topic:mui stars:>300'),
    ("d2-primevue", '"primevue" in:name stars:>12'),
    ("d2-quasar", '"quasar" in:name stars:>20'),
    ("d2-vuetify", '"vuetify" in:name stars:>25'),
    ("d2-heroui", '"hero" in:name "ui" stars:>12'),
    ("d2-matui", '"material ui" in:description stars:>40'),
    ("d2-dsconnect", '"design system" in:description stars:>250'),
    ("d2-dsdoc", '"design system" in:description "documentation" stars:>60'),
    ("d2-webcomp", '"web components" in:description stars:>120'),
]


def fetch(query: str, per_page: int = 100, pages: int = 1) -> list[dict]:
    """检索一页 100 条；只在 403/429 时退避重试。"""
    out: list[dict] = []
    for page in range(1, pages + 1):
        params = urllib.parse.urlencode(
            {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page}
        )
        headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
        # 带 token 时搜索端点的限额是每分钟 30 次，不带只有 10 次。
        # token 只从环境变量读，不落盘、不写进仓库。
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(f"{API}?{params}", headers=headers)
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
    parser.add_argument("--set", default="all",
                        choices=["engine", "design", "guide", "guide2", "framework", "case", "case2", "design2", "all"], help="要跑的检索组")
    parser.add_argument("--per-page", type=int, default=0, help="覆盖每页条数（0=按组默认）")
    parser.add_argument("--pages", type=int, default=0, help="覆盖翻页数（0=按组默认）")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)

    groups = {"engine": ENGINE_QUERIES, "design": DESIGN_QUERIES, "guide": GUIDE_QUERIES, "case": CASE_QUERIES,
              "guide2": GUIDE2_QUERIES, "framework": FRAMEWORK_QUERIES, "design2": DESIGN2_QUERIES,
              "case2": CASE2_QUERIES}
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

    # 候选池 = 本栏目缓存 + 上一轮 jiahao 池（同一批 GitHub 公开检索，去重后复用）
    all_repos: dict[str, dict] = {}
    for folder in (CACHE, ROOT / "collect" / "cache" / "jiahao"):
        if not folder.exists():
            continue
        for item in sorted(folder.glob("*.json")):
            if item.name.startswith("_"):
                continue
            try:
                rows = json.loads(item.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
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
