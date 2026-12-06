#!/usr/bin/env python3
"""为「12 炫酷嘉豪交互设计」栏目采集候选：全球最炫的前端渲染、Shader、微交互、音画与空间实验。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/jiahao/ 里便于复跑。
每个候选都带真实仓库地址、默认分支、SPDX 许可、星标与最近推送时间，
证据由 jiahao_merge.py 回访 README 与许可原文后补齐。

检索分五组：
  --set spatial   空间与音画实验、WebGL/WebGPU/Shader 渲染
  --set craft     CSS 与矢量动效、微交互与物理、创意组件与游乐场
  --set craft2    同样针对上面几类但更细的检索词（CSS 动画、滚动驱动动画、微交互、
                  手势、创意官网与作品集），第一轮候选不够时用来补池子
  --set craft4    微交互与物理动效、手势与指针、布局与视图过渡
  --set cssvec    CSS 与矢量动效：SVG 路径与滤镜、CSS 新特性、矢量绘图库、
                  字体排印动效、形状裁剪与混合模式
  --set gpu3     WebGL 与 Shader 渲染 + 空间与音画实验：GPU 驱动的几何与动画、
                纹理压缩、Neural Rendering、生成式音频与音频机器学习、沉浸式音频引擎
  --set play     创意组件与游乐场：创意组件库、在线游乐场与沙盒、代码编辑器、
                生成式创作工具、可视化编辑器与白板类作品
八组都跑用 --set all。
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
CACHE = ROOT / "collect" / "cache" / "jiahao"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 空间与音画实验 / WebGL 与 Shader 渲染：栏目里条目最少的两个子分类，优先补
SPATIAL_QUERIES = [
    ("spatial-webgl", "topic:webgl stars:>400"),
    ("spatial-webgpu", "topic:webgpu stars:>100"),
    ("spatial-shader", "topic:shader stars:>350"),
    ("spatial-glsl", "topic:glsl stars:>200"),
    ("spatial-wgsl", "topic:wgsl stars:>60"),
    ("spatial-raymarch", "topic:raymarching stars:>120"),
    ("spatial-audiovis", "topic:audio-visualizer stars:>250"),
    ("spatial-musicvis", "topic:music-visualizer stars:>120"),
    ("spatial-spatialaudio", "topic:spatial-audio stars:>60"),
    ("spatial-webxr", "topic:webxr stars:>120"),
    ("spatial-volumetric", "topic:volumetric-rendering stars:>120"),
    ("spatial-generative", "topic:generative-art stars:>150"),
    ("spatial-creative", "topic:creative-coding stars:>150"),
    ("spatial-threejs", "topic:threejs stars:>800"),
    ("spatial-audioreactive", '"audio reactive" in:description stars:>50'),
    ("spatial-spatialgl", '"spatial" "webgl" in:description stars:>60'),
    ("spatial-interactive", "topic:interactive-art stars:>30"),
    ("spatial-fluid", "topic:fluid-simulation stars:>120"),
    ("spatial-pointcloud", "topic:point-cloud stars:>150"),
    ("spatial-terrain", "topic:terrain stars:>250"),
]

# CSS 与矢量动效 / 微交互与物理 / 创意组件与游乐场
CRAFT_QUERIES = [
    ("craft-svg", "topic:svg stars:>700"),
    ("craft-canvas", "topic:canvas stars:>700"),
    ("craft-animation", "topic:animation stars:>1200"),
    ("craft-physics", "topic:physics-engine stars:>400"),
    ("craft-spring", "topic:spring-animation stars:>40"),
    ("craft-gesture", "topic:gesture stars:>120"),
    ("craft-playground", "topic:playground stars:>250"),
    ("craft-motion", "topic:motion-design stars:>40"),
    ("craft-particles", "topic:particles stars:>250"),
    ("craft-glsl-lib", "topic:fragment-shader stars:>80"),
    ("craft-scroll", "topic:scroll-animation stars:>60"),
    ("craft-designeng", "topic:design-engineering stars:>250"),
]


# CSS 与矢量动效 / 微交互与物理 / 创意组件与游乐场 / 标杆创意官网：更细的补充检索词
CRAFT2_QUERIES = [
    ("craft2-cssanim", "topic:css-animation stars:>200"),
    ("craft2-scrollanim", "topic:scroll-driven-animation stars:>25"),
    ("craft2-cssart", "topic:css-art stars:>40"),
    ("craft2-svgpath", "topic:svg-animation stars:>80"),
    ("craft2-vector", "topic:vector-graphics stars:>100"),
    ("craft2-textanim", "topic:text-animation stars:>30"),
    ("craft2-cursoreff", "topic:cursor-effects stars:>25"),
    ("craft2-motionui", "topic:motion-ui stars:>25"),
    ("craft2-reactanim", "topic:react-animation stars:>80"),
    ("craft2-vueanim", "topic:vue-animation stars:>25"),
    ("craft2-svelteanim", "topic:svelte-animation stars:>25"),
    ("craft2-webgl2", "topic:webgl2 stars:>120"),
    ("craft2-bg", "topic:animated-background stars:>40"),
    ("craft2-micro", "topic:micro-interactions stars:>25"),
    ("craft2-ripple", "topic:ripple stars:>50"),
    ("craft2-tooltip", "topic:tooltip stars:>40"),
    ("craft2-loadinganim", "topic:loading-animation stars:>40"),
    ("craft2-drag", "topic:drag-drop stars:>300"),
    ("craft2-awwwards", "topic:awwwards stars:>25"),
    ("craft2-awardsite", "topic:award-winning-websites stars:>15"),
    ("craft2-webdesign", "topic:web-design stars:>250"),
    ("craft2-webdevanim", '"css" "animation" in:description stars:>120'),
]


# 第 54 轮新增：继续压 WebGL/Shader 渲染与空间音画实验这两个最薄的子分类。
# 前面三组（spatial / craft / craft2）扫的是大面，这组换更细的词，
# 覆盖前者没碰到的渲染路径（compute / signed distance / 粒子流体 / 声画同步）与
# 空间音频的新做法（ambisonics / HRTF / 空间混音）。
CRAFT3_QUERIES = [
    ("craft3-webgpu-compute", "topic:webgpu-compute stars:>20"),
    ("craft3-sdf", "topic:signed-distance-field stars:>40"),
    ("craft3-shadertoy", "topic:shadertoy stars:>30"),
    ("craft3-pathtracing", "topic:path-tracing stars:>60"),
    ("craft3-rendersketch", "topic:rendersketch stars:>25"),
    ("craft3-pixijs", "topic:pixijs stars:>150"),
    ("craft3-ogl", "topic:opengl stars:>400"),
    ("craft3-graphics", "topic:graphics-programming stars:>80"),
    ("craft3-fluid-webgl", '"fluid simulation" "webgl" in:description stars:>40'),
    ("craft3-particle-system", '"particle system" in:description "three.js" stars:>40'),
    ("craft3-vertex-shader", '"vertex shader" in:description stars:>60'),
    ("craft3-postprocessing", '"post-processing" in:description "webgl" stars:>40'),
    ("craft3-audio-engine", "topic:audio-engine stars:>40"),
    ("craft3-spatial-audio-lib", "topic:ambisonics stars:>20"),
    ("craft3-hrtf", "topic:hrtf stars:>20"),
    ("craft3-midi-visual", "topic:midi stars:>300"),
    ("craft3-sound-visualizer", '"sound visualizer" in:description stars:>30'),
    ("craft3-rendering-engine", "topic:rendering-engine stars:>80"),
    ("craft3-vr-ar", "topic:vr-ar stars:>30"),
    ("craft3-virtual-world", "topic:virtual-world stars:>40"),
    ("craft3-metaverse", "topic:metaverse stars:>60"),
    ("craft3-procedural", "topic:procedural-generation stars:>150"),
    ("craft3-noise", "topic:noise stars:>100"),
    ("craft3-wavefield", '"wave field" in:description stars:>20"'),
]


# 第 64 轮新增：专攻「微交互与物理动效」这个最薄子分类。
# 前几组扫的是大面（CSS / Shader / 空间 / 创意组件），这组换更细的物理与手感检索词：
# 弹簧与缓动、惯性与回弹、手势与指针、点击与磁吸、涟漪与形变、布局与视图过渡。
CRAFT4_QUERIES = [
    ("craft4-springphys", "topic:spring-physics stars:>20"),
    ("craft4-physicsanim", "topic:physics-animation stars:>20"),
    ("craft4-tween", "topic:tweening stars:>40"),
    ("craft4-tweenlib", "topic:tween stars:>120"),
    ("craft4-easing", "topic:easing stars:>60"),
    ("craft4-cubicbezier", "topic:cubic-bezier stars:>25"),
    ("craft4-inertia", "topic:inertia stars:>80"),
    ("craft4-smoothscroll", "topic:smooth-scroll stars:>60"),
    ("craft4-scrolllinked", "topic:scroll-linked-animation stars:>20"),
    ("craft4-swipe", "topic:swipe stars:>40"),
    ("craft4-touchgesture", "topic:touch-gestures stars:>20"),
    ("craft4-haptic", "topic:haptics stars:>30"),
    ("craft4-magnetic", "topic:magnetic-button stars:>15"),
    ("craft4-clickfx", "topic:click-effects stars:>20"),
    ("craft4-cursorfollow", '"custom cursor" in:description stars:>60'),
    ("craft4-confetti", "topic:confetti stars:>30"),
    ("craft4-rubberband", "topic:rubber-band stars:>15"),
    ("craft4-gooey", "topic:gooey stars:>30"),
    ("craft4-jelly", "topic:jelly stars:>20"),
    ("craft4-morph", "topic:svg-morph stars:>20"),
    ("craft4-flipanim", "topic:flip-animation stars:>20"),
    ("craft4-viewtransition", "topic:view-transitions stars:>30"),
    ("craft4-sharedelement", "topic:shared-element-transition stars:>15"),
    ("craft4-layoutanim", "topic:layout-animation stars:>30"),
    ("craft4-reactspring", "topic:react-spring stars:>25"),
    ("craft4-framermotion", "topic:framer-motion stars:>40"),
    ("craft4-animejs", "topic:animejs stars:>20"),
    ("craft4-motionone", "topic:motion-one stars:>15"),
    ("craft4-gsap", "topic:gsap stars:>60"),
    ("craft4-popmotion", "topic:popmotion stars:>15"),
    ("craft4-microinteract", "topic:micro-interactions stars:>25"),
    ("craft4-pointerfx", "topic:pointer-effects stars:>20"),
    ("craft4-elasticui", '"elastic" "animation" in:description stars:>40'),
    ("craft4-bounce", "topic:bounce stars:>30"),
    ("craft4-stagger", "topic:stagger stars:>20"),
    ("craft4-lottie", "topic:lottie stars:>60"),
    ("craft4-motiondesign", "topic:motion-design stars:>25"),
    ("craft4-springjs", '"spring physics" in:description stars:>40'),
    ("craft4-tilt", "topic:tilt-effect stars:>15"),
]




# 第 68 轮新增：专攻「CSS 与矢量动效」这个最薄子分类。
# 前面几组（craft / craft2）扫的是 CSS 动画与 SVG 动画的大面，
# craft3 走的是 WebGL/Shader，craft4 走的是微交互与物理动效；
# 这一组换更细的矢量与 CSS 新特性检索词：
# SVG 路径与滤镜、渐变与网格、CSS 新特性（容器查询 / @property / 级联层 / 作用域）、
# 矢量绘图库与几何、Canvas 2D 图形、字体与排印动效、形状裁剪与混合模式。
CSSVEC_QUERIES = [
    ("cssvec-svgpath", "topic:svg-path stars:>15"),
    ("cssvec-svgfilter", "topic:svg-filters stars:>15"),
    ("cssvec-svggradient", "topic:svg-gradient stars:>15"),
    ("cssvec-svgpattern", "topic:svg-pattern stars:>10"),
    ("cssvec-svgtools", "topic:svg-tools stars:>40"),
    ("cssvec-svgeditor", "topic:svg-editor stars:>40"),
    ("cssvec-svgcomponent", "topic:svg-component stars:>15"),
    ("cssvec-vectorlib", "topic:vector-library stars:>15"),
    ("cssvec-vectorize", "topic:vectorize stars:>20"),
    ("cssvec-geometry", "topic:geometry stars:>120"),
    ("cssvec-polygon", "topic:polygon stars:>15"),
    ("cssvec-bezier", "topic:bezier stars:>25"),
    ("cssvec-canvas2d", "topic:canvas2d stars:>25"),
    ("cssvec-canvasart", "topic:canvas-art stars:>15"),
    ("cssvec-csscontainer", "topic:container-queries stars:>15"),
    ("cssvec-cssproperty", "topic:css-properties stars:>15"),
    ("cssvec-cascadelayers", "topic:cascade-layers stars:>10"),
    ("cssvec-cssscope", "topic:css-scope stars:>10"),
    ("cssvec-csscustomprop", "topic:custom-properties stars:>15"),
    ("cssvec-cssnest", "topic:css-nesting stars:>10"),
    ("cssvec-cssanchor", "topic:anchor-positioning stars:>10"),
    ("cssvec-transitions", "topic:css-transitions stars:>30"),
    ("cssvec-keyframes", "topic:keyframes stars:>40"),
    ("cssvec-typography", "topic:typography stars:>150"),
    ("cssvec-variablefont", "topic:variable-font stars:>25"),
    ("cssvec-fontanim", "topic:font-animation stars:>10"),
    ("cssvec-textmotion", "topic:text-motion stars:>15"),
    ("cssvec-clippath", "topic:clip-path stars:>40"),
    ("cssvec-mask", "topic:css-mask stars:>25"),
    ("cssvec-blendmode", "topic:blend-mode stars:>20"),
    ("cssvec-filter", "topic:css-filter stars:>25"),
    ("cssvec-backdrop", "topic:backdrop-filter stars:>20"),
    ("cssvec-shape", "topic:css-shapes stars:>15"),
    ("cssvec-motionpath", "topic:motion-path stars:>15"),
    ("cssvec-houdini", "topic:houdini stars:>40"),
    ("cssvec-pixi", "topic:pixi.js stars:>100"),
    ("cssvec-fabric", "topic:fabricjs stars:>50"),
    ("cssvec-konva", "topic:konva stars:>40"),
    ("cssvec-twofold", "topic:twofold stars:>10"),
    ("cssvec-p5", "topic:p5js stars:>60"),
    ("cssvec-svgkit", "topic:svgkit stars:>15"),
    ("cssvec-vitepress", "topic:vitepress stars:>30"),
    ("cssvec-particlesjs", "topic:particles.js stars:>20"),
    ("cssvec-tweenmax", "topic:greensock stars:>25"),
]




# 第 70 轮新增：专攻「WebGL 与 Shader 渲染」与「空间与音画实验」这两个并列最薄的子分类。
# craft3 那组扫的是 WebGL/Shader 的大面（compute / SDF / 路径追踪 / 粒子 / 后期处理），
# spatial 那组扫的是 WebGL/WebGPU/Shader 与音频可视化的大面，两者都停在 2023–2024 年的技术栈：
# 这一组换更新的词，覆盖 GPU 驱动的几何与动画、纹理与压缩、Neural Rendering、
# WebGPU 计算与 AI 推理、生成式音频与语音模型、音频机器学习、沉浸式音频引擎与空间计算。
GPU3_QUERIES = [
    ("gpu3-neuralrender", "topic:neural-rendering stars:>40"),
    ("gpu3-gaussian", "\"Gaussian Splatting\" in:description stars:>30"),
    ("gpu3-neuraltexture", "\"neural texture\" in:description stars:>15"),
    ("gpu3-3dgen", "\"3D generation\" \"diffusion\" in:description stars:>20"),
    ("gpu3-texturegen", "\"text-to-3D\" in:description stars:>20"),
    ("gpu3-triangulate", "topic:triangulation stars:>40"),
    ("gpu3-meshopt", "\"mesh optimization\" in:description stars:>15"),
    ("gpu3-compute-render", "\"compute shader\" \"rendering\" in:description stars:>20"),
    ("gpu3-texturecompress", "\"texture compression\" in:description stars:>20"),
    ("gpu3-meshcompression", "\"mesh compression\" in:description stars:>20"),
    ("gpu3-gltf", "topic:gltf stars:>200"),
    ("gpu3-draco", "\"Draco\" \"compression\" in:description stars:>20"),
    ("gpu3-basis", "\"Basis Universal\" in:description stars:>10"),
    ("gpu3-rendergpu", "topic:rendering stars:>300"),
    ("gpu3-rdpgpu", "\"real-time rendering\" \"GPU\" in:description stars:>30"),
    ("gpu3-vrs", "\"variable rate shading\" in:description stars:>10"),
    ("gpu3-portal", "\"portal rendering\" in:description stars:>15"),
    ("gpu3-nanite", "\"Nanite\" in:description stars:>15"),
    ("gpu3-virtualtexture", "\"virtual texture\" in:description stars:>15"),
    ("gpu3-clustered", "\"clustered\" \"lighting\" in:description stars:>15"),
    ("gpu3-gpudriven", "\"GPU-driven\" in:description stars:>15"),
    ("gpu3-gi", "\"global illumination\" in:description stars:>25"),
    ("gpu3-ssr", "\"screen space\" in:description stars:>20"),
    ("gpu3-tbn", "\"temporal\" \"denoising\" in:description stars:>15"),
    ("gpu3-mlshader", "\"neural\" \"shader\" in:description stars:>15"),
    ("gpu3-sdf3d", "\"SDF\" \"raymarching\" in:description stars:>20"),
    ("gpu3-gpuinfo", "\"GPU\" \"capabilities\" in:description stars:>20"),
    ("gpu3-procedural3d", "\"procedural\" \"geometry\" in:description stars:>20"),
    ("gpu3-gpuanim", "\"GPU\" \"skinning\" in:description stars:>15"),
    ("gpu3-webgpuengine", "\"WebGPU\" \"engine\" in:description stars:>20"),
    ("gpu3-wgslib", "\"WGSL\" in:description stars:>25"),
    ("gpu3-shadergraph", "\"shader graph\" in:description stars:>15"),
    ("gpu3-visualscripting", "\"visual scripting\" in:description stars:>20"),
    ("gpu3-audioml", "\"audio\" \"machine learning\" in:description stars:>15"),
    ("gpu3-sourcesep", "\"source separation\" in:description stars:>15"),
    ("gpu3-audiocodec", "\"audio codec\" in:description stars:>20"),
    ("gpu3-speechaudio", "\"speech\" \"audio processing\" in:description stars:>15"),
    ("gpu3-sounddesign", "\"sound design\" in:description stars:>15"),
    ("gpu3-audiogen", "\"audio generation\" in:description stars:>15"),
    ("gpu3-texttospeech", "\"text-to-speech\" in:description stars:>40"),
    ("gpu3-soundfont", "\"soundfont\" in:description stars:>15"),
    ("gpu3-audiowasm", "\"audio\" \"WebAssembly\" in:description stars:>15"),
    ("gpu3-spatialaudio2", "\"spatial audio\" in:description stars:>25"),
    ("gpu3-ambisonics", "\"ambisonics\" in:description stars:>15"),
    ("gpu3-binaural", "\"binaural\" in:description stars:>20"),
    ("gpu3-audioworklet", "\"AudioWorklet\" in:description stars:>15"),
    ("gpu3-realtimeaudio", "\"realtime\" \"audio\" in:description stars:>25"),
    ("gpu3-webxr-audio", "\"WebXR\" \"audio\" in:description stars:>10"),
    ("gpu3-vr-audio", "\"virtual reality\" \"audio\" in:description stars:>15"),
    ("gpu3-spatialcompute", "\"spatial computing\" in:description stars:>25"),
    ("gpu3-volumetricvideo", "\"volumetric video\" in:description stars:>25"),
    ("gpu3-neuralrender2", "\"real-time\" \"neural rendering\" in:description stars:>10"),
]


# 第 73 轮新增：专攻「创意组件与游乐场」这个全站最薄子分类。
# 前几组扫的是渲染与动效的大面（spatial / craft / craft2 / craft3 / craft4 / cssvec / gpu3），
# 这一组换更细的检索词，覆盖创意组件库、在线游乐场与代码沙盒、
# 可视化编辑器与白板、生成式创作与 live coding 这几层。
PLAY_QUERIES = [
    ('play-component-lib', 'topic:component-library stars:>600'),
    ('play-ui-components', 'topic:ui-components stars:>400'),
    ('play-shadcn', 'topic:shadcn stars:>60'),
    ('play-reactui', 'topic:react-ui stars:>300'),
    ('play-animlib', 'topic:animation-library stars:>60'),
    ('play-playground', 'topic:playground stars:>120'),
    ('play-sandbox', 'topic:sandbox stars:>150'),
    ('play-repl', 'topic:repl stars:>80'),
    ('play-interactivetut', 'topic:interactive-tutorial stars:>40'),
    ('play-codesandbox', 'topic:code-sandbox stars:>15'),
    ('play-webcontainer', 'topic:webcontainer stars:>40'),
    ('play-sandpack', 'topic:sandpack stars:>15'),
    ('play-stackblitz', 'topic:stackblitz stars:>15'),
    ('play-p5', 'topic:p5js stars:>150'),
    ('play-openframeworks', 'topic:openframeworks stars:>40'),
    ('play-nannou', 'topic:nannou stars:>20'),
    ('play-3dmodel', 'topic:3d-model stars:>150'),
    ('play-modelviewer', 'topic:model-viewer stars:>15'),
    ('play-gltfviewer', 'topic:gltf-viewer stars:>15'),
    ('play-whiteboard', 'topic:whiteboard stars:>200'),
    ('play-diagram', 'topic:diagram stars:>300'),
    ('play-flowchart', 'topic:flowchart stars:>200'),
    ('play-canvaseditor', 'topic:canvas-editor stars:>25'),
    ('play-excalidraw', 'topic:excalidraw stars:>20'),
    ('play-tldraw', 'topic:tldraw stars:>20'),
    ('play-prototyping', 'topic:prototyping stars:>100'),
    ('play-wireframing', 'topic:wireframing stars:>60'),
    ('play-visualprog', 'topic:visual-programming stars:>150'),
    ('play-nodebased', 'topic:node-based stars:>40'),
    ('play-shadereditor', 'topic:shader-editor stars:>15'),
    ('play-glsleditor', 'topic:glsl-editor stars:>10'),
    ('play-audioeditor', 'topic:audio-editor stars:>40'),
    ('play-musiceditor', 'topic:music-editor stars:>30'),
    ('play-waveform', 'topic:waveform stars:>50'),
    ('play-generative', 'topic:generative stars:>150'),
    ('play-nftgen', 'topic:nft-generator stars:>30'),
    ('play-ascii', 'topic:ascii stars:>60'),
    ('play-2dengine', 'topic:2d-game-engine stars:>40'),
    ('play-browsergame', 'topic:browser-game stars:>80'),
    ('play-webxrar', 'topic:webxr-ar stars:>20'),
    ('play-arjs', 'topic:ar.js stars:>30'),
    ('play-designtool', 'topic:design-tool stars:>100'),
    ('play-visprog2', '"visual programming" in:description stars:>60'),
    ('play-desc-sandbox', '"online sandbox" in:description stars:>30'),
    ('play-desc-editor', '"visual editor" in:description stars:>40'),
    ('play-desc-playground', '"playground" in:description "components" stars:>30'),
    ('play-desc-creative', '"creative coding" in:description stars:>40'),
    ('play-desc-sketcher', '"live coding" in:description stars:>30'),
]


# 第 103 轮新增：专攻「标杆创意官网」这个全站最薄的子分类。
# 前面几组扫的是渲染、动效、创意组件的技术面（WebGL / Shader / CSS / 物理 / 组件库），
# 这一组换成品类词：获奖感官网、作品集、品牌落地页、工作室官网、创意建站框架。
BENCHMARK_QUERIES = [
    ('bench-awwwards', 'topic:awwwards stars:>20'),
    ('bench-awwwards-name', 'awwwards in:name stars:>15'),
    ('bench-award-desc', '"award winning" in:description stars:>30'),
    ('bench-awardsite', 'topic:award-winning-website'),
    ('bench-creative', 'topic:creative-website stars:>15'),
    ('bench-portfolio-site', 'topic:portfolio-website stars:>40'),
    ('bench-agency', 'topic:agency-website stars:>15'),
    ('bench-landing', 'topic:landing-page stars:>500'),
    ('bench-webdesign', 'topic:web-design stars:>120'),
    ('bench-showcase', 'topic:showcase stars:>60'),
    ('bench-studio', 'topic:studio-website stars:>10'),
    ('bench-clone', '"site clone" in:description stars:>20'),
    ('bench-spline', 'topic:spline-3d stars:>50'),
    ('bench-portfolio-desc', '"portfolio" in:description topic:react stars:>100'),
]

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
    parser.add_argument("--set", default="spatial",
                        choices=["spatial", "craft", "craft2", "craft3", "craft4", "cssvec", "gpu3", "play", "benchmark", "all"], help="要跑的检索组")
    parser.add_argument("--per-page", type=int, default=0, help="覆盖每页条数（0=按组默认）")
    parser.add_argument("--pages", type=int, default=0, help="覆盖翻页数（0=按组默认）")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)

    if arguments.set == "spatial":
        plan = [(label, query, 50, 2) for label, query in SPATIAL_QUERIES]
    elif arguments.set == "craft":
        plan = [(label, query, 50, 2) for label, query in CRAFT_QUERIES]
    elif arguments.set == "craft2":
        plan = [(label, query, 50, 2) for label, query in CRAFT2_QUERIES]
    elif arguments.set == "craft3":
        plan = [(label, query, 50, 2) for label, query in CRAFT3_QUERIES]
    elif arguments.set == "craft4":
        plan = [(label, query, 50, 2) for label, query in CRAFT4_QUERIES]
    elif arguments.set == "cssvec":
        plan = [(label, query, 50, 2) for label, query in CSSVEC_QUERIES]
    elif arguments.set == "play":
        plan = [(label, query, 50, 2) for label, query in PLAY_QUERIES]
    elif arguments.set == "gpu3":
        plan = [(label, query, 50, 2) for label, query in GPU3_QUERIES]
    elif arguments.set == "benchmark":
        plan = [(label, query, 50, 2) for label, query in BENCHMARK_QUERIES]
    else:
        plan = ([(label, query, 50, 2) for label, query in SPATIAL_QUERIES]
                + [(label, query, 50, 2) for label, query in CRAFT_QUERIES]
                + [(label, query, 50, 2) for label, query in CRAFT2_QUERIES]
                + [(label, query, 50, 2) for label, query in CRAFT3_QUERIES]
                + [(label, query, 50, 2) for label, query in CRAFT4_QUERIES]
                + [(label, query, 50, 2) for label, query in CSSVEC_QUERIES]
                + [(label, query, 50, 2) for label, query in GPU3_QUERIES]
                + [(label, query, 50, 2) for label, query in PLAY_QUERIES]
                + [(label, query, 50, 2) for label, query in BENCHMARK_QUERIES])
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

    # 候选池 = 本栏目全部缓存的并集
    all_repos: dict[str, dict] = {}
    for item in sorted(CACHE.glob("*.json")):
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