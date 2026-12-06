#!/usr/bin/env python3
"""「AIGC 创作」与「游戏开发」两个新栏目的候选采集。

扫面：GitHub（高星择优）、B 站（关键词检索 + 播放量择优）。
小红书 / 抖音 / 小黑盒 / X 这几家用公开接口探不到（反爬或域名不可达），
每次运行都实测一遍并把可达性写进报告，探到了就接进来，探不到就如实记「不可达」。

GitHub 用本机 gh CLI 已登录的账号（搜索 30 次/分），token 只在内存里用。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "studio"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"
BILI_API = "https://api.bilibili.com/x/web-interface/search/all/v2"

# 每个子分类：GitHub 检索式 + B 站关键词 + 该子分类的判定词
AIGC_GROUPS: dict[str, dict] = {
    "AI 图片生成": {
        "queries": [
            "topic:stable-diffusion stars:>800", "topic:text-to-image stars:>300",
            "topic:comfyui stars:>300", "topic:ai-image-generation stars:>200",
            "diffusion model in:name stars:>400", "image generation in:name,description stars:>600",
            "flux model in:name stars:>200", "sdxl in:name stars:>500",
            "controlnet in:name stars:>500", "topic:img2img stars:>200",
        ],
        "bili": ["AI绘画", "ComfyUI教程", "SDXL绘画", "AI生成图片"],
        "keywords": ["image generation", "text-to-image", "diffusion", "comfyui", "stable diffusion",
                     "sdxl", "flux", "img2img", "inpainting", "lora", "upscal", "controlnet"],
    },
    "短视频创作": {
        # 稀薄子分类：单独调低星标下限，让 stars:>20 这类长尾检索式真正生效。
        "min_stars": 30,
        "queries": [
            "faceless video generator in:description stars:20..149",
            "short video batch generator in:description stars:20..149",
            "youtube shorts creator in:description stars:20..149",
            "tiktok video automation in:description stars:20..149",
            "topic:short-form-video stars:>20",
            "vertical video generator stars:>30",
            "reels automation stars:>20",
            "batch short video maker stars:>20",
            "youtube short auto clip stars:>30",
            "tiktok content automation stars:>30",
            "short video workflow ffmpeg stars:>30",
            "topic:faceless-video-maker stars:>20",
            "short video editor ai stars:>50",
            "bulk short video generator stars:>20",
            "topic:short-video stars:>100", "short video generator in:name,description stars:>200",
            "topic:faceless-video stars:>100", "topic:tiktok stars:>300",
            "ai video generator in:description stars:>300", "batch video in:name,description stars:>100",
            "topic:shorts-generator stars:>20",
            "youtube shorts automation stars:>20",
            "faceless channel automation stars:>20",
            "tiktok video generator stars:>50",
        
        "shorts maker ai stars:>30",
        "topic:short-video stars:>30",
        "ai video clip generator stars:>30",
        "batch video generation pipeline stars:>30",
        "youtube shorts automation stars:>30",
        "script to short video stars:>30",
        "ai vlog generator stars:>20",
        "ai short drama generator stars:>30",
        "vertical video generation ai stars:>30",],
        "bili": ["AI短视频", "短视频AI生成", "AI视频工作流", "AI短视频教程", "口播视频批量", "AI视频号",
                    "短视频批量剪辑",
                    "短视频一键生成",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  "数字人口播视频制作",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  "AI短视频批量生成",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  "无人出镜视频教程",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  "短视频一键成片",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  ],
        "keywords": ["short video", "faceless", "tiktok", "reels", "batch video", "video generator"],
    },
    "电影与影视创作": {
        # 稀薄子分类：检索式表里本来就写着 stars:>10 的长尾意图，被全局下限压掉了。
        "min_stars": 30,
        "queries": [
            "ai short drama generator in:description stars:25..149",
            "storyboard generator ai in:description stars:25..149",
            "script to storyboard ai in:description stars:25..149",
            "ai movie trailer generator in:description stars:25..149",
            "ai anime episode generation in:description stars:25..149",
            "topic:storyboard stars:>100", "ai film in:name,description stars:>100",
            "topic:screenplay stars:>100", "movie generation in:description stars:>200",
            "script to video in:description stars:>50",
            "topic:ai-film stars:>20",
            "storyboard generator stars:>30",
            "ai screenplay stars:>20",
            "short drama ai stars:>20",
            "ai anime video stars:>30",
            "topic:ai-storyboard stars:>10",
            "topic:screenplay-ai stars:>10",
            "ai comic video generator stars:>20",
            "character consistency ai video stars:>20",
            "topic:storyboard-generator stars:>20",
            "ai film trailer generator stars:>20",
            "cinematic video generation stars:>30",
            "ai movie dubbing stars:>20",
            "ai episode generation stars:>20",
            "shot list generator ai stars:>20",
            "video scene generation stars:>20",
            "ai storyboard to video stars:>20",
            "ai video dubbing in:description stars:>20",
            "ai animation pipeline stars:>20",
            "topic:ai-cinematic stars:>10",
            "topic:ai-movie stars:>20",
            "topic:ai-animation stars:>30",
        ],
        "bili": ["AI电影", "AI短剧", "AI分镜", "AI漫剧", "AI短剧教程", "AI分镜教程", "AI动画制作",
                     "AI漫剧制作", "AI短剧工作流", "AI影视创作", "AI电影工作流", "AI短剧批量生产", "AI动画电影", "AI影视配音"],
        "keywords": ["film", "movie", "cinema", "screenplay", "storyboard", "script to video", "drama"],
    },
    "字幕与转写": {
        "min_stars": 30,
        "queries": [
            "subtitle in:name,description stars:>300", "topic:subtitles stars:>200",
            "whisper subtitle in:description stars:>200", "topic:speech-to-text stars:>800",
            "topic:asr stars:>500", "caption in:name,description stars:>400",
        ],
        "bili": ["AI字幕", "语音转文字", "自动加字幕"],
        "keywords": ["subtitle", "caption", "speech-to-text", "asr", "transcri", "whisper"],
    },
    "剪辑与自动成片": {
        "min_stars": 30,
        "queries": [
            "auto clip long video in:description stars:25..149",
            "batch subtitle burn video in:description stars:25..149",
            "ai video editor automation in:description stars:25..149",
            "topic:auto-editor stars:>100",
            "topic:auto-cut stars:>20", "video montage in:name stars:>50",
            "shorts generator in:name stars:>50", "topic:video-maker stars:>20",
            "caption burn in:name stars:>30",
            "auto editor in:name,description stars:>50",
            "batch clip in:name,description stars:>30",
            "shorts maker in:name stars:>30",
            "ffmpeg batch in:description stars:>30",
            "auto subtitles in:description stars:>50",
            "reels generator in:name stars:>30",
            "video cut in:name stars:>50", "ai video editor in:name,description stars:>200",
            "topic:video-editing stars:>300", "automatic editing in:description stars:>100",
            "topic:ffmpeg stars:>2000", "topic:moviepy stars:>200",
            "topic:auto-subtitle stars:>50",
            "video clipping automation stars:>50",
            "topic:ffmpeg-ui stars:>30",
            "silence removal video stars:>20",
            "topic:video-trimming stars:>20",
            "auto cut highlights stars:>20",
        
        "auto editor video stars:>50",
        "automatic video editing stars:>50",
        "moviepy in:name stars:>100",
        "pyvideoedit in:name stars:>20",
        "video cutting automation stars:>50",
        "ai clip generator stars:>50",
        "auto cut video stars:>30",
        "ffmpeg batch edit stars:>50",
        "topic:auto-editing stars:>10",
        "subtitle burn in stars:>20",
        "short video assembly tool stars:>30",
        "video highlight generator stars:>50",],
        "bili": ["AI剪辑", "自动剪辑", "剪映教程", "AI自动成片", "口播视频批量",
                 "自动成片工具", "批量剪辑软件", "AI视频切片"
                 "AI自动剪辑教程",
                 "视频批量剪辑工具",
                 "一键成片工具",
                 "剪映自动化脚本",],
        "keywords": ["video editing", "auto edit", "editor", "timeline", "clip", "render video", "montage", "auto-cut", "burn", "caption"],
    },
    "配音与语音合成": {
        "min_stars": 30,
        "queries": [
            "topic:text-to-speech stars:>800", "topic:tts stars:>500",
            "topic:voice-synthesis stars:>200", "ai dubbing in:description stars:>100",
            "elevenlabs in:description stars:>200", "topic:speech-synthesis stars:>200",
        ],
        "bili": ["AI配音", "文字转语音", "TTS配音"],
        "keywords": ["text-to-speech", "tts", "voice synthesis", "dubbing", "speech"],
    },
    "语音克隆": {
        "pages": 2,
        "min_stars": 30,
        "queries": [
            "voice cloning model in:description stars:25..149",
            "rvc voice conversion in:description stars:25..149",
            "zero shot tts voice in:description stars:25..149",
            "topic:voice-clone-webui stars:>150",
            "singing voice conversion model stars:>150",
            "voice conversion realtime stars:>150",
            "speaker encoder embedding stars:>150",
            "timbre cloning model stars:>150",
            "voice conversion dataset stars:>150",
            "rvc webui stars:>150",
            "voice clone chinese model stars:>150",
            "tts voice cloning api stars:>150",
            "voice conversion toolkit stars:>150",
            "topic:voice-cloning stars:>150", "voice clone in:name,description stars:>200",
            "topic:voice-clone stars:>150", "rvc in:name stars:>200",
            "gpt-sovits in:name stars:>150", "fish-speech in:name stars:>150",
            "topic:cosyvoice stars:>150",
            "xtts in:name stars:>150", "fish-speech in:name stars:>150",
            "openvoice in:name stars:>150", "melotts in:name stars:>150",
            "gpt-sovits in:name stars:>150", "so-vits-svc in:name stars:>150",
            "applio in:name stars:>150", "tortoise-tts in:name stars:>150",
            "chatterbox in:name stars:>150", "index-tts in:name stars:>150",
            "opencosy in:name stars:>150", "voice-changer in:name stars:>150",
            "voice cloning app in:description stars:>150",
            "topic:voice-conversion stars:>150",
            "speaker embedding in:description stars:>150",
            "timbre clone in:name,description stars:>150",
            "voice cloning model stars:>150",
            "topic:rvc stars:>150",
            "voice conversion webui stars:>150",
            "zero shot voice clone stars:>150",
            "topic:speaker-diarization stars:>150",
            "topic:tts-models stars:>150",
            "emotional voice cloning stars:>150",
            "voice cloning api in:name,description stars:>150",
            "voice clone webui stars:>150",
            "instant voice cloning stars:>150",
            "zero shot tts stars:>150",
            "custom voice model training stars:>150",
            "voice clone chinese in:description stars:>150",
            "ai singing voice conversion stars:>150",
            "voice cloning discord in:description stars:>150",
            "emotion control tts stars:>150",
            "multilingual tts in:name stars:>150",
            "topic:voice-cloning-api stars:>150",
            "topic:speech-synthesis stars:>150",
            "topic:tts-engine stars:>150",
        
        "voice cloning model stars:>150",
        "speaker cloning tts stars:>150",
        "voice clone api service stars:>150",
        "zero shot voice cloning stars:>150",
        "voice cloning toolkit stars:>150",
        "ai voice clone app stars:>150",
        "voice clone realtime stars:>150",
        "speech synthesis voice cloning stars:>150",
        "custom voice ai stars:>150",
        "voice cloning chinese model stars:>150",
        "vits voice clone stars:>150",],
        "bili": ["语音克隆", "声音克隆", "语音克隆教程", "RVC", "变声", "声音复刻", "音色复刻",
                    "音色克隆网页",
                    "声音克隆模型训练",
                 "变声器制作", "语音克隆模型", "音色训练教程", "实时语音克隆", "声音克隆网页版", "AI翻唱制作", "语音克隆手机版"
                 "AI声音克隆工具推荐",
                 "语音克隆模型部署",
                 "免费音色克隆网站",
                 "AI配音克隆教程",],
        "keywords": ["voice clon", "voice conversion", "rvc", "sovits", "tts voice", "speaker embedding"],
    },
    "图生视频": {
        "min_stars": 30,
        "queries": [
            "topic:image-to-video stars:>100",
            "image animation in:name stars:>100", "topic:img2video stars:>20",
            "ai video diffusion in:name stars:>50", "animate picture stars:>30",
            "video frame interpolation in:description stars:>100",
            "framepack in:name stars:>50", "mimicmotion in:name stars:>20",
            "wan2.2 in:name stars:>20", "hunyuanvideo in:name stars:>20",
            "animatediff in:name stars:>50", "dynamiCrafter in:name stars:>50",
            "stable-video-diffusion in:name stars:>50", "svd in:name stars:>50",
            "i2vgen in:name stars:>20", "show-1 in:name stars:>50",
            "anipose in:name stars:>20", "musetalk in:name stars:>100",
            "latent-sync in:name stars:>50", "wav2lip in:name stars:>200", "image to video in:name,description stars:>200",
            "topic:video-generation stars:>200", "wan2 in:name stars:>50",
            "cogvideo in:name stars:>100", "hunyuanvideo in:name stars:>20",
            "topic:ltx-video stars:>20", "mochi diffusion in:description stars:>50",
        ],
        "bili": ["图生视频", "图片转视频", "AI视频生成", "静态图转动态", "AI图生视频教程"],
        "keywords": ["image-to-video", "image to video", "video generation", "video diffusion",
                     "i2v", "animate image", "animate", "animation", "interpolat", "motion"],
    },
    "成本与开支平衡": {
        "pages": 2,
        # 稀薄子分类：头部仓库早已收尽，缺的是中段长尾。
        "min_stars": 30,
        "queries": [
            "token usage cost tracker in:description stars:25..149",
            "cost tracking coding agent in:description stars:25..149",
            "llm cost dashboard in:description stars:25..149",
            "prompt cache cost savings in:description stars:25..149",
            "model routing cheaper model in:description stars:25..149",
            "usage and cost tracking llm in:description stars:25..149",
            "token spend analytics in:description stars:25..149",
            "ai gateway cost control in:description stars:25..149",
            "token budget quota in:description stars:25..149",
            "llm price compare in:description stars:25..149",
            "token cost calculator llm in:name,description stars:25..149",
            "spend tracking ai agent in:description stars:25..149",
            "cloud cost k8s gpu in:description stars:25..149",
            "llm price per token compare in:description stars:25..149",
            "ai budget quota limits in:description stars:25..149",
            "cost comparison openai anthropic in:description stars:25..149",
            "cheap inference stars:>150",
            "self hosted saves cost stars:>150",
            "topic:llm-price-comparison stars:>150",
            "topic:ai-pricing stars:>150",
            "price per million tokens stars:>150",
            "budget guardrails llm stars:>150",
            "cost aware routing stars:>150",
            "spend limit proxy stars:>150",
            "free tier tracking stars:>150",
            "token savings cache stars:>150",
            "reduce token usage stars:>150",
            "prompt compression cost stars:>150",
            "cheap gpt alternative stars:>150",
            "open source substitute cheaper stars:>150",
            "cost per request api stars:>150",
            "llm cost optimization in:name,description stars:>150",
            "llm pricing in:name stars:>150", "topic:llm-pricing stars:>150",
            "ai cost tracker stars:>150", "token cost in:description stars:>150",
            "cloud cost optimization stars:>200",
            "topic:llm-cost stars:>150", "ai cost analysis in:description stars:>150",
            "token pricing in:name,description stars:>150",
            "topic:finops stars:>150", "gpu cost in:description stars:>150",
            "topic:llm-cost-tracking stars:>150",
            "ai spend monitoring stars:>150",
            "token budget manager stars:>150",
            "llm cost calculator stars:>150",
            "open source vs api cost stars:>150",
            "topic:ai-cost stars:>150",
            "ai inference cost tracker stars:>150",
            "topic:token-usage stars:>150",
            "llm price comparison stars:>150",
            "ai spend dashboard stars:>150",
            "prompt cost calculator stars:>150",
            "topic:cost-optimization stars:>150",
            "local vs api cost in:description stars:>150",
            "open source alternative to api in:description stars:>150",
            "semantic cache in:name,description stars:>150",
            "prompt caching in:name,description stars:>150",
            "batch api discount in:description stars:>150",
            "ai model router cost in:name,description stars:>150",
            "local llm inference cost stars:>150",
            "cost per token in:description stars:>150",
            "free tier vs paid in:description stars:>150",
            "ai bill analysis in:description stars:>150",
            "spend anomaly detection stars:>150",
            "gpu rental price comparison stars:>150",
            "topic:cost-saving stars:>150",
            "topic:inference-cost stars:>150",
        
        "llm spend dashboard in:description stars:>150",
        "ai api cost comparison stars:>150",
        "token usage tracker stars:>150",
        "prompt token counter stars:>150",
        "context cache cost stars:>150",
        "model routing cost optimization stars:>150",
        "ai compute cost estimator stars:>150",
        "llm pricing calculator stars:>150",
        "subscription vs api cost stars:>150",
        "open source vs paid model stars:>150",
        "cost of ownership ai stars:>150",
        "finops for ai teams stars:>150",
        "topic:llm-pricing stars:>150",
        "gpu spot pricing comparison stars:>150",],
        "bili": ["AI成本", "API价格对比", "AI推理成本", "Token成本对比",
                    "api费用对比",
                    "大模型价格表",
                    "ai成本账单",
                    "推理费用计算",
                 "token价格", "免费额度", "AI工具省钱", "token",
                 "AI成本核算", "大模型价格对比", "token用量统计", "AI省钱技巧", "AI账单分析", "本地部署成本", "API还是本地", "推理成本对比"
                 "AI API费用对比",
                 "大模型成本核算",
                 "本地部署还是API",
                 "AI推理服务器成本",],
        "keywords": ["cost", "pricing", "price", "budget", "spend", "expense", "finops", "cheaper", "optimi.*cost"],
    },
    "稳定输出策略": {
        "min_stars": 30,
        "queries": [
            "stable diffusion workflow in:name,description stars:>100",
            "ai workflow in:name,description stars:>150", "topic:workflow stars:>100",
            "consistency in:name,description stars:>50", "batch generation pipeline in:description stars:>50",
            "ai reproducible workflow in:description stars:>50",
            "seed control in:name,description stars:>100",
            "topic:consistency in:name stars:>50",
            "ai upscaling pipeline in:description stars:>50",
            "consistency model in:name,description stars:>50",
            "ip-adapter in:name stars:>50", "ipadapter in:name stars:>50",
            "latent consistency in:name,description stars:>20",
            "seed locking in:description stars:>30",
            "reproducible generation in:description stars:>30",
            "character consistency in:description stars:>30",
            "workflow api in:description stars:>30",
        ],
        "bili": ["AI出图技巧", "工作流复用", "AI绘画参数", "AI出图一致性", "批量出图工作流"],
        "keywords": ["reproduc", "consistent", "consistency", "deterministic", "workflow", "pipeline", "seed", "batch"],
    },
    "真人质感": {
        "min_stars": 30,
        "queries": [
            "face swap ai model in:description stars:25..149",
            "ai portrait photo generator in:description stars:25..149",
            "photo avatar lip sync in:description stars:25..149",
            "photorealistic in:name,description stars:>100",
            "topic:photorealistic stars:>50", "realistic portrait in:name stars:>100",
            "human face generation stars:>50", "topic:face-swapping stars:>50",
            "lipsync in:name stars:>200",
            "talking head in:name stars:>50",
            "live portrait in:name stars:>50",
            "photo ai in:name,description stars:>100",
            "portrait animation in:name,description stars:>50",
            "topic:realistic in:name stars:>100", "human likeness in:description stars:>50",
            "topic:face-swap stars:>200", "topic:deepfake stars:>100",
        ],
        "bili": ["AI真人感", "AI换脸", "AI写真", "数字人生成", "AI人脸一致性"],
        "keywords": ["photorealistic", "realistic", "human", "face swap", "deepfake", "lifelike", "portrait", "lipsync", "avatar", "talking head"],
    },
    "低成本高质量视频生成": {
        "min_stars": 30,
        "queries": [
            "cheap text to video model in:description stars:25..149",
            "local video generation model in:description stars:25..149",
            "video generation low gpu memory in:description stars:25..149",
            "open source video model weights in:description stars:25..149",
            "video model training dataset prepare in:description stars:25..149",
            "comfyui video workflow lora in:description stars:25..149",
            "text to video lightweight model in:description stars:25..149",
            "video generation cpu offload in:description stars:25..149",
            "video generation model evaluation benchmark in:description stars:25..149",
            "video generation model training stars:>150",
            "distilled video generation stars:>150",
            "video generation quantization stars:>150",
            "lightweight video diffusion stars:>150",
            "video model consumer gpu stars:>150",
            "topic:open-source-video-model stars:>150",
            "video synthesis model stars:>150",
            "video generation lora training stars:>150",
            "fast video generation model stars:>150",
            "topic:cheap-video-generation stars:>150",
            "video generation api in:description stars:>150",
            "video generation local in:description stars:>150",
            "free video model in:description stars:>150",
            "video api pricing in:description stars:>150",
            "open source video generation in:description stars:>150",
            "ai video on consumer gpu in:description stars:>150",
            "ai video api in:name,description stars:>150", "video generation model in:name stars:>150",
            "open source video model stars:>150", "topic:ai-video stars:>150",
            "wan2.1 in:name stars:>150", "video synthesis in:description stars:>150",
            "cheap video generation in:description stars:>150",
            "kling in:name stars:>150", "topic:veo stars:>150",
            "topic:sora stars:>150", "ai video sdk in:description stars:>150",
            "topic:video-generation stars:>150",
            "topic:wan-video stars:>150",
            "topic:hunyuan-video stars:>150",
            "topic:video-diffusion stars:>150",
            "text to video local in:description stars:>150",
            "topic:motion-generation stars:>150",
            "topic:wan2.2 stars:>150",
            "topic:cogvideox stars:>150",
            "video diffusion consumer gpu stars:>150",
            "topic:video-generation-api stars:>150",
            "text2video local stars:>150",
            "topic:frame-interpolation stars:>150",
            "video generation model vram in:description stars:>150",
            "text to video consumer gpu in:description stars:>150",
            "efficient video diffusion in:name,description stars:>150",
            "lightweight video model stars:>150",
            "few step video generation stars:>150",
            "real time video generation stars:>150",
            "video model quantization stars:>150",
            "video generation on laptop stars:>150",
            "video diffusion distilled stars:>150",
            "video upscaling in:name stars:>150",
            "topic:video-upscaling stars:>150",
            "topic:video-efficiency stars:>150",
            "topic:low-resource-video stars:>150",
            "video interpolation open source stars:>150",
        
        "consumer gpu video generation in:description stars:>150",
        "video generation 8gb vram stars:>150",
        "video generation 4gb vram stars:>150",
        "lightweight video diffusion in:name stars:>150",
        "video model distilled in:name,description stars:>150",
        "few step video diffusion stars:>150",
        "open source text to video stars:>150",
        "video generation without gpu in:description stars:>150",
        "video generation sdxl in:description stars:>150",
        "wan video model stars:>150",
        "hunyuan video model stars:>150",
        "mochi video model stars:>150",
        "video generation colab in:description stars:>150",
        "realtime video generation stars:>150",
        "video generation image conditioned stars:>150",
        "video frame interpolation webui stars:>150",],
        "pages": 2,
        "bili": ["AI视频免费", "AI视频工具推荐", "可灵AI", "开源视频模型", "AI视频性价比",
                    "开源视频模型本地部署",
                    "视频模型量化",
                 "本地跑视频模型", "视频生成平替",
                 "开源视频模型本地部署", "免费视频生成模型", "低显存跑视频模型", "低显存视频生成", "视频模型量化", "视频生成蒸馏", "视频插帧开源"
                 "AI视频本地部署显卡",
                 "视频生成模型推荐",
                 "开源视频模型排行",
                 "AI视频免费生成",],
        "keywords": ["video generation api", "video generation model", "video synthesis", "open source video", "affordable video", "cheap video", "sora", "veo", "kling",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     "wan",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     "ltx",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     "mochi",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     "cogvideo",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     ],
    },
    "Skill 与 Agent Harness": {
        "min_stars": 30,
        "queries": [
            "video agent skill in:name,description stars:>20",
            "mcp server video in:description stars:>50",
            "claude skill video in:description stars:>20",
            "topic:agent-skills stars:>100", "agent harness video in:description stars:>50",
            "openclaw skill in:name,description stars:>20",
        ],
        "bili": ["AI Skill", "Agent 视频工作流"],
        "keywords": ["skill", "mcp", "agent harness", "claude skill", "openclaw"],
    },
}

GAME_GROUPS: dict[str, dict] = {
    "工具与引擎": {
        "queries": [
            "topic:game-engine stars:>1500",
            "topic:cross-platform-engine stars:>50",
            "topic:voxel-engine stars:>50",
            "game engine framework in:name stars:>200",
            "love2d in:name stars:>50", "cocos-creator in:name stars:>50",
            "phaser in:name stars:>50", "raylib in:name stars:>50",
            "defold in:name stars:>50", "o3de in:name stars:>50",
            "gamemaker in:name stars:>50", "flame in:name stars:>50",
            "kaboom in:name stars:>100", "microstudio in:name stars:>20",
            "stride3d in:name stars:>20", "torque3d in:name stars:>20",
            "monkey in:name stars:>50", "haxe in:name stars:>50", "topic:godot stars:>800",
            "topic:unity3d stars:>1000", "topic:unreal-engine stars:>800",
            "topic:game-development stars:>2000", "game engine in:name stars:>500",
            "topic:raylib stars:>400", "topic:pygame stars:>400",
            "topic:gamedev-toolkit stars:>50", "topic:level-editor stars:>50",
        ],
        "bili": ["独立游戏引擎", "Godot教程", "游戏开发工具"],
        "keywords": ["engine", "editor", "toolkit", "framework", "sdk", "toolchain", "runtime"],
    },
    "教程与路线": {
        "min_stars": 30,
        "queries": [
            "godot tutorial in:name,description stars:25..149",
            "unity learning path in:description stars:25..149",
            "game development course in:description stars:25..149",
            "game development tutorial in:name,description stars:>200",
            "game programming guide in:name,description stars:>100",
            "game dev handbook in:name,description stars:>50",
            "learn to make games in:description stars:>50",
            "game jam resources in:description stars:>30",
            "topic:game-jam stars:>100",
            "topic:game-tutorial stars:>50", "learn game development in:name,description stars:>100",
            "game programming book in:name,description stars:>100",
            "topic:gamedev-course stars:>20",
            "awesome gamedev in:name stars:>50",
            "awesome game development in:name stars:>50",
            "game programming book in:name stars:>30",
            "gamedev curriculum in:name,description stars:>30",
            "gamedev roadmap in:name,description stars:>30",
            "learn gamedev in:description stars:>50",
            "game design book in:name stars:>30",
            "gamedev resources in:name,description stars:>50",
            "game development roadmap in:name,description stars:>30",
            "topic:gamedev-tutorial stars:>20",
            "learn game programming stars:>30",
            "topic:indie-game-dev stars:>100",
            "topic:game-dev-course stars:>20",
            "game development book in:name stars:>50",
            "topic:indie-game-tutorial stars:>20",
            "godot course in:name,description stars:>50",
            "unity learning path stars:>20",
            "topic:gamedev-book stars:>20",
            "game development in:name,description stars:>2000",
            "topic:game-development stars:>500",
            "game programming patterns stars:>100",
            "gamedev cheatsheet in:name,description stars:>20",
            "gamedev wiki stars:>30",
            "godot tutorial in:name,description stars:>50",
            "unreal tutorial in:name,description stars:>50",
            "unity tutorial in:name,description stars:>50",
            "raylib tutorial stars:>20",
            "make games from scratch in:description stars:>30",
            "game dev notes in:name,description stars:>20",
            "awesome game engine stars:>20",
            "game math for programmers stars:>30",
            "topic:learn-game-dev stars:>20",
        
        "unity shader tutorial stars:>50",
        "unreal tutorial project stars:>50",
        "godot tutorial project stars:>30",
        "game programming course stars:>50",
        "game engine tutorial series stars:>30",
        "topic:game-dev-tutorial stars:>50",
        "learn game dev path stars:>30",
        "gamedev source code learning stars:>30",
        "game jam starter kit stars:>30",
        "3d game programming tutorial stars:>30",],
        "bili": ["游戏开发教程", "独立开发教程", "游戏编程学习", "游戏开发路线图", "Godot入门",
                 "游戏开发自学", "独立游戏开发教程", "游戏开发入门",
                 "游戏开发学习路线", "游戏引擎教程", "Unity教程", "Unreal教程", "游戏编程入门"
                 "引擎源码阅读",
                 "游戏开发课程",
                 "Unity项目实战",
                 "Unreal项目实战",],
        "keywords": ["tutorial", "course", "learn", "guide", "roadmap", "book", "handbook", "curriculum", "bootcamp", "curated list", "sample",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             "awesome",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             ],
    },
    "美术资产": {
        "min_stars": 30,
        "queries": [
            "topic:game-assets stars:>200", "game assets in:name,description stars:>200",
            "topic:3d-models stars:>1000", "topic:sprites stars:>100",
            "topic:game-art stars:>100", "free game assets in:description stars:>200",
            "topic:lowpoly stars:>300",
            "unity package in:name stars:>50",
            "blender addon in:name stars:>50",
            "sprite pack in:name,description stars:>50",
            "tilemap in:name stars:>50",
            "asset store in:name,description stars:>50",
            "free game art in:description stars:>50",
            "3d model pack in:description stars:>50",
        ],
        "bili": ["免费素材", "游戏美术资源", "像素素材"],
        "keywords": ["asset", "sprite", "texture", "3d model", "mesh", "animation pack", "audio"],
    },
    "玩法与关卡": {
        "min_stars": 30,
        "queries": [
            "procedural level generation in:description stars:20..149",
            "roguelike generator in:description stars:20..149",
            "level design tutorial stars:>50",
            "game mechanic plugin stars:>30",
            "roguelike generator stars:>50",
            "procedural dungeon stars:>50",
            "topic:tilemap stars:>50",
            "level editor tool stars:>50",
            "puzzle mechanic framework stars:>30",
            "game jam entry stars:>20",
            "game design document template stars:>30",
            "tilemap autotiling stars:>30",
            "topic:game-design stars:>200",
            "level editor tool in:name,description stars:>100",
            "game jam template in:description stars:>50",
            "topic:game-loop stars:>30",
            "gamedev-jam in:name stars:>50",
            "level editor in:name,description stars:>50",
            "ecs framework in:name,description stars:>50",
            "procedural generation in:name stars:>100",
            "roguelike framework in:name stars:>50",
            "game jam template in:name,description stars:>30", "level design in:name,description stars:>100",
            "topic:roguelike stars:>500", "topic:procedural-generation stars:>500",
            "game jam in:name,description stars:>50",
            "topic:level-design stars:>50",
            "topic:roguelike-generator stars:>30",
            "procedural level generation stars:>50",
            "topic:game-mechanics stars:>20",
            "dungeon generator game stars:>30",
            "topic:game-ecs stars:>30",
        
        "level design tutorial stars:>50",
        "gameplay programming stars:>50",
        "roguelike generator stars:>50",
        "puzzle game implementation stars:>50",
        "game mechanic framework stars:>30",
        "level editor tool stars:>30",
        "gameplay system framework stars:>30",
        "tile map roguelike stars:>30",
        "game state machine stars:>30",
        "combat system gamedev stars:>30",
        "topic:level-design stars:>30",
        "game design pattern stars:>30",],
        "bili": ["游戏设计", "关卡设计", "玩法拆解",
                    "关卡设计教程",
                    "肉鸽地牢生成",
                 "关卡设计教程", "玩法设计", "随机生成地图"
                 "玩法系统实现",
                 "Roguelike生成教程",
                 "游戏战斗系统设计",],
        "keywords": ["game design", "level", "mechanic", "roguelike", "procedural", "gamedev",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     "tilemap",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     ],
    },
    "模组与插件": {
        "min_stars": 30,
        "queries": [
            "topic:mod in:name stars:>300", "topic:game-mod stars:>100",
            "unity package in:name,description stars:>200",
            "godot addon in:name,description stars:>100",
            "topic:unreal-engine-plugin stars:>50",
            "godot addon in:name stars:>50",
            "unreal engine plugin in:name,description stars:>50",
            "bepinex in:name stars:>50",
            "mod loader in:name,description stars:>50",
            "unity asset store tool in:description stars:>30",
            "godot module in:name stars:>30",
        ],
        "bili": ["游戏模组", "Unity插件", "Godot插件"],
        "keywords": ["mod", "modding", "plugin", "addon", "package", "extension"],
    },
    "性能与优化": {
        # 稀薄子分类：这一类的检索式本来就写到了 stars:>20 / stars:>30，
        # 全局下限一压，长尾仓库全被挡在门外。
        "min_stars": 30,
        "queries": [
            "unity profiling tool in:description stars:20..149",
            "unity memory optimization texture in:description stars:20..149",
            "mipmap streaming optimization in:description stars:20..149",
            "godot performance optimization in:description stars:20..149",
            "unreal performance profiling in:description stars:20..149",
            "game draw call reduction in:description stars:20..149",
            "texture compression game in:description stars:20..149",
            "occlusion culling implementation in:description stars:20..149",
            "topic:unity-optimization stars:>20",
            "godot performance optimization stars:>30",
            "mesh optimization importer stars:>30",
            "occlusion culling implementation stars:>20",
            "texture compression pipeline stars:>30",
            "drawcall batching unity stars:>20",
            "unreal performance profiling stars:>50",
            "gc allocation unity stars:>20",
            "gpu instancing implementation stars:>30",
            "topic:game-performance stars:>30",
            "game performance optimization in:name,description stars:>200",
            "gpu optimization in:name,description stars:>100",
            "draw call batching in:description stars:>30",
            "game loading optimization in:description stars:>30",
            "topic:asset-bundling stars:>50",
            "texture compression in:description stars:>50",
            "gpu instancing in:name,description stars:>50",
            "occlusion culling in:name,description stars:>30",
            "texture atlas in:name,description stars:>30",
            "game profiler in:name,description stars:>30",
            "object pooling in:name,description stars:>50",
            "shader optimization in:description stars:>30",
            "mesh compression in:description stars:>30",
            "topic:profiling stars:>200", "gamedev profiler in:name,description stars:>100",
            "topic:occlusion-culling stars:>50", "game optimization in:name stars:>100",
            "topic:mesh-optimization stars:>20",
            "unreal performance in:description stars:>30",
            "topic:shader-optimization stars:>20",
            "game loading time optimization stars:>30",
            "topic:unity-profiler stars:>20",
            "topic:unreal-optimization stars:>10",
            "mesh LOD generator stars:>30",
            "texture atlas packer stars:>50",
            "game object pooling stars:>30",
            "topic:gpu-instancing stars:>50",
            "unity profiler in:name,description stars:>30",
            "unreal insights in:name,description stars:>30",
            "gpu profiler in:name,description stars:>50",
            "render optimization in:name,description stars:>50",
            "frame budget in:description stars:>30",
            "overdraw in:description stars:>30",
            "shader compilation in:description stars:>30",
            "texture streaming in:description stars:>30",
            "android game performance in:description stars:>30",
            "ios game performance in:description stars:>30",
            "memory profiler game stars:>30",
            "topic:rendering-optimization stars:>20",
            "game engine performance tools stars:>20",
            "bake pipeline optimization stars:>20",
        
        "unity profiler analysis stars:>30",
        "unreal performance profiling stars:>30",
        "game render optimization stars:>50",
        "gpu profiling tool stars:>50",
        "frame time analysis stars:>30",
        "memory profiling unity stars:>30",
        "asset bundle optimization stars:>30",
        "shader compilation optimization stars:>30",
        "occlusion culling implementation stars:>30",
        "lod generation tool stars:>30",
        "game build size optimization stars:>30",
        "draw call reduction stars:>30",
        "topic:performance-profiling stars:>20",
        "mobile game optimization stars:>30",],
        "bili": ["游戏性能优化", "Unity优化", "Unreal优化", "DrawCall优化", "游戏内存优化",
                    "unity内存优化",
                    "shader预编译",
                 "游戏加载速度", "内存优化",
                 "Unity性能优化", "DrawCall优化", "帧率优化", "Unity性能分析", "Unreal性能优化", "游戏加载优化", "游戏包体优化"
                 "Unity Profiler教程",
                 "Unreal性能剖析",
                 "DrawCall怎么降",],
        "keywords": ["profil", "optimiz", "performance", "culling", "lod", "bake", "memory", "batch", "compress", "frame rate", "fps",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      "shader compil",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      ],
    },
    "发行与商业化": {
        "pages": 2,
        "min_stars": 30,
        "queries": [
            "steamworks integration in:name,description stars:25..149",
            "steamworks unity in:description stars:25..149",
            "steamworks foundation in:name,description stars:>100",
            "itch io release in:description stars:25..149",
            "publish game steam upload in:description stars:25..149",
            "itch io publish tool in:description stars:25..149",
            "game trailer generator in:description stars:25..149",
            "game wishlist tracker in:description stars:25..149",
            "game store page builder in:description stars:25..149",
            "indie game marketing campaign in:description stars:25..149",
            "publish game on steam in:description stars:25..149",
            "game monetization ads in:description stars:25..149",
            "topic:game-launch stars:>150",
            "steam page optimization stars:>150",
            "itch.io dev monetization stars:>150",
            "app store optimization game stars:>150",
            "game key distribution stars:>150",
            "playstation submission guide stars:>150",
            "xbox publish game stars:>150",
            "switch eshop submission stars:>150",
            "game publisher partnership stars:>150",
            "revenue share game publisher stars:>150",
            "marketing budget indie game stars:>150",
            "game press kit template stars:>150",
            "steam next fest guide stars:>150",
            "game launch checklist stars:>150",
            "topic:indie-gamedev stars:>200",
            "itch.io game in:description stars:>150",
            "steamworks integration in:description stars:>150",
            "game trailer generator in:name,description stars:>150",
            "game wishlist campaign in:description stars:>150",
            "topic:game-monetization stars:>150",
            "steamworks in:name stars:>150",
            "game trailer in:name,description stars:>150",
            "wishlist campaign in:description stars:>150",
            "itch io tool in:description stars:>150",
            "game portfolio site in:description stars:>150",
            "playtest in:description stars:>150", "game marketing in:name,description stars:>150",
            "steam game launch in:description stars:>150", "topic:publishing stars:>200",
            "game monetization in:description stars:>150",
            "itch.io release in:description stars:>150",
            "steam marketing in:description stars:>150",
            "topic:game-marketing stars:>150",
            "topic:indie-game-publisher stars:>150",
            "store page conversion stars:>150",
            "topic:steam-game-release stars:>150",
            "itch.io publish tool stars:>150",
            "topic:game-marketing-tool stars:>150",
            "game store page builder stars:>150",
            "steam trailer generator stars:>150",
            "game wishlist tracker stars:>150",
            "press kit game in:description stars:>150",
            "steam festival in:description stars:>150",
            "crowdfunding game in:description stars:>150",
            "early access strategy in:description stars:>150",
            "game demo submission stars:>150",
            "game pricing strategy in:description stars:>150",
            "in app purchase game in:description stars:>150",
            "game ads monetization in:description stars:>150",
            "patreon game dev stars:>150",
            "game funding platform stars:>150",
            "user acquisition game in:description stars:>150",
            "game retention analytics stars:>150",
            "topic:indie-game-marketing stars:>150",
            "topic:game-business stars:>150",
        
        "steam release automation stars:>150",
        "game store page builder stars:>150",
        "itch io publish tool stars:>150",
        "indie game marketing plan stars:>150",
        "game launch trailer stars:>150",
        "game crowdfunding campaign stars:>150",
        "free to play monetization stars:>150",
        "game ads creative stars:>150",
        "user acquisition mobile game stars:>150",
        "game press kit stars:>150",
        "game wishlist campaign tool stars:>150",
        "topic:game-publishing stars:>150",
        "game revenue dashboard stars:>150",],
        "bili": ["独立游戏发行", "Steam上架", "游戏买量", "itch.io上架", "游戏商业化",
                    "steam发布流程",
                    "独立游戏变现",
                    "游戏预告片制作",
                 "Steam上架教程", "独立游戏宣传",
                 "独立游戏上架Steam", "游戏发行教程", "游戏宣传片制作", "独立游戏宣传片", "Steam新品节", "游戏众筹", "游戏买量投放"
                 "独立游戏上线流程",
                 "Steam发行教程",
                 "游戏营销怎么做",
                 "游戏内购变现教程",],
        "keywords": ["publish", "launch", "marketing", "monetiz", "steam", "itch.io", "trailer", "wishlist", "store page", "revenue"],
    },
    "AI 与游戏开发": {
        "min_stars": 30,
        "queries": [
            "unity mcp server in:description stars:25..149",
            "godot mcp in:name,description stars:25..149",
            "unity mcp in:name,description stars:25..149",
            "unreal mcp in:name,description stars:25..149",
            "godot ai agent addon in:description stars:25..149",
            "godot utility ai in:description stars:25..149",
            "unity ai workflow agent in:description stars:25..149",
            "game ai reinforcement learning environment in:description stars:25..149",
            "llm agent game engine integration in:description stars:25..149",
            "ai dialogue npc game engine in:description stars:25..149",
            "godot skill claude code in:description stars:25..149",
            "ai generated game assets in:description stars:25..149",
            "llm npc dialogue in:description stars:25..149",
            "godot ai assistant in:description stars:25..149",
            "ai game level generation in:description stars:25..149",
            "game ai agent in:description stars:25..149",
            "utility ai game stars:>150",
            "goap game ai stars:>150",
            "ai blackboard game stars:>150",
            "llm agent unity stars:>150",
            "ai powered enemy stars:>150",
            "game agent framework stars:>150",
            "topic:ai-game-agents stars:>150",
            "npc brain llm stars:>150",
            "learning agent game stars:>150",
            "ai difficulty director stars:>150",
            "topic:ai-game-development stars:>150",
            "ai game agent in:name,description stars:>150",
            "llm driven game in:description stars:>150",
            "ai npc dialogue in:description stars:>150",
            "ai game art generation in:description stars:>150",
            "topic:game-ai stars:>150", "ai game engine in:description stars:>150",
            "llm game agent in:description stars:>150",
            "topic:procedural-content-generation stars:>150",
            "ai npc in:description stars:>150",
            "reinforcement learning game in:description stars:>150",
            "game ai library in:name,description stars:>150",
            "behavior tree in:name,description stars:>150",
            "pathfinding in:name,description stars:>150",
            "procedural content generation in:description stars:>150",
            "neural game ai in:description stars:>150",
            "ai level generator in:description stars:>150",
            "topic:ai-game stars:>150",
            "game npc ai in:description stars:>150",
            "topic:reinforcement-learning-environment stars:>150",
            "godot ai agent stars:>150",
            "unity ai agent stars:>150",
            "topic:pcg stars:>150",
            "llm game in:description stars:>150",
            "topic:llm-game stars:>150",
            "ai game design assistant stars:>150",
            "topic:game-ai-agents stars:>150",
            "godot llm plugin stars:>150",
            "topic:game-npc-ai stars:>150",
            "ai level design tool stars:>150",
            "minecraft ai in:name,description stars:>200",
            "game ai framework stars:>150",
            "ai dialogue system stars:>150",
            "automated game testing stars:>150",
            "ai game testing in:description stars:>150",
            "game npc behavior stars:>150",
            "ai character dialogue engine stars:>150",
            "game story generation ai stars:>150",
            "ai game mod generation stars:>150",
            "3d asset generation ai in:description stars:>150",
            "ai voice narration game stars:>150",
            "game ai companion stars:>150",
            "topic:game-ai-framework stars:>150",
            "topic:game-bot stars:>150",
        
        "game ai agent framework stars:>150",
        "npc dialogue system stars:>150",
        "llm in game engine stars:>150",
        "ai game testing stars:>150",
        "procedural content generation game stars:>150",
        "behavior tree ai game stars:>150",
        "game ai sdk stars:>150",
        "minecraft agent framework stars:>150",
        "ai game asset generation stars:>150",
        "game narrative generation stars:>150",
        "reinforcement learning game environment stars:>150",
        "ai game character stars:>150",
        "unity ai behaviour stars:>150",
        "godot ai behaviour stars:>150",],
        "pages": 2,
        "bili": ["AI游戏开发", "AI NPC", "AI生成关卡", "AI生成游戏素材", "LLM做游戏",
                    "ai智能体游戏",
                    "ai关卡生成器",
                 "AI做游戏", "大模型做游戏", "AI NPC开发",
                 "AI写游戏代码", "AI游戏引擎", "AI游戏NPC对话", "AI关卡设计", "AI游戏美术", "游戏AI框架"
                 "AI游戏引擎开发",
                 "AI NPC框架",
                 "AI自动测试游戏",
                 "游戏内AI对话系统",],
        "keywords": ["ai game", "llm", "agent", "npc", "generation", "gpt", "diffusion", "ai-driven", "ai powered",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                "pathfinding",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                ],
    },
}

MODULES = {"aigc": AIGC_GROUPS, "games": GAME_GROUPS}


def star_range_twins(queries: list[str], low: int = 30) -> list[str]:
    """给宽口径检索式补一条同题材的星标区间孪生式。

    头部检索式（stars:>N）按星标降序只给头部仓库；中段那层（low..N-1）
    得靠区间式才翻得到。同一个题材两边各写一条，中段就永远缺一块。
    这里只给宽口径检索式补（topic: 与 in:name），短语式匹配本来就窄，
    再拆区间也翻不出多少货。
    """
    out: list[str] = []
    for query in queries:
        match = re.search(r"stars:>(\d+)", query)
        if not match:
            continue
        high = int(match.group(1))
        if high <= low:
            continue
        wide = query.startswith("topic:") or ("in:name" in query and "in:name,description" not in query)
        if not wide:
            continue
        out.append(query.replace(match.group(0), f"stars:{low}..{high - 1}"))
    return out


# 第 115 轮：给最薄的十个子分类补区间孪生式。
# 这十格是目录里最薄的：AIGC 成本与开支平衡 211 / 低成本高质量视频生成 225 /
# 真人质感 263 / 稳定输出策略 268 / 语音克隆 264 / 剪辑与自动成片 265，
# 游戏 发行与商业化 215 / AI 与游戏开发 216 / 美术资产 273 / 性能与优化 299。
ROUND115_TWIN_GROUPS: dict[str, list[str]] = {
    "aigc": ["成本与开支平衡", "低成本高质量视频生成", "真人质感", "稳定输出策略",
              "语音克隆", "剪辑与自动成片"],
    "games": ["发行与商业化", "AI 与游戏开发", "美术资产", "性能与优化"],
}
for _module, _names in ROUND115_TWIN_GROUPS.items():
    for _name in _names:
        _spec = MODULES[_module].get(_name)
        if not _spec:
            continue
        _existing = set(_spec["queries"])
        for _twin in star_range_twins(_spec["queries"]):
            if _twin not in _existing:
                _spec["queries"].append(_twin)
                _existing.add(_twin)


# 第 115 轮：给稀薄子分类补「星标区间孪生检索式」。
# 同一个题材，头部（stars:>150）和中段（stars:25..149）各写了一条检索式，
# 但中段那条只按星标降序给了前一百条，>150 那条又全是头部——
# 30–149★ 这一层从来没人完整翻过，稀薄子分类就永远卡在头部那几个仓库上。
# 这里给每条宽口径检索式（topic: 与 in:name）补一条同题材的区间孪生式，
# 再补一批没写过的题材词，把中间那层和新的说法一起翻出来。
ROUND115_QUERIES: dict[str, dict[str, list[str]]] = {
    "aigc": {
        "成本与开支平衡": [
            "topic:cloud-cost stars:30..149", "topic:gpu-cost stars:30..149",
            "topic:usage-metering stars:30..149", "topic:cost-guardrail stars:30..149",
            "llm-cost in:name stars:30..149", "token-price in:name stars:30..149",
            "cost-tracker in:name stars:30..149", "spend-tracker in:name stars:30..149",
            "usage-metering in:name stars:30..149", "budget-guardrail in:name stars:30..149",
            "quota-manager in:name stars:30..149", "topic:cost-observability stars:30..149",
        ],
        "低成本高质量视频生成": [
            "topic:video-gen stars:30..149", "topic:diffusion-model stars:30..149",
            "topic:text-to-video stars:30..149", "topic:video-model stars:30..149",
            "video-upscale in:name stars:30..149", "video-model in:name stars:30..149",
        ],
        "真人质感": [
            "topic:ai-photo stars:30..149", "topic:photo-realistic stars:30..149",
            "photo-generator in:name stars:30..149", "portrait-generator in:name stars:30..149",
            "topic:ai-avatar stars:30..149",
        ],
        "稳定输出策略": [
            "topic:reproducible stars:30..149", "topic:seed-control stars:30..149",
            "topic:workflow-automation stars:30..149", "topic:batch-generation stars:30..149",
            "consistency-model in:name stars:30..149", "seed-locking in:name stars:30..149",
        ],
    },
    "games": {
        "发行与商业化": [
            "topic:itch-io stars:30..149", "topic:game-release stars:30..149",
            "topic:wishlist stars:30..149", "topic:game-publisher stars:30..149",
            "game-publish in:name stars:30..149", "store-page in:name stars:30..149",
            "trailer-generator in:name stars:30..149", "topic:game-trailer stars:30..149",
        ],
        "AI 与游戏开发": [
            "topic:ai-game-dev stars:30..149", "topic:game-ai-agent stars:30..149",
            "topic:ai-npc stars:30..149", "topic:agent-game stars:30..149",
            "topic:llm-agent stars:30..149", "topic:game-agent stars:30..149",
            "topic:ai-dialogue stars:30..149", "topic:game-procedural stars:30..149",
        ],
        "美术资产": [
            "topic:asset-pipeline stars:30..149", "topic:procedural-texture stars:30..149",
            "topic:game-art-pack stars:30..149", "topic:sprite-pack stars:30..149",
            "sprite-forge in:name stars:30..149", "asset-maker in:name stars:30..149",
        ],
    },
}

for _module, _groups in ROUND115_QUERIES.items():
    for _group, _queries in _groups.items():
        _spec = MODULES[_module].get(_group)
        if not _spec:
            continue
        _existing = set(_spec["queries"])
        for _query in _queries:
            if _query not in _existing:
                _spec["queries"].append(_query)
                _existing.add(_query)



def gh_token() -> str:
    proc = subprocess.run(["gh", "auth", "token"], capture_output=True, timeout=60)
    if proc.returncode:
        return ""
    return proc.stdout.decode("utf-8", "replace").strip()


SEARCH_LOCK = threading.Lock()
SEARCH_PER_MIN = 28          # 认证后搜索是 30 次/分，别顶着上限打
SEARCH_INTERVAL = 60.0 / SEARCH_PER_MIN   # 平滑间隔：突发请求会被二次限流打回
SEARCH_NEXT_AT = 0.0         # 下一次允许发起搜索请求的时刻
SEARCH_BLOCKED_UNTIL = 0.0   # 被限流后全局暂停发起的时刻
SEARCH_SLOWDOWN = 1.0        # 自适应退避系数：命中二次限流就上调，请求顺了再慢慢回落


def _throttle_search() -> None:
    """平滑节流：把搜索请求按固定间隔铺开，而不是在一分钟窗口开头一次性放行。

    原来的令牌桶在窗口开头会把 28 次请求全放出去，这种突发正好撞上 GitHub 的
    二次限流（403 + Retry-After），重试反而比匀速发更慢。
    """
    global SEARCH_NEXT_AT
    while True:
        with SEARCH_LOCK:
            now = time.time()
            ready = max(SEARCH_NEXT_AT, SEARCH_BLOCKED_UNTIL)
            if now >= ready:
                SEARCH_NEXT_AT = now + SEARCH_INTERVAL * SEARCH_SLOWDOWN
                return
            wait = ready - now
        time.sleep(max(0.2, wait))


def _slow_down_search() -> None:
    """命中二次限流就整体降速。

    GitHub 的二次限流会回 403 + Retry-After: 1，意思是「至少等一秒」。
    按这个提示只等一秒再打回去，等于硬撞同一个闸——检索式一条都取不回来，
    整个扫描被拖成几十分钟还全是空结果。这里把间隔按倍数拉长（上限 6 倍），
    让请求真正慢下来；请求顺了再逐次回落。
    """
    global SEARCH_SLOWDOWN
    with SEARCH_LOCK:
        SEARCH_SLOWDOWN = min(SEARCH_SLOWDOWN * 1.6, 6.0)


def _speed_up_search() -> None:
    """请求成功就把退避系数慢慢收回去，回到稳态速度。"""
    global SEARCH_SLOWDOWN
    with SEARCH_LOCK:
        SEARCH_SLOWDOWN = max(1.0, SEARCH_SLOWDOWN * 0.97)


def _block_search(seconds: float) -> None:
    """全局暂停搜索：所有 worker 一起等，别一起去撞限流。"""
    global SEARCH_BLOCKED_UNTIL
    with SEARCH_LOCK:
        SEARCH_BLOCKED_UNTIL = max(SEARCH_BLOCKED_UNTIL, time.time() + seconds)


def _retry_after_seconds(error: urllib.error.HTTPError, attempt: int) -> float:
    """按服务端给的头决定等多久：优先 Retry-After，其次 x-ratelimit-reset。"""
    headers = getattr(error, "headers", None)
    if headers is not None:
        retry_after = headers.get("Retry-After")
        if retry_after:
            try:
                return max(1.0, float(retry_after))
            except (TypeError, ValueError):
                pass
        reset = headers.get("x-ratelimit-reset")
        if reset:
            try:
                return max(1.0, float(reset) - time.time() + 1.0)
            except (TypeError, ValueError):
                pass
    return 20.0 + attempt * 20


def github_search_page(token: str, query: str, page: int = 1, per_page: int = 100) -> tuple[list[dict], bool]:
    """取 GitHub 搜索的第 page 页。

    GitHub 搜索最多给 1000 条，按星标排序。只取第 1 页的话，
    每个检索式的高星头部很快就被收尽了，剩下的都是没被翻到过的中段好仓库。
    """
    url = API + "?" + urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": per_page, "page": page})
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"bearer {token}"
    for attempt in range(5):
        _throttle_search()
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                payload = json.loads(response.read().decode("utf-8"))
            _speed_up_search()
            return payload.get("items") or [], True
        except urllib.error.HTTPError as error:
            if error.code in (403, 429) and attempt < 4:
                _slow_down_search()
                wait = _retry_after_seconds(error, attempt)
                _block_search(wait)
                print(f"    搜索限流（HTTP {error.code}），暂停 {int(wait)}s 后重试"
                      f"（当前间隔 ×{SEARCH_SLOWDOWN:.1f}）", flush=True)
                continue
            print(f"    搜索 HTTP {error.code}", flush=True)
            return [], False
        except Exception:
            return [], False
    return [], False


def github_search(token: str, query: str, per_page: int = 100, pages: int = 1) -> list[dict]:
    """按星标排序翻若干页，去重后合并。

    某一页真的取失败时停止往下翻，而不是把空页当成「没有更多结果」，
    否则限流失败的检索式会被误认为已翻到底。

    结果按检索式落盘缓存：搜索配额紧张，中途失败重跑时不必从头再打一遍。
    """
    cache_path = CACHE / "ghq" / (hashlib.sha1(query.encode("utf-8")).hexdigest()[:16] + ".json")
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list):
                return cached
        except Exception:
            pass

    out: list[dict] = []
    seen: set[str] = set()
    failed = False
    for page in range(1, pages + 1):
        items, ok = github_search_page(token, query, page, per_page)
        if not ok:
            failed = True
            break
        for item in items:
            key = (item.get("full_name") or "").lower()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(item)
        if len(items) < per_page:
            break

    # 零结果也要落缓存：GitHub 的多词限定符是短语匹配，
    # 很多检索式（"flux model in:name"、"short video batch generator in:description"）
    # 本来就匹配不到任何仓库。以前只缓存非空结果，这些空查询每轮都被重打一遍，
    # 白白吃掉配额，还把 GitHub 的二次限流撞出来（403 风暴，扫描越跑越慢）。
    # 只有请求本身失败时才算失败，不落缓存。
    if not failed:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def bili_search(keyword: str, limit: int = 30, pages: int = 1) -> list[dict]:
    """B 站公开检索接口。

    search/all/v2 混着多种类型：视频条目在 row["data"] 里，不在 row 本身。
    只翻第 1 页时热门视频很快收尽，翻页能翻到长尾里同样对口的教程。
    """
    cache_path = CACHE / "biliq" / (hashlib.sha1(keyword.encode("utf-8")).hexdigest()[:16] + ".json")
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list):
                return cached[:limit]
        except Exception:
            pass

    out: list[dict] = []
    seen: set[str] = set()
    for page in range(1, pages + 1):
        url = BILI_API + "?" + urllib.parse.urlencode({"keyword": keyword, "page": page})
        request = urllib.request.Request(
            url, headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            break
        rows = (payload.get("data") or {}).get("result") or []
        found = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get("result_type") != "video":
                continue
            for video in row.get("data") or []:
                if isinstance(video, dict) and video.get("bvid"):
                    bvid = video["bvid"]
                    if bvid in seen:
                        continue
                    seen.add(bvid)
                    out.append(video)
                    found += 1
        if found == 0:
            break
    if out:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out[:limit]


def bili_view(bvid: str) -> dict:
    url = "https://api.bilibili.com/x/web-interface/view?" + urllib.parse.urlencode({"bvid": bvid})
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return {}
    return payload.get("data") or {}


def probe_platforms() -> dict:
    """小红书 / 抖音 / 小黑盒 / X 的公开可达性：探到就记下，探不到如实写不可达。

    只探首页状态码不算数——那只能证明域名活着，证明不了能取到条目。
    这里探的是「能不能拿到可用的结构化数据」：接口是否返回 200、body 里有没有真的条目。
    只有 probe 判定 usable 的平台才允许接进扫描流程。
    """
    browser_ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

    def fetch(url: str, referer: str = "") -> tuple[int | None, str]:
        headers = {"User-Agent": browser_ua, "Accept": "*/*"}
        if referer:
            headers["Referer"] = referer
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=25) as response:
                return response.status, response.read(400000).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            try:
                body = error.read(2000).decode("utf-8", "replace")
            except Exception:
                body = ""
            return error.code, body
        except Exception as error:
            return None, type(error).__name__

    checks: dict[str, dict] = {
        "小红书": {
            "url": "https://www.xiaohongshu.com/api/sns/web/v1/search/notes?keyword=AI&page=1",
            "referer": "https://www.xiaohongshu.com/",
            "usable": lambda body: '"items"' in body and '"note_id"' in body,
            "why": "搜索接口要求 x-s 签名，未签名返回 500 create invoker failed",
        },
        "抖音": {
            "url": "https://www.douyin.com/aweme/v1/web/general/search/single/?keyword=AI&offset=0&count=20",
            "referer": "https://www.douyin.com/",
            "usable": lambda body: '"aweme_list"' in body and '"aweme_id"' in body,
            "why": "搜索接口返回空 aweme_list；热榜接口只有泛化词条、没有视频条目",
        },
        "小黑盒": {
            "url": "https://api.xiaoheihe.cn/app/bbs/app/api/web/search/all?keyword=AI&page=1",
            "referer": "https://www.xiaoheihe.cn/",
            "usable": lambda body: '"data"' in body and '"id"' in body,
            "why": "公开检索接口 404",
        },
        "X": {
            "url": "https://nitter.net/search?f=tweets&q=openai",
            "referer": "https://nitter.net/",
            "usable": lambda body: "timeline-item" in body or "tweet-link" in body,
            "why": "nitter 只返回落地页，没有推文条目；RSSHub 的 twitter 路由 404",
        },
    }

    out: dict[str, dict] = {}
    for name, spec in checks.items():
        status, body = fetch(spec["url"], spec["referer"])
        usable = bool(status == 200 and spec["usable"](body))
        entry = {"ok": usable, "status": status, "bytes": len(body)}
        if not usable:
            entry["reason"] = spec["why"]
        out[name] = entry
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", default="aigc", choices=["aigc", "games", "both"])
    parser.add_argument("--min-stars", type=int, default=150)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--pages", type=int, default=1,
                        help="每个 GitHub 检索式翻几页；第 1 页收尽后翻到第 2、3 页能翻到新的中段仓库")
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)
    token = gh_token()
    modules = list(MODULES) if arguments.module == "both" else [arguments.module]

    for module in modules:
        groups = MODULES[module]
        pool: list[dict] = []
        seen: set[str] = set()
        jobs = []
        for group, spec in groups.items():
            # 稀薄子分类可以单独翻更深：第 1 页收尽之后，第 2 页还压着一批没被翻到的中段仓库。
            depth = int(spec.get("pages") or arguments.pages)
            # 子分类可以单独调低星标下限：检索式里写着的 stars:>20 / stars:>30
            # 本来就是「这一类要多翻长尾」的明确意图，可全局下限一压就全成了摆设，
            # 稀薄子分类于是永远停在头部那几个仓库上。这里让子分类自己的下限说了算。
            floor = int(spec.get("min_stars") or arguments.min_stars)
            for query in spec["queries"]:
                jobs.append((group, "github", query, depth, floor))
            for keyword in spec["bili"]:
                jobs.append((group, "bili", keyword, arguments.pages, floor))
        print(f"[{module}] {len(jobs)} 个检索任务", flush=True)

        def run_job(job):
            group, kind, term, depth, floor = job
            if kind == "github":
                return [(group, "github", item)
                        for item in github_search(token, term, pages=depth)]
            return [(group, "bili", item)
                    for item in bili_search(term, pages=depth)]

        with concurrent.futures.ThreadPoolExecutor(max_workers=arguments.workers) as pool_exec:
            for results in pool_exec.map(run_job, jobs):
                for group, kind, item in results:
                    if kind == "github":
                        # 下限要按这条结果所属的子分类取，不能沿用建任务时的那个变量：
                        # 那个变量在建任务那层循环里已经被最后一组覆盖成全局下限了。
                        floor = int((MODULES[module].get(group) or {}).get("min_stars")
                                    or arguments.min_stars)
                        key = (item.get("full_name") or "").lower()
                        if not key or key in seen:
                            continue
                        if item.get("archived") or item.get("fork") or item.get("disabled"):
                            continue
                        if (item.get("stargazers_count") or 0) < floor:
                            continue
                        if not (item.get("description") or "").strip():
                            continue
                        seen.add(key)
                        pool.append({"kind": "github", "group": group, "repo": item})
                    else:
                        bvid = item.get("bvid")
                        if not bvid or bvid in seen:
                            continue
                        seen.add(bvid)
                        pool.append({"kind": "bili", "group": group, "bvid": bvid,
                                     "title": item.get("title"), "author": item.get("author"),
                                     "mid": item.get("mid"), "view": item.get("play"),
                                     "like": item.get("like"), "pubdate": item.get("pubdate")})

        out = CACHE / f"{module}_pool.json"
        # 流式写：一次 json.dumps 会把整池拼成一个大字符串，
        # 两个栏目连着跑时内存吃紧会 MemoryError，还顺手把旧的池文件截成 0 字节。
        with out.open("w", encoding="utf-8") as fh:
            json.dump(pool, fh, ensure_ascii=False, indent=1)
        print(f"[{module}] 候选 {len(pool)} 条 → {out}", flush=True)

    report = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "platforms": probe_platforms()}
    (CACHE / "_platforms.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("平台可达性:", json.dumps(report["platforms"], ensure_ascii=False))
    return 0


# 第 116 轮：给薄桶补新题材的检索式（只补中段 25-149 星标这一层，
# 头部 150+ 已经被前几轮的头条检索式翻尽了）。
# 这批词是新题材，不与既有检索式重复：GitHub 是短语匹配，
# 换一批词就等于换一批仓库，这比再拆星标区间更有效。
ROUND116_QUERIES: dict[str, dict[str, list[str]]] = {
    "aigc": {
        "成本与开支平衡": [
            "llm spend report in:description stars:25..149",
            "token billing analysis in:description stars:25..149",
            "model price comparison tool in:description stars:25..149",
            "gpu cost calculator in:description stars:25..149",
            "inference cost benchmark in:description stars:25..149",
            "llm cost audit in:name,description stars:25..149",
            "token burn monitor in:description stars:25..149",
            "api key spend limit in:description stars:25..149",
            "chatbot token cost in:description stars:25..149",
            "local gpu rental price compare in:description stars:25..149",
            "cost per conversation ai in:description stars:25..149",
            "llm budget report daily in:description stars:25..149"
        ],
        "低成本高质量视频生成": [
            "video diffusion acceleration in:description stars:25..149",
            "video model cpu offload in:description stars:25..149",
            "text to video colab notebook stars:25..149",
            "video interpolation realtime in:description stars:25..149",
            "video generation one gpu in:description stars:25..149",
            "video model merge checkpoint in:description stars:25..149",
            "video generation small vram in:description stars:25..149",
            "webui video generation in:name,description stars:25..149",
            "video generation sdxl base in:description stars:25..149",
            "video model merge lora in:description stars:25..149"
        ],
        "真人质感": [
            "ai portrait retouch in:description stars:25..149",
            "face restoration model in:description stars:25..149",
            "headshot generator ai in:description stars:25..149",
            "ai photo studio in:description stars:25..149",
            "avatar video lipsync in:description stars:25..149",
            "skin texture generation in:description stars:25..149",
            "realistic human image diffusion in:description stars:25..149",
            "face swap local gpu in:description stars:25..149",
            "photo color grading ai in:description stars:25..149",
            "digital human avatar creator in:description stars:25..149"
        ],
        "稳定输出策略": [
            "comfyui api server in:description stars:25..149",
            "workflow runner queue in:description stars:25..149",
            "batch render worker in:description stars:25..149",
            "reproducible image pipeline in:description stars:25..149",
            "seed fixed generation in:description stars:25..149",
            "controlnet reproducible in:description stars:25..149",
            "image pipeline automation workflow in:description stars:25..149",
            "api to comfyui bridge in:description stars:25..149"
        ],
        "剪辑与自动成片": [
            "auto highlight editor in:description stars:25..149",
            "silence remover video tool in:description stars:25..149",
            "subtitle srt generator in:description stars:25..149",
            "video assembly ffmpeg gui in:description stars:25..149",
            "short clip generator social in:description stars:25..149",
            "audio waveform editor video in:description stars:25..149",
            "automatic cut video tool in:description stars:25..149",
            "video captions burn in in:description stars:25..149"
        ],
        "短视频创作": [
            "short video maker ai in:description stars:25..149",
            "vertical video generator in:description stars:25..149",
            "tiktok content tool in:description stars:25..149",
            "reels script video ai in:description stars:25..149",
            "shortform video editor ai in:description stars:25..149",
            "hook script generator video in:description stars:25..149"
        ],
        "电影与影视创作": [
            "storyboard generator ai in:description stars:25..149",
            "script to scene breakdown in:description stars:25..149",
            "film preproduction planning in:description stars:25..149",
            "shot list cinematography tool in:description stars:25..149",
            "character consistency storyboard in:description stars:25..149",
            "film budget schedule template in:description stars:25..149"
        ]
    },
    "games": {
        "发行与商业化": [
            "steam deck certification in:description stars:25..149",
            "game store localization in:description stars:25..149",
            "steam achievements integration in:description stars:25..149",
            "game beta feedback platform in:description stars:25..149",
            "game press kit builder in:description stars:25..149",
            "itch io jam organizer in:description stars:25..149",
            "game console submission in:description stars:25..149",
            "game community manager tool in:description stars:25..149",
            "game demo build upload in:description stars:25..149",
            "game wishlist notification in:description stars:25..149",
            "game review copy send tool in:description stars:25..149",
            "game revenue split contract in:description stars:25..149"
        ],
        "AI 与游戏开发": [
            "godot ai plugin in:description stars:25..149",
            "unity ai tool in:description stars:25..149",
            "game npc memory system in:description stars:25..149",
            "ai playtest bot in:description stars:25..149",
            "game bot automated testing in:description stars:25..149",
            "llm game designer assistant in:description stars:25..149",
            "ai dialogue unity in:description stars:25..149",
            "ai sprite animation game in:description stars:25..149",
            "game asset ai pipeline in:description stars:25..149",
            "ai agent godot scene in:description stars:25..149",
            "game quest generator ai in:description stars:25..149",
            "unity ai behavior tree llm in:description stars:25..149"
        ],
        "性能与优化": [
            "godot profiler in:description stars:25..149",
            "unity burst compilation in:description stars:25..149",
            "game memory budget in:description stars:25..149",
            "gpu profiling unity in:description stars:25..149",
            "godot draw call batching in:description stars:25..149",
            "android game memory profiler in:description stars:25..149",
            "unreal asset cooking speed in:description stars:25..149",
            "game cpu vs gpu bottleneck in:description stars:25..149"
        ],
        "玩法与关卡": [
            "level editor godot in:description stars:25..149",
            "dungeon generator toolkit in:description stars:25..149",
            "card game framework in:description stars:25..149",
            "game jam starter kit in:description stars:25..149",
            "tilemap autotiling tool in:description stars:25..149",
            "physics puzzle implementation in:description stars:25..149",
            "inventory system rpg in:description stars:25..149",
            "dialogue tree system game in:description stars:25..149"
        ],
        "教程与路线": [
            "game development roadmap in:description stars:25..149",
            "learn game engine guide in:description stars:25..149",
            "godot learning path in:description stars:25..149",
            "unity learning path in:description stars:25..149"
        ],
        "美术资产": [
            "procedural sprite generator in:description stars:25..149",
            "pixel art palette tool in:description stars:25..149",
            "3d model retopology tool in:description stars:25..149",
            "game audio sfx library in:description stars:25..149",
            "character sprite sheet pack in:description stars:25..149",
            "texture atlas builder game in:description stars:25..149"
        ]
    }
}
for _module, _groups in ROUND116_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec["queries"])
        for _q in _queries:
            if _q not in _existing:
                _spec["queries"].append(_q)
                _existing.add(_q)

# ── 第 117 轮：两条新的检索索引面 ──────────────────────────────
# 上一轮证明 GitHub 的短语匹配基本见底（92 条新题材式只带来 AIGC +21、游戏 +0），
# 于是这轮换两个此前没用过的索引面：
#   一是「新鲜度」——加 pushed:>2026-09-01，只看最近三个月还在动的仓库；
#   二是「README 全文」——引号短语 + in:readme，捞名字与简介里不写题材、
#     只在 README 里露面的仓库。两条都仍是星标区间式，不放宽关键词闸门。
ROUND117_QUERIES: dict[str, dict[str, list[str]]] = {
    "aigc": {
        "成本与开支平衡": [
            "ai cost tracking in:readme stars:20..149",
            "token usage dashboard in:readme stars:20..149",
            "llm price tracker in:readme stars:15..149",
            "video generation cost in:readme stars:10..149",
            "gpu cost calculator in:readme stars:15..149",
            "topic:ai-cost pushed:>2026-09-01 stars:10..149",
            "topic:cost-optimization pushed:>2026-09-01 stars:15..149",
            "topic:finops pushed:>2026-09-01 stars:15..149",
            "topic:llm-cost pushed:>2026-09-01 stars:10..149"
        ],
        "短视频创作": [
            "short video generator in:readme stars:15..149",
            "vertical video maker in:readme stars:15..149",
            "reels generator in:readme stars:10..149",
            "topic:short-video pushed:>2026-09-01 stars:15..149",
            "topic:shorts-generator pushed:>2026-09-01 stars:10..149",
            "topic:faceless-video pushed:>2026-09-01 stars:15..149"
        ],
        "真人质感": [
            "realistic portrait in:readme stars:30..149",
            "talking avatar in:readme stars:30..149",
            "digital human in:readme stars:30..149",
            "topic:ai-avatar pushed:>2026-09-01 stars:15..149",
            "topic:photo-realistic pushed:>2026-09-01 stars:15..149",
            "topic:ai-photo pushed:>2026-09-01 stars:15..149"
        ],
        "字幕与转写": [
            "auto subtitle in:readme stars:15..149",
            "speech to text in:readme stars:20..149",
            "subtitle generator in:readme stars:15..149",
            "whisper transcription in:readme stars:15..149",
            "topic:subtitles pushed:>2026-09-01 stars:15..149",
            "topic:speech-to-text pushed:>2026-09-01 stars:15..149",
            "topic:asr pushed:>2026-09-01 stars:15..149"
        ],
        "图生视频": [
            "image to video in:readme stars:30..149",
            "topic:image-to-video pushed:>2026-09-01 stars:20..149",
            "topic:img2video pushed:>2026-09-01 stars:20..149",
            "topic:wan-video pushed:>2026-09-01 stars:20..149",
            "topic:ltx-video pushed:>2026-09-01 stars:15..149",
            "topic:hunyuan-video pushed:>2026-09-01 stars:15..149",
            "topic:video-generation pushed:>2026-09-01 stars:30..149"
        ],
        "配音与语音合成": [
            "text to speech in:readme stars:30..149",
            "tts engine in:readme stars:20..149",
            "voice synthesis in:readme stars:30..149",
            "topic:tts pushed:>2026-09-01 stars:20..149",
            "topic:text-to-speech pushed:>2026-09-01 stars:20..149",
            "topic:speech-synthesis pushed:>2026-09-01 stars:20..149",
            "topic:voice-clone-webui pushed:>2026-09-01 stars:15..149"
        ],
        "语音克隆": [
            "voice cloning in:readme stars:30..149",
            "topic:voice-cloning pushed:>2026-09-01 stars:15..149",
            "topic:voice-conversion pushed:>2026-09-01 stars:15..149",
            "topic:rvc pushed:>2026-09-01 stars:15..149"
        ],
        "Skill 与 Agent Harness": [
            "claude code skill in:readme stars:20..149",
            "agent skill video editing in:readme stars:15..149",
            "topic:agent-skills pushed:>2026-09-01 stars:15..149"
        ],
        "稳定输出策略": [
            "seed control in:readme stars:20..149",
            "topic:consistency pushed:>2026-09-01 stars:15..149",
            "topic:reproducible pushed:>2026-09-01 stars:15..149"
        ],
        "低成本高质量视频生成": [
            "low resource video generation in:readme stars:15..149",
            "topic:cheap-video-generation pushed:>2026-09-01 stars:15..149",
            "topic:video-efficiency pushed:>2026-09-01 stars:15..149"
        ],
        "电影与影视创作": [
            "storyboard generator in:readme stars:20..149",
            "topic:ai-film pushed:>2026-09-01 stars:15..149",
            "topic:screenplay pushed:>2026-09-01 stars:15..149"
        ],
        "剪辑与自动成片": [
            "video editor in:readme stars:80..400",
            "topic:auto-editor pushed:>2026-09-01 stars:15..149"
        ]
    },
    "games": {
        "工具与引擎": [
            "topic:game-engine pushed:>2026-09-01 stars:30..149",
            "topic:godot pushed:>2026-09-01 stars:30..149",
            "topic:unity3d pushed:>2026-09-01 stars:30..149"
        ],
        "美术资产": [
            "3d asset pack in:readme stars:20..149",
            "topic:game-assets pushed:>2026-09-01 stars:15..149",
            "topic:sprite-pack pushed:>2026-09-01 stars:15..149",
            "topic:lowpoly pushed:>2026-09-01 stars:15..149"
        ],
        "玩法与关卡": [
            "level design in:readme stars:20..149",
            "procedural dungeon in:readme stars:20..149",
            "topic:level-editor pushed:>2026-09-01 stars:15..149",
            "topic:procedural-content-generation pushed:>2026-09-01 stars:15..149",
            "topic:roguelike-generator pushed:>2026-09-01 stars:15..149"
        ],
        "模组与插件": [
            "godot plugin in:readme stars:20..149",
            "unity package in:readme stars:20..149",
            "topic:game-mod pushed:>2026-09-01 stars:15..149",
            "topic:unreal-engine-plugin pushed:>2026-09-01 stars:15..149",
            "topic:mod pushed:>2026-09-01 stars:15..149"
        ],
        "性能与优化": [
            "rendering optimization in:readme stars:20..149",
            "performance profiling in:readme stars:20..149",
            "topic:performance-profiling pushed:>2026-09-01 stars:15..149",
            "topic:mesh-optimization pushed:>2026-09-01 stars:15..149",
            "topic:occlusion-culling pushed:>2026-09-01 stars:15..149"
        ],
        "AI 与游戏开发": [
            "game ai agent in:readme stars:20..149",
            "topic:ai-game-development pushed:>2026-09-01 stars:15..149",
            "topic:game-npc-ai pushed:>2026-09-01 stars:15..149",
            "topic:llm-game pushed:>2026-09-01 stars:15..149",
            "topic:reinforcement-learning-environment pushed:>2026-09-01 stars:15..149"
        ],
        "发行与商业化": [
            "steam release in:readme stars:15..149",
            "itch.io upload in:readme stars:10..149",
            "topic:game-publishing pushed:>2026-09-01 stars:15..149",
            "topic:game-marketing-tool pushed:>2026-09-01 stars:15..149",
            "topic:steam-game-release pushed:>2026-09-01 stars:15..149"
        ],
        "教程与路线": [
            "learning path game development in:readme stars:20..149",
            "topic:gamedev-tutorial pushed:>2026-09-01 stars:15..149",
            "topic:game-dev-course pushed:>2026-09-01 stars:15..149"
        ]
    }
}
for _module, _groups in ROUND117_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec["queries"])
        for _q in _queries:
            if _q not in _existing:
                _spec["queries"].append(_q)
                _existing.add(_q)

# ── 第 118 轮：三条此前没用过的索引面 ──────────────────────────
# 第 116/117 轮加的检索式这轮才真正生效（入口顺序修好后），
# 池子一下子变大，所以这轮再补三个新面：
#   一是 in:name —— 仓库名里就写着题材的（tts / whisper / video editor / mod loader…）；
#   二是 in:description —— 简介里写着题材、README 里不写的；
#   三是此前没覆盖过的 topic（mcp / claude-code / piper / bepinex / steamworks…）。
ROUND118_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        'AI 图片生成': [
            "text to image in:name stars:10..149 pushed:>2026-09-01",
            "image generator in:description stars:10..149 pushed:>2026-09-01",
            "topic:sdxl pushed:>2026-09-01 stars:10..149",
            "topic:diffusion-models pushed:>2026-09-01 stars:10..149",
            "topic:controlnet pushed:>2026-09-01 stars:10..149",
            "topic:invokeai pushed:>2026-09-01 stars:10..149",
            "topic:automatic1111 pushed:>2026-09-01 stars:10..149",
            "topic:comfyui-workflow pushed:>2026-09-01 stars:10..149",
            "topic:comfyui-custom-node pushed:>2026-09-01 stars:10..149",
        ],
        '短视频创作': [
            "short video in:name stars:10..149 pushed:>2026-09-01",
            "faceless channel in:description stars:10..149 pushed:>2026-09-01",
            "topic:reels pushed:>2026-09-01 stars:10..149",
            "topic:youtube-automation pushed:>2026-09-01 stars:10..149",
            "topic:clip-generation pushed:>2026-09-01 stars:10..149",
            "topic:script-to-video pushed:>2026-09-01 stars:10..149",
            "topic:tiktok-automation pushed:>2026-09-01 stars:10..149",
        ],
        '电影与影视创作': [
            "storyboard in:name stars:10..149 pushed:>2026-09-01",
            "screenplay generator in:description stars:10..149 pushed:>2026-09-01",
            "topic:scriptwriting pushed:>2026-09-01 stars:10..149",
            "topic:cinematography pushed:>2026-09-01 stars:10..149",
            "topic:shot-list pushed:>2026-09-01 stars:10..149",
            "topic:previs pushed:>2026-09-01 stars:10..149",
            "topic:ai-film-tools pushed:>2026-09-01 stars:10..149",
        ],
        '字幕与转写': [
            "whisper in:name stars:10..149 pushed:>2026-09-01",
            "transcription in:description stars:10..149 pushed:>2026-09-01",
            "topic:whisper pushed:>2026-09-01 stars:10..149",
            "topic:whisperx pushed:>2026-09-01 stars:10..149",
            "topic:pyannote pushed:>2026-09-01 stars:10..149",
            "topic:captioning pushed:>2026-09-01 stars:10..149",
            "topic:karaoke pushed:>2026-09-01 stars:10..149",
        ],
        '剪辑与自动成片': [
            "video editor in:name stars:10..149 pushed:>2026-09-01",
            "auto cut video in:description stars:10..149 pushed:>2026-09-01",
            "topic:remotion pushed:>2026-09-01 stars:10..149",
            "topic:video-effects pushed:>2026-09-01 stars:10..149",
            "topic:highlight-extraction pushed:>2026-09-01 stars:10..149",
            "topic:chapter-generator pushed:>2026-09-01 stars:10..149",
            "topic:subtitle-burn pushed:>2026-09-01 stars:10..149",
        ],
        '配音与语音合成': [
            "tts in:name stars:10..149 pushed:>2026-09-01",
            "text to speech in:description stars:10..149 pushed:>2026-09-01",
            "topic:piper pushed:>2026-09-01 stars:10..149",
            "topic:coqui pushed:>2026-09-01 stars:10..149",
            "topic:fish-speech pushed:>2026-09-01 stars:10..149",
            "topic:kokoro pushed:>2026-09-01 stars:10..149",
            "topic:elevenlabs pushed:>2026-09-01 stars:10..149",
            "topic:chatterbox pushed:>2026-09-01 stars:10..149",
        ],
        '语音克隆': [
            "voice clone in:name stars:10..149 pushed:>2026-09-01",
            "voice cloning api in:description stars:10..149 pushed:>2026-09-01",
            "topic:openvoice pushed:>2026-09-01 stars:10..149",
            "topic:voice-changer pushed:>2026-09-01 stars:10..149",
            "topic:xtts pushed:>2026-09-01 stars:10..149",
            "topic:speaker-embedding pushed:>2026-09-01 stars:10..149",
        ],
        '图生视频': [
            "image to video in:name stars:10..149 pushed:>2026-09-01",
            "animate image in:description stars:10..149 pushed:>2026-09-01",
            "topic:video-diffusion pushed:>2026-09-01 stars:10..149",
            "topic:live-portrait pushed:>2026-09-01 stars:10..149",
            "topic:animatediff pushed:>2026-09-01 stars:10..149",
            "topic:stable-video-diffusion pushed:>2026-09-01 stars:10..149",
            "topic:vid2vid pushed:>2026-09-01 stars:10..149",
        ],
        '成本与开支平衡': [
            "llm cost in:name stars:10..149 pushed:>2026-09-01",
            "spend tracking in:description stars:10..149 pushed:>2026-09-01",
            "topic:litellm pushed:>2026-09-01 stars:10..149",
            "topic:openrouter pushed:>2026-09-01 stars:10..149",
            "topic:llm-gateway pushed:>2026-09-01 stars:10..149",
            "topic:llm-observability pushed:>2026-09-01 stars:10..149",
            "topic:spend-analysis pushed:>2026-09-01 stars:10..149",
        ],
        '稳定输出策略': [
            "seed control in:description stars:10..149 pushed:>2026-09-01",
            "reproducible generation in:name stars:10..149 pushed:>2026-09-01",
            "topic:seed-variance pushed:>2026-09-01 stars:10..149",
            "topic:lora-training pushed:>2026-09-01 stars:10..149",
            "topic:genai-testing pushed:>2026-09-01 stars:10..149",
            "topic:llm-testing pushed:>2026-09-01 stars:10..149",
            "topic:eval-harness pushed:>2026-09-01 stars:10..149",
        ],
        '真人质感': [
            "photoreal in:name stars:10..149 pushed:>2026-09-01",
            "realistic portrait in:description stars:10..149 pushed:>2026-09-01",
            "topic:portrait-enhancement pushed:>2026-09-01 stars:10..149",
            "topic:photography-ai pushed:>2026-09-01 stars:10..149",
            "topic:realistic-images pushed:>2026-09-01 stars:10..149",
        ],
        '低成本高质量视频生成': [
            "quantization in:name stars:10..149 pushed:>2026-09-01",
            "efficient inference in:description stars:10..149 pushed:>2026-09-01",
            "topic:quantization pushed:>2026-09-01 stars:10..149",
            "topic:gguf pushed:>2026-09-01 stars:10..149",
            "topic:lightning-lora pushed:>2026-09-01 stars:10..149",
            "topic:tensorrt pushed:>2026-09-01 stars:10..149",
            "topic:one-step-generation pushed:>2026-09-01 stars:10..149",
        ],
        'Skill 与 Agent Harness': [
            "mcp server in:name stars:10..149 pushed:>2026-09-01",
            "agent skills in:description stars:10..149 pushed:>2026-09-01",
            "topic:mcp pushed:>2026-09-01 stars:10..149",
            "topic:mcp-server pushed:>2026-09-01 stars:10..149",
            "topic:claude-code pushed:>2026-09-01 stars:10..149",
            "topic:claude-skills pushed:>2026-09-01 stars:10..149",
            "topic:skills-md pushed:>2026-09-01 stars:10..149",
            "topic:subagent pushed:>2026-09-01 stars:10..149",
        ],
    },
    'games': {
        '工具与引擎': [
            "game engine in:name stars:10..149 pushed:>2026-09-01",
            "game engine framework in:description stars:10..149 pushed:>2026-09-01",
            "topic:godot4 pushed:>2026-09-01 stars:10..149",
            "topic:unity6 pushed:>2026-09-01 stars:10..149",
            "topic:unreal-engine-5 pushed:>2026-09-01 stars:10..149",
            "topic:gameengine pushed:>2026-09-01 stars:10..149",
        ],
        '教程与路线': [
            "game dev tutorial in:name stars:10..149 pushed:>2026-09-01",
            "learn game development in:description stars:10..149 pushed:>2026-09-01",
            "topic:game-dev-roadmap pushed:>2026-09-01 stars:10..149",
            "topic:learn-gamedev pushed:>2026-09-01 stars:10..149",
            "topic:book-game-dev pushed:>2026-09-01 stars:10..149",
        ],
        '美术资产': [
            "game asset in:name stars:10..149 pushed:>2026-09-01",
            "asset pack in:description stars:10..149 pushed:>2026-09-01",
            "topic:asset-store pushed:>2026-09-01 stars:10..149",
            "topic:godot-assets pushed:>2026-09-01 stars:10..149",
            "topic:blender-addon pushed:>2026-09-01 stars:10..149",
            "topic:sketchfab pushed:>2026-09-01 stars:10..149",
            "topic:shader-graph pushed:>2026-09-01 stars:10..149",
        ],
        '玩法与关卡': [
            "level editor in:name stars:10..149 pushed:>2026-09-01",
            "gameplay system in:description stars:10..149 pushed:>2026-09-01",
            "topic:combat-system pushed:>2026-09-01 stars:10..149",
            "topic:inventory-system pushed:>2026-09-01 stars:10..149",
            "topic:quest-system pushed:>2026-09-01 stars:10..149",
            "topic:dialogue-tree pushed:>2026-09-01 stars:10..149",
            "topic:physics2d pushed:>2026-09-01 stars:10..149",
            "topic:game-feel pushed:>2026-09-01 stars:10..149",
        ],
        '模组与插件': [
            "mod loader in:name stars:10..149 pushed:>2026-09-01",
            "unity plugin in:description stars:10..149 pushed:>2026-09-01",
            "topic:roblox pushed:>2026-09-01 stars:10..149",
            "topic:godot-plugin pushed:>2026-09-01 stars:10..149",
            "topic:bepinex pushed:>2026-09-01 stars:10..149",
            "topic:mod-loader pushed:>2026-09-01 stars:10..149",
            "topic:spigot-plugin pushed:>2026-09-01 stars:10..149",
            "topic:paper-plugin pushed:>2026-09-01 stars:10..149",
            "topic:minecraft-mod pushed:>2026-09-01 stars:10..149",
        ],
        '性能与优化': [
            "profiler in:name stars:10..149 pushed:>2026-09-01",
            "performance optimization in:description stars:10..149 pushed:>2026-09-01",
            "topic:draw-call pushed:>2026-09-01 stars:10..149",
            "topic:object-pooling pushed:>2026-09-01 stars:10..149",
            "topic:mesh-compression pushed:>2026-09-01 stars:10..149",
            "topic:webgl-optimization pushed:>2026-09-01 stars:10..149",
            "topic:rust-game-engine pushed:>2026-09-01 stars:10..149",
            "topic:memory-profiler pushed:>2026-09-01 stars:10..149",
        ],
        '发行与商业化': [
            "game release in:name stars:10..149 pushed:>2026-09-01",
            "steam page in:description stars:10..149 pushed:>2026-09-01",
            "topic:steamworks pushed:>2026-09-01 stars:10..149",
            "topic:game-analytics pushed:>2026-09-01 stars:10..149",
            "topic:early-access pushed:>2026-09-01 stars:10..149",
            "topic:free-to-play pushed:>2026-09-01 stars:10..149",
            "topic:game-funding pushed:>2026-09-01 stars:10..149",
            "topic:store-page pushed:>2026-09-01 stars:10..149",
        ],
        'AI 与游戏开发': [
            "ai npc in:name stars:10..149 pushed:>2026-09-01",
            "game ai in:description stars:10..149 pushed:>2026-09-01",
            "topic:game-llm pushed:>2026-09-01 stars:10..149",
            "topic:behavior-tree pushed:>2026-09-01 stars:10..149",
            "topic:goap pushed:>2026-09-01 stars:10..149",
            "topic:ai-level-design pushed:>2026-09-01 stars:10..149",
            "topic:character-ai-game pushed:>2026-09-01 stars:10..149",
            "topic:game-asset-gen pushed:>2026-09-01 stars:10..149",
        ],
    },
}
for _module, _groups in ROUND118_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# ── 第 119 轮检索面：换检索维度，不换题材词 ──────────────────
# 上一轮把 stars 压到 10..149 的新仓区间，这轮换三个新维度：
#   1) in:readme —— 读 README 正文，不再只看仓库名与描述；
#   2) stars:150..399 —— 中段星标带，上一轮刻意没碰，而这几个桶的下限是 30；
#   3) 补上上一轮没覆盖到的话题（低成本视频、真人质感、发行商业化、性能优化）。
ROUND119_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'cost efficient inference in:readme stars:10..149 pushed:>2026-01-01',
            'cheap video generation in:readme stars:10..149 pushed:>2026-01-01',
            'topic:ollama stars:10..149 pushed:>2026-01-01',
            'topic:local-llm stars:10..149 pushed:>2026-01-01',
            'topic:gguf stars:10..149 pushed:>2026-01-01',
            'topic:quantization stars:10..149 pushed:>2026-01-01',
            'topic:self-hosted-ai stars:10..149 pushed:>2026-01-01',
            'topic:edge-inference stars:10..149 pushed:>2026-01-01',
            'topic:on-device-inference stars:10..149 pushed:>2026-01-01',
            'topic:open-source-alternative stars:10..149 pushed:>2026-01-01',
            'topic:free-tier stars:10..149 pushed:>2026-01-01',
            'topic:low-resource stars:10..149 pushed:>2026-01-01',
            'topic:tiny-llm stars:10..149 pushed:>2026-01-01',
            'topic:llama-cpp stars:10..149 pushed:>2026-01-01',
            'topic:cost-optimization stars:10..149 pushed:>2026-01-01',
            'topic:comfyui-workflow stars:150..399 pushed:>2026-01-01',
            'topic:comfyui-custom-node stars:150..399 pushed:>2026-01-01',
            'ollama video in:description stars:10..149 pushed:>2026-01-01',
        ],
        '低成本高质量视频生成': [
            'topic:stable-video-diffusion stars:10..149 pushed:>2026-01-01',
            'topic:animatediff stars:10..149 pushed:>2026-01-01',
            'topic:svd stars:10..149 pushed:>2026-01-01',
            'topic:ltx-video stars:10..149 pushed:>2026-01-01',
            'topic:hunyuan-video stars:10..149 pushed:>2026-01-01',
            'topic:wan-video stars:10..149 pushed:>2026-01-01',
            'topic:moviepy stars:10..149 pushed:>2026-01-01',
            'topic:frames-interpolation stars:10..149 pushed:>2026-01-01',
            'topic:rife stars:10..149 pushed:>2026-01-01',
            'topic:real-esrgan stars:10..149 pushed:>2026-01-01',
            'topic:open-source-video-generation stars:10..149 pushed:>2026-01-01',
            'topic:video-upscale stars:10..149 pushed:>2026-01-01',
            'topic:frame-interpolation stars:10..149 pushed:>2026-01-01',
            'cheap video generation model in:readme stars:10..149 pushed:>2026-01-01',
            'topic:video-effects stars:150..399 pushed:>2026-01-01',
            'topic:comfyui-video stars:10..149 pushed:>2026-01-01',
        ],
        '真人质感': [
            'topic:liveportrait stars:10..149 pushed:>2026-01-01',
            'topic:musetalk stars:10..149 pushed:>2026-01-01',
            'topic:wav2lip stars:10..149 pushed:>2026-01-01',
            'topic:sadtalker stars:10..149 pushed:>2026-01-01',
            'topic:codeformer stars:10..149 pushed:>2026-01-01',
            'topic:gfpgan stars:10..149 pushed:>2026-01-01',
            'topic:face-enhancer stars:10..149 pushed:>2026-01-01',
            'topic:reenface stars:10..149 pushed:>2026-01-01',
            'topic:latent-swap stars:10..149 pushed:>2026-01-01',
            'topic:roop stars:10..149 pushed:>2026-01-01',
            'topic:restore-face stars:10..149 pushed:>2026-01-01',
            'topic:photo-realistic stars:10..149 pushed:>2026-01-01',
            'topic:photorealistic stars:10..149 pushed:>2026-01-01',
            'realistic human video in:readme stars:10..149 pushed:>2026-01-01',
            'topic:portrait-animation stars:10..149 pushed:>2026-01-01',
            'topic:head-animation stars:10..149 pushed:>2026-01-01',
            'topic:image-upscale stars:150..399 pushed:>2026-01-01',
        ],
        '电影与影视创作': [
            'topic:story-diffusion stars:10..149 pushed:>2026-01-01',
            'topic:consistent-character stars:10..149 pushed:>2026-01-01',
            'topic:character-consistency stars:10..149 pushed:>2026-01-01',
            'topic:ip-adapter stars:10..149 pushed:>2026-01-01',
            'topic:comic-generation stars:10..149 pushed:>2026-01-01',
            'topic:motion-comic stars:10..149 pushed:>2026-01-01',
            'topic:manhua stars:10..149 pushed:>2026-01-01',
            'topic:visual-novel stars:10..149 pushed:>2026-01-01',
            'topic:script-to-storyboard stars:10..149 pushed:>2026-01-01',
            'storyboard generator in:readme stars:10..149 pushed:>2026-01-01',
            'topic:previs stars:10..149 pushed:>2026-01-01',
            'topic:virtual-production stars:10..149 pushed:>2026-01-01',
            'topic:shotstack stars:10..149 pushed:>2026-01-01',
            'topic:anime-generation stars:10..149 pushed:>2026-01-01',
            'topic:manga-generator stars:10..149 pushed:>2026-01-01',
        ],
        '短视频创作': [
            'topic:short-video-maker stars:10..149 pushed:>2026-01-01',
            'topic:faceless-video stars:150..399 pushed:>2026-01-01',
            'topic:content-pipeline stars:10..149 pushed:>2026-01-01',
            'topic:social-media-automation stars:10..149 pushed:>2026-01-01',
            'topic:youtube-automation stars:150..399 pushed:>2026-01-01',
            'topic:auto-clip stars:10..149 pushed:>2026-01-01',
            'topic:clip-generation stars:150..399 pushed:>2026-01-01',
            'topic:viral-video stars:10..149 pushed:>2026-01-01',
            'topic:script-generator-video stars:10..149 pushed:>2026-01-01',
            'topic:batch-video stars:10..149 pushed:>2026-01-01',
            'topic:ffmpeg-wrapper stars:10..149 pushed:>2026-01-01',
            'topic:vidgear stars:10..149 pushed:>2026-01-01',
            'topic:scenedetect stars:10..149 pushed:>2026-01-01',
        ],
        '图生视频': [
            'topic:video-to-video stars:10..149 pushed:>2026-01-01',
            'topic:image-to-video stars:150..399 pushed:>2026-01-01',
            'topic:seedance stars:10..149 pushed:>2026-01-01',
            'topic:kling stars:10..149 pushed:>2026-01-01',
            'topic:seedance stars:150..399 pushed:>2026-01-01',
            'topic:controlnet-video stars:10..149 pushed:>2026-01-01',
        ],
        '稳定输出策略': [
            'topic:reproducible-generation stars:10..149 pushed:>2026-01-01',
            'topic:consistent-style stars:10..149 pushed:>2026-01-01',
            'topic:batch-inference stars:10..149 pushed:>2026-01-01',
            'topic:seed-select stars:10..149 pushed:>2026-01-01',
        ],
        '语音克隆': [
            'topic:voice-cloning stars:150..399 pushed:>2026-01-01',
            'topic:rvc stars:10..149 pushed:>2026-01-01',
        ],
    },
    'games': {
        '发行与商业化': [
            'steam release in:readme stars:10..149 pushed:>2026-01-01',
            'topic:itch-io stars:10..149 pushed:>2026-01-01',
            'topic:game-monetization stars:10..149 pushed:>2026-01-01',
            'topic:game-analytics stars:10..149 pushed:>2026-01-01',
            'topic:achievement stars:10..149 pushed:>2026-01-01',
            'topic:cloud-save stars:10..149 pushed:>2026-01-01',
            'topic:game-localization stars:10..149 pushed:>2026-01-01',
            'topic:iap stars:10..149 pushed:>2026-01-01',
            'topic:ads-sdk stars:10..149 pushed:>2026-01-01',
            'topic:game-funding stars:10..149 pushed:>2026-01-01',
            'topic:steam-deck stars:10..149 pushed:>2026-01-01',
            'topic:early-access stars:150..399 pushed:>2026-01-01',
            'topic:playtesting stars:10..149 pushed:>2026-01-01',
            'topic:game-marketing stars:10..149 pushed:>2026-01-01',
            'topic:app-store-connect stars:10..149 pushed:>2026-01-01',
            'topic:gamepress stars:10..149 pushed:>2026-01-01',
        ],
        'AI 与游戏开发': [
            'topic:reinforcement-learning stars:10..149 pushed:>2026-01-01',
            'topic:gymnasium stars:10..149 pushed:>2026-01-01',
            'topic:pettingzoo stars:10..149 pushed:>2026-01-01',
            'topic:ml-agents stars:10..149 pushed:>2026-01-01',
            'topic:llm-agent stars:10..149 pushed:>2026-01-01',
            'topic:npc-dialogue stars:10..149 pushed:>2026-01-01',
            'topic:procedural-generation stars:10..149 pushed:>2026-01-01',
            'topic:pcg stars:10..149 pushed:>2026-01-01',
            'topic:game-bot stars:10..149 pushed:>2026-01-01',
            'topic:diffusion-game-assets stars:10..149 pushed:>2026-01-01',
            'topic:neural-gameplay stars:10..149 pushed:>2026-01-01',
            'topic:pathfinding stars:10..149 pushed:>2026-01-01',
            'topic:behavior-tree stars:150..399 pushed:>2026-01-01',
            'topic:goap stars:150..399 pushed:>2026-01-01',
            'topic:game-llm stars:150..399 pushed:>2026-01-01',
        ],
        '性能与优化': [
            'topic:profiling stars:10..149 pushed:>2026-01-01',
            'topic:draw-call stars:10..149 pushed:>2026-01-01',
            'topic:gpu-instancing stars:10..149 pushed:>2026-01-01',
            'topic:occlusion-culling stars:10..149 pushed:>2026-01-01',
            'topic:level-of-detail stars:10..149 pushed:>2026-01-01',
            'topic:mesh-optimization stars:10..149 pushed:>2026-01-01',
            'topic:data-oriented-design stars:10..149 pushed:>2026-01-01',
            'topic:entity-component-system stars:10..149 pushed:>2026-01-01',
            'topic:memory-leak stars:10..149 pushed:>2026-01-01',
            'topic:unity-profiler stars:10..149 pushed:>2026-01-01',
            'topic:shader-optimization stars:10..149 pushed:>2026-01-01',
            'topic:asset-bundle stars:10..149 pushed:>2026-01-01',
            'topic:occlusion-culling stars:150..399 pushed:>2026-01-01',
            'topic:webgl-performance stars:10..149 pushed:>2026-01-01',
        ],
        '玩法与关卡': [
            'topic:level-design stars:10..149 pushed:>2026-01-01',
            'topic:procgen stars:10..149 pushed:>2026-01-01',
            'topic:roguelike stars:10..149 pushed:>2026-01-01',
            'topic:roguelite stars:10..149 pushed:>2026-01-01',
            'topic:platformer stars:10..149 pushed:>2026-01-01',
            'topic:navmesh stars:10..149 pushed:>2026-01-01',
            'topic:tilemap stars:10..149 pushed:>2026-01-01',
            'topic:terrain-generation stars:10..149 pushed:>2026-01-01',
            'topic:physics-based stars:10..149 pushed:>2026-01-01',
            'topic:wave-function-collapse stars:10..149 pushed:>2026-01-01',
            'topic:dungeon-generator stars:10..149 pushed:>2026-01-01',
        ],
        '美术资产': [
            'topic:lowpoly stars:10..149 pushed:>2026-01-01',
            'topic:blender-addon stars:10..149 pushed:>2026-01-01',
            'topic:voxel stars:10..149 pushed:>2026-01-01',
            'topic:procedural-mesh stars:10..149 pushed:>2026-01-01',
            'topic:sprite-pack stars:10..149 pushed:>2026-01-01',
            'topic:shader-graph stars:10..149 pushed:>2026-01-01',
            'topic:unity-shaders stars:10..149 pushed:>2026-01-01',
            'topic:animation-rig stars:10..149 pushed:>2026-01-01',
            'topic:asset-store stars:10..149 pushed:>2026-01-01',
            'topic:retopo stars:10..149 pushed:>2026-01-01',
            'topic:mdl-material stars:10..149 pushed:>2026-01-01',
        ],
        '模组与插件': [
            'topic:unity-package stars:10..149 pushed:>2026-01-01',
            'topic:unreal-plugin stars:10..149 pushed:>2026-01-01',
        ],
        '教程与路线': [
            'topic:game-jam stars:10..149 pushed:>2026-01-01',
            'topic:godot-tutorial stars:10..149 pushed:>2026-01-01',
            'topic:learn-game-dev stars:10..149 pushed:>2026-01-01',
        ],
    },
}
for _module, _groups in ROUND119_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# B 站侧同样补一批关键词：稀薄桶的中文叫法比 GitHub 话题词更容易命中。
ROUND119_BILI: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            '本地部署AI',
            '低成本AI视频',
            '免费AI工具',
            '显卡占用优化',
            '开源大模型本地',
        ],
        '低成本高质量视频生成': [
            'AI视频生成教程',
            '低成本视频生成',
            'SD视频生成',
            'AnimateDiff教程',
        ],
        '真人质感': [
            'AI写真',
            '数字人',
            '口型同步',
            '人脸增强',
            '照片转视频',
        ],
        '电影与影视创作': [
            'AI短剧制作',
            'AI分镜',
            'AI漫画短剧',
            'AI动画制作',
            '剧本生成',
        ],
        '短视频创作': [
            'AI短视频批量',
            '短视频矩阵',
            'AI混剪',
            '口播视频生成',
        ],
    },
    'games': {
        '发行与商业化': [
            '独立游戏发行',
            'Steam上架',
            '游戏内购',
            '游戏广告变现',
            '游戏本地化',
        ],
        'AI 与游戏开发': [
            'AI NPC',
            '游戏AI行为树',
            'AI生成游戏素材',
            '强化学习游戏',
        ],
        '性能与优化': [
            'Unity性能优化',
            '游戏DrawCall',
            '游戏内存优化',
            'Unreal性能',
        ],
        '玩法与关卡': [
            '关卡设计教程',
            '程序化生成关卡',
            '地牢生成器',
            'Roguelike开发',
        ],
        '美术资产': [
            '低模资产',
            'Blender插件',
            '像素素材生成',
            '着色器教程',
            'Unity材质',
        ],
    },
}

for _module, _groups in ROUND119_BILI.items():
    for _name, _keywords in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _bili = _spec.setdefault('bili', [])
        for _k in _keywords:
            if _k not in _bili:
                _bili.append(_k)

# ── 第 120 轮检索面：三个此前完全没用过的维度 ──────────────────
# 第 118 轮用了 pushed:>2026-09-01 + stars:10..149，第 119 轮用了 in:readme + stars:150..399。
# 这轮换三个全新维度，专打仍然稀薄的桶（发行与商业化 234、AI 与游戏开发 317、
# 低成本高质量视频生成 319、性能与优化 320、成本与开支平衡 323、语音克隆 351……）：
#   1) language: —— 前面所有轮次都没按语言过滤过，游戏侧 GDScript/C#/C++/Rust/Lua 与
#      AIGC 侧的 Python/TypeScript/Rust 各自是独立的检索面；
#   2) org: / user: —— 按作者找中小仓库，避开已被前几轮扫干净的高星项目；
#   3) created:>2026-07-01 —— 只看今年新仓，不靠星标判断新旧；
#   4) 星标带：30..79 / 80..149 / 400..999 / 1000..2999 这四段此前都没单独用过。
ROUND120_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:llm-cost stars:400..999',
            'topic:token-usage stars:30..79',
            'topic:finops stars:30..149',
            'topic:prompt-caching stars:30..149',
            'cost estimation llm in:readme stars:80..149',
            'org:BerriAI stars:30..149',
            'user:langfuse stars:30..149',
            'inference cost language:Python stars:30..149',
        ],
        '低成本高质量视频生成': [
            'topic:video-generation stars:400..999',
            'topic:wan2.1 stars:30..149',
            'topic:ltx-video stars:30..149',
            'topic:animatediff stars:30..149',
            'topic:frame-interpolation stars:30..149',
            'org:kijai stars:30..149',
            'video generation on gpu language:Python stars:30..149',
            'video model quantization language:Rust stars:30..149',
        ],
        '语音克隆': [
            'topic:voice-cloning stars:30..149',
            'topic:zero-shot-tts stars:30..149',
            'topic:speaker-embedding stars:30..149',
            'topic:audio-separation stars:30..149',
            'topic:xtts stars:30..149',
            'org:RVC-Boss stars:30..149',
            'voice conversion stars:400..999',
            'voice cloning language:Python stars:30..149',
        ],
        '短视频创作': [
            'topic:shorts-generator stars:30..149',
            'topic:faceless-video stars:30..149',
            'topic:video-batch stars:30..149',
            'topic:social-media-video stars:30..149',
            'topic:reels stars:30..149',
            'topic:tiktok stars:30..149',
            'shorts automation stars:400..999',
            'batch clip generator language:Python stars:30..149',
        ],
        '稳定输出策略': [
            'topic:reproducible stars:30..149',
            'topic:deterministic stars:30..149',
            'topic:workflow-engine stars:30..149',
            'topic:seed-control stars:30..149',
            'topic:character-consistency stars:30..149',
            'topic:model-consistency stars:30..149',
            'consistency workflow stars:400..999',
            'topic:comfyui-workflow stars:400..999',
        ],
        '电影与影视创作': [
            'topic:storyboard stars:30..149',
            'topic:screenplay stars:30..149',
            'topic:shot-list stars:30..149',
            'topic:cinematography stars:30..149',
            'topic:scriptwriter stars:30..149',
            'topic:previs stars:30..149',
            'ai film production stars:400..999',
            'topic:character-sheet stars:30..149',
        ],
        '真人质感': [
            'topic:face-swap stars:30..149',
            'topic:live-portrait stars:30..149',
            'topic:photorealistic stars:30..149',
            'topic:talking-head stars:30..149',
            'topic:reenactment stars:30..149',
            'topic:expression-transfer stars:30..149',
            'topic:human-video stars:30..149',
            'face animation stars:400..999',
        ],
        '图生视频': [
            'topic:image-to-video stars:400..999',
            'topic:img2video stars:30..149',
            'topic:motion-transfer stars:30..149',
            'topic:first-last-frame stars:30..149',
            'topic:animatediff-motion stars:30..149',
            'topic:video-upscale stars:30..149',
            'image animation stars:400..999',
            'video frame interpolation language:C++ stars:30..149',
        ],
        'AI 图片生成': [
            'topic:controlnet stars:400..999',
            'topic:diffusion-model stars:400..999',
            'topic:ip-adapter stars:30..149',
            'topic:instant-id stars:30..149',
            'topic:flux-model stars:30..149',
            'topic:comfyui-node stars:30..149',
            'topic:upscaler stars:30..149',
            'topic:inpainting stars:30..149',
        ],
        '剪辑与自动成片': [
            'topic:auto-editor stars:30..149',
            'topic:remotion stars:30..149',
            'topic:ffmpeg-wrapper stars:30..149',
            'topic:scene-detection stars:30..149',
            'topic:highlight-detection stars:30..149',
            'topic:subtitle-burn stars:30..149',
            'topic:aspect-ratio-crop stars:30..149',
            'topic:video-editing stars:400..999',
        ],
        '配音与语音合成': [
            'topic:tts stars:400..999',
            'topic:voice-synthesis stars:400..999',
            'topic:speech-synthesis stars:400..999',
            'topic:dubbing stars:30..149',
            'topic:lip-sync stars:30..149',
            'topic:sound-effects stars:30..149',
            'topic:text-to-speech-model stars:30..149',
            'topic:audiobook stars:30..149',
        ],
        '字幕与转写': [
            'topic:subtitles stars:400..999',
            'topic:speech-to-text stars:400..999',
            'topic:asr stars:400..999',
            'topic:whisper stars:400..999',
            'topic:transcription stars:400..999',
            'topic:captioning stars:30..149',
            'topic:diarization stars:30..149',
            'topic:srt stars:30..149',
        ],
        'Skill 与 Agent Harness': [
            'topic:claude-skills stars:30..149',
            'topic:agent-harness stars:30..149',
            'topic:tool-use stars:30..149',
            'topic:mcp-server stars:1000..2999',
        ],
    },
    'games': {
        '发行与商业化': [
            'topic:steamworks stars:30..79',
            'topic:itch-io stars:30..149',
            'topic:monetization stars:30..149',
            'topic:achievements stars:30..149',
            'topic:leaderboard stars:30..149',
            'topic:game-analytics stars:30..149',
            'topic:early-access stars:30..149',
            'topic:game-server-backend stars:30..149',
            'topic:localization stars:30..149',
            'topic:game-marketing stars:30..149',
            'game publishing checklist stars:30..149',
            'topic:in-app-purchase stars:30..149',
        ],
        'AI 与游戏开发': [
            'topic:game-ai stars:30..149',
            'topic:npc-ai stars:30..149',
            'topic:ml-agents stars:30..149',
            'topic:procedural-dialogue stars:30..149',
            'topic:game-asset-generation stars:30..149',
            'topic:reinforcement-learning-game stars:30..149',
            'topic:behavior-tree stars:30..149',
            'topic:llm-agent stars:400..999',
        ],
        '性能与优化': [
            'topic:profiling stars:30..149',
            'topic:lod stars:30..149',
            'topic:occlusion-culling stars:30..149',
            'topic:instancing stars:30..149',
            'topic:gpu-instancing stars:30..149',
            'topic:object-pooling stars:30..149',
            'topic:shader-compiler stars:30..149',
            'topic:webgl-performance stars:30..149',
            'game profiling language:C++ stars:30..149',
        ],
        '美术资产': [
            'topic:game-assets stars:400..999',
            'topic:3d-models stars:400..999',
            'topic:sprites stars:400..999',
            'topic:lowpoly stars:30..149',
            'topic:shader-graph stars:30..149',
            'topic:procedural-texture stars:30..149',
            'topic:blender-addon stars:30..149',
            'topic:sketchfab stars:30..149',
        ],
        '玩法与关卡': [
            'topic:level-design stars:30..149',
            'topic:procedural-generation stars:30..149',
            'topic:physics-engine stars:30..149',
            'topic:platformer stars:30..149',
            'topic:dungeon-generator stars:30..149',
            'topic:gameplay-system stars:30..149',
            'topic:state-machine stars:30..149',
            'topic:roguelike stars:400..999',
        ],
        '教程与路线': [
            'topic:tutorial stars:400..999',
            'topic:course stars:400..999',
            'topic:roadmap stars:30..149',
            'topic:learning-path stars:30..149',
            'topic:workshop stars:30..149',
            'topic:curriculum stars:30..149',
            'topic:examples stars:30..149',
            'topic:handbook stars:30..149',
        ],
        '模组与插件': [
            'topic:unity-package stars:400..999',
            'topic:godot-plugin stars:400..999',
            'topic:unreal-plugin stars:400..999',
            'topic:mod-loader stars:30..149',
        ],
        '工具与引擎': [
            'topic:game-engine stars:400..999',
            'topic:wasm-game stars:30..149',
            'topic:game-toolkit stars:30..149',
            'topic:cross-platform-engine stars:30..149',
            'topic:game-loop stars:30..149',
            'org:godotengine stars:30..149',
            'user:ocornut stars:30..149',
            'game engine language:Rust stars:30..149',
        ],
    },
}
for _module, _groups in ROUND120_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# B 站侧补一批中文叫法：稀薄桶的中文词更容易命中本地教程与工具演示。
ROUND120_BILI: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'API成本对比',
            '推理成本优化',
            '显卡成本',
            'Token用量统计',
        ],
        '低成本高质量视频生成': [
            '显存优化视频生成',
            'SDXL视频',
            'Wan视频模型',
            '开源视频模型',
        ],
        '语音克隆': [
            '声音克隆模型',
            '音色复刻',
            '语音转换模型',
            '本地TTS部署',
        ],
        '短视频创作': [
            '短视频矩阵玩法',
            '批量剪辑工作流',
            'AI混剪工具',
        ],
        '稳定输出策略': [
            '一致性控制',
            '固定种子复现',
            '工作流编排',
            '批量出图一致性',
        ],
        '电影与影视创作': [
            'AI短剧分镜',
            '镜头语言',
            '剧本转画面',
        ],
    },
    'games': {
        '发行与商业化': [
            'Steam发行教程',
            '游戏商业化',
            '游戏内购系统',
            '游戏本地化',
        ],
        'AI 与游戏开发': [
            'AI游戏开发',
            '智能NPC框架',
            '游戏大模型',
            'AI关卡生成',
        ],
        '性能与优化': [
            '游戏优化实战',
            'DrawCall优化',
            '内存优化实战',
            '帧率优化',
        ],
        '美术资产': [
            '游戏美术资源',
            'AI生成贴图',
            '低模制作',
            '程序化纹理',
        ],
        '玩法与关卡': [
            '关卡系统设计',
            '游戏玩法原型',
            '物理平台开发',
        ],
        '教程与路线': [
            '游戏开发路线',
            '独立开发教程',
            '引擎源码精读',
        ],
    },
}
for _module, _groups in ROUND120_BILI.items():
    for _name, _keywords in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _bili = _spec.setdefault('bili', [])
        for _k in _keywords:
            if _k not in _bili:
                _bili.append(_k)

# ── 第 121 轮检索面：五个此前完全没用过的限定符 ──────────────────
# 前三轮用的限定符已经盘清：in:name(229) / in:description(315) / in:readme(47) /
# pushed:(374) / topic:(667) / language:(9) / org:(5) / user:(3) 都用透了；
# 闭区间星标带也只用过 10..149 / 15..149 / 20..149 / 25..149 / 30..79 / 30..149 /
# 80..149 / 80..400 / 150..399 / 400..999 / 1000..2999。
# 这一轮只用此前 0 次出现的限定符，专打仍然最薄的桶：
#   14 栏：发行与商业化 239、性能与优化 327、AI 与游戏开发 331、美术资产 414、
#           玩法与关卡 472、教程与路线 498；
#   13 栏：低成本高质量视频生成 330、成本与开支平衡 333、短视频创作 365、
#           稳定输出策略 376、语音克隆 385、电影与影视创作 390、真人质感 425。
#   1) license: —— 直接按 GitHub 许可过滤，与「许可只认 spdx_id」的口径同源，
#      命中即可预期拿到确定许可，省掉一轮许可待确认；
#   2) archived:false —— 只看没归档的活跃仓库，避开已停更的老项目；
#   3) good-first-issues:>N —— 有社区参与信号的新仓，通常维护更认真；
#   4) size:100..900 —— 中小体量仓库，避开巨型 monorepo 与权重模型仓；
#   5) fork:false —— 排除镜像与分叉，避免同一个项目重复入库；
#   6) 新星标闭区间：100..149 / 100..299 / 200..299 / 500..999 / 3000..9999 / 10000..49999。
#      前几轮只覆盖到 1000..2999，3000 以上和 100..299 这两段基本是空白。
ROUND121_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '低成本高质量视频生成': [
            'topic:video-generation license:mit stars:100..299',
            'topic:text-to-video size:100..900 stars:500..999',
            'topic:video-diffusion license:apache-2.0 stars:200..299',
            'topic:video-compression archived:false stars:100..149',
            'topic:video-generation good-first-issues:>1 stars:100..299',
            'topic:video-generation fork:false stars:10000..49999',
            'topic:video-generation created:>2026-10-01 stars:100..299',
            'topic:frame-interpolation license:mit stars:30..149',
        ],
        '成本与开支平衡': [
            'topic:llm-cost license:mit stars:100..299',
            'topic:cost-optimization size:100..900 stars:500..999',
            'topic:finops license:apache-2.0 stars:200..299',
            'topic:prompt-caching archived:false stars:100..149',
            'topic:inference-cost good-first-issues:>1 stars:100..299',
            'topic:llm-cost fork:false stars:10000..49999',
            'topic:cost-tracking created:>2026-10-01 stars:100..299',
            'topic:token-usage license:mit stars:30..149',
        ],
        '短视频创作': [
            'topic:faceless-video license:mit stars:100..299',
            'topic:shorts size:100..900 stars:500..999',
            'topic:video-automation license:apache-2.0 stars:200..299',
            'topic:clip-generator archived:false stars:100..149',
            'topic:youtube-automation good-first-issues:>1 stars:100..299',
            'topic:short-video fork:false stars:10000..49999',
            'topic:video-automation created:>2026-10-01 stars:100..299',
            'topic:subtitle-generator license:mit stars:30..149',
        ],
        '稳定输出策略': [
            'topic:reproducibility license:mit stars:100..299',
            'topic:workflow-engine size:100..900 stars:500..999',
            'topic:batch-processing license:apache-2.0 stars:200..299',
            'topic:seed-control archived:false stars:100..149',
            'topic:model-versioning good-first-issues:>1 stars:100..299',
            'topic:workflow-engine fork:false stars:10000..49999',
            'topic:batch-generation created:>2026-10-01 stars:100..299',
            'topic:caching license:mit stars:30..149',
        ],
        '语音克隆': [
            'topic:voice-cloning license:mit stars:100..299',
            'topic:text-to-speech size:100..900 stars:500..999',
            'topic:speech-synthesis license:apache-2.0 stars:200..299',
            'topic:voice-conversion archived:false stars:100..149',
            'topic:tts good-first-issues:>1 stars:100..299',
            'topic:voice-cloning fork:false stars:10000..49999',
            'topic:speech-synthesis created:>2026-10-01 stars:100..299',
            'topic:audio-separation license:mit stars:30..149',
        ],
        '电影与影视创作': [
            'topic:storyboard license:mit stars:100..299',
            'topic:film-production size:100..900 stars:500..999',
            'topic:video-editing license:apache-2.0 stars:200..299',
            'topic:color-grading archived:false stars:100..149',
            'topic:screenplay good-first-issues:>1 stars:100..299',
            'topic:storyboard fork:false stars:10000..49999',
            'topic:video-editing created:>2026-10-01 stars:100..299',
            'topic:rendering license:mit stars:30..149',
        ],
        '真人质感': [
            'topic:face-animation license:mit stars:100..299',
            'topic:portrait size:100..900 stars:500..999',
            'topic:digital-human license:apache-2.0 stars:200..299',
            'topic:face-swap archived:false stars:100..149',
            'topic:photorealistic good-first-issues:>1 stars:100..299',
            'topic:face-animation fork:false stars:10000..49999',
            'topic:portrait created:>2026-10-01 stars:100..299',
            'topic:lip-sync license:mit stars:30..149',
        ],
        '图生视频': [
            'topic:image-to-video license:mit stars:100..299',
            'topic:video-generation size:100..900 stars:500..999',
            'topic:diffusion license:apache-2.0 stars:200..299',
            'topic:animation archived:false stars:100..149',
            'topic:keyframe-interpolation good-first-issues:>1 stars:100..299',
            'topic:image-to-video fork:false stars:10000..49999',
            'topic:animation created:>2026-10-01 stars:100..299',
            'topic:video-inpainting license:mit stars:30..149',
        ],
        '剪辑与自动成片': [
            'topic:video-editing license:mit stars:100..299',
            'topic:ffmpeg size:100..900 stars:500..999',
            'topic:subtitle license:apache-2.0 stars:200..299',
            'topic:scene-detection archived:false stars:100..149',
            'topic:autoclip good-first-issues:>1 stars:100..299',
            'topic:video-editing fork:false stars:10000..49999',
            'topic:ffmpeg created:>2026-10-01 stars:100..299',
            'topic:audio-visualization license:mit stars:30..149',
        ],
        'AI 图片生成': [
            'topic:stable-diffusion license:mit stars:100..299',
            'topic:comfyui size:100..900 stars:500..999',
            'topic:controlnet license:apache-2.0 stars:200..299',
            'topic:inpainting archived:false stars:100..149',
            'topic:upscaling good-first-issues:>1 stars:100..299',
            'topic:stable-diffusion fork:false stars:10000..49999',
            'topic:comfyui created:>2026-10-01 stars:100..299',
            'topic:diffusion-models license:mit stars:30..149',
        ],
        '配音与语音合成': [
            'topic:text-to-speech license:mit stars:100..299',
            'topic:speech-recognition size:100..900 stars:500..999',
            'topic:dubbing license:apache-2.0 stars:200..299',
            'topic:voiceover archived:false stars:100..149',
            'topic:tts good-first-issues:>1 stars:100..299',
            'topic:text-to-speech fork:false stars:10000..49999',
            'topic:speech-recognition created:>2026-10-01 stars:100..299',
            'topic:audiobook license:mit stars:30..149',
        ],
        '字幕与转写': [
            'topic:subtitles license:mit stars:100..299',
            'topic:whisper size:100..900 stars:500..999',
            'topic:speech-to-text license:apache-2.0 stars:200..299',
            'topic:transcription archived:false stars:100..149',
            'topic:captioning good-first-issues:>1 stars:100..299',
            'topic:subtitles fork:false stars:10000..49999',
            'topic:whisper created:>2026-10-01 stars:100..299',
            'topic:translation license:mit stars:30..149',
        ],
        'Skill 与 Agent Harness': [
            'topic:mcp-server license:mit stars:100..299',
            'topic:agent size:100..900 stars:500..999',
            'topic:claude-code license:apache-2.0 stars:200..299',
            'topic:llm-agents archived:false stars:100..149',
            'topic:agent-skills good-first-issues:>1 stars:100..299',
            'topic:mcp-server fork:false stars:10000..49999',
            'topic:agent created:>2026-10-01 stars:100..299',
            'topic:prompt-engineering license:mit stars:30..149',
        ],
    },
    'games': {
        '发行与商业化': [
            'topic:game-marketing license:mit stars:100..299',
            'topic:steam size:100..900 stars:500..999',
            'topic:game-analytics license:apache-2.0 stars:200..299',
            'topic:game-monetization archived:false stars:100..149',
            'topic:itch-io good-first-issues:>1 stars:100..299',
            'topic:steam fork:false stars:10000..49999',
            'topic:game-analytics created:>2026-10-01 stars:100..299',
            'topic:localization license:mit stars:30..149',
        ],
        '性能与优化': [
            'topic:optimization license:mit stars:100..299',
            'topic:profiling size:100..900 stars:500..999',
            'topic:occlusion-culling license:apache-2.0 stars:200..299',
            'topic:performance archived:false stars:100..149',
            'topic:memory-optimization good-first-issues:>1 stars:100..299',
            'topic:optimization fork:false stars:10000..49999',
            'topic:profiling created:>2026-10-01 stars:100..299',
            'topic:rendering license:mit stars:30..149',
        ],
        'AI 与游戏开发': [
            'topic:game-ai license:mit stars:100..299',
            'topic:procedural-generation size:100..900 stars:500..999',
            'topic:llm license:apache-2.0 stars:200..299',
            'topic:game-development archived:false stars:100..149',
            'topic:reinforcement-learning good-first-issues:>1 stars:100..299',
            'topic:game-ai fork:false stars:10000..49999',
            'topic:game-development created:>2026-10-01 stars:100..299',
            'topic:neural-network license:mit stars:30..149',
        ],
        '美术资产': [
            'topic:blender license:mit stars:100..299',
            'topic:game-assets size:100..900 stars:500..999',
            'topic:procedural-texture license:apache-2.0 stars:200..299',
            'topic:modeling archived:false stars:100..149',
            'topic:asset-pipeline good-first-issues:>1 stars:100..299',
            'topic:blender fork:false stars:10000..49999',
            'topic:game-assets created:>2026-10-01 stars:100..299',
            'topic:rigging license:mit stars:30..149',
        ],
        '玩法与关卡': [
            'topic:level-design license:mit stars:100..299',
            'topic:roguelike size:100..900 stars:500..999',
            'topic:gameplay license:apache-2.0 stars:200..299',
            'topic:pathfinding archived:false stars:100..149',
            'topic:tilemap good-first-issues:>1 stars:100..299',
            'topic:level-design fork:false stars:10000..49999',
            'topic:roguelike created:>2026-10-01 stars:100..299',
            'topic:physics license:mit stars:30..149',
        ],
        '教程与路线': [
            'topic:tutorial license:mit stars:100..299',
            'topic:course size:100..900 stars:500..999',
            'topic:awesome-list license:apache-2.0 stars:200..299',
            'topic:learning archived:false stars:100..149',
            'topic:roadmap good-first-issues:>1 stars:100..299',
            'topic:tutorial fork:false stars:10000..49999',
            'topic:course created:>2026-10-01 stars:100..299',
            'topic:book license:mit stars:30..149',
        ],
        '模组与插件': [
            'topic:godot-plugin license:mit stars:100..299',
            'topic:unity size:100..900 stars:500..999',
            'topic:modding license:apache-2.0 stars:200..299',
            'topic:addon archived:false stars:100..149',
            'topic:asset-pack good-first-issues:>1 stars:100..299',
            'topic:godot-plugin fork:false stars:10000..49999',
            'topic:modding created:>2026-10-01 stars:100..299',
            'topic:plugin license:mit stars:30..149',
        ],
        '工具与引擎': [
            'topic:game-engine license:mit stars:100..299',
            'topic:game-dev-toolkit size:100..900 stars:500..999',
            'topic:level-editor license:apache-2.0 stars:200..299',
            'topic:game-engine archived:false stars:100..149',
            'topic:tooling good-first-issues:>1 stars:100..299',
            'topic:game-engine fork:false stars:10000..49999',
            'topic:game-dev-toolkit created:>2026-10-01 stars:100..299',
            'topic:cross-platform license:mit stars:30..149',
        ],
    },
}
for _module, _groups in ROUND121_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# B 站侧补一批中文叫法：稀薄桶的中文词更容易命中本地教程与工具演示。
ROUND121_BILI: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '低成本高质量视频生成': ['轻量级开源视频模型', '低显存视频生成', '视频模型量化'],
        '成本与开支平衡': ['API成本实测', '推理费用对比', '本地部署省钱'],
        '短视频创作': ['批量生成短视频', '混剪自动化', '口播视频制作'],
        '稳定输出策略': ['固定种子复现', '批量出图一致性', '工作流预设管理'],
        '语音克隆': ['音色克隆实测', '歌声转换模型', '角色配音'],
        '电影与影视创作': ['AI短剧分镜', '剧本转画面', '镜头运镜'],
        '真人质感': ['数字人驱动', '照片开口说话', '真人感视频'],
        '图生视频': ['图生视频实测', '首尾帧控制', '静态图动起来'],
        '剪辑与自动成片': ['自动剪辑工具', '一键成片', '素材智能切片'],
        'AI 图片生成': ['中文提示词出图', '本地出图部署', 'ControlNet 用法'],
        '配音与语音合成': ['免费配音工具', '情感语音合成', '多语言配音'],
        '字幕与转写': ['字幕自动生成', '视频转文字', '会议录音转写'],
        'Skill 与 Agent Harness': ['Agent技能包', 'MCP接入实战', '提示词工作流'],
    },
    'games': {
        '发行与商业化': ['独立游戏发行', 'Steam上架流程', '游戏定价策略'],
        '性能与优化': ['Unity性能优化', 'Unreal渲染优化', '游戏内存优化'],
        'AI 与游戏开发': ['AI NPC实战', 'AI关卡生成', '智能体做游戏'],
        '美术资产': ['游戏美术资源', '程序化贴图', 'Blender游戏资产'],
        '玩法与关卡': ['关卡设计教程', '地牢生成算法', '平台跳跃物理'],
        '教程与路线': ['独立游戏开发路线', '引擎源码精读', '从零学做游戏'],
        '模组与插件': ['游戏MOD制作', '引擎插件开发', '模组打包发布'],
        '工具与引擎': ['开源游戏引擎', '游戏工具链', '引擎选型对比'],
    },
}
for _module, _groups in ROUND121_BILI.items():
    for _name, _keywords in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _bili = _spec.setdefault('bili', [])
        for _k in _keywords:
            if _k not in _bili:
                _bili.append(_k)

# ── 第 122 轮：稀薄子分类补新面 ──────────────────────────────
# 前面 115–121 轮把「主题 × 星标区间」切得很细了，剩下的空白在时间维：
# 11 月以后新建、已经攒到 30 星以上的仓库，现有检索式（绝大多数没有 created:
# 限定）按相关度/星标排序时排不进前两页，所以一直没被扫到。
# 这一轮对 11 个最稀薄的子分类各补一批 created: 限定的新面，
# 外加几个此前没试过的主题词。空结果同样会落缓存，不浪费配额。
ROUND122_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:llm-cost created:>2026-11-01 stars:30..99999',
            'topic:ai-cost created:>2026-11-01 stars:30..99999',
            'topic:cost-optimization created:>2026-11-01 stars:30..99999',
            'topic:cost-tracking created:>2026-11-01 stars:30..99999',
            'topic:finops created:>2026-11-01 stars:30..99999',
            'topic:token-usage created:>2026-11-01 stars:30..99999',
            'topic:llm-pricing created:>2026-11-01 stars:30..99999',
            'topic:inference-cost created:>2026-11-01 stars:30..99999',
            'topic:gpu-cost created:>2026-11-01 stars:30..99999',
            'topic:prompt-caching created:>2026-11-01 stars:30..99999',
            'topic:semantic-cache created:>2026-11-01 stars:30..99999',
            'topic:model-routing created:>2026-11-01 stars:30..99999',
            'topic:llm-observability created:>2026-11-01 stars:30..99999',
            'topic:usage-metering created:>2026-11-01 stars:30..99999',
            'topic:llm-gateway created:>2026-11-01 stars:30..99999',
            'topic:cost-guardrail created:>2026-11-01 stars:30..99999',
            'llm cost in:name,description created:>2026-10-15 stars:30..99999',
            'token cost in:name,description created:>2026-10-15 stars:30..99999',
            'api pricing in:name,description created:>2026-10-15 stars:30..99999',
            'inference cost in:name,description created:>2026-10-15 stars:30..99999',
            'gpu cost in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:video-generation created:>2026-11-01 stars:30..99999',
            'topic:text-to-video created:>2026-11-01 stars:30..99999',
            'topic:video-diffusion created:>2026-11-01 stars:30..99999',
            'topic:video-model created:>2026-11-01 stars:30..99999',
            'topic:wan-video created:>2026-11-01 stars:30..99999',
            'topic:wan2.1 created:>2026-11-01 stars:30..99999',
            'topic:ltx-video created:>2026-11-01 stars:30..99999',
            'topic:hunyuan-video created:>2026-11-01 stars:30..99999',
            'topic:cogvideox created:>2026-11-01 stars:30..99999',
            'topic:frame-interpolation created:>2026-11-01 stars:30..99999',
            'topic:video-upscaling created:>2026-11-01 stars:30..99999',
            'topic:video-upscale created:>2026-11-01 stars:30..99999',
            'topic:comfyui-video created:>2026-11-01 stars:30..99999',
            'topic:video-lora created:>2026-11-01 stars:30..99999',
            'topic:low-vram created:>2026-11-01 stars:30..99999',
            'topic:distillation created:>2026-11-01 stars:30..99999',
            'video generation model in:name,description created:>2026-10-15 stars:30..99999',
            'text to video in:name,description created:>2026-10-15 stars:30..99999',
            'video upscale in:name,description created:>2026-10-15 stars:30..99999',
            'frame interpolation in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '短视频创作': [
            'topic:short-video created:>2026-11-01 stars:30..99999',
            'topic:shorts-generator created:>2026-11-01 stars:30..99999',
            'topic:faceless-video created:>2026-11-01 stars:30..99999',
            'topic:faceless-video-maker created:>2026-11-01 stars:30..99999',
            'topic:tiktok created:>2026-11-01 stars:30..99999',
            'topic:reels created:>2026-11-01 stars:30..99999',
            'topic:youtube-automation created:>2026-11-01 stars:30..99999',
            'topic:clip-generation created:>2026-11-01 stars:30..99999',
            'topic:auto-clip created:>2026-11-01 stars:30..99999',
            'topic:script-to-video created:>2026-11-01 stars:30..99999',
            'topic:video-automation created:>2026-11-01 stars:30..99999',
            'topic:social-media-automation created:>2026-11-01 stars:30..99999',
            'topic:video-clipper created:>2026-11-01 stars:30..99999',
            'topic:podcast-clip created:>2026-11-01 stars:30..99999',
            'topic:content-repurposing created:>2026-11-01 stars:30..99999',
            'topic:video-scheduler created:>2026-11-01 stars:30..99999',
            'short video in:name,description created:>2026-10-15 stars:30..99999',
            'faceless video in:name,description created:>2026-10-15 stars:30..99999',
            'video clip generator in:name,description created:>2026-10-15 stars:30..99999',
            'youtube shorts in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '稳定输出策略': [
            'topic:comfyui-workflow created:>2026-11-01 stars:30..99999',
            'topic:comfyui-custom-node created:>2026-11-01 stars:30..99999',
            'topic:controlnet created:>2026-11-01 stars:30..99999',
            'topic:lora created:>2026-11-01 stars:30..99999',
            'topic:stable-diffusion created:>2026-11-01 stars:30..99999',
            'topic:sdxl created:>2026-11-01 stars:30..99999',
            'topic:flux created:>2026-11-01 stars:30..99999',
            'topic:consistency-model created:>2026-11-01 stars:30..99999',
            'topic:upscaler created:>2026-11-01 stars:30..99999',
            'topic:super-resolution created:>2026-11-01 stars:30..99999',
            'topic:inpainting created:>2026-11-01 stars:30..99999',
            'topic:img2img created:>2026-11-01 stars:30..99999',
            'topic:prompt-engineering created:>2026-11-01 stars:30..99999',
            'topic:diffusion-model created:>2026-11-01 stars:30..99999',
            'workflow preset in:name,description created:>2026-10-15 stars:30..99999',
            'fixed seed in:name,description created:>2026-10-15 stars:30..99999',
            'character consistency in:name,description created:>2026-10-15 stars:30..99999',
            'reproducible diffusion in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '电影与影视创作': [
            'topic:storyboard created:>2026-11-01 stars:30..99999',
            'topic:screenplay created:>2026-11-01 stars:30..99999',
            'topic:ai-film created:>2026-11-01 stars:30..99999',
            'topic:ai-storyboard created:>2026-11-01 stars:30..99999',
            'topic:ai-animation created:>2026-11-01 stars:30..99999',
            'topic:animation created:>2026-11-01 stars:30..99999',
            'topic:novel-to-video created:>2026-11-01 stars:30..99999',
            'topic:ai-novel created:>2026-11-01 stars:30..99999',
            'topic:script-generator created:>2026-11-01 stars:30..99999',
            'topic:cinematic created:>2026-11-01 stars:30..99999',
            'topic:character-consistency created:>2026-11-01 stars:30..99999',
            'topic:comic-to-video created:>2026-11-01 stars:30..99999',
            'storyboard in:name,description created:>2026-10-15 stars:30..99999',
            'screenplay in:name,description created:>2026-10-15 stars:30..99999',
            'ai film in:name,description created:>2026-10-15 stars:30..99999',
            'short drama in:name,description created:>2026-10-15 stars:30..99999',
            'novel to video in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '语音克隆': [
            'topic:voice-cloning created:>2026-11-01 stars:30..99999',
            'topic:voice-conversion created:>2026-11-01 stars:30..99999',
            'topic:rvc created:>2026-11-01 stars:30..99999',
            'topic:sovits created:>2026-11-01 stars:30..99999',
            'topic:fish-speech created:>2026-11-01 stars:30..99999',
            'topic:speaker-verification created:>2026-11-01 stars:30..99999',
            'topic:speech-synthesis created:>2026-11-01 stars:30..99999',
            'topic:tts created:>2026-11-01 stars:30..99999',
            'topic:zero-shot-tts created:>2026-11-01 stars:30..99999',
            'topic:voice-changer created:>2026-11-01 stars:30..99999',
            'topic:singing-voice-conversion created:>2026-11-01 stars:30..99999',
            'topic:speaker-embedding created:>2026-11-01 stars:30..99999',
            'topic:voice-ai created:>2026-11-01 stars:30..99999',
            'topic:audio-generation created:>2026-11-01 stars:30..99999',
            'voice cloning in:name,description created:>2026-10-15 stars:30..99999',
            'voice conversion in:name,description created:>2026-10-15 stars:30..99999',
            'voice clone in:name,description created:>2026-10-15 stars:30..99999',
            'speaker embedding in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '真人质感': [
            'topic:deepfake created:>2026-11-01 stars:30..99999',
            'topic:face-swap created:>2026-11-01 stars:30..99999',
            'topic:lipsync created:>2026-11-01 stars:30..99999',
            'topic:lip-sync created:>2026-11-01 stars:30..99999',
            'topic:talking-head created:>2026-11-01 stars:30..99999',
            'topic:avatar created:>2026-11-01 stars:30..99999',
            'topic:digital-human created:>2026-11-01 stars:30..99999',
            'topic:liveportrait created:>2026-11-01 stars:30..99999',
            'topic:portrait created:>2026-11-01 stars:30..99999',
            'topic:photorealistic created:>2026-11-01 stars:30..99999',
            'topic:face-restoration created:>2026-11-01 stars:30..99999',
            'topic:face-animation created:>2026-11-01 stars:30..99999',
            'topic:identity-preservation created:>2026-11-01 stars:30..99999',
            'topic:face-editing created:>2026-11-01 stars:30..99999',
            'face swap in:name,description created:>2026-10-15 stars:30..99999',
            'talking head in:name,description created:>2026-10-15 stars:30..99999',
            'lip sync in:name,description created:>2026-10-15 stars:30..99999',
            'photorealistic in:name,description created:>2026-10-15 stars:30..99999',
        ],
    },
    'games': {
        '发行与商业化': [
            'topic:game-publishing created:>2026-11-01 stars:30..99999',
            'topic:game-marketing created:>2026-11-01 stars:30..99999',
            'topic:game-monetization created:>2026-11-01 stars:30..99999',
            'topic:steamworks created:>2026-11-01 stars:30..99999',
            'topic:itch-io created:>2026-11-01 stars:30..99999',
            'topic:game-launch created:>2026-11-01 stars:30..99999',
            'topic:indie-gamedev created:>2026-11-01 stars:30..99999',
            'topic:game-analytics created:>2026-11-01 stars:30..99999',
            'topic:game-localization created:>2026-11-01 stars:30..99999',
            'topic:early-access created:>2026-11-01 stars:30..99999',
            'topic:playtesting created:>2026-11-01 stars:30..99999',
            'topic:game-trailer created:>2026-11-01 stars:30..99999',
            'topic:steam-deck created:>2026-11-01 stars:30..99999',
            'topic:in-app-purchase created:>2026-11-01 stars:30..99999',
            'topic:game-funding created:>2026-11-01 stars:30..99999',
            'topic:game-business created:>2026-11-01 stars:30..99999',
            'game publishing in:name,description created:>2026-10-15 stars:30..99999',
            'steam release in:name,description created:>2026-10-15 stars:30..99999',
            'game monetization in:name,description created:>2026-10-15 stars:30..99999',
            'game marketing in:name,description created:>2026-10-15 stars:30..99999',
        ],
        'AI 与游戏开发': [
            'topic:game-ai created:>2026-11-01 stars:30..99999',
            'topic:ai-game-development created:>2026-11-01 stars:30..99999',
            'topic:game-npc-ai created:>2026-11-01 stars:30..99999',
            'topic:procedural-content-generation created:>2026-11-01 stars:30..99999',
            'topic:procedural-generation created:>2026-11-01 stars:30..99999',
            'topic:behavior-tree created:>2026-11-01 stars:30..99999',
            'topic:pathfinding created:>2026-11-01 stars:30..99999',
            'topic:reinforcement-learning created:>2026-11-01 stars:30..99999',
            'topic:ml-agents created:>2026-11-01 stars:30..99999',
            'topic:llm-game created:>2026-11-01 stars:30..99999',
            'topic:game-llm created:>2026-11-01 stars:30..99999',
            'topic:ai-game-assets created:>2026-11-01 stars:30..99999',
            'topic:game-asset-generation created:>2026-11-01 stars:30..99999',
            'topic:godot-ai created:>2026-11-01 stars:30..99999',
            'topic:unity-ai created:>2026-11-01 stars:30..99999',
            'ai npc in:name,description created:>2026-10-15 stars:30..99999',
            'game agent in:name,description created:>2026-10-15 stars:30..99999',
            'procedural level generation in:name,description created:>2026-10-15 stars:30..99999',
            'llm game in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '性能与优化': [
            'topic:game-performance created:>2026-11-01 stars:30..99999',
            'topic:performance-optimization created:>2026-11-01 stars:30..99999',
            'topic:profiling created:>2026-11-01 stars:30..99999',
            'topic:occlusion-culling created:>2026-11-01 stars:30..99999',
            'topic:gpu-instancing created:>2026-11-01 stars:30..99999',
            'topic:shader-optimization created:>2026-11-01 stars:30..99999',
            'topic:object-pooling created:>2026-11-01 stars:30..99999',
            'topic:mesh-optimization created:>2026-11-01 stars:30..99999',
            'topic:texture-compression created:>2026-11-01 stars:30..99999',
            'topic:entity-component-system created:>2026-11-01 stars:30..99999',
            'topic:data-oriented-design created:>2026-11-01 stars:30..99999',
            'topic:memory-optimization created:>2026-11-01 stars:30..99999',
            'topic:level-of-detail created:>2026-11-01 stars:30..99999',
            'topic:webgl-optimization created:>2026-11-01 stars:30..99999',
            'topic:frame-pacing created:>2026-11-01 stars:30..99999',
            'topic:netcode created:>2026-11-01 stars:30..99999',
            'game performance in:name,description created:>2026-10-15 stars:30..99999',
            'draw call in:name,description created:>2026-10-15 stars:30..99999',
            'shader optimization in:name,description created:>2026-10-15 stars:30..99999',
            'game profiler in:name,description created:>2026-10-15 stars:30..99999',
        ],
        '美术资产': [
            'topic:game-assets created:>2026-11-01 stars:30..99999',
            'topic:game-asset created:>2026-11-01 stars:30..99999',
            'topic:blender created:>2026-11-01 stars:30..99999',
            'topic:procedural-texture created:>2026-11-01 stars:30..99999',
            'topic:pixel-art created:>2026-11-01 stars:30..99999',
            'topic:sprite created:>2026-11-01 stars:30..99999',
            'topic:3d-model created:>2026-11-01 stars:30..99999',
            'topic:rigging created:>2026-11-01 stars:30..99999',
            'topic:asset-pipeline created:>2026-11-01 stars:30..99999',
            'topic:game-audio created:>2026-11-01 stars:30..99999',
            'topic:sound-effects created:>2026-11-01 stars:30..99999',
            'topic:tile-set created:>2026-11-01 stars:30..99999',
            'topic:low-poly created:>2026-11-01 stars:30..99999',
            'topic:animation-pack created:>2026-11-01 stars:30..99999',
            'game assets in:name,description created:>2026-10-15 stars:30..99999',
            'pixel art in:name,description created:>2026-10-15 stars:30..99999',
            'procedural texture in:name,description created:>2026-10-15 stars:30..99999',
            'sprite sheet in:name,description created:>2026-10-15 stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND122_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# B 站侧：稀薄桶再补一批此前没试过的中文叫法。
ROUND122_BILI: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': ['大模型费用实测', 'AI订阅怎么选', '算力账单', '推理省钱方案'],
        '低成本高质量视频生成': ['免费视频生成模型', '视频模型部署', '低配显卡跑视频'],
        '短视频创作': ['AI切片工具', '短视频批量制作', '口播自动剪辑'],
        '稳定输出策略': ['出图稳定性', '提示词复现', '工作流模板复用'],
        '电影与影视创作': ['AI影视流程', '分镜自动生成', '小说转短剧'],
        '语音克隆': ['声音复刻教程', 'AI变声工具', '语音克隆部署'],
        '真人质感': ['AI数字人制作', '人脸驱动', '照片级生成'],
    },
    'games': {
        '发行与商业化': ['游戏上线流程', 'Steam发行经验', '独立游戏推广'],
        'AI 与游戏开发': ['AI做游戏实战', '游戏智能体', 'AI生成游戏'],
        '性能与优化': ['游戏卡顿优化', '渲染性能调优', '加载速度优化'],
        '美术资产': ['游戏素材制作', '像素素材生成', '3D资产管线'],
    },
}
for _module, _groups in ROUND122_BILI.items():
    for _name, _keywords in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _bili = _spec.setdefault('bili', [])
        for _k in _keywords:
            if _k not in _bili:
                _bili.append(_k)

# ── 第 129 轮：按语言切分现有主题面 ──────────────────────────
# 检索一律 sort=stars 取前 100，所以热门主题下排在 100 名之后的仓库，
# 无论星标区间怎么切都翻不到。语言是此前几乎没用过的正交维度
# （2027 条检索式里只有 8 条带 language:），加上语言限定后同一个主题的
# 结果集被切开，中段长尾才露出来。空结果同样落缓存，不浪费配额。
ROUND129_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:llm-cost language:Python stars:30..99999',
            'topic:llm-cost language:TypeScript stars:30..99999',
            'topic:llm-cost language:Go stars:30..99999',
            'topic:ai-cost language:Python stars:30..99999',
            'topic:ai-cost language:TypeScript stars:30..99999',
            'topic:ai-cost language:Go stars:30..99999',
            'topic:cost-optimization language:Python stars:30..99999',
            'topic:cost-optimization language:TypeScript stars:30..99999',
            'topic:cost-optimization language:Go stars:30..99999',
            'topic:llm-gateway language:Python stars:30..99999',
            'topic:llm-gateway language:TypeScript stars:30..99999',
            'topic:llm-gateway language:Go stars:30..99999',
            'topic:model-routing language:Python stars:30..99999',
            'topic:model-routing language:TypeScript stars:30..99999',
            'topic:model-routing language:Go stars:30..99999',
            'topic:prompt-caching language:Python stars:30..99999',
            'topic:prompt-caching language:TypeScript stars:30..99999',
            'topic:prompt-caching language:Go stars:30..99999',
            'topic:token-usage language:Python stars:30..99999',
            'topic:token-usage language:TypeScript stars:30..99999',
            'topic:token-usage language:Go stars:30..99999',
            'topic:llm-observability language:Python stars:30..99999',
            'topic:llm-observability language:TypeScript stars:30..99999',
            'topic:llm-observability language:Go stars:30..99999',
            'topic:finops language:Python stars:30..99999',
            'topic:finops language:TypeScript stars:30..99999',
            'topic:finops language:Go stars:30..99999',
            'topic:usage-metering language:Python stars:30..99999',
            'topic:usage-metering language:TypeScript stars:30..99999',
            'topic:usage-metering language:Go stars:30..99999',
            'topic:semantic-cache language:Python stars:30..99999',
            'topic:semantic-cache language:TypeScript stars:30..99999',
            'topic:semantic-cache language:Go stars:30..99999',
            'topic:inference-cost language:Python stars:30..99999',
            'topic:inference-cost language:TypeScript stars:30..99999',
            'topic:inference-cost language:Go stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:video-generation language:Python stars:30..99999',
            'topic:video-generation language:C++ stars:30..99999',
            'topic:video-generation language:JavaScript stars:30..99999',
            'topic:text-to-video language:Python stars:30..99999',
            'topic:text-to-video language:C++ stars:30..99999',
            'topic:text-to-video language:JavaScript stars:30..99999',
            'topic:video-diffusion language:Python stars:30..99999',
            'topic:video-diffusion language:C++ stars:30..99999',
            'topic:video-diffusion language:JavaScript stars:30..99999',
            'topic:video-model language:Python stars:30..99999',
            'topic:video-model language:C++ stars:30..99999',
            'topic:video-model language:JavaScript stars:30..99999',
            'topic:wan-video language:Python stars:30..99999',
            'topic:wan-video language:C++ stars:30..99999',
            'topic:wan-video language:JavaScript stars:30..99999',
            'topic:ltx-video language:Python stars:30..99999',
            'topic:ltx-video language:C++ stars:30..99999',
            'topic:ltx-video language:JavaScript stars:30..99999',
            'topic:hunyuan-video language:Python stars:30..99999',
            'topic:hunyuan-video language:C++ stars:30..99999',
            'topic:hunyuan-video language:JavaScript stars:30..99999',
            'topic:cogvideox language:Python stars:30..99999',
            'topic:cogvideox language:C++ stars:30..99999',
            'topic:cogvideox language:JavaScript stars:30..99999',
            'topic:frame-interpolation language:Python stars:30..99999',
            'topic:frame-interpolation language:C++ stars:30..99999',
            'topic:frame-interpolation language:JavaScript stars:30..99999',
            'topic:video-upscaling language:Python stars:30..99999',
            'topic:video-upscaling language:C++ stars:30..99999',
            'topic:video-upscaling language:JavaScript stars:30..99999',
            'topic:comfyui-video language:Python stars:30..99999',
            'topic:comfyui-video language:C++ stars:30..99999',
            'topic:comfyui-video language:JavaScript stars:30..99999',
            'topic:video-lora language:Python stars:30..99999',
            'topic:video-lora language:C++ stars:30..99999',
            'topic:video-lora language:JavaScript stars:30..99999',
        ],
        '短视频创作': [
            'topic:short-video language:TypeScript stars:30..99999',
            'topic:short-video language:JavaScript stars:30..99999',
            'topic:short-video language:Python stars:30..99999',
            'topic:shorts-generator language:TypeScript stars:30..99999',
            'topic:shorts-generator language:JavaScript stars:30..99999',
            'topic:shorts-generator language:Python stars:30..99999',
            'topic:faceless-video language:TypeScript stars:30..99999',
            'topic:faceless-video language:JavaScript stars:30..99999',
            'topic:faceless-video language:Python stars:30..99999',
            'topic:tiktok language:TypeScript stars:30..99999',
            'topic:tiktok language:JavaScript stars:30..99999',
            'topic:tiktok language:Python stars:30..99999',
            'topic:reels language:TypeScript stars:30..99999',
            'topic:reels language:JavaScript stars:30..99999',
            'topic:reels language:Python stars:30..99999',
            'topic:youtube-automation language:TypeScript stars:30..99999',
            'topic:youtube-automation language:JavaScript stars:30..99999',
            'topic:youtube-automation language:Python stars:30..99999',
            'topic:clip-generation language:TypeScript stars:30..99999',
            'topic:clip-generation language:JavaScript stars:30..99999',
            'topic:clip-generation language:Python stars:30..99999',
            'topic:auto-clip language:TypeScript stars:30..99999',
            'topic:auto-clip language:JavaScript stars:30..99999',
            'topic:auto-clip language:Python stars:30..99999',
            'topic:script-to-video language:TypeScript stars:30..99999',
            'topic:script-to-video language:JavaScript stars:30..99999',
            'topic:script-to-video language:Python stars:30..99999',
            'topic:video-automation language:TypeScript stars:30..99999',
            'topic:video-automation language:JavaScript stars:30..99999',
            'topic:video-automation language:Python stars:30..99999',
            'topic:video-clipper language:TypeScript stars:30..99999',
            'topic:video-clipper language:JavaScript stars:30..99999',
            'topic:video-clipper language:Python stars:30..99999',
            'topic:podcast-clip language:TypeScript stars:30..99999',
            'topic:podcast-clip language:JavaScript stars:30..99999',
            'topic:podcast-clip language:Python stars:30..99999',
        ],
        '稳定输出策略': [
            'topic:comfyui-workflow language:Python stars:30..99999',
            'topic:comfyui-workflow language:C++ stars:30..99999',
            'topic:comfyui-custom-node language:Python stars:30..99999',
            'topic:comfyui-custom-node language:C++ stars:30..99999',
            'topic:controlnet language:Python stars:30..99999',
            'topic:controlnet language:C++ stars:30..99999',
            'topic:lora language:Python stars:30..99999',
            'topic:lora language:C++ stars:30..99999',
            'topic:stable-diffusion language:Python stars:30..99999',
            'topic:stable-diffusion language:C++ stars:30..99999',
            'topic:sdxl language:Python stars:30..99999',
            'topic:sdxl language:C++ stars:30..99999',
            'topic:flux language:Python stars:30..99999',
            'topic:flux language:C++ stars:30..99999',
            'topic:consistency-model language:Python stars:30..99999',
            'topic:consistency-model language:C++ stars:30..99999',
            'topic:upscaler language:Python stars:30..99999',
            'topic:upscaler language:C++ stars:30..99999',
            'topic:super-resolution language:Python stars:30..99999',
            'topic:super-resolution language:C++ stars:30..99999',
            'topic:inpainting language:Python stars:30..99999',
            'topic:inpainting language:C++ stars:30..99999',
            'topic:img2img language:Python stars:30..99999',
            'topic:img2img language:C++ stars:30..99999',
        ],
        '电影与影视创作': [
            'topic:storyboard language:Python stars:30..99999',
            'topic:storyboard language:TypeScript stars:30..99999',
            'topic:storyboard language:JavaScript stars:30..99999',
            'topic:screenplay language:Python stars:30..99999',
            'topic:screenplay language:TypeScript stars:30..99999',
            'topic:screenplay language:JavaScript stars:30..99999',
            'topic:ai-film language:Python stars:30..99999',
            'topic:ai-film language:TypeScript stars:30..99999',
            'topic:ai-film language:JavaScript stars:30..99999',
            'topic:ai-storyboard language:Python stars:30..99999',
            'topic:ai-storyboard language:TypeScript stars:30..99999',
            'topic:ai-storyboard language:JavaScript stars:30..99999',
            'topic:ai-animation language:Python stars:30..99999',
            'topic:ai-animation language:TypeScript stars:30..99999',
            'topic:ai-animation language:JavaScript stars:30..99999',
            'topic:animation language:Python stars:30..99999',
            'topic:animation language:TypeScript stars:30..99999',
            'topic:animation language:JavaScript stars:30..99999',
            'topic:novel-to-video language:Python stars:30..99999',
            'topic:novel-to-video language:TypeScript stars:30..99999',
            'topic:novel-to-video language:JavaScript stars:30..99999',
            'topic:ai-novel language:Python stars:30..99999',
            'topic:ai-novel language:TypeScript stars:30..99999',
            'topic:ai-novel language:JavaScript stars:30..99999',
            'topic:script-generator language:Python stars:30..99999',
            'topic:script-generator language:TypeScript stars:30..99999',
            'topic:script-generator language:JavaScript stars:30..99999',
            'topic:cinematic language:Python stars:30..99999',
            'topic:cinematic language:TypeScript stars:30..99999',
            'topic:cinematic language:JavaScript stars:30..99999',
            'topic:character-consistency language:Python stars:30..99999',
            'topic:character-consistency language:TypeScript stars:30..99999',
            'topic:character-consistency language:JavaScript stars:30..99999',
            'topic:comic-to-video language:Python stars:30..99999',
            'topic:comic-to-video language:TypeScript stars:30..99999',
            'topic:comic-to-video language:JavaScript stars:30..99999',
        ],
        '语音克隆': [
            'topic:voice-cloning language:Python stars:30..99999',
            'topic:voice-cloning language:C++ stars:30..99999',
            'topic:voice-cloning language:Rust stars:30..99999',
            'topic:voice-conversion language:Python stars:30..99999',
            'topic:voice-conversion language:C++ stars:30..99999',
            'topic:voice-conversion language:Rust stars:30..99999',
            'topic:rvc language:Python stars:30..99999',
            'topic:rvc language:C++ stars:30..99999',
            'topic:rvc language:Rust stars:30..99999',
            'topic:sovits language:Python stars:30..99999',
            'topic:sovits language:C++ stars:30..99999',
            'topic:sovits language:Rust stars:30..99999',
            'topic:fish-speech language:Python stars:30..99999',
            'topic:fish-speech language:C++ stars:30..99999',
            'topic:fish-speech language:Rust stars:30..99999',
            'topic:speaker-verification language:Python stars:30..99999',
            'topic:speaker-verification language:C++ stars:30..99999',
            'topic:speaker-verification language:Rust stars:30..99999',
            'topic:speech-synthesis language:Python stars:30..99999',
            'topic:speech-synthesis language:C++ stars:30..99999',
            'topic:speech-synthesis language:Rust stars:30..99999',
            'topic:tts language:Python stars:30..99999',
            'topic:tts language:C++ stars:30..99999',
            'topic:tts language:Rust stars:30..99999',
            'topic:zero-shot-tts language:Python stars:30..99999',
            'topic:zero-shot-tts language:C++ stars:30..99999',
            'topic:zero-shot-tts language:Rust stars:30..99999',
            'topic:voice-changer language:Python stars:30..99999',
            'topic:voice-changer language:C++ stars:30..99999',
            'topic:voice-changer language:Rust stars:30..99999',
            'topic:singing-voice-conversion language:Python stars:30..99999',
            'topic:singing-voice-conversion language:C++ stars:30..99999',
            'topic:singing-voice-conversion language:Rust stars:30..99999',
            'topic:speaker-embedding language:Python stars:30..99999',
            'topic:speaker-embedding language:C++ stars:30..99999',
            'topic:speaker-embedding language:Rust stars:30..99999',
        ],
        '真人质感': [
            'topic:deepfake language:Python stars:30..99999',
            'topic:deepfake language:C++ stars:30..99999',
            'topic:face-swap language:Python stars:30..99999',
            'topic:face-swap language:C++ stars:30..99999',
            'topic:lipsync language:Python stars:30..99999',
            'topic:lipsync language:C++ stars:30..99999',
            'topic:lip-sync language:Python stars:30..99999',
            'topic:lip-sync language:C++ stars:30..99999',
            'topic:talking-head language:Python stars:30..99999',
            'topic:talking-head language:C++ stars:30..99999',
            'topic:avatar language:Python stars:30..99999',
            'topic:avatar language:C++ stars:30..99999',
            'topic:digital-human language:Python stars:30..99999',
            'topic:digital-human language:C++ stars:30..99999',
            'topic:liveportrait language:Python stars:30..99999',
            'topic:liveportrait language:C++ stars:30..99999',
            'topic:portrait language:Python stars:30..99999',
            'topic:portrait language:C++ stars:30..99999',
            'topic:photorealistic language:Python stars:30..99999',
            'topic:photorealistic language:C++ stars:30..99999',
            'topic:face-restoration language:Python stars:30..99999',
            'topic:face-restoration language:C++ stars:30..99999',
            'topic:face-animation language:Python stars:30..99999',
            'topic:face-animation language:C++ stars:30..99999',
        ],
    },
    'games': {
        '发行与商业化': [
            'topic:game-publishing language:C# stars:30..99999',
            'topic:game-publishing language:JavaScript stars:30..99999',
            'topic:game-publishing language:TypeScript stars:30..99999',
            'topic:game-publishing language:Python stars:30..99999',
            'topic:game-marketing language:C# stars:30..99999',
            'topic:game-marketing language:JavaScript stars:30..99999',
            'topic:game-marketing language:TypeScript stars:30..99999',
            'topic:game-marketing language:Python stars:30..99999',
            'topic:game-monetization language:C# stars:30..99999',
            'topic:game-monetization language:JavaScript stars:30..99999',
            'topic:game-monetization language:TypeScript stars:30..99999',
            'topic:game-monetization language:Python stars:30..99999',
            'topic:steamworks language:C# stars:30..99999',
            'topic:steamworks language:JavaScript stars:30..99999',
            'topic:steamworks language:TypeScript stars:30..99999',
            'topic:steamworks language:Python stars:30..99999',
            'topic:itch-io language:C# stars:30..99999',
            'topic:itch-io language:JavaScript stars:30..99999',
            'topic:itch-io language:TypeScript stars:30..99999',
            'topic:itch-io language:Python stars:30..99999',
            'topic:game-launch language:C# stars:30..99999',
            'topic:game-launch language:JavaScript stars:30..99999',
            'topic:game-launch language:TypeScript stars:30..99999',
            'topic:game-launch language:Python stars:30..99999',
            'topic:indie-gamedev language:C# stars:30..99999',
            'topic:indie-gamedev language:JavaScript stars:30..99999',
            'topic:indie-gamedev language:TypeScript stars:30..99999',
            'topic:indie-gamedev language:Python stars:30..99999',
            'topic:game-analytics language:C# stars:30..99999',
            'topic:game-analytics language:JavaScript stars:30..99999',
            'topic:game-analytics language:TypeScript stars:30..99999',
            'topic:game-analytics language:Python stars:30..99999',
            'topic:game-localization language:C# stars:30..99999',
            'topic:game-localization language:JavaScript stars:30..99999',
            'topic:game-localization language:TypeScript stars:30..99999',
            'topic:game-localization language:Python stars:30..99999',
            'topic:early-access language:C# stars:30..99999',
            'topic:early-access language:JavaScript stars:30..99999',
            'topic:early-access language:TypeScript stars:30..99999',
            'topic:early-access language:Python stars:30..99999',
            'topic:playtesting language:C# stars:30..99999',
            'topic:playtesting language:JavaScript stars:30..99999',
            'topic:playtesting language:TypeScript stars:30..99999',
            'topic:playtesting language:Python stars:30..99999',
            'topic:steam-deck language:C# stars:30..99999',
            'topic:steam-deck language:JavaScript stars:30..99999',
            'topic:steam-deck language:TypeScript stars:30..99999',
            'topic:steam-deck language:Python stars:30..99999',
        ],
        'AI 与游戏开发': [
            'topic:game-ai language:Python stars:30..99999',
            'topic:game-ai language:C# stars:30..99999',
            'topic:game-ai language:C++ stars:30..99999',
            'topic:ai-game-development language:Python stars:30..99999',
            'topic:ai-game-development language:C# stars:30..99999',
            'topic:ai-game-development language:C++ stars:30..99999',
            'topic:game-npc-ai language:Python stars:30..99999',
            'topic:game-npc-ai language:C# stars:30..99999',
            'topic:game-npc-ai language:C++ stars:30..99999',
            'topic:procedural-content-generation language:Python stars:30..99999',
            'topic:procedural-content-generation language:C# stars:30..99999',
            'topic:procedural-content-generation language:C++ stars:30..99999',
            'topic:procedural-generation language:Python stars:30..99999',
            'topic:procedural-generation language:C# stars:30..99999',
            'topic:procedural-generation language:C++ stars:30..99999',
            'topic:behavior-tree language:Python stars:30..99999',
            'topic:behavior-tree language:C# stars:30..99999',
            'topic:behavior-tree language:C++ stars:30..99999',
            'topic:pathfinding language:Python stars:30..99999',
            'topic:pathfinding language:C# stars:30..99999',
            'topic:pathfinding language:C++ stars:30..99999',
            'topic:reinforcement-learning language:Python stars:30..99999',
            'topic:reinforcement-learning language:C# stars:30..99999',
            'topic:reinforcement-learning language:C++ stars:30..99999',
            'topic:ml-agents language:Python stars:30..99999',
            'topic:ml-agents language:C# stars:30..99999',
            'topic:ml-agents language:C++ stars:30..99999',
            'topic:llm-game language:Python stars:30..99999',
            'topic:llm-game language:C# stars:30..99999',
            'topic:llm-game language:C++ stars:30..99999',
            'topic:game-llm language:Python stars:30..99999',
            'topic:game-llm language:C# stars:30..99999',
            'topic:game-llm language:C++ stars:30..99999',
            'topic:ai-game-assets language:Python stars:30..99999',
            'topic:ai-game-assets language:C# stars:30..99999',
            'topic:ai-game-assets language:C++ stars:30..99999',
        ],
        '性能与优化': [
            'topic:game-performance language:C++ stars:30..99999',
            'topic:game-performance language:C# stars:30..99999',
            'topic:game-performance language:Rust stars:30..99999',
            'topic:performance-optimization language:C++ stars:30..99999',
            'topic:performance-optimization language:C# stars:30..99999',
            'topic:performance-optimization language:Rust stars:30..99999',
            'topic:profiling language:C++ stars:30..99999',
            'topic:profiling language:C# stars:30..99999',
            'topic:profiling language:Rust stars:30..99999',
            'topic:occlusion-culling language:C++ stars:30..99999',
            'topic:occlusion-culling language:C# stars:30..99999',
            'topic:occlusion-culling language:Rust stars:30..99999',
            'topic:gpu-instancing language:C++ stars:30..99999',
            'topic:gpu-instancing language:C# stars:30..99999',
            'topic:gpu-instancing language:Rust stars:30..99999',
            'topic:shader-optimization language:C++ stars:30..99999',
            'topic:shader-optimization language:C# stars:30..99999',
            'topic:shader-optimization language:Rust stars:30..99999',
            'topic:object-pooling language:C++ stars:30..99999',
            'topic:object-pooling language:C# stars:30..99999',
            'topic:object-pooling language:Rust stars:30..99999',
            'topic:mesh-optimization language:C++ stars:30..99999',
            'topic:mesh-optimization language:C# stars:30..99999',
            'topic:mesh-optimization language:Rust stars:30..99999',
            'topic:texture-compression language:C++ stars:30..99999',
            'topic:texture-compression language:C# stars:30..99999',
            'topic:texture-compression language:Rust stars:30..99999',
            'topic:entity-component-system language:C++ stars:30..99999',
            'topic:entity-component-system language:C# stars:30..99999',
            'topic:entity-component-system language:Rust stars:30..99999',
            'topic:data-oriented-design language:C++ stars:30..99999',
            'topic:data-oriented-design language:C# stars:30..99999',
            'topic:data-oriented-design language:Rust stars:30..99999',
            'topic:memory-optimization language:C++ stars:30..99999',
            'topic:memory-optimization language:C# stars:30..99999',
            'topic:memory-optimization language:Rust stars:30..99999',
        ],
        '美术资产': [
            'topic:game-assets language:Python stars:30..99999',
            'topic:game-assets language:C# stars:30..99999',
            'topic:game-assets language:JavaScript stars:30..99999',
            'topic:game-asset language:Python stars:30..99999',
            'topic:game-asset language:C# stars:30..99999',
            'topic:game-asset language:JavaScript stars:30..99999',
            'topic:blender language:Python stars:30..99999',
            'topic:blender language:C# stars:30..99999',
            'topic:blender language:JavaScript stars:30..99999',
            'topic:procedural-texture language:Python stars:30..99999',
            'topic:procedural-texture language:C# stars:30..99999',
            'topic:procedural-texture language:JavaScript stars:30..99999',
            'topic:pixel-art language:Python stars:30..99999',
            'topic:pixel-art language:C# stars:30..99999',
            'topic:pixel-art language:JavaScript stars:30..99999',
            'topic:sprite language:Python stars:30..99999',
            'topic:sprite language:C# stars:30..99999',
            'topic:sprite language:JavaScript stars:30..99999',
            'topic:3d-model language:Python stars:30..99999',
            'topic:3d-model language:C# stars:30..99999',
            'topic:3d-model language:JavaScript stars:30..99999',
            'topic:rigging language:Python stars:30..99999',
            'topic:rigging language:C# stars:30..99999',
            'topic:rigging language:JavaScript stars:30..99999',
            'topic:asset-pipeline language:Python stars:30..99999',
            'topic:asset-pipeline language:C# stars:30..99999',
            'topic:asset-pipeline language:JavaScript stars:30..99999',
            'topic:game-audio language:Python stars:30..99999',
            'topic:game-audio language:C# stars:30..99999',
            'topic:game-audio language:JavaScript stars:30..99999',
            'topic:sound-effects language:Python stars:30..99999',
            'topic:sound-effects language:C# stars:30..99999',
            'topic:sound-effects language:JavaScript stars:30..99999',
            'topic:tile-set language:Python stars:30..99999',
            'topic:tile-set language:C# stars:30..99999',
            'topic:tile-set language:JavaScript stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND129_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# B 站侧：稀薄桶再补一批此前没试过的中文叫法。
ROUND129_BILI: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': ['AI 成本控制', '推理成本对比', 'API 省钱技巧'],
        '低成本高质量视频生成': ['低显存视频生成', '视频模型量化', '本地跑视频模型'],
        '短视频创作': ['AI 短视频流水线', '批量混剪工具', '短视频自动化'],
        '稳定输出策略': ['ComfyUI 工作流分享', 'LoRA 训练复现', '出图可控性'],
        '电影与影视创作': ['AI 短片制作', '分镜脚本生成', 'AI 动画流程'],
        '语音克隆': ['音色克隆实测', '语音合成部署', '歌声转换'],
        '真人质感': ['数字人直播', '换脸工具实测', '照片转视频'],
    },
    'games': {
        '发行与商业化': ['独立游戏发行', 'Steam 愿望单', '游戏定价策略'],
        'AI 与游戏开发': ['AI 游戏开发实战', '游戏 AI 行为树', '程序化生成关卡'],
        '性能与优化': ['游戏帧率优化', 'DrawCall 优化', '着色器性能'],
        '美术资产': ['游戏美术管线', 'AI 生成游戏素材', '像素画工具'],
    },
}
for _module, _groups in ROUND129_BILI.items():
    for _name, _keywords in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _bili = _spec.setdefault('bili', [])
        for _k in _keywords:
            if _k not in _bili:
                _bili.append(_k)

# ── 第 132 轮检索式：六个薄桶各换一组此前没用过的 topic 维度 ──────────
# 上一轮（第 131 轮）预览基线只有 4 条：现有 559 个 topic 的检索面在这两个栏目
# 已经收尽，薄桶连续两轮 +0。这里给「发行与商业化」「成本与开支平衡」
# 「低成本高质量视频生成」「短视频创作」「语音克隆」「性能与优化」各补一组
# 新维度：发行链条上的具体环节（presskit / liveops / dlc / 结算与买量）、
# 计量与降本的具体手段（kv-cache / speculative-decoding / 预算看板）、
# 视频侧的量化与蒸馏、新一代零样本语音克隆模型、引擎底层的 job system 与剔除。
# 检索式必须挂在这个入口之前：入口在文件末尾，挂在后面就是死代码。
ROUND132_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:token-cost language:Python stars:30..99999',
            'topic:token-cost language:JavaScript stars:30..99999',
            'topic:token-cost language:TypeScript stars:30..99999',
            'topic:cost-estimation language:Python stars:30..99999',
            'topic:cost-estimation language:JavaScript stars:30..99999',
            'topic:cost-estimation language:TypeScript stars:30..99999',
            'topic:budget-tracking language:Python stars:30..99999',
            'topic:budget-tracking language:JavaScript stars:30..99999',
            'topic:budget-tracking language:TypeScript stars:30..99999',
            'topic:cost-monitoring language:Python stars:30..99999',
            'topic:cost-monitoring language:JavaScript stars:30..99999',
            'topic:cost-monitoring language:TypeScript stars:30..99999',
            'topic:gpu-utilization language:Python stars:30..99999',
            'topic:gpu-utilization language:JavaScript stars:30..99999',
            'topic:gpu-utilization language:TypeScript stars:30..99999',
            'topic:kv-cache language:Python stars:30..99999',
            'topic:kv-cache language:JavaScript stars:30..99999',
            'topic:kv-cache language:TypeScript stars:30..99999',
            'topic:speculative-decoding language:Python stars:30..99999',
            'topic:speculative-decoding language:JavaScript stars:30..99999',
            'topic:speculative-decoding language:TypeScript stars:30..99999',
            'topic:model-quantization language:Python stars:30..99999',
            'topic:model-quantization language:JavaScript stars:30..99999',
            'topic:model-quantization language:TypeScript stars:30..99999',
            'topic:api-cost language:Python stars:30..99999',
            'topic:api-cost language:JavaScript stars:30..99999',
            'topic:api-cost language:TypeScript stars:30..99999',
            'topic:spend-tracking language:Python stars:30..99999',
            'topic:spend-tracking language:JavaScript stars:30..99999',
            'topic:spend-tracking language:TypeScript stars:30..99999',
            'topic:pricing-calculator language:Python stars:30..99999',
            'topic:pricing-calculator language:JavaScript stars:30..99999',
            'topic:pricing-calculator language:TypeScript stars:30..99999',
            'topic:inference-optimization language:Python stars:30..99999',
            'topic:inference-optimization language:JavaScript stars:30..99999',
            'topic:inference-optimization language:TypeScript stars:30..99999',
            'topic:cost-aware language:Python stars:30..99999',
            'topic:cost-aware language:JavaScript stars:30..99999',
            'topic:cost-aware language:TypeScript stars:30..99999',
            'topic:usage-based-pricing language:Python stars:30..99999',
            'topic:usage-based-pricing language:JavaScript stars:30..99999',
            'topic:usage-based-pricing language:TypeScript stars:30..99999',
            'topic:llm-budget language:Python stars:30..99999',
            'topic:llm-budget language:JavaScript stars:30..99999',
            'topic:llm-budget language:TypeScript stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:video-quantization language:Python stars:30..99999',
            'topic:video-quantization language:C++ stars:30..99999',
            'topic:video-quantization language:JavaScript stars:30..99999',
            'topic:video-distillation language:Python stars:30..99999',
            'topic:video-distillation language:C++ stars:30..99999',
            'topic:video-distillation language:JavaScript stars:30..99999',
            'topic:real-time-video language:Python stars:30..99999',
            'topic:real-time-video language:C++ stars:30..99999',
            'topic:real-time-video language:JavaScript stars:30..99999',
            'topic:autoregressive-video language:Python stars:30..99999',
            'topic:autoregressive-video language:C++ stars:30..99999',
            'topic:autoregressive-video language:JavaScript stars:30..99999',
            'topic:causal-video language:Python stars:30..99999',
            'topic:causal-video language:C++ stars:30..99999',
            'topic:causal-video language:JavaScript stars:30..99999',
            'topic:frame-packing language:Python stars:30..99999',
            'topic:frame-packing language:C++ stars:30..99999',
            'topic:frame-packing language:JavaScript stars:30..99999',
            'topic:video-turbo language:Python stars:30..99999',
            'topic:video-turbo language:C++ stars:30..99999',
            'topic:video-turbo language:JavaScript stars:30..99999',
            'topic:mochi language:Python stars:30..99999',
            'topic:mochi language:C++ stars:30..99999',
            'topic:mochi language:JavaScript stars:30..99999',
            'topic:video-lcm language:Python stars:30..99999',
            'topic:video-lcm language:C++ stars:30..99999',
            'topic:video-lcm language:JavaScript stars:30..99999',
            'topic:streaming-video-generation language:Python stars:30..99999',
            'topic:streaming-video-generation language:C++ stars:30..99999',
            'topic:streaming-video-generation language:JavaScript stars:30..99999',
            'topic:efficient-video language:Python stars:30..99999',
            'topic:efficient-video language:C++ stars:30..99999',
            'topic:efficient-video language:JavaScript stars:30..99999',
            'topic:video-sr language:Python stars:30..99999',
            'topic:video-sr language:C++ stars:30..99999',
            'topic:video-sr language:JavaScript stars:30..99999',
        ],
        '短视频创作': [
            'topic:youtube-shorts language:Python stars:30..99999',
            'topic:youtube-shorts language:JavaScript stars:30..99999',
            'topic:youtube-shorts language:TypeScript stars:30..99999',
            'topic:instagram-reels language:Python stars:30..99999',
            'topic:instagram-reels language:JavaScript stars:30..99999',
            'topic:instagram-reels language:TypeScript stars:30..99999',
            'topic:vertical-video language:Python stars:30..99999',
            'topic:vertical-video language:JavaScript stars:30..99999',
            'topic:vertical-video language:TypeScript stars:30..99999',
            'topic:silence-removal language:Python stars:30..99999',
            'topic:silence-removal language:JavaScript stars:30..99999',
            'topic:silence-removal language:TypeScript stars:30..99999',
            'topic:jump-cut language:Python stars:30..99999',
            'topic:jump-cut language:JavaScript stars:30..99999',
            'topic:jump-cut language:TypeScript stars:30..99999',
            'topic:video-repurpose language:Python stars:30..99999',
            'topic:video-repurpose language:JavaScript stars:30..99999',
            'topic:video-repurpose language:TypeScript stars:30..99999',
            'topic:content-creator language:Python stars:30..99999',
            'topic:content-creator language:JavaScript stars:30..99999',
            'topic:content-creator language:TypeScript stars:30..99999',
            'topic:ai-video-editor language:Python stars:30..99999',
            'topic:ai-video-editor language:JavaScript stars:30..99999',
            'topic:ai-video-editor language:TypeScript stars:30..99999',
            'topic:clipper language:Python stars:30..99999',
            'topic:clipper language:JavaScript stars:30..99999',
            'topic:clipper language:TypeScript stars:30..99999',
            'topic:auto-caption language:Python stars:30..99999',
            'topic:auto-caption language:JavaScript stars:30..99999',
            'topic:auto-caption language:TypeScript stars:30..99999',
        ],
        '语音克隆': [
            'topic:index-tts language:Python stars:30..99999',
            'topic:index-tts language:C++ stars:30..99999',
            'topic:index-tts language:JavaScript stars:30..99999',
            'topic:gpt-sovits language:Python stars:30..99999',
            'topic:gpt-sovits language:C++ stars:30..99999',
            'topic:gpt-sovits language:JavaScript stars:30..99999',
            'topic:f5-tts language:Python stars:30..99999',
            'topic:f5-tts language:C++ stars:30..99999',
            'topic:f5-tts language:JavaScript stars:30..99999',
            'topic:cosyvoice2 language:Python stars:30..99999',
            'topic:cosyvoice2 language:C++ stars:30..99999',
            'topic:cosyvoice2 language:JavaScript stars:30..99999',
            'topic:spark-tts language:Python stars:30..99999',
            'topic:spark-tts language:C++ stars:30..99999',
            'topic:spark-tts language:JavaScript stars:30..99999',
            'topic:maskgct language:Python stars:30..99999',
            'topic:maskgct language:C++ stars:30..99999',
            'topic:maskgct language:JavaScript stars:30..99999',
            'topic:voice-design language:Python stars:30..99999',
            'topic:voice-design language:C++ stars:30..99999',
            'topic:voice-design language:JavaScript stars:30..99999',
            'topic:svc language:Python stars:30..99999',
            'topic:svc language:C++ stars:30..99999',
            'topic:svc language:JavaScript stars:30..99999',
            'topic:zero-shot-voice language:Python stars:30..99999',
            'topic:zero-shot-voice language:C++ stars:30..99999',
            'topic:zero-shot-voice language:JavaScript stars:30..99999',
            'topic:voice-clone-app language:Python stars:30..99999',
            'topic:voice-clone-app language:C++ stars:30..99999',
            'topic:voice-clone-app language:JavaScript stars:30..99999',
        ],
    },
    'games': {
        '发行与商业化': [
            'topic:presskit language:C# stars:30..99999',
            'topic:presskit language:JavaScript stars:30..99999',
            'topic:presskit language:Python stars:30..99999',
            'topic:press-kit language:C# stars:30..99999',
            'topic:press-kit language:JavaScript stars:30..99999',
            'topic:press-kit language:Python stars:30..99999',
            'topic:game-pr language:C# stars:30..99999',
            'topic:game-pr language:JavaScript stars:30..99999',
            'topic:game-pr language:Python stars:30..99999',
            'topic:crowdfunding language:C# stars:30..99999',
            'topic:crowdfunding language:JavaScript stars:30..99999',
            'topic:crowdfunding language:Python stars:30..99999',
            'topic:kickstarter language:C# stars:30..99999',
            'topic:kickstarter language:JavaScript stars:30..99999',
            'topic:kickstarter language:Python stars:30..99999',
            'topic:liveops language:C# stars:30..99999',
            'topic:liveops language:JavaScript stars:30..99999',
            'topic:liveops language:Python stars:30..99999',
            'topic:dlc language:C# stars:30..99999',
            'topic:dlc language:JavaScript stars:30..99999',
            'topic:dlc language:Python stars:30..99999',
            'topic:game-economy language:C# stars:30..99999',
            'topic:game-economy language:JavaScript stars:30..99999',
            'topic:game-economy language:Python stars:30..99999',
            'topic:user-acquisition language:C# stars:30..99999',
            'topic:user-acquisition language:JavaScript stars:30..99999',
            'topic:user-acquisition language:Python stars:30..99999',
            'topic:app-store-optimization language:C# stars:30..99999',
            'topic:app-store-optimization language:JavaScript stars:30..99999',
            'topic:app-store-optimization language:Python stars:30..99999',
            'topic:ad-mediation language:C# stars:30..99999',
            'topic:ad-mediation language:JavaScript stars:30..99999',
            'topic:ad-mediation language:Python stars:30..99999',
            'topic:rewarded-ads language:C# stars:30..99999',
            'topic:rewarded-ads language:JavaScript stars:30..99999',
            'topic:rewarded-ads language:Python stars:30..99999',
            'topic:game-certification language:C# stars:30..99999',
            'topic:game-certification language:JavaScript stars:30..99999',
            'topic:game-certification language:Python stars:30..99999',
            'topic:self-publishing language:C# stars:30..99999',
            'topic:self-publishing language:JavaScript stars:30..99999',
            'topic:self-publishing language:Python stars:30..99999',
            'topic:game-pitch language:C# stars:30..99999',
            'topic:game-pitch language:JavaScript stars:30..99999',
            'topic:game-pitch language:Python stars:30..99999',
            'topic:gog language:C# stars:30..99999',
            'topic:gog language:JavaScript stars:30..99999',
            'topic:gog language:Python stars:30..99999',
            'topic:epic-games-store language:C# stars:30..99999',
            'topic:epic-games-store language:JavaScript stars:30..99999',
            'topic:epic-games-store language:Python stars:30..99999',
            'topic:game-bundle language:C# stars:30..99999',
            'topic:game-bundle language:JavaScript stars:30..99999',
            'topic:game-bundle language:Python stars:30..99999',
            'topic:patch-notes language:C# stars:30..99999',
            'topic:patch-notes language:JavaScript stars:30..99999',
            'topic:patch-notes language:Python stars:30..99999',
            'topic:trailer-maker language:C# stars:30..99999',
            'topic:trailer-maker language:JavaScript stars:30..99999',
            'topic:trailer-maker language:Python stars:30..99999',
            'topic:game-store language:C# stars:30..99999',
            'topic:game-store language:JavaScript stars:30..99999',
            'topic:game-store language:Python stars:30..99999',
            'topic:game-advertising language:C# stars:30..99999',
            'topic:game-advertising language:JavaScript stars:30..99999',
            'topic:game-advertising language:Python stars:30..99999',
            'topic:age-rating language:C# stars:30..99999',
            'topic:age-rating language:JavaScript stars:30..99999',
            'topic:age-rating language:Python stars:30..99999',
            'topic:game-licensing language:C# stars:30..99999',
            'topic:game-licensing language:JavaScript stars:30..99999',
            'topic:game-licensing language:Python stars:30..99999',
        ],
        '性能与优化': [
            'topic:job-system language:C# stars:30..99999',
            'topic:job-system language:C++ stars:30..99999',
            'topic:job-system language:JavaScript stars:30..99999',
            'topic:burst-compiler language:C# stars:30..99999',
            'topic:burst-compiler language:C++ stars:30..99999',
            'topic:burst-compiler language:JavaScript stars:30..99999',
            'topic:compute-shader language:C# stars:30..99999',
            'topic:compute-shader language:C++ stars:30..99999',
            'topic:compute-shader language:JavaScript stars:30..99999',
            'topic:multithreading language:C# stars:30..99999',
            'topic:multithreading language:C++ stars:30..99999',
            'topic:multithreading language:JavaScript stars:30..99999',
            'topic:garbage-collection language:C# stars:30..99999',
            'topic:garbage-collection language:C++ stars:30..99999',
            'topic:garbage-collection language:JavaScript stars:30..99999',
            'topic:spatial-hash language:C# stars:30..99999',
            'topic:spatial-hash language:C++ stars:30..99999',
            'topic:spatial-hash language:JavaScript stars:30..99999',
            'topic:frustum-culling language:C# stars:30..99999',
            'topic:frustum-culling language:C++ stars:30..99999',
            'topic:frustum-culling language:JavaScript stars:30..99999',
            'topic:batching language:C# stars:30..99999',
            'topic:batching language:C++ stars:30..99999',
            'topic:batching language:JavaScript stars:30..99999',
            'topic:texture-atlas language:C# stars:30..99999',
            'topic:texture-atlas language:C++ stars:30..99999',
            'topic:texture-atlas language:JavaScript stars:30..99999',
            'topic:shadow-map language:C# stars:30..99999',
            'topic:shadow-map language:C++ stars:30..99999',
            'topic:shadow-map language:JavaScript stars:30..99999',
            'topic:profiling-tool language:C# stars:30..99999',
            'topic:profiling-tool language:C++ stars:30..99999',
            'topic:profiling-tool language:JavaScript stars:30..99999',
            'topic:unity-burst language:C# stars:30..99999',
            'topic:unity-burst language:C++ stars:30..99999',
            'topic:unity-burst language:JavaScript stars:30..99999',
            'topic:culling language:C# stars:30..99999',
            'topic:culling language:C++ stars:30..99999',
            'topic:culling language:JavaScript stars:30..99999',
            'topic:mipmap language:C# stars:30..99999',
            'topic:mipmap language:C++ stars:30..99999',
            'topic:mipmap language:JavaScript stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND132_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# ── 第 133 轮检索式：七个薄桶再换一组 topic 维度 ──────────────────
# 第 132 轮加了 255 条之后，本轮基线预览两栏都是 0：那一批已经把新面收尽。
# 这里给「成本与开支平衡」「低成本高质量视频生成」「短视频创作」「语音克隆」
# 「电影与影视创作」「稳定输出策略」「AI 与游戏开发」各补一组此前没用过的维度：
# 本地与量化推理的具体技术栈（vllm / onnxruntime / int4 / fp8）、视频生成的具体模型
# 与加速手段（ltx / wan2.5 / video-tokenizer / rectified-flow）、短视频的钩子与标题、
# 语音克隆的工程环节（tts-server / vits2 / bark）、影视工业的具体环节（vfx / matchmove /
# mocap）、可控生成的具体手段（openpose / canny / lora-consistency）、
# 游戏 AI 的具体能力（npc-behavior / ai-playtesting / procedural-narrative）。
# 检索式必须挂在这个入口之前：入口在文件末尾，挂在后面就是死代码。
ROUND133_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:vllm language:Python stars:30..99999',
            'topic:vllm language:C++ stars:30..99999',
            'topic:sglang language:Python stars:30..99999',
            'topic:sglang language:C++ stars:30..99999',
            'topic:llama-cpp-python language:Python stars:30..99999',
            'topic:llama-cpp-python language:C++ stars:30..99999',
            'topic:onnxruntime language:Python stars:30..99999',
            'topic:onnxruntime language:C++ stars:30..99999',
            'topic:openvino language:Python stars:30..99999',
            'topic:openvino language:C++ stars:30..99999',
            'topic:coreml language:Python stars:30..99999',
            'topic:coreml language:C++ stars:30..99999',
            'topic:tflite language:Python stars:30..99999',
            'topic:tflite language:C++ stars:30..99999',
            'topic:ncnn language:Python stars:30..99999',
            'topic:ncnn language:C++ stars:30..99999',
            'topic:mnn language:Python stars:30..99999',
            'topic:mnn language:C++ stars:30..99999',
            'topic:mlx language:Python stars:30..99999',
            'topic:mlx language:C++ stars:30..99999',
            'topic:exl2 language:Python stars:30..99999',
            'topic:exl2 language:C++ stars:30..99999',
            'topic:int4 language:Python stars:30..99999',
            'topic:int4 language:C++ stars:30..99999',
            'topic:fp8 language:Python stars:30..99999',
            'topic:fp8 language:C++ stars:30..99999',
            'topic:gguf-quantization language:Python stars:30..99999',
            'topic:gguf-quantization language:C++ stars:30..99999',
            'topic:model-compression language:Python stars:30..99999',
            'topic:model-compression language:C++ stars:30..99999',
            'topic:knowledge-distillation language:Python stars:30..99999',
            'topic:knowledge-distillation language:C++ stars:30..99999',
            'topic:llm-serving language:Python stars:30..99999',
            'topic:llm-serving language:C++ stars:30..99999',
            'topic:inference-server language:Python stars:30..99999',
            'topic:inference-server language:C++ stars:30..99999',
            'topic:token-counter language:Python stars:30..99999',
            'topic:token-counter language:C++ stars:30..99999',
            'topic:expense-tracker language:Python stars:30..99999',
            'topic:expense-tracker language:C++ stars:30..99999',
            'topic:billing-alert language:Python stars:30..99999',
            'topic:billing-alert language:C++ stars:30..99999',
            'topic:free-llm language:Python stars:30..99999',
            'topic:free-llm language:C++ stars:30..99999',
            'topic:local-inference language:Python stars:30..99999',
            'topic:local-inference language:C++ stars:30..99999',
            'topic:cpu-inference language:Python stars:30..99999',
            'topic:cpu-inference language:C++ stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:ltx language:Python stars:30..99999',
            'topic:ltx language:C++ stars:30..99999',
            'topic:wan2.5 language:Python stars:30..99999',
            'topic:wan2.5 language:C++ stars:30..99999',
            'topic:hunyuan-video-1.5 language:Python stars:30..99999',
            'topic:hunyuan-video-1.5 language:C++ stars:30..99999',
            'topic:cogvideox-2 language:Python stars:30..99999',
            'topic:cogvideox-2 language:C++ stars:30..99999',
            'topic:video-world-model language:Python stars:30..99999',
            'topic:video-world-model language:C++ stars:30..99999',
            'topic:interactive-video language:Python stars:30..99999',
            'topic:interactive-video language:C++ stars:30..99999',
            'topic:long-video-generation language:Python stars:30..99999',
            'topic:long-video-generation language:C++ stars:30..99999',
            'topic:video-super-resolution language:Python stars:30..99999',
            'topic:video-super-resolution language:C++ stars:30..99999',
            'topic:video-frame-interpolation language:Python stars:30..99999',
            'topic:video-frame-interpolation language:C++ stars:30..99999',
            'topic:temporal-consistency language:Python stars:30..99999',
            'topic:temporal-consistency language:C++ stars:30..99999',
            'topic:video-tokenizer language:Python stars:30..99999',
            'topic:video-tokenizer language:C++ stars:30..99999',
            'topic:video-vae language:Python stars:30..99999',
            'topic:video-vae language:C++ stars:30..99999',
            'topic:video-llm language:Python stars:30..99999',
            'topic:video-llm language:C++ stars:30..99999',
            'topic:diffusion-transformer language:Python stars:30..99999',
            'topic:diffusion-transformer language:C++ stars:30..99999',
            'topic:flow-matching language:Python stars:30..99999',
            'topic:flow-matching language:C++ stars:30..99999',
            'topic:rectified-flow language:Python stars:30..99999',
            'topic:rectified-flow language:C++ stars:30..99999',
            'topic:consistency-distillation language:Python stars:30..99999',
            'topic:consistency-distillation language:C++ stars:30..99999',
            'topic:lcm-lora language:Python stars:30..99999',
            'topic:lcm-lora language:C++ stars:30..99999',
            'topic:hyper-sd language:Python stars:30..99999',
            'topic:hyper-sd language:C++ stars:30..99999',
            'topic:sdxl-turbo language:Python stars:30..99999',
            'topic:sdxl-turbo language:C++ stars:30..99999',
            'topic:video-inference language:Python stars:30..99999',
            'topic:video-inference language:C++ stars:30..99999',
            'topic:batch-video-generation language:Python stars:30..99999',
            'topic:batch-video-generation language:C++ stars:30..99999',
        ],
        '短视频创作': [
            'topic:shorts-automation language:Python stars:30..99999',
            'topic:shorts-automation language:JavaScript stars:30..99999',
            'topic:shorts-automation language:TypeScript stars:30..99999',
            'topic:tiktok-creator language:Python stars:30..99999',
            'topic:tiktok-creator language:JavaScript stars:30..99999',
            'topic:tiktok-creator language:TypeScript stars:30..99999',
            'topic:reels-maker language:Python stars:30..99999',
            'topic:reels-maker language:JavaScript stars:30..99999',
            'topic:reels-maker language:TypeScript stars:30..99999',
            'topic:youtube-shorts-automation language:Python stars:30..99999',
            'topic:youtube-shorts-automation language:JavaScript stars:30..99999',
            'topic:youtube-shorts-automation language:TypeScript stars:30..99999',
            'topic:short-video-automation language:Python stars:30..99999',
            'topic:short-video-automation language:JavaScript stars:30..99999',
            'topic:short-video-automation language:TypeScript stars:30..99999',
            'topic:video-captions language:Python stars:30..99999',
            'topic:video-captions language:JavaScript stars:30..99999',
            'topic:video-captions language:TypeScript stars:30..99999',
            'topic:hook-generator language:Python stars:30..99999',
            'topic:hook-generator language:JavaScript stars:30..99999',
            'topic:hook-generator language:TypeScript stars:30..99999',
            'topic:thumbnail-generator language:Python stars:30..99999',
            'topic:thumbnail-generator language:JavaScript stars:30..99999',
            'topic:thumbnail-generator language:TypeScript stars:30..99999',
            'topic:video-title-generator language:Python stars:30..99999',
            'topic:video-title-generator language:JavaScript stars:30..99999',
            'topic:video-title-generator language:TypeScript stars:30..99999',
            'topic:video-seo language:Python stars:30..99999',
            'topic:video-seo language:JavaScript stars:30..99999',
            'topic:video-seo language:TypeScript stars:30..99999',
            'topic:shorts-maker language:Python stars:30..99999',
            'topic:shorts-maker language:JavaScript stars:30..99999',
            'topic:shorts-maker language:TypeScript stars:30..99999',
            'topic:ai-shorts language:Python stars:30..99999',
            'topic:ai-shorts language:JavaScript stars:30..99999',
            'topic:ai-shorts language:TypeScript stars:30..99999',
            'topic:ai-reels language:Python stars:30..99999',
            'topic:ai-reels language:JavaScript stars:30..99999',
            'topic:ai-reels language:TypeScript stars:30..99999',
            'topic:video-repurposing language:Python stars:30..99999',
            'topic:video-repurposing language:JavaScript stars:30..99999',
            'topic:video-repurposing language:TypeScript stars:30..99999',
            'topic:content-automation language:Python stars:30..99999',
            'topic:content-automation language:JavaScript stars:30..99999',
            'topic:content-automation language:TypeScript stars:30..99999',
            'topic:social-video language:Python stars:30..99999',
            'topic:social-video language:JavaScript stars:30..99999',
            'topic:social-video language:TypeScript stars:30..99999',
            'topic:video-posting language:Python stars:30..99999',
            'topic:video-posting language:JavaScript stars:30..99999',
            'topic:video-posting language:TypeScript stars:30..99999',
            'topic:auto-post language:Python stars:30..99999',
            'topic:auto-post language:JavaScript stars:30..99999',
            'topic:auto-post language:TypeScript stars:30..99999',
            'topic:video-workflow language:Python stars:30..99999',
            'topic:video-workflow language:JavaScript stars:30..99999',
            'topic:video-workflow language:TypeScript stars:30..99999',
            'topic:vertical-video-editing language:Python stars:30..99999',
            'topic:vertical-video-editing language:JavaScript stars:30..99999',
            'topic:vertical-video-editing language:TypeScript stars:30..99999',
        ],
        '语音克隆': [
            'topic:voice-cloning-tool language:Python stars:30..99999',
            'topic:voice-cloning-tool language:JavaScript stars:30..99999',
            'topic:voice-clone-api language:Python stars:30..99999',
            'topic:voice-clone-api language:JavaScript stars:30..99999',
            'topic:voice-clone-ui language:Python stars:30..99999',
            'topic:voice-clone-ui language:JavaScript stars:30..99999',
            'topic:voice-clone-server language:Python stars:30..99999',
            'topic:voice-clone-server language:JavaScript stars:30..99999',
            'topic:tts-api language:Python stars:30..99999',
            'topic:tts-api language:JavaScript stars:30..99999',
            'topic:tts-server language:Python stars:30..99999',
            'topic:tts-server language:JavaScript stars:30..99999',
            'topic:tts-webui language:Python stars:30..99999',
            'topic:tts-webui language:JavaScript stars:30..99999',
            'topic:tts-ui language:Python stars:30..99999',
            'topic:tts-ui language:JavaScript stars:30..99999',
            'topic:speech-synthesis-tool language:Python stars:30..99999',
            'topic:speech-synthesis-tool language:JavaScript stars:30..99999',
            'topic:voice-clone-zh language:Python stars:30..99999',
            'topic:voice-clone-zh language:JavaScript stars:30..99999',
            'topic:chinese-tts language:Python stars:30..99999',
            'topic:chinese-tts language:JavaScript stars:30..99999',
            'topic:chinese-voice-clone language:Python stars:30..99999',
            'topic:chinese-voice-clone language:JavaScript stars:30..99999',
            'topic:voice-clone-model language:Python stars:30..99999',
            'topic:voice-clone-model language:JavaScript stars:30..99999',
            'topic:voice-prompt language:Python stars:30..99999',
            'topic:voice-prompt language:JavaScript stars:30..99999',
            'topic:timbre language:Python stars:30..99999',
            'topic:timbre language:JavaScript stars:30..99999',
            'topic:speaker-adaptation language:Python stars:30..99999',
            'topic:speaker-adaptation language:JavaScript stars:30..99999',
            'topic:voice-conversion-tool language:Python stars:30..99999',
            'topic:voice-conversion-tool language:JavaScript stars:30..99999',
            'topic:svc-model language:Python stars:30..99999',
            'topic:svc-model language:JavaScript stars:30..99999',
            'topic:rvc-model language:Python stars:30..99999',
            'topic:rvc-model language:JavaScript stars:30..99999',
            'topic:so-vits-svc language:Python stars:30..99999',
            'topic:so-vits-svc language:JavaScript stars:30..99999',
            'topic:vits language:Python stars:30..99999',
            'topic:vits language:JavaScript stars:30..99999',
            'topic:vits2 language:Python stars:30..99999',
            'topic:vits2 language:JavaScript stars:30..99999',
            'topic:bark language:Python stars:30..99999',
            'topic:bark language:JavaScript stars:30..99999',
            'topic:tortoise-tts language:Python stars:30..99999',
            'topic:tortoise-tts language:JavaScript stars:30..99999',
            'topic:voice-clone-gradio language:Python stars:30..99999',
            'topic:voice-clone-gradio language:JavaScript stars:30..99999',
            'topic:gradio-tts language:Python stars:30..99999',
            'topic:gradio-tts language:JavaScript stars:30..99999',
        ],
        '电影与影视创作': [
            'topic:vfx language:Python stars:30..99999',
            'topic:vfx language:C++ stars:30..99999',
            'topic:visual-effects language:Python stars:30..99999',
            'topic:visual-effects language:C++ stars:30..99999',
            'topic:compositing language:Python stars:30..99999',
            'topic:compositing language:C++ stars:30..99999',
            'topic:motion-graphics language:Python stars:30..99999',
            'topic:motion-graphics language:C++ stars:30..99999',
            'topic:video-compositing language:Python stars:30..99999',
            'topic:video-compositing language:C++ stars:30..99999',
            'topic:greenscreen language:Python stars:30..99999',
            'topic:greenscreen language:C++ stars:30..99999',
            'topic:chroma-key language:Python stars:30..99999',
            'topic:chroma-key language:C++ stars:30..99999',
            'topic:rotoscoping language:Python stars:30..99999',
            'topic:rotoscoping language:C++ stars:30..99999',
            'topic:matte-painting language:Python stars:30..99999',
            'topic:matte-painting language:C++ stars:30..99999',
            'topic:previsualization language:Python stars:30..99999',
            'topic:previsualization language:C++ stars:30..99999',
            'topic:shot-planning language:Python stars:30..99999',
            'topic:shot-planning language:C++ stars:30..99999',
            'topic:camera-path language:Python stars:30..99999',
            'topic:camera-path language:C++ stars:30..99999',
            'topic:depth-of-field language:Python stars:30..99999',
            'topic:depth-of-field language:C++ stars:30..99999',
            'topic:volumetric-lighting language:Python stars:30..99999',
            'topic:volumetric-lighting language:C++ stars:30..99999',
            'topic:ray-tracing language:Python stars:30..99999',
            'topic:ray-tracing language:C++ stars:30..99999',
            'topic:path-tracing language:Python stars:30..99999',
            'topic:path-tracing language:C++ stars:30..99999',
            'topic:matchmove language:Python stars:30..99999',
            'topic:matchmove language:C++ stars:30..99999',
            'topic:motion-capture language:Python stars:30..99999',
            'topic:motion-capture language:C++ stars:30..99999',
            'topic:mocap language:Python stars:30..99999',
            'topic:mocap language:C++ stars:30..99999',
            'topic:character-animation language:Python stars:30..99999',
            'topic:character-animation language:C++ stars:30..99999',
            'topic:facial-animation language:Python stars:30..99999',
            'topic:facial-animation language:C++ stars:30..99999',
            'topic:film-look language:Python stars:30..99999',
            'topic:film-look language:C++ stars:30..99999',
        ],
        '稳定输出策略': [
            'topic:openpose language:Python stars:30..99999',
            'topic:openpose language:JavaScript stars:30..99999',
            'topic:pose-control language:Python stars:30..99999',
            'topic:pose-control language:JavaScript stars:30..99999',
            'topic:canny language:Python stars:30..99999',
            'topic:canny language:JavaScript stars:30..99999',
            'topic:depth-control language:Python stars:30..99999',
            'topic:depth-control language:JavaScript stars:30..99999',
            'topic:lineart language:Python stars:30..99999',
            'topic:lineart language:JavaScript stars:30..99999',
            'topic:scribble language:Python stars:30..99999',
            'topic:scribble language:JavaScript stars:30..99999',
            'topic:inpaint language:Python stars:30..99999',
            'topic:inpaint language:JavaScript stars:30..99999',
            'topic:outpaint language:Python stars:30..99999',
            'topic:outpaint language:JavaScript stars:30..99999',
            'topic:reference-image language:Python stars:30..99999',
            'topic:reference-image language:JavaScript stars:30..99999',
            'topic:style-reference language:Python stars:30..99999',
            'topic:style-reference language:JavaScript stars:30..99999',
            'topic:prompt-template language:Python stars:30..99999',
            'topic:prompt-template language:JavaScript stars:30..99999',
            'topic:prompt-library language:Python stars:30..99999',
            'topic:prompt-library language:JavaScript stars:30..99999',
            'topic:negative-prompt language:Python stars:30..99999',
            'topic:negative-prompt language:JavaScript stars:30..99999',
            'topic:cfg-scale language:Python stars:30..99999',
            'topic:cfg-scale language:JavaScript stars:30..99999',
            'topic:sampler language:Python stars:30..99999',
            'topic:sampler language:JavaScript stars:30..99999',
            'topic:workflow-json language:Python stars:30..99999',
            'topic:workflow-json language:JavaScript stars:30..99999',
            'topic:deterministic-generation language:Python stars:30..99999',
            'topic:deterministic-generation language:JavaScript stars:30..99999',
            'topic:seed language:Python stars:30..99999',
            'topic:seed language:JavaScript stars:30..99999',
            'topic:lora-consistency language:Python stars:30..99999',
            'topic:lora-consistency language:JavaScript stars:30..99999',
            'topic:character-lora language:Python stars:30..99999',
            'topic:character-lora language:JavaScript stars:30..99999',
            'topic:style-lora language:Python stars:30..99999',
            'topic:style-lora language:JavaScript stars:30..99999',
            'topic:flux-kontext language:Python stars:30..99999',
            'topic:flux-kontext language:JavaScript stars:30..99999',
            'topic:qwen-image language:Python stars:30..99999',
            'topic:qwen-image language:JavaScript stars:30..99999',
            'topic:instruction-editing language:Python stars:30..99999',
            'topic:instruction-editing language:JavaScript stars:30..99999',
        ],
    },
    'games': {
        'AI 与游戏开发': [
            'topic:game-ai-tools language:Python stars:30..99999',
            'topic:game-ai-tools language:C# stars:30..99999',
            'topic:game-ai-tools language:JavaScript stars:30..99999',
            'topic:ai-game-dev-tools language:Python stars:30..99999',
            'topic:ai-game-dev-tools language:C# stars:30..99999',
            'topic:ai-game-dev-tools language:JavaScript stars:30..99999',
            'topic:llm-gamedev language:Python stars:30..99999',
            'topic:llm-gamedev language:C# stars:30..99999',
            'topic:llm-gamedev language:JavaScript stars:30..99999',
            'topic:game-llm-agent language:Python stars:30..99999',
            'topic:game-llm-agent language:C# stars:30..99999',
            'topic:game-llm-agent language:JavaScript stars:30..99999',
            'topic:npc-behavior language:Python stars:30..99999',
            'topic:npc-behavior language:C# stars:30..99999',
            'topic:npc-behavior language:JavaScript stars:30..99999',
            'topic:npc-generation language:Python stars:30..99999',
            'topic:npc-generation language:C# stars:30..99999',
            'topic:npc-generation language:JavaScript stars:30..99999',
            'topic:ai-companion language:Python stars:30..99999',
            'topic:ai-companion language:C# stars:30..99999',
            'topic:ai-companion language:JavaScript stars:30..99999',
            'topic:game-dialogue-ai language:Python stars:30..99999',
            'topic:game-dialogue-ai language:C# stars:30..99999',
            'topic:game-dialogue-ai language:JavaScript stars:30..99999',
            'topic:ai-dungeon-master language:Python stars:30..99999',
            'topic:ai-dungeon-master language:C# stars:30..99999',
            'topic:ai-dungeon-master language:JavaScript stars:30..99999',
            'topic:procedural-level language:Python stars:30..99999',
            'topic:procedural-level language:C# stars:30..99999',
            'topic:procedural-level language:JavaScript stars:30..99999',
            'topic:level-generation language:Python stars:30..99999',
            'topic:level-generation language:C# stars:30..99999',
            'topic:level-generation language:JavaScript stars:30..99999',
            'topic:game-balance language:Python stars:30..99999',
            'topic:game-balance language:C# stars:30..99999',
            'topic:game-balance language:JavaScript stars:30..99999',
            'topic:ai-playtesting language:Python stars:30..99999',
            'topic:ai-playtesting language:C# stars:30..99999',
            'topic:ai-playtesting language:JavaScript stars:30..99999',
            'topic:automated-playtesting language:Python stars:30..99999',
            'topic:automated-playtesting language:C# stars:30..99999',
            'topic:automated-playtesting language:JavaScript stars:30..99999',
            'topic:game-test-automation language:Python stars:30..99999',
            'topic:game-test-automation language:C# stars:30..99999',
            'topic:game-test-automation language:JavaScript stars:30..99999',
            'topic:ai-director language:Python stars:30..99999',
            'topic:ai-director language:C# stars:30..99999',
            'topic:ai-director language:JavaScript stars:30..99999',
            'topic:procedural-narrative language:Python stars:30..99999',
            'topic:procedural-narrative language:C# stars:30..99999',
            'topic:procedural-narrative language:JavaScript stars:30..99999',
            'topic:game-narrative language:Python stars:30..99999',
            'topic:game-narrative language:C# stars:30..99999',
            'topic:game-narrative language:JavaScript stars:30..99999',
            'topic:text-to-game language:Python stars:30..99999',
            'topic:text-to-game language:C# stars:30..99999',
            'topic:text-to-game language:JavaScript stars:30..99999',
            'topic:prompt-to-game language:Python stars:30..99999',
            'topic:prompt-to-game language:C# stars:30..99999',
            'topic:prompt-to-game language:JavaScript stars:30..99999',
            'topic:ai-game-builder language:Python stars:30..99999',
            'topic:ai-game-builder language:C# stars:30..99999',
            'topic:ai-game-builder language:JavaScript stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND133_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# ── 第 134 轮检索式：八个薄桶再换一组 topic 维度 ──────────────────
# 第 133 轮加了 359 条之后，本轮基线预览两栏都是 0。上一轮游戏栏只捞回 1 条，
# 这一轮把力气往游戏栏挪：性能与优化补渲染管线与内存分配的具体环节，
# AI 与游戏开发补游戏 AI 的工程化（SDK、MCP、代码与着色器生成、QA）。
# AIGC 侧给成本桶补推理服务的部署与限流、给视频桶补注意力与缓存加速、
# 给短视频桶补口播与平台分发、给语音桶补克隆的上下游、给影视桶补虚拟制作与调色的 AI 化、
# 给稳定输出桶补一致性评估与区域控制。
# 检索式必须挂在这个入口之前：入口在文件末尾，挂在后面就是死代码。
ROUND134_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:llm-router language:Python stars:30..99999',
            'topic:llm-router language:C++ stars:30..99999',
            'topic:llm-proxy language:Python stars:30..99999',
            'topic:llm-proxy language:C++ stars:30..99999',
            'topic:llm-cache language:Python stars:30..99999',
            'topic:llm-cache language:C++ stars:30..99999',
            'topic:token-billing language:Python stars:30..99999',
            'topic:token-billing language:C++ stars:30..99999',
            'topic:usage-tracking language:Python stars:30..99999',
            'topic:usage-tracking language:C++ stars:30..99999',
            'topic:api-key-management language:Python stars:30..99999',
            'topic:api-key-management language:C++ stars:30..99999',
            'topic:rate-limiting language:Python stars:30..99999',
            'topic:rate-limiting language:C++ stars:30..99999',
            'topic:quota-management language:Python stars:30..99999',
            'topic:quota-management language:C++ stars:30..99999',
            'topic:cost-reporting language:Python stars:30..99999',
            'topic:cost-reporting language:C++ stars:30..99999',
            'topic:finops-ai language:Python stars:30..99999',
            'topic:finops-ai language:C++ stars:30..99999',
            'topic:gpu-cluster language:Python stars:30..99999',
            'topic:gpu-cluster language:C++ stars:30..99999',
            'topic:model-serving language:Python stars:30..99999',
            'topic:model-serving language:C++ stars:30..99999',
            'topic:triton-inference-server language:Python stars:30..99999',
            'topic:triton-inference-server language:C++ stars:30..99999',
            'topic:text-generation-inference language:Python stars:30..99999',
            'topic:text-generation-inference language:C++ stars:30..99999',
            'topic:lmdeploy language:Python stars:30..99999',
            'topic:lmdeploy language:C++ stars:30..99999',
            'topic:llamafile language:Python stars:30..99999',
            'topic:llamafile language:C++ stars:30..99999',
            'topic:localai language:Python stars:30..99999',
            'topic:localai language:C++ stars:30..99999',
            'topic:model-benchmark language:Python stars:30..99999',
            'topic:model-benchmark language:C++ stars:30..99999',
            'topic:llm-benchmark language:Python stars:30..99999',
            'topic:llm-benchmark language:C++ stars:30..99999',
            'topic:throughput language:Python stars:30..99999',
            'topic:throughput language:C++ stars:30..99999',
            'topic:latency-optimization language:Python stars:30..99999',
            'topic:latency-optimization language:C++ stars:30..99999',
            'topic:prefix-caching language:Python stars:30..99999',
            'topic:prefix-caching language:C++ stars:30..99999',
            'topic:paged-attention language:Python stars:30..99999',
            'topic:paged-attention language:C++ stars:30..99999',
            'topic:flash-attention language:Python stars:30..99999',
            'topic:flash-attention language:C++ stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:video-diffusion-transformer language:Python stars:30..99999',
            'topic:video-diffusion-transformer language:C++ stars:30..99999',
            'topic:sparse-attention language:Python stars:30..99999',
            'topic:sparse-attention language:C++ stars:30..99999',
            'topic:linear-attention language:Python stars:30..99999',
            'topic:linear-attention language:C++ stars:30..99999',
            'topic:token-merging language:Python stars:30..99999',
            'topic:token-merging language:C++ stars:30..99999',
            'topic:token-compression language:Python stars:30..99999',
            'topic:token-compression language:C++ stars:30..99999',
            'topic:feature-cache language:Python stars:30..99999',
            'topic:feature-cache language:C++ stars:30..99999',
            'topic:cache-reuse language:Python stars:30..99999',
            'topic:cache-reuse language:C++ stars:30..99999',
            'topic:step-distillation language:Python stars:30..99999',
            'topic:step-distillation language:C++ stars:30..99999',
            'topic:few-step language:Python stars:30..99999',
            'topic:few-step language:C++ stars:30..99999',
            'topic:one-step language:Python stars:30..99999',
            'topic:one-step language:C++ stars:30..99999',
            'topic:trajectory-distillation language:Python stars:30..99999',
            'topic:trajectory-distillation language:C++ stars:30..99999',
            'topic:causal-attention language:Python stars:30..99999',
            'topic:causal-attention language:C++ stars:30..99999',
            'topic:chunked-generation language:Python stars:30..99999',
            'topic:chunked-generation language:C++ stars:30..99999',
            'topic:temporal-compression language:Python stars:30..99999',
            'topic:temporal-compression language:C++ stars:30..99999',
            'topic:latent-compression language:Python stars:30..99999',
            'topic:latent-compression language:C++ stars:30..99999',
            'topic:video-codec language:Python stars:30..99999',
            'topic:video-codec language:C++ stars:30..99999',
            'topic:video-latent language:Python stars:30..99999',
            'topic:video-latent language:C++ stars:30..99999',
            'topic:diffusion-cache language:Python stars:30..99999',
            'topic:diffusion-cache language:C++ stars:30..99999',
            'topic:inference-speedup language:Python stars:30..99999',
            'topic:inference-speedup language:C++ stars:30..99999',
            'topic:model-acceleration language:Python stars:30..99999',
            'topic:model-acceleration language:C++ stars:30..99999',
            'topic:framepack language:Python stars:30..99999',
            'topic:framepack language:C++ stars:30..99999',
            'topic:open-sora language:Python stars:30..99999',
            'topic:open-sora language:C++ stars:30..99999',
            'topic:hunyuanvideo language:Python stars:30..99999',
            'topic:hunyuanvideo language:C++ stars:30..99999',
            'topic:wan2.6 language:Python stars:30..99999',
            'topic:wan2.6 language:C++ stars:30..99999',
            'topic:qwen-video language:Python stars:30..99999',
            'topic:qwen-video language:C++ stars:30..99999',
            'topic:video-2x language:Python stars:30..99999',
            'topic:video-2x language:C++ stars:30..99999',
        ],
        '短视频创作': [
            'topic:podcast-to-video language:Python stars:30..99999',
            'topic:podcast-to-video language:JavaScript stars:30..99999',
            'topic:text-to-shorts language:Python stars:30..99999',
            'topic:text-to-shorts language:JavaScript stars:30..99999',
            'topic:blog-to-video language:Python stars:30..99999',
            'topic:blog-to-video language:JavaScript stars:30..99999',
            'topic:article-to-video language:Python stars:30..99999',
            'topic:article-to-video language:JavaScript stars:30..99999',
            'topic:news-to-video language:Python stars:30..99999',
            'topic:news-to-video language:JavaScript stars:30..99999',
            'topic:product-video language:Python stars:30..99999',
            'topic:product-video language:JavaScript stars:30..99999',
            'topic:explainer-video language:Python stars:30..99999',
            'topic:explainer-video language:JavaScript stars:30..99999',
            'topic:talking-head-video language:Python stars:30..99999',
            'topic:talking-head-video language:JavaScript stars:30..99999',
            'topic:avatar-video language:Python stars:30..99999',
            'topic:avatar-video language:JavaScript stars:30..99999',
            'topic:subtitle-video language:Python stars:30..99999',
            'topic:subtitle-video language:JavaScript stars:30..99999',
            'topic:kinetic-typography language:Python stars:30..99999',
            'topic:kinetic-typography language:JavaScript stars:30..99999',
            'topic:video-template language:Python stars:30..99999',
            'topic:video-template language:JavaScript stars:30..99999',
            'topic:b-roll language:Python stars:30..99999',
            'topic:b-roll language:JavaScript stars:30..99999',
            'topic:video-script-generator language:Python stars:30..99999',
            'topic:video-script-generator language:JavaScript stars:30..99999',
            'topic:voiceover-video language:Python stars:30..99999',
            'topic:voiceover-video language:JavaScript stars:30..99999',
            'topic:transcribe-video language:Python stars:30..99999',
            'topic:transcribe-video language:JavaScript stars:30..99999',
            'topic:video-chapters language:Python stars:30..99999',
            'topic:video-chapters language:JavaScript stars:30..99999',
            'topic:video-summarizer language:Python stars:30..99999',
            'topic:video-summarizer language:JavaScript stars:30..99999',
            'topic:video-highlight language:Python stars:30..99999',
            'topic:video-highlight language:JavaScript stars:30..99999',
            'topic:clip-extraction language:Python stars:30..99999',
            'topic:clip-extraction language:JavaScript stars:30..99999',
            'topic:beat-detection language:Python stars:30..99999',
            'topic:beat-detection language:JavaScript stars:30..99999',
            'topic:music-sync language:Python stars:30..99999',
            'topic:music-sync language:JavaScript stars:30..99999',
            'topic:douyin language:Python stars:30..99999',
            'topic:douyin language:JavaScript stars:30..99999',
            'topic:xiaohongshu language:Python stars:30..99999',
            'topic:xiaohongshu language:JavaScript stars:30..99999',
            'topic:bilibili language:Python stars:30..99999',
            'topic:bilibili language:JavaScript stars:30..99999',
            'topic:kuaishou language:Python stars:30..99999',
            'topic:kuaishou language:JavaScript stars:30..99999',
        ],
        '语音克隆': [
            'topic:voice-clone-cli language:Python stars:30..99999',
            'topic:voice-clone-cli language:JavaScript stars:30..99999',
            'topic:voice-clone-sdk language:Python stars:30..99999',
            'topic:voice-clone-sdk language:JavaScript stars:30..99999',
            'topic:voice-clone-docker language:Python stars:30..99999',
            'topic:voice-clone-docker language:JavaScript stars:30..99999',
            'topic:voice-clone-fastapi language:Python stars:30..99999',
            'topic:voice-clone-fastapi language:JavaScript stars:30..99999',
            'topic:voice-clone-onnx language:Python stars:30..99999',
            'topic:voice-clone-onnx language:JavaScript stars:30..99999',
            'topic:voice-clone-web language:Python stars:30..99999',
            'topic:voice-clone-web language:JavaScript stars:30..99999',
            'topic:tts-cli language:Python stars:30..99999',
            'topic:tts-cli language:JavaScript stars:30..99999',
            'topic:tts-sdk language:Python stars:30..99999',
            'topic:tts-sdk language:JavaScript stars:30..99999',
            'topic:tts-onnx language:Python stars:30..99999',
            'topic:tts-onnx language:JavaScript stars:30..99999',
            'topic:tts-plugin language:Python stars:30..99999',
            'topic:tts-plugin language:JavaScript stars:30..99999',
            'topic:speech-to-speech language:Python stars:30..99999',
            'topic:speech-to-speech language:JavaScript stars:30..99999',
            'topic:voice-translation language:Python stars:30..99999',
            'topic:voice-translation language:JavaScript stars:30..99999',
            'topic:voice-conversion-webui language:Python stars:30..99999',
            'topic:voice-conversion-webui language:JavaScript stars:30..99999',
            'topic:emotional-tts language:Python stars:30..99999',
            'topic:emotional-tts language:JavaScript stars:30..99999',
            'topic:expressive-tts language:Python stars:30..99999',
            'topic:expressive-tts language:JavaScript stars:30..99999',
            'topic:prosody language:Python stars:30..99999',
            'topic:prosody language:JavaScript stars:30..99999',
            'topic:text-normalization language:Python stars:30..99999',
            'topic:text-normalization language:JavaScript stars:30..99999',
            'topic:g2p language:Python stars:30..99999',
            'topic:g2p language:JavaScript stars:30..99999',
            'topic:phoneme language:Python stars:30..99999',
            'topic:phoneme language:JavaScript stars:30..99999',
            'topic:vocoder language:Python stars:30..99999',
            'topic:vocoder language:JavaScript stars:30..99999',
            'topic:voice-activity-detection language:Python stars:30..99999',
            'topic:voice-activity-detection language:JavaScript stars:30..99999',
            'topic:voice-restoration language:Python stars:30..99999',
            'topic:voice-restoration language:JavaScript stars:30..99999',
            'topic:denoising language:Python stars:30..99999',
            'topic:denoising language:JavaScript stars:30..99999',
            'topic:voice-enhancement language:Python stars:30..99999',
            'topic:voice-enhancement language:JavaScript stars:30..99999',
            'topic:voice-separation language:Python stars:30..99999',
            'topic:voice-separation language:JavaScript stars:30..99999',
            'topic:tts-extension language:Python stars:30..99999',
            'topic:tts-extension language:JavaScript stars:30..99999',
        ],
        '电影与影视创作': [
            'topic:neural-rendering language:Python stars:30..99999',
            'topic:neural-rendering language:C++ stars:30..99999',
            'topic:nerf language:Python stars:30..99999',
            'topic:nerf language:C++ stars:30..99999',
            'topic:gaussian-splatting language:Python stars:30..99999',
            'topic:gaussian-splatting language:C++ stars:30..99999',
            'topic:3dgs language:Python stars:30..99999',
            'topic:3dgs language:C++ stars:30..99999',
            'topic:photogrammetry language:Python stars:30..99999',
            'topic:photogrammetry language:C++ stars:30..99999',
            'topic:camera-tracking language:Python stars:30..99999',
            'topic:camera-tracking language:C++ stars:30..99999',
            'topic:ai-color-grading language:Python stars:30..99999',
            'topic:ai-color-grading language:C++ stars:30..99999',
            'topic:film-simulation language:Python stars:30..99999',
            'topic:film-simulation language:C++ stars:30..99999',
            'topic:lut-generation language:Python stars:30..99999',
            'topic:lut-generation language:C++ stars:30..99999',
            'topic:ai-lighting language:Python stars:30..99999',
            'topic:ai-lighting language:C++ stars:30..99999',
            'topic:relighting language:Python stars:30..99999',
            'topic:relighting language:C++ stars:30..99999',
            'topic:light-estimation language:Python stars:30..99999',
            'topic:light-estimation language:C++ stars:30..99999',
            'topic:shadow-removal language:Python stars:30..99999',
            'topic:shadow-removal language:C++ stars:30..99999',
            'topic:object-removal language:Python stars:30..99999',
            'topic:object-removal language:C++ stars:30..99999',
            'topic:ai-video-effects language:Python stars:30..99999',
            'topic:ai-video-effects language:C++ stars:30..99999',
            'topic:style-transfer-video language:Python stars:30..99999',
            'topic:style-transfer-video language:C++ stars:30..99999',
            'topic:video-style-transfer language:Python stars:30..99999',
            'topic:video-style-transfer language:C++ stars:30..99999',
            'topic:neural-style language:Python stars:30..99999',
            'topic:neural-style language:C++ stars:30..99999',
            'topic:deepfake-video language:Python stars:30..99999',
            'topic:deepfake-video language:C++ stars:30..99999',
            'topic:face-reenactment language:Python stars:30..99999',
            'topic:face-reenactment language:C++ stars:30..99999',
            'topic:head-pose language:Python stars:30..99999',
            'topic:head-pose language:C++ stars:30..99999',
            'topic:eye-gaze language:Python stars:30..99999',
            'topic:eye-gaze language:C++ stars:30..99999',
            'topic:lip-sync-video language:Python stars:30..99999',
            'topic:lip-sync-video language:C++ stars:30..99999',
            'topic:talking-avatar language:Python stars:30..99999',
            'topic:talking-avatar language:C++ stars:30..99999',
            'topic:digital-double language:Python stars:30..99999',
            'topic:digital-double language:C++ stars:30..99999',
            'topic:crowd-simulation language:Python stars:30..99999',
            'topic:crowd-simulation language:C++ stars:30..99999',
        ],
        '稳定输出策略': [
            'topic:image-consistency language:Python stars:30..99999',
            'topic:image-consistency language:JavaScript stars:30..99999',
            'topic:video-consistency language:Python stars:30..99999',
            'topic:video-consistency language:JavaScript stars:30..99999',
            'topic:character-consistency-video language:Python stars:30..99999',
            'topic:character-consistency-video language:JavaScript stars:30..99999',
            'topic:multi-view-consistency language:Python stars:30..99999',
            'topic:multi-view-consistency language:JavaScript stars:30..99999',
            'topic:3d-consistency language:Python stars:30..99999',
            'topic:3d-consistency language:JavaScript stars:30..99999',
            'topic:lighting-consistency language:Python stars:30..99999',
            'topic:lighting-consistency language:JavaScript stars:30..99999',
            'topic:id-preservation language:Python stars:30..99999',
            'topic:id-preservation language:JavaScript stars:30..99999',
            'topic:subject-driven language:Python stars:30..99999',
            'topic:subject-driven language:JavaScript stars:30..99999',
            'topic:subject-consistency language:Python stars:30..99999',
            'topic:subject-consistency language:JavaScript stars:30..99999',
            'topic:attention-injection language:Python stars:30..99999',
            'topic:attention-injection language:JavaScript stars:30..99999',
            'topic:cross-attention language:Python stars:30..99999',
            'topic:cross-attention language:JavaScript stars:30..99999',
            'topic:prompt-adherence language:Python stars:30..99999',
            'topic:prompt-adherence language:JavaScript stars:30..99999',
            'topic:controlnet-union language:Python stars:30..99999',
            'topic:controlnet-union language:JavaScript stars:30..99999',
            'topic:t2i-adapter language:Python stars:30..99999',
            'topic:t2i-adapter language:JavaScript stars:30..99999',
            'topic:ip-adapter-face language:Python stars:30..99999',
            'topic:ip-adapter-face language:JavaScript stars:30..99999',
            'topic:structural-control language:Python stars:30..99999',
            'topic:structural-control language:JavaScript stars:30..99999',
            'topic:layout-control language:Python stars:30..99999',
            'topic:layout-control language:JavaScript stars:30..99999',
            'topic:region-control language:Python stars:30..99999',
            'topic:region-control language:JavaScript stars:30..99999',
            'topic:regional-prompting language:Python stars:30..99999',
            'topic:regional-prompting language:JavaScript stars:30..99999',
            'topic:masked-generation language:Python stars:30..99999',
            'topic:masked-generation language:JavaScript stars:30..99999',
            'topic:comfyui-manager language:Python stars:30..99999',
            'topic:comfyui-manager language:JavaScript stars:30..99999',
            'topic:comfyui-api language:Python stars:30..99999',
            'topic:comfyui-api language:JavaScript stars:30..99999',
            'topic:comfyui-pack language:Python stars:30..99999',
            'topic:comfyui-pack language:JavaScript stars:30..99999',
            'topic:workflow-template language:Python stars:30..99999',
            'topic:workflow-template language:JavaScript stars:30..99999',
            'topic:aesthetic-score language:Python stars:30..99999',
            'topic:aesthetic-score language:JavaScript stars:30..99999',
            'topic:clip-score language:Python stars:30..99999',
            'topic:clip-score language:JavaScript stars:30..99999',
        ],
    },
    'games': {
        '性能与优化': [
            'topic:srp language:C# stars:30..99999',
            'topic:srp language:C++ stars:30..99999',
            'topic:urp language:C# stars:30..99999',
            'topic:urp language:C++ stars:30..99999',
            'topic:hdrp language:C# stars:30..99999',
            'topic:hdrp language:C++ stars:30..99999',
            'topic:render-pipeline language:C# stars:30..99999',
            'topic:render-pipeline language:C++ stars:30..99999',
            'topic:deferred-rendering language:C# stars:30..99999',
            'topic:deferred-rendering language:C++ stars:30..99999',
            'topic:render-graph language:C# stars:30..99999',
            'topic:render-graph language:C++ stars:30..99999',
            'topic:frame-graph language:C# stars:30..99999',
            'topic:frame-graph language:C++ stars:30..99999',
            'topic:gpu-driven-rendering language:C# stars:30..99999',
            'topic:gpu-driven-rendering language:C++ stars:30..99999',
            'topic:indirect-draw language:C# stars:30..99999',
            'topic:indirect-draw language:C++ stars:30..99999',
            'topic:meshlet language:C# stars:30..99999',
            'topic:meshlet language:C++ stars:30..99999',
            'topic:nanite language:C# stars:30..99999',
            'topic:nanite language:C++ stars:30..99999',
            'topic:virtual-texture language:C# stars:30..99999',
            'topic:virtual-texture language:C++ stars:30..99999',
            'topic:virtual-shadow-map language:C# stars:30..99999',
            'topic:virtual-shadow-map language:C++ stars:30..99999',
            'topic:hlod language:C# stars:30..99999',
            'topic:hlod language:C++ stars:30..99999',
            'topic:occlusion-query language:C# stars:30..99999',
            'topic:occlusion-query language:C++ stars:30..99999',
            'topic:depth-prepass language:C# stars:30..99999',
            'topic:depth-prepass language:C++ stars:30..99999',
            'topic:overdraw language:C# stars:30..99999',
            'topic:overdraw language:C++ stars:30..99999',
            'topic:shader-variant language:C# stars:30..99999',
            'topic:shader-variant language:C++ stars:30..99999',
            'topic:async-compute language:C# stars:30..99999',
            'topic:async-compute language:C++ stars:30..99999',
            'topic:command-buffer language:C# stars:30..99999',
            'topic:command-buffer language:C++ stars:30..99999',
            'topic:struct-of-arrays language:C# stars:30..99999',
            'topic:struct-of-arrays language:C++ stars:30..99999',
            'topic:simd language:C# stars:30..99999',
            'topic:simd language:C++ stars:30..99999',
            'topic:zero-allocation language:C# stars:30..99999',
            'topic:zero-allocation language:C++ stars:30..99999',
            'topic:allocation language:C# stars:30..99999',
            'topic:allocation language:C++ stars:30..99999',
            'topic:tracy language:C# stars:30..99999',
            'topic:tracy language:C++ stars:30..99999',
            'topic:renderdoc language:C# stars:30..99999',
            'topic:renderdoc language:C++ stars:30..99999',
        ],
        'AI 与游戏开发': [
            'topic:game-ai-sdk language:Python stars:30..99999',
            'topic:game-ai-sdk language:C# stars:30..99999',
            'topic:npc-sdk language:Python stars:30..99999',
            'topic:npc-sdk language:C# stars:30..99999',
            'topic:game-llm-sdk language:Python stars:30..99999',
            'topic:game-llm-sdk language:C# stars:30..99999',
            'topic:ai-game-engine language:Python stars:30..99999',
            'topic:ai-game-engine language:C# stars:30..99999',
            'topic:game-agent-framework language:Python stars:30..99999',
            'topic:game-agent-framework language:C# stars:30..99999',
            'topic:mcp-game language:Python stars:30..99999',
            'topic:mcp-game language:C# stars:30..99999',
            'topic:mcp-unity language:Python stars:30..99999',
            'topic:mcp-unity language:C# stars:30..99999',
            'topic:mcp-godot language:Python stars:30..99999',
            'topic:mcp-godot language:C# stars:30..99999',
            'topic:mcp-unreal language:Python stars:30..99999',
            'topic:mcp-unreal language:C# stars:30..99999',
            'topic:unity-mcp language:Python stars:30..99999',
            'topic:unity-mcp language:C# stars:30..99999',
            'topic:godot-mcp language:Python stars:30..99999',
            'topic:godot-mcp language:C# stars:30..99999',
            'topic:unreal-mcp language:Python stars:30..99999',
            'topic:unreal-mcp language:C# stars:30..99999',
            'topic:claude-game language:Python stars:30..99999',
            'topic:claude-game language:C# stars:30..99999',
            'topic:ai-game-assistant language:Python stars:30..99999',
            'topic:ai-game-assistant language:C# stars:30..99999',
            'topic:game-code-generation language:Python stars:30..99999',
            'topic:game-code-generation language:C# stars:30..99999',
            'topic:shader-generation language:Python stars:30..99999',
            'topic:shader-generation language:C# stars:30..99999',
            'topic:ai-shader language:Python stars:30..99999',
            'topic:ai-shader language:C# stars:30..99999',
            'topic:procedural-quest language:Python stars:30..99999',
            'topic:procedural-quest language:C# stars:30..99999',
            'topic:quest-generation language:Python stars:30..99999',
            'topic:quest-generation language:C# stars:30..99999',
            'topic:item-generation language:Python stars:30..99999',
            'topic:item-generation language:C# stars:30..99999',
            'topic:loot-generation language:Python stars:30..99999',
            'topic:loot-generation language:C# stars:30..99999',
            'topic:game-text-generation language:Python stars:30..99999',
            'topic:game-text-generation language:C# stars:30..99999',
            'topic:ai-localization language:Python stars:30..99999',
            'topic:ai-localization language:C# stars:30..99999',
            'topic:game-translation language:Python stars:30..99999',
            'topic:game-translation language:C# stars:30..99999',
            'topic:game-qa language:Python stars:30..99999',
            'topic:game-qa language:C# stars:30..99999',
            'topic:ai-playtest language:Python stars:30..99999',
            'topic:ai-playtest language:C# stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND134_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# ── 第 135 轮检索式：八个薄桶再换一组 topic 维度 ──────────────────
# 第 134 轮加了 412 条之后基线预览两栏都是 0，新面明显变窄（aigc 池只多 1062 条、
# games 只多 224 条）。这一轮不再重复上一轮的 topic，换成还没用过的维度：
# 成本桶补账单与预算治理和弹性伸缩，视频桶补 t2v/i2v 与生成质量评测，
# 短视频桶补短剧与脚本钩子和多语言配音，语音桶补跨语种克隆与声纹防伪，
# 影视桶补新视角合成与虚拟制作的具体环节，稳定输出桶补身份锁定与内容溯源水印；
# 游戏性能桶补光照烘焙、资产流式加载与超分抗锯齿，AI 桶补 NPC 记忆与程序化音频和 3D 生成。
# 检索式必须挂在这个入口之前：入口在文件末尾，挂在后面就是死代码。
ROUND135_QUERIES: dict[str, dict[str, list[str]]] = {
    'aigc': {
        '成本与开支平衡': [
            'topic:cost-anomaly language:Python stars:30..99999',
            'topic:cost-anomaly language:C++ stars:30..99999',
            'topic:cloud-billing language:Python stars:30..99999',
            'topic:cloud-billing language:C++ stars:30..99999',
            'topic:billing-export language:Python stars:30..99999',
            'topic:billing-export language:C++ stars:30..99999',
            'topic:usage-analytics language:Python stars:30..99999',
            'topic:usage-analytics language:C++ stars:30..99999',
            'topic:llm-usage language:Python stars:30..99999',
            'topic:llm-usage language:C++ stars:30..99999',
            'topic:api-usage language:Python stars:30..99999',
            'topic:api-usage language:C++ stars:30..99999',
            'topic:spend-limit language:Python stars:30..99999',
            'topic:spend-limit language:C++ stars:30..99999',
            'topic:budget-alert language:Python stars:30..99999',
            'topic:budget-alert language:C++ stars:30..99999',
            'topic:cost-allocation language:Python stars:30..99999',
            'topic:cost-allocation language:C++ stars:30..99999',
            'topic:showback language:Python stars:30..99999',
            'topic:showback language:C++ stars:30..99999',
            'topic:chargeback language:Python stars:30..99999',
            'topic:chargeback language:C++ stars:30..99999',
            'topic:cost-dashboard language:Python stars:30..99999',
            'topic:cost-dashboard language:C++ stars:30..99999',
            'topic:usage-dashboard language:Python stars:30..99999',
            'topic:usage-dashboard language:C++ stars:30..99999',
            'topic:ai-budget language:Python stars:30..99999',
            'topic:ai-budget language:C++ stars:30..99999',
            'topic:inference-budget language:Python stars:30..99999',
            'topic:inference-budget language:C++ stars:30..99999',
            'topic:price-tracker language:Python stars:30..99999',
            'topic:price-tracker language:C++ stars:30..99999',
            'topic:llm-price language:Python stars:30..99999',
            'topic:llm-price language:C++ stars:30..99999',
            'topic:model-price language:Python stars:30..99999',
            'topic:model-price language:C++ stars:30..99999',
            'topic:cost-estimator language:Python stars:30..99999',
            'topic:cost-estimator language:C++ stars:30..99999',
            'topic:cost-forecast language:Python stars:30..99999',
            'topic:cost-forecast language:C++ stars:30..99999',
            'topic:spend-forecast language:Python stars:30..99999',
            'topic:spend-forecast language:C++ stars:30..99999',
            'topic:serverless-gpu language:Python stars:30..99999',
            'topic:serverless-gpu language:C++ stars:30..99999',
            'topic:spot-instance language:Python stars:30..99999',
            'topic:spot-instance language:C++ stars:30..99999',
            'topic:autoscaling language:Python stars:30..99999',
            'topic:autoscaling language:C++ stars:30..99999',
            'topic:scale-to-zero language:Python stars:30..99999',
            'topic:scale-to-zero language:C++ stars:30..99999',
            'topic:cold-start language:Python stars:30..99999',
            'topic:cold-start language:C++ stars:30..99999',
        ],
        '低成本高质量视频生成': [
            'topic:t2v language:Python stars:30..99999',
            'topic:t2v language:C++ stars:30..99999',
            'topic:i2v language:Python stars:30..99999',
            'topic:i2v language:C++ stars:30..99999',
            'topic:video-generation-model language:Python stars:30..99999',
            'topic:video-generation-model language:C++ stars:30..99999',
            'topic:distilled-video-model language:Python stars:30..99999',
            'topic:distilled-video-model language:C++ stars:30..99999',
            'topic:video-benchmark language:Python stars:30..99999',
            'topic:video-benchmark language:C++ stars:30..99999',
            'topic:vbench language:Python stars:30..99999',
            'topic:vbench language:C++ stars:30..99999',
            'topic:video-quality language:Python stars:30..99999',
            'topic:video-quality language:C++ stars:30..99999',
            'topic:video-generation-quality language:Python stars:30..99999',
            'topic:video-generation-quality language:C++ stars:30..99999',
            'topic:local-video-generation language:Python stars:30..99999',
            'topic:local-video-generation language:C++ stars:30..99999',
            'topic:fast-video-generation language:Python stars:30..99999',
            'topic:fast-video-generation language:C++ stars:30..99999',
            'topic:hd-video-generation language:Python stars:30..99999',
            'topic:hd-video-generation language:C++ stars:30..99999',
            'topic:video-generation-ui language:Python stars:30..99999',
            'topic:video-generation-ui language:C++ stars:30..99999',
            'topic:video-generation-cli language:Python stars:30..99999',
            'topic:video-generation-cli language:C++ stars:30..99999',
            'topic:video-generation-server language:Python stars:30..99999',
            'topic:video-generation-server language:C++ stars:30..99999',
            'topic:video-generation-docker language:Python stars:30..99999',
            'topic:video-generation-docker language:C++ stars:30..99999',
            'topic:video-generation-agent language:Python stars:30..99999',
            'topic:video-generation-agent language:C++ stars:30..99999',
            'topic:video-generation-eval language:Python stars:30..99999',
            'topic:video-generation-eval language:C++ stars:30..99999',
            'topic:open-video-model language:Python stars:30..99999',
            'topic:open-video-model language:C++ stars:30..99999',
            'topic:video-model-distillation language:Python stars:30..99999',
            'topic:video-model-distillation language:C++ stars:30..99999',
            'topic:video-generation-local language:Python stars:30..99999',
            'topic:video-generation-local language:C++ stars:30..99999',
            'topic:video-generation-free language:Python stars:30..99999',
            'topic:video-generation-free language:C++ stars:30..99999',
            'topic:cinematic-video-generation language:Python stars:30..99999',
            'topic:cinematic-video-generation language:C++ stars:30..99999',
            'topic:game-video-generation language:Python stars:30..99999',
            'topic:game-video-generation language:C++ stars:30..99999',
            'topic:video-generation-lora language:Python stars:30..99999',
            'topic:video-generation-lora language:C++ stars:30..99999',
            'topic:video-generation-workflow language:Python stars:30..99999',
            'topic:video-generation-workflow language:C++ stars:30..99999',
            'topic:video-generation-4k language:Python stars:30..99999',
            'topic:video-generation-4k language:C++ stars:30..99999',
        ],
        '短视频创作': [
            'topic:short-drama language:Python stars:30..99999',
            'topic:short-drama language:JavaScript stars:30..99999',
            'topic:micro-drama language:Python stars:30..99999',
            'topic:micro-drama language:JavaScript stars:30..99999',
            'topic:mini-drama language:Python stars:30..99999',
            'topic:mini-drama language:JavaScript stars:30..99999',
            'topic:short-film language:Python stars:30..99999',
            'topic:short-film language:JavaScript stars:30..99999',
            'topic:short-video-script language:Python stars:30..99999',
            'topic:short-video-script language:JavaScript stars:30..99999',
            'topic:short-script language:Python stars:30..99999',
            'topic:short-script language:JavaScript stars:30..99999',
            'topic:reels-script language:Python stars:30..99999',
            'topic:reels-script language:JavaScript stars:30..99999',
            'topic:shorts-script language:Python stars:30..99999',
            'topic:shorts-script language:JavaScript stars:30..99999',
            'topic:video-hook language:Python stars:30..99999',
            'topic:video-hook language:JavaScript stars:30..99999',
            'topic:viral-hook language:Python stars:30..99999',
            'topic:viral-hook language:JavaScript stars:30..99999',
            'topic:caption-generator language:Python stars:30..99999',
            'topic:caption-generator language:JavaScript stars:30..99999',
            'topic:hashtag-generator language:Python stars:30..99999',
            'topic:hashtag-generator language:JavaScript stars:30..99999',
            'topic:short-video-batch language:Python stars:30..99999',
            'topic:short-video-batch language:JavaScript stars:30..99999',
            'topic:ai-tiktok language:Python stars:30..99999',
            'topic:ai-tiktok language:JavaScript stars:30..99999',
            'topic:tiktok-ai language:Python stars:30..99999',
            'topic:tiktok-ai language:JavaScript stars:30..99999',
            'topic:youtube-shorts-ai language:Python stars:30..99999',
            'topic:youtube-shorts-ai language:JavaScript stars:30..99999',
            'topic:video-dubbing language:Python stars:30..99999',
            'topic:video-dubbing language:JavaScript stars:30..99999',
            'topic:multi-language-video language:Python stars:30..99999',
            'topic:multi-language-video language:JavaScript stars:30..99999',
            'topic:short-video-translation language:Python stars:30..99999',
            'topic:short-video-translation language:JavaScript stars:30..99999',
            'topic:short-video-analytics language:Python stars:30..99999',
            'topic:short-video-analytics language:JavaScript stars:30..99999',
            'topic:video-b-roll language:Python stars:30..99999',
            'topic:video-b-roll language:JavaScript stars:30..99999',
            'topic:stock-footage language:Python stars:30..99999',
            'topic:stock-footage language:JavaScript stars:30..99999',
            'topic:mobile-video-editing language:Python stars:30..99999',
            'topic:mobile-video-editing language:JavaScript stars:30..99999',
            'topic:short-video-editing language:Python stars:30..99999',
            'topic:short-video-editing language:JavaScript stars:30..99999',
            'topic:short-video-template language:Python stars:30..99999',
            'topic:short-video-template language:JavaScript stars:30..99999',
            'topic:tiktok-shop language:Python stars:30..99999',
            'topic:tiktok-shop language:JavaScript stars:30..99999',
        ],
        '语音克隆': [
            'topic:instant-voice-clone language:Python stars:30..99999',
            'topic:instant-voice-clone language:JavaScript stars:30..99999',
            'topic:voice-cloning-model language:Python stars:30..99999',
            'topic:voice-cloning-model language:JavaScript stars:30..99999',
            'topic:voice-clone-training language:Python stars:30..99999',
            'topic:voice-clone-training language:JavaScript stars:30..99999',
            'topic:voice-training language:Python stars:30..99999',
            'topic:voice-training language:JavaScript stars:30..99999',
            'topic:voice-clone-dataset language:Python stars:30..99999',
            'topic:voice-clone-dataset language:JavaScript stars:30..99999',
            'topic:realtime-voice-clone language:Python stars:30..99999',
            'topic:realtime-voice-clone language:JavaScript stars:30..99999',
            'topic:voice-clone-streaming language:Python stars:30..99999',
            'topic:voice-clone-streaming language:JavaScript stars:30..99999',
            'topic:cross-lingual-tts language:Python stars:30..99999',
            'topic:cross-lingual-tts language:JavaScript stars:30..99999',
            'topic:cross-lingual-voice-clone language:Python stars:30..99999',
            'topic:cross-lingual-voice-clone language:JavaScript stars:30..99999',
            'topic:few-shot-voice language:Python stars:30..99999',
            'topic:few-shot-voice language:JavaScript stars:30..99999',
            'topic:voice-style-transfer language:Python stars:30..99999',
            'topic:voice-style-transfer language:JavaScript stars:30..99999',
            'topic:voice-conversion-model language:Python stars:30..99999',
            'topic:voice-conversion-model language:JavaScript stars:30..99999',
            'topic:voice-conversion-realtime language:Python stars:30..99999',
            'topic:voice-conversion-realtime language:JavaScript stars:30..99999',
            'topic:any-to-any-voice language:Python stars:30..99999',
            'topic:any-to-any-voice language:JavaScript stars:30..99999',
            'topic:voice-anonymization language:Python stars:30..99999',
            'topic:voice-anonymization language:JavaScript stars:30..99999',
            'topic:voice-privacy language:Python stars:30..99999',
            'topic:voice-privacy language:JavaScript stars:30..99999',
            'topic:voice-deepfake language:Python stars:30..99999',
            'topic:voice-deepfake language:JavaScript stars:30..99999',
            'topic:audio-deepfake language:Python stars:30..99999',
            'topic:audio-deepfake language:JavaScript stars:30..99999',
            'topic:audio-deepfake-detection language:Python stars:30..99999',
            'topic:audio-deepfake-detection language:JavaScript stars:30..99999',
            'topic:speaker-encoder language:Python stars:30..99999',
            'topic:speaker-encoder language:JavaScript stars:30..99999',
            'topic:voice-print language:Python stars:30..99999',
            'topic:voice-print language:JavaScript stars:30..99999',
            'topic:voice-identity language:Python stars:30..99999',
            'topic:voice-identity language:JavaScript stars:30..99999',
            'topic:neural-voice-clone language:Python stars:30..99999',
            'topic:neural-voice-clone language:JavaScript stars:30..99999',
            'topic:voice-clone-mcp language:Python stars:30..99999',
            'topic:voice-clone-mcp language:JavaScript stars:30..99999',
            'topic:voice-clone-comfyui language:Python stars:30..99999',
            'topic:voice-clone-comfyui language:JavaScript stars:30..99999',
            'topic:voice-clone-quality language:Python stars:30..99999',
            'topic:voice-clone-quality language:JavaScript stars:30..99999',
        ],
        '电影与影视创作': [
            'topic:novel-view-synthesis language:Python stars:30..99999',
            'topic:novel-view-synthesis language:C++ stars:30..99999',
            'topic:3d-reconstruction language:Python stars:30..99999',
            'topic:3d-reconstruction language:C++ stars:30..99999',
            'topic:radiance-field language:Python stars:30..99999',
            'topic:radiance-field language:C++ stars:30..99999',
            'topic:neural-radiance-field language:Python stars:30..99999',
            'topic:neural-radiance-field language:C++ stars:30..99999',
            'topic:free-viewpoint-video language:Python stars:30..99999',
            'topic:free-viewpoint-video language:C++ stars:30..99999',
            'topic:view-synthesis language:Python stars:30..99999',
            'topic:view-synthesis language:C++ stars:30..99999',
            'topic:neural-fields language:Python stars:30..99999',
            'topic:neural-fields language:C++ stars:30..99999',
            'topic:4d-gaussian-splatting language:Python stars:30..99999',
            'topic:4d-gaussian-splatting language:C++ stars:30..99999',
            'topic:dynamic-scene language:Python stars:30..99999',
            'topic:dynamic-scene language:C++ stars:30..99999',
            'topic:3d-video language:Python stars:30..99999',
            'topic:3d-video language:C++ stars:30..99999',
            'topic:camera-control language:Python stars:30..99999',
            'topic:camera-control language:C++ stars:30..99999',
            'topic:camera-motion language:Python stars:30..99999',
            'topic:camera-motion language:C++ stars:30..99999',
            'topic:animatic language:Python stars:30..99999',
            'topic:animatic language:C++ stars:30..99999',
            'topic:post-production language:Python stars:30..99999',
            'topic:post-production language:C++ stars:30..99999',
            'topic:film-editing language:Python stars:30..99999',
            'topic:film-editing language:C++ stars:30..99999',
            'topic:beat-sheet language:Python stars:30..99999',
            'topic:beat-sheet language:C++ stars:30..99999',
            'topic:ai-screenwriter language:Python stars:30..99999',
            'topic:ai-screenwriter language:C++ stars:30..99999',
            'topic:film-grain language:Python stars:30..99999',
            'topic:film-grain language:C++ stars:30..99999',
            'topic:hdr-video language:Python stars:30..99999',
            'topic:hdr-video language:C++ stars:30..99999',
            'topic:high-dynamic-range language:Python stars:30..99999',
            'topic:high-dynamic-range language:C++ stars:30..99999',
            'topic:depth-estimation language:Python stars:30..99999',
            'topic:depth-estimation language:C++ stars:30..99999',
            'topic:3d-gaussian language:Python stars:30..99999',
            'topic:3d-gaussian language:C++ stars:30..99999',
            'topic:splatting language:Python stars:30..99999',
            'topic:splatting language:C++ stars:30..99999',
            'topic:neural-avatar language:Python stars:30..99999',
            'topic:neural-avatar language:C++ stars:30..99999',
            'topic:digital-avatar language:Python stars:30..99999',
            'topic:digital-avatar language:C++ stars:30..99999',
            'topic:title-sequence language:Python stars:30..99999',
            'topic:title-sequence language:C++ stars:30..99999',
        ],
        '稳定输出策略': [
            'topic:fixed-seed language:Python stars:30..99999',
            'topic:fixed-seed language:JavaScript stars:30..99999',
            'topic:seed-lock language:Python stars:30..99999',
            'topic:seed-lock language:JavaScript stars:30..99999',
            'topic:face-id language:Python stars:30..99999',
            'topic:face-id language:JavaScript stars:30..99999',
            'topic:pulid language:Python stars:30..99999',
            'topic:pulid language:JavaScript stars:30..99999',
            'topic:identity-lock language:Python stars:30..99999',
            'topic:identity-lock language:JavaScript stars:30..99999',
            'topic:style-consistency language:Python stars:30..99999',
            'topic:style-consistency language:JavaScript stars:30..99999',
            'topic:color-consistency language:Python stars:30..99999',
            'topic:color-consistency language:JavaScript stars:30..99999',
            'topic:object-consistency language:Python stars:30..99999',
            'topic:object-consistency language:JavaScript stars:30..99999',
            'topic:scene-consistency language:Python stars:30..99999',
            'topic:scene-consistency language:JavaScript stars:30..99999',
            'topic:prompt-consistency language:Python stars:30..99999',
            'topic:prompt-consistency language:JavaScript stars:30..99999',
            'topic:deterministic-inference language:Python stars:30..99999',
            'topic:deterministic-inference language:JavaScript stars:30..99999',
            'topic:reproducible-pipeline language:Python stars:30..99999',
            'topic:reproducible-pipeline language:JavaScript stars:30..99999',
            'topic:provenance language:Python stars:30..99999',
            'topic:provenance language:JavaScript stars:30..99999',
            'topic:watermark language:Python stars:30..99999',
            'topic:watermark language:JavaScript stars:30..99999',
            'topic:invisible-watermark language:Python stars:30..99999',
            'topic:invisible-watermark language:JavaScript stars:30..99999',
            'topic:ai-watermark language:Python stars:30..99999',
            'topic:ai-watermark language:JavaScript stars:30..99999',
            'topic:c2pa language:Python stars:30..99999',
            'topic:c2pa language:JavaScript stars:30..99999',
            'topic:content-credentials language:Python stars:30..99999',
            'topic:content-credentials language:JavaScript stars:30..99999',
            'topic:stable-generation language:Python stars:30..99999',
            'topic:stable-generation language:JavaScript stars:30..99999',
            'topic:controllability language:Python stars:30..99999',
            'topic:controllability language:JavaScript stars:30..99999',
            'topic:flux-controlnet language:Python stars:30..99999',
            'topic:flux-controlnet language:JavaScript stars:30..99999',
            'topic:controlnet-depth language:Python stars:30..99999',
            'topic:controlnet-depth language:JavaScript stars:30..99999',
            'topic:controlnet-pose language:Python stars:30..99999',
            'topic:controlnet-pose language:JavaScript stars:30..99999',
            'topic:multi-reference language:Python stars:30..99999',
            'topic:multi-reference language:JavaScript stars:30..99999',
            'topic:reference-consistency language:Python stars:30..99999',
            'topic:reference-consistency language:JavaScript stars:30..99999',
            'topic:consistent-avatar language:Python stars:30..99999',
            'topic:consistent-avatar language:JavaScript stars:30..99999',
        ],
    },
    'games': {
        '性能与优化': [
            'topic:mesh-simplification language:C# stars:30..99999',
            'topic:mesh-simplification language:C++ stars:30..99999',
            'topic:mesh-decimation language:C# stars:30..99999',
            'topic:mesh-decimation language:C++ stars:30..99999',
            'topic:auto-lod language:C# stars:30..99999',
            'topic:auto-lod language:C++ stars:30..99999',
            'topic:lightmap language:C# stars:30..99999',
            'topic:lightmap language:C++ stars:30..99999',
            'topic:baked-lighting language:C# stars:30..99999',
            'topic:baked-lighting language:C++ stars:30..99999',
            'topic:global-illumination language:C# stars:30..99999',
            'topic:global-illumination language:C++ stars:30..99999',
            'topic:static-batching language:C# stars:30..99999',
            'topic:static-batching language:C++ stars:30..99999',
            'topic:dynamic-batching language:C# stars:30..99999',
            'topic:dynamic-batching language:C++ stars:30..99999',
            'topic:sprite-atlas language:C# stars:30..99999',
            'topic:sprite-atlas language:C++ stars:30..99999',
            'topic:texture-array language:C# stars:30..99999',
            'topic:texture-array language:C++ stars:30..99999',
            'topic:gpu-profiling language:C# stars:30..99999',
            'topic:gpu-profiling language:C++ stars:30..99999',
            'topic:frame-time language:C# stars:30..99999',
            'topic:frame-time language:C++ stars:30..99999',
            'topic:memory-budget language:C# stars:30..99999',
            'topic:memory-budget language:C++ stars:30..99999',
            'topic:asset-streaming language:C# stars:30..99999',
            'topic:asset-streaming language:C++ stars:30..99999',
            'topic:texture-streaming language:C# stars:30..99999',
            'topic:texture-streaming language:C++ stars:30..99999',
            'topic:level-streaming language:C# stars:30..99999',
            'topic:level-streaming language:C++ stars:30..99999',
            'topic:addressables language:C# stars:30..99999',
            'topic:addressables language:C++ stars:30..99999',
            'topic:shader-cache language:C# stars:30..99999',
            'topic:shader-cache language:C++ stars:30..99999',
            'topic:shader-warmup language:C# stars:30..99999',
            'topic:shader-warmup language:C++ stars:30..99999',
            'topic:forward-plus language:C# stars:30..99999',
            'topic:forward-plus language:C++ stars:30..99999',
            'topic:temporal-upscaling language:C# stars:30..99999',
            'topic:temporal-upscaling language:C++ stars:30..99999',
            'topic:dlss language:C# stars:30..99999',
            'topic:dlss language:C++ stars:30..99999',
            'topic:fsr language:C# stars:30..99999',
            'topic:fsr language:C++ stars:30..99999',
            'topic:anti-aliasing language:C# stars:30..99999',
            'topic:anti-aliasing language:C++ stars:30..99999',
            'topic:dynamic-resolution language:C# stars:30..99999',
            'topic:dynamic-resolution language:C++ stars:30..99999',
            'topic:dots language:C# stars:30..99999',
            'topic:dots language:C++ stars:30..99999',
        ],
        'AI 与游戏开发': [
            'topic:llm-npc language:Python stars:30..99999',
            'topic:llm-npc language:C# stars:30..99999',
            'topic:npc-llm language:Python stars:30..99999',
            'topic:npc-llm language:C# stars:30..99999',
            'topic:npc-memory language:Python stars:30..99999',
            'topic:npc-memory language:C# stars:30..99999',
            'topic:agentic-game language:Python stars:30..99999',
            'topic:agentic-game language:C# stars:30..99999',
            'topic:game-copilot language:Python stars:30..99999',
            'topic:game-copilot language:C# stars:30..99999',
            'topic:ai-game-narrative language:Python stars:30..99999',
            'topic:ai-game-narrative language:C# stars:30..99999',
            'topic:ai-game-art language:Python stars:30..99999',
            'topic:ai-game-art language:C# stars:30..99999',
            'topic:ai-game-audio language:Python stars:30..99999',
            'topic:ai-game-audio language:C# stars:30..99999',
            'topic:ai-game-music language:Python stars:30..99999',
            'topic:ai-game-music language:C# stars:30..99999',
            'topic:ai-game-animation language:Python stars:30..99999',
            'topic:ai-game-animation language:C# stars:30..99999',
            'topic:ai-game-level language:Python stars:30..99999',
            'topic:ai-game-level language:C# stars:30..99999',
            'topic:ai-game-testing language:Python stars:30..99999',
            'topic:ai-game-testing language:C# stars:30..99999',
            'topic:ai-game-balance language:Python stars:30..99999',
            'topic:ai-game-balance language:C# stars:30..99999',
            'topic:ai-game-qa language:Python stars:30..99999',
            'topic:ai-game-qa language:C# stars:30..99999',
            'topic:ai-game-debugging language:Python stars:30..99999',
            'topic:ai-game-debugging language:C# stars:30..99999',
            'topic:game-code-assistant language:Python stars:30..99999',
            'topic:game-code-assistant language:C# stars:30..99999',
            'topic:procedural-animation language:Python stars:30..99999',
            'topic:procedural-animation language:C# stars:30..99999',
            'topic:procedural-audio language:Python stars:30..99999',
            'topic:procedural-audio language:C# stars:30..99999',
            'topic:text-to-3d language:Python stars:30..99999',
            'topic:text-to-3d language:C# stars:30..99999',
            'topic:image-to-3d language:Python stars:30..99999',
            'topic:image-to-3d language:C# stars:30..99999',
            'topic:ai-3d-model language:Python stars:30..99999',
            'topic:ai-3d-model language:C# stars:30..99999',
            'topic:ai-voxel language:Python stars:30..99999',
            'topic:ai-voxel language:C# stars:30..99999',
            'topic:game-world-generation language:Python stars:30..99999',
            'topic:game-world-generation language:C# stars:30..99999',
            'topic:ai-world-generation language:Python stars:30..99999',
            'topic:ai-world-generation language:C# stars:30..99999',
            'topic:generative-game language:Python stars:30..99999',
            'topic:generative-game language:C# stars:30..99999',
            'topic:game-asset-pipeline language:Python stars:30..99999',
            'topic:game-asset-pipeline language:C# stars:30..99999',
        ],
    },
}
for _module, _groups in ROUND135_QUERIES.items():
    for _name, _queries in _groups.items():
        _spec = MODULES.get(_module, {}).get(_name)
        if not _spec:
            continue
        _existing = set(_spec['queries'])
        for _q in _queries:
            if _q not in _existing:
                _spec['queries'].append(_q)
                _existing.add(_q)

# ── 运行入口放在文件末尾 ──────────────────────────────────────
# 之前 `if __name__ == '__main__'` 写在第 116/117 轮检索式定义之前：
# 脚本模式下 main() 跑完就 SystemExit，后面两轮新加的 203 条检索式
# 根本没进 MODULES（脚本模式 977 条 vs 导入模式 1180 条），
# 也就是说那两轮的检索面一直是死的。入口移到文件末尾才对。
if __name__ == '__main__':
    raise SystemExit(main())
