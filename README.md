<p align="center">
  <img src="assets/icon.svg" alt="他山之石" width="96" height="96" />
</p>

<h1 align="center">他山之石，可以攻玉</h1>

<p align="center">
  开发者、开源作品、Agent 专题、AIGC、游戏开发与实测信源的纯静态收藏册与公开只读 MCP 服务。
</p>

<p align="center">
  <a href="https://idea.thomasthzh.top/">在线站点</a> ·
  <a href="https://idea.thomasthzh.top/.well-known/mcp.json">公开 MCP 服务发现</a> ·
  <a href="#快速开始">本地构建</a> ·
  <a href="#mcp-接入">Agent MCP 接入</a>
</p>

<p align="center">
  <img src="assets/social-preview.png" alt="他山之石预览图" width="760" />
</p>

---

## 简介

**「他山之石」**（[`idea.thomasthzh.top`](https://idea.thomasthzh.top/)）是一份持续迭代的纯静态技术与创意资料册：

- **纯静态、零追踪、零外部字体**：无账号体系、无统计脚本，所有收藏仅保存在访客浏览器本地（支持 Netscape HTML 书签导入导出）。
- **按栏目分片加载 + 单文件离线版**：在线版按 15 个公开栏目按需拉取 JSON 分片；构建脚本同时支持把整套样式、脚本、图标与全量目录折叠为一份可独立双击打开的单文件离线收藏册。
- **内置标准只读 MCP 服务**：零外部依赖（纯 Python 标准库），支持 Streamable HTTP 与 `stdio` 两种传输方式，让 AI Agent 直接检索全部 15 个公开栏目。
- **完整图标套件**：内置朱红石刻印章矢量图标（`icon.svg`、`favicon.svg`）、高分 PNG（`icon-512.png`、`apple-touch-icon.png`）、多分辨率 `favicon.ico` 与分享预览图 `social-preview.png`。

> 说明：本仓库仅包含「他山之石」公开收藏册、图标资产、采集/构建流水线与公开只读 MCP 服务，不包含任何私人笔记或私域后端代码。

---

## 当前收录概览（第 138 轮 · 2026-12-04）

| 编号 | 栏目 | 收录数量 | 说明 |
| --- | --- | ---: | --- |
| `01` | 开发者 (`authors`) | **6,368** | 独立开发者、创作者与技术工作室（含 681 位 B 站作者） |
| `02` | 作品与仓库 (`software`) | **33,265** | 独立产品、实用工具与开源项目总索引（22,357 项已核实开源，累计星标 1.30 亿+） |
| `03` | Agent 专题 (`agents`) | **2,685** | AI Agent 执行框架、创作工作室与自动化平台 |
| `04` | 学习资料 (`learning`) | **3,520** | 计算机体系结构、网络协议、安全攻防、系统内核与工程指南 |
| `05` | 小黑盒来源 (`xhh`) | **414** | 社区精选与实访核验的开源项目 |
| `06` | 信息差平准 (`signals`) | **397** | 实测更新频率的 AI 日报、官方发布源、价格雷达与社区热榜（220 个含订阅源） |
| `07` | UI 与动效学习 (`ui-motion`) | **740** | 动效引擎、无样式组件、微交互范本与设计系统 |
| `08` | 成熟网站设计案例 (`web-cases`) | **986** | 现代官网、SaaS 控制台、AI 网关与商业模式拆解 |
| `09` | 网络安全与运维 (`secops`) | **865** | WAF、Bot 流量识别、可观测性、安全审计与零信任运维 |
| `10` | Awesome 精选 (`awesome`) | **799** | 高信噪比、持续维护的精选主题清单 |
| `11` | 成熟软件设计 (`software-craft`) | **727** | 桌面/移动/跨端旗舰软件的 UI、功能与前后端解剖 |
| `12` | 炫酷嘉豪交互设计 (`jiahao-craft`) | **930** | WebGL/Shader 渲染、物理微交互、创意官网与音画实验 |
| `13` | AIGC 创作 (`aigc`) | **9,621** | AI 图像/视频生成、剪辑转写、语音合成克隆与成本平衡 |
| `14` | 游戏开发 (`games`) | **4,528** | 游戏引擎、像素与美术资产、玩法关卡、模组与性能优化 |
| `15` | 竞品网站 (`competitors`) | **57** | 同类工具目录、产品发现与设计灵感站点观察 |

---

## 目录结构

```text
tashan-zhishi/
├── assets/                     # 完整图标套件（SVG / PNG / ICO / Social Preview）
│   ├── icon.svg
│   ├── favicon.svg
│   ├── icon-512.png
│   ├── apple-touch-icon.png
│   ├── favicon.ico
│   └── social-preview.png
├── src/                        # 纯前端源码（无构建框架依赖）
│   ├── index.html
│   ├── style.css
│   ├── review.css
│   ├── core.js                 # 纯逻辑契约：路由、筛选、检索、本地收藏
│   └── app.js                  # 视图渲染、按需分片加载、命令板 (⌘K)、导入导出
├── data/                       # 公开目录本体（按栏目拆分为 15 个分片，单文件均 < 20 MB）
│   ├── meta.json               # 元数据、轮次与全站统计
│   └── shards/                 # 15 个公开栏目分片 JSON
├── build/
│   ├── build.py                # 校验星标一致性，产出在线分片版、图标、离线单文件与严格 CSP
│   └── serve_with_csp.py       # 本地按产物真实 CSP 头启动调试服务
├── mcp/
│   └── idea_mcp_server.py      # 公开只读 MCP 服务端（支持 Streamable HTTP 与 stdio）
├── collect/                    # 公开采集、星标同步与分类合并脚本（仅读环境变量 GITHUB_TOKEN）
└── .github/workflows/pages.yml # GitHub Pages 自动构建工作流
```

---

## 快速开始

需要 **Python 3.10+**，无第三方依赖。

### 1. 构建完整站点（含在线分片版 + 离线单文件版）

```bash
python build/build.py --no-tar
```

若仅需在线分片版（更快，适合静态托管 / GitHub Pages）：

```bash
python build/build.py --no-tar --no-offline
```

### 2. 本地按真实 CSP 预览

```bash
python build/serve_with_csp.py dist 8789
```

浏览器打开 `http://127.0.0.1:8789/` 即可使用（含全局检索 `⌘K` / `/`、密集索引与 Bento 展柜切换、纸/墨主题与本地收藏导入导出）。

---

## MCP 接入

### 方式一：直连线上只读 MCP（Streamable HTTP）

在支持 MCP 的客户端（Claude Desktop、Cursor、Codex 等）配置：

```json
{
  "mcpServers": {
    "idea-thomasthzh": {
      "url": "https://idea.thomasthzh.top/mcp"
    }
  }
}
```

### 方式二：从本仓库本地运行（支持 `stdio` 与 HTTP）

`mcp/idea_mcp_server.py` 自动读取本仓库 `data/meta.json` 与 `data/shards/*.json`，无需额外依赖：

```bash
# Stdio 模式（可直接配置到本机 MCP 客户端）
python mcp/idea_mcp_server.py --stdio

# 本地 Streamable HTTP 模式
python mcp/idea_mcp_server.py --host 127.0.0.1 --port 18760
```

内置 5 个只读 Tools：`get_catalog_overview`、`search_catalog`、`get_item_detail`、`list_module_filters`、`get_latest_additions`，以及 `idea://overview`、`idea://module/{view}`、`idea://item/{id}` 三类 Resources。

---

## 许可协议

- 本仓库的网站前端、构建脚本、MCP 服务端与图标资产采用 [MIT License](LICENSE) 开源。
- 收藏册中收录的第三方开发者作品、仓库与文档的著作权与开源许可均归其各自原作者所有，以各条目所附来源与原文许可为准。
