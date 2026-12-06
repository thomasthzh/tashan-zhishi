/* 他山之石 · 收藏册 — 界面层 (ArchiveDesign + Bento/Index + ⌘K 命令板)
   在线版与单文件版共用这一份代码；严格遵守 CSP 零内联样式、零 CSSOM style 属性赋值。 */
(function () {
'use strict';

const C = window.DirectoryCore, data = window.CATALOG;
const $ = s => document.querySelector(s), E = C.escapeHTML;
/* 数据按栏目分片存放：索引里只有计数与元数据，切到哪一栏才把那一栏的分片拉回来。
   离线单文件版把整份目录内联在 catalog-data.js 里，没有分片清单，直接当全量用。 */
const shardManifest = data.shards || null;
const shardLoaded = new Set();
const shardPending = new Map();
let signals = data.signals || [];
let competitors = data.competitors || [];
let all = [], byId = new Map(), byURL = new Map(), index = new Map();
function reindex() {
  all = [...(data.authors || []), ...(data.software || []), ...signals, ...competitors];
  byId = new Map(all.map(x => [x.id, x]));
  byURL = new Map((data.software || []).map(x => [C.safeURL(x.url), x]));
  for (const s of [...signals, ...competitors]) { const u = C.safeURL(s.url); if (u && !byURL.has(u)) byURL.set(u, s); }
  index = new Map(all.map(x => [x.id, C.searchText(x)]));
}
reindex();

let storage;
try { storage = window.localStorage; }
catch { storage = { getItem() { throw Error('UNAVAILABLE'); } }; }

const favorites = new C.Favorites(storage, all);

/* ---- 栏目分片加载 ---- */
function mergeCatalog(kind, rows) {
  if (!rows || !rows.length) return;
  const current = data[kind] || (data[kind] = []);
  const map = new Map(current.map(x => [x.id, x]));
  for (const x of rows) map.set(x.id, x);
  data[kind] = [...map.values()];
  if (kind === 'signals') signals = data.signals;
  if (kind === 'competitors') competitors = data.competitors;
}
function shardFiles(view) {
  if (!shardManifest) return [];
  return shardManifest.views[view] || [];
}
function missingShards(view) {
  return shardFiles(view).filter(name => !shardLoaded.has(name));
}
async function loadShard(name) {
  if (shardLoaded.has(name)) return;
  if (shardPending.has(name)) return shardPending.get(name);
  const url = shardManifest.files[name];
  const task = (async () => {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) throw new Error(url + ' → HTTP ' + res.status);
    const payload = await res.json();
    mergeCatalog('authors', payload.authors);
    mergeCatalog('software', payload.software);
    mergeCatalog('signals', payload.signals);
    mergeCatalog('competitors', payload.competitors);
    shardLoaded.add(name);
    reindex();
    // 老收藏（builders-saved-v1）按条目 id 迁移，条目到齐后重读一次。
    favorites.items = new Map(all.map(x => [x.id, x]));
    favorites.read();
  })();
  shardPending.set(name, task);
  try { await task; } finally { shardPending.delete(name); }
}
async function ensureView(view) {
  const files = missingShards(view);
  if (!files.length) return;
  await Promise.all(files.map(loadShard));
}
async function fullCatalog() {
  // 在线版目录按分片存放，要整份导出得回源取 catalog.json；离线版整份已内联。
  if (!shardManifest) return data;
  try {
    const res = await fetch('catalog.json', { cache: 'no-cache' });
    if (res.ok) return await res.json();
  } catch { /* 离线单文件版没有 catalog.json，回落到已加载的分片 */ }
  return data;
}
const pageSize = 40;
const reduce = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
const colorSchemeDark = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : { matches: false };
const overlay = window.matchMedia ? window.matchMedia('(max-width: 1180px)') : { matches: false };
const EASE = 'cubic-bezier(.22,.61,.36,1)';
const EASE_SPRING = 'cubic-bezier(.3,1.4,.6,1)';

const THEME_KEY = 'thzh-archive-theme-v1';
const LAYOUT_KEY = 'thzh-public-layout-v1';

let state = C.parseRoute(location.hash);
let renderedBase = '', renderedDetail = '', composing = false, lastView = '';
let searchTimer, toastTimer, positionTimer, layoutTimer;
let publicLayout = 'index';

const dialog = $('#detail-dialog');
const cmdDialog = $('#cmd-dialog');
const scrim = $('#scrim');
const card = $('#inspector');

const EMPTY_CARD =
  '<div class="card-empty"><p class="head-label">CATALOGUE CARD</p>' +
  '<h3>选一条，看看它从哪来</h3>' +
  '<p>每一条都记着来源、许可与核查日期。点开就能看到它凭什么被收进来。</p></div>';

/* ==========================================================================
   共享主题系统 (Light / Dark / Auto)
   ========================================================================== */

const themeListeners = new Set();

function resolveTheme(mode) {
  if (mode === 'dark') return 'dark';
  if (mode === 'light') return 'light';
  return colorSchemeDark.matches ? 'dark' : 'light';
}

function getThemeMode() {
  try {
    const saved = storage.getItem(THEME_KEY);
    if (saved === 'light' || saved === 'dark' || saved === 'auto') return saved;
  } catch { /* ignore */ }
  return 'auto';
}

function applyTheme(mode, persist = false) {
  const valid = ['light', 'dark', 'auto'].includes(mode) ? mode : 'auto';
  const resolved = resolveTheme(valid);
  document.documentElement.classList.add('is-theme-switching');
  document.documentElement.dataset.theme = valid;
  document.documentElement.dataset.resolvedTheme = resolved;
  void document.documentElement.offsetHeight;
  requestAnimationFrame(() => {
    document.documentElement.classList.remove('is-theme-switching');
  });
  const meta = $('#meta-theme-color');
  if (meta) meta.setAttribute('content', resolved === 'dark' ? '#191919' : '#F4F3EF');
  document.querySelectorAll('[data-theme-set]').forEach(btn => {
    btn.setAttribute('aria-pressed', String(btn.dataset.themeSet === valid));
  });
  if (persist) {
    try { storage.setItem(THEME_KEY, valid); } catch { /* ignore */ }
  }
  themeListeners.forEach(fn => {
    try { fn(resolved === 'dark', valid); } catch { /* ignore */ }
  });
}

if (typeof colorSchemeDark.addEventListener === 'function') {
  colorSchemeDark.addEventListener('change', () => {
    if (getThemeMode() === 'auto') applyTheme('auto', false);
  });
}

window.ArchiveTheme = {
  get: getThemeMode,
  set(mode) { applyTheme(mode, true); },
  isDark() { return document.documentElement.dataset.resolvedTheme === 'dark'; },
  subscribe(fn) {
    themeListeners.add(fn);
    return () => themeListeners.delete(fn);
  },
};

applyTheme(getThemeMode(), false);

/* ==========================================================================
   Native <dialog closedby="any"> 指针点击矩形外部降级兼容 (绝不阻断 Esc)
   ========================================================================== */

function installDialogLightDismiss(dlg) {
  if (!dlg) return;
  let downOutside = false;
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    dlg.addEventListener('pointerdown', e => {
      if (e.target !== dlg) { downOutside = false; return; }
      const r = dlg.getBoundingClientRect();
      downOutside = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    });
    dlg.addEventListener('pointerup', e => {
      if (!downOutside || e.target !== dlg) return;
      const r = dlg.getBoundingClientRect();
      const outside = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      downOutside = false;
      if (outside && dlg.open) dlg.close('backdrop');
    });
  }
}

installDialogLightDismiss(dialog);
installDialogLightDismiss(cmdDialog);

/* ==========================================================================
   动效基元
   ========================================================================== */

function still() { return !reduce.matches && typeof Element.prototype.animate === 'function'; }

function play(node, frames, options) {
  if (!still() || !node) return null;
  try { return node.animate(frames, options); } catch { return null; }
}

function countTo(node, value) {
  const target = Number(value) || 0;
  if (!node) return;
  const from = Number(node.textContent) || 0;
  if (!still() || from === target) { node.textContent = String(target); return; }
  const start = performance.now(), duration = 480;
  const step = now => {
    const t = Math.min(1, (now - start) / duration);
    node.textContent = String(Math.round(from + (target - from) * (1 - Math.pow(1 - t, 3))));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* ==========================================================================
   视图文案与 Bento/Index 切换
   ========================================================================== */

function initLayoutMode() {
  try {
    const saved = storage.getItem(LAYOUT_KEY);
    if (saved === 'bento' || saved === 'index') publicLayout = saved;
  } catch { /* ignore */ }
  applyPublicLayout(publicLayout, false);
}

function applyPublicLayout(mode, persist = true) {
  publicLayout = mode === 'bento' ? 'bento' : 'index';
  const list = $('#results');
  if (list) list.dataset.layout = publicLayout;
  document.querySelectorAll('[data-layout-opt]').forEach(btn => {
    btn.setAttribute('aria-pressed', String(btn.dataset.layoutOpt === publicLayout));
  });
  if (persist) {
    try { storage.setItem(LAYOUT_KEY, publicLayout); } catch { /* ignore */ }
  }
}

const labels = {
  authors: ['01 / PEOPLE', '发现开发者', '从作品，认识创造它的人。'],
  software: ['02 / WORKS', '值得研究的作品', '找到可用的产品，也找到可借鉴的实现。'],
  agents: ['03 / AGENTS', '把任务交给 Agent', '关注实际执行方式，保留能力与边界。'],
  learning: ['04 / LEARNING', '深入学习资料', '体系化的技术学习路径：从网络协议到体系结构与软件工程。'],
  xhh: ['05 / SOURCES', '小黑盒来源', '从小黑盒的收藏与关注里，捡回值得看的开源项目。'],
  signals: ['06 / SIGNALS', '信息差平准', '高频更新的 AI 资讯源；每条都实测过更新节奏。'],
  'ui-motion': ['07 / UI & MOTION', 'UI 与动效学习', '从动效引擎、无障碍组件到交互范本拆解，把好手感沉淀成工程能力。'],
  'web-cases': ['08 / WEB & BUSINESS', '成熟网站设计案例', '全球一流现代前端、SaaS 管理台、AI 中转网关与成熟商业产品的全维度设计及经营模式拆解。'],
  secops: ['09 / SECOPS & OPS', '网络安全与运维', 'WAF 防护、Bot/爬虫流量识别、可观测监控、安全审计与服务器运维面板精选。'],
  awesome: ['10 / AWESOME LISTS', 'Awesome 精选清单', '全球社区人工审核、持续维护的高质量 Awesome 知识图谱与技术生态索引（含 Zig、Rust、AI、前端、运维与独立开发）。'],
  'software-craft': ['11 / SOFTWARE CRAFT', '成熟软件设计', '深度解剖全球桌面端、移动端与跨端旗舰软件的 UI、设计哲学、功能闭环、管理体系与前后端架构。'],
  'jiahao-craft': ['12 / JIAHAO INTERACTION', '炫酷嘉豪交互设计', '高并发搜罗全球最炫酷的前端渲染、WebGL/WebGPU Shader、微交互物理引擎、标杆创意官网与音画空间实验。'],
  aigc: ['13 / AIGC STUDIO', 'AIGC 创作', 'AI 图片、短视频、电影、字幕、剪辑、配音、语音克隆与图生视频；按创作环节分门别类，附实测星标与成本视角。'],
  games: ['14 / GAME CRAFT', '游戏开发', '引擎与工具、教程路线、美术资产、玩法关卡、模组插件、性能优化与发行商业化。'],
  competitors: ['15 / COMPETITORS', '竞品网站', '与本站争夺同一批「想发现好作品」的站点；每条都记着实访到哪一步。'],
  favorites: ['16 / YOUR CHOICES', '我的收藏', '你的认可，留给下一次灵感。']
};

function isAuthor(x) { return x?.id?.startsWith('author-'); }
function isSignal(x) { return x?.id?.startsWith('signal-'); }
function isCompetitor(x) { return x?.id?.startsWith('competitor-'); }
/* ⌘K 与跨栏目跳转共用：一条资料归到哪一栏、那一栏的标签叫什么。 */
function viewOf(x) {
  if (isCompetitor(x)) return 'competitors';
  if (isAuthor(x)) return 'authors';
  if (isSignal(x)) return 'signals';
  if (x.jiahao_craft_profile) return 'jiahao-craft';
  if (x.learning_profile) return 'learning';
  if (x.software_craft_profile) return 'software-craft';
  if (x.awesome_profile) return 'awesome';
  if (x.secops_profile) return 'secops';
  if (x.web_case_profile) return 'web-cases';
  if (x.ui_motion_profile) return 'ui-motion';
  if (x.agent_profile) return 'agents';
  return 'software';
}
const VIEW_TAGS = {
  authors: 'PEOPLE', signals: 'SIGNAL', competitors: 'COMPETITOR',
  'jiahao-craft': 'JIAHAO', learning: 'LEARNING', 'software-craft': 'SOFTWARE',
  awesome: 'AWESOME', secops: 'SECOPS', 'web-cases': 'WEB·CASE',
  'ui-motion': 'UI·MOTION', agents: 'AGENT', software: 'WORKS'
};
function tagOf(x) { return VIEW_TAGS[viewOf(x)] || 'WORKS'; }
function formatStars(n) {
  const v = Number(n) || 0;
  if (v >= 1000000) return (v / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
  if (v >= 1000) return (v / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
  return String(v);
}
function isSignal(x) { return x?.id?.startsWith('signal-'); }

function external(url, label, cls = '') {
  const u = C.safeURL(url);
  return u ? `<a href="${E(u)}" target="_blank" rel="noopener noreferrer"${cls ? ` class="${cls}"` : ''}>${E(label)}</a>` : '';
}

function saveButton(x, link = false) {
  const f = C.record({ ...x, kind: x.kind || (isAuthor(x) ? 'authors' : ((isSignal(x) || isCompetitor(x)) ? 'links' : 'software')) });
  if (!f) return '';
  const yes = favorites.saved.has(f.url);
  if (link) {
    return `<button type="button" class="link-save${yes ? ' saved' : ''}" data-save-url="${E(f.url)}" data-save-name="${E(f.name)}" data-save-kind="${f.kind}" data-save-description="${E(f.description)}" aria-label="${yes ? '取消收藏' : '收藏'} ${E(f.name)}" aria-pressed="${yes}">${yes ? '已收藏' : '收藏'}</button>`;
  }
  return `<button type="button" class="seal-toggle${yes ? ' saved' : ''}" data-save-url="${E(f.url)}" data-save-name="${E(f.name)}" data-save-kind="${f.kind}" data-save-description="${E(f.description)}" aria-label="${yes ? '取消收藏' : '收藏'} ${E(f.name)}" aria-pressed="${yes}">${yes ? '★' : '☆'}</button>`;
}

function link(url, label, owner = '') {
  const u = C.safeURL(url);
  if (!u) return '';
  return `<span class="bookmark-link">${external(u, label)}${saveButton({ url: u, name: owner ? owner + ' · ' + label : label, kind: 'links', description: owner ? '收录于：' + owner : '' }, true)}</span>`;
}

function shortLicense(value) {
  const s = String(value || '').split(/[（(]/)[0].trim();
  if (!s) return '';
  return s.length > 14 ? s.slice(0, 13) + '…' : s;
}

/* ==========================================================================
   索引条目（同时承载 Dense Index 行与 Bento Spotlight 卡片）
   ========================================================================== */

function catalogueNo(item) {
  const m = String(item.id || '').match(/(\d+)$/);
  const prefix = isAuthor(item) ? 'P' : (isSignal(item) ? 'S' : (isCompetitor(item) ? 'C' : 'W'));
  return m ? `${prefix}-${m[1].padStart(4, '0')}` : '····';
}

function signalRow(item) {
  const url = C.safeURL(item.url) || '#';
  const who = C.hostname(item.url);
  const desc = String(item.description || item.note || '').trim();
  const flags = [];
  if (item.cadence) flags.push('<em data-tone="signal">' + E(item.cadence) + '</em>');
  if (item.language) flags.push('<em>' + E(item.language) + '</em>');
  if (item.measure_method === 'manual') flags.push('<em>人工核对</em>');
  else if (item.measure_method === 'rss' && item.items_7d != null) flags.push('<em>近 7 天 ' + E(item.items_7d) + ' 条</em>');
  else if (item.active_days_30d != null) flags.push('<em>30 天内 ' + E(item.active_days_30d) + ' 天有更新</em>');
  const current = state.detail === item.id ? ' aria-current="true"' : '';
  return '<li class="entry" data-id="' + E(item.id) + '"' + current + '>' +
    '<span class="entry-no">' + catalogueNo(item) + '</span>' +
    '<span class="entry-body">' +
      '<span class="entry-name"><a href="' + E(url) + '" target="_blank" rel="noopener noreferrer">' + mark(item.name, terms()) + '<i class="entry-out" aria-hidden="true">↗</i></a></span>' +
      '<span class="entry-meta">' +
        (who ? '<span class="who">' + E(who) + '</span><i class="leader"></i>' : '') +
        (item.kind ? '<span class="topic">' + E(item.kind) + '</span>' : '') +
      '</span>' +
      (desc ? '<p class="entry-desc">' + E(desc) + '</p>' : '') +
    '</span>' +
    '<span class="entry-flags">' + flags.join('') + '</span>' +
    '<span class="entry-actions">' + saveButton(item) +
      '<button type="button" class="entry-detail" data-detail="' + E(item.id) + '">详情 →</button>' +
    '</span>' +
  '</li>';
}

function competitorRow(item) {
  const url = C.safeURL(item.url) || '#';
  const who = C.hostname(item.url);
  const desc = String(item.what || '').trim();
  const flags = [];
  if (item.status && item.status !== '在营') flags.push('<em data-tone="fresh">' + E(item.status) + '</em>');
  if (item.already_in_catalog) flags.push('<em data-tone="open">本站已收录</em>');
  if (item.verified_level) flags.push('<em>' + E(item.verified_level) + '</em>');
  if (item.language) flags.push('<em>' + E(item.language) + '</em>');
  const current = state.detail === item.id ? ' aria-current="true"' : '';
  return '<li class="entry" data-id="' + E(item.id) + '"' + current + '>' +
    '<span class="entry-no">' + catalogueNo(item) + '</span>' +
    '<span class="entry-body">' +
      '<span class="entry-name"><a href="' + E(url) + '" target="_blank" rel="noopener noreferrer">' + mark(item.name, terms()) + '<i class="entry-out" aria-hidden="true">↗</i></a></span>' +
      '<span class="entry-meta">' +
        (who ? '<span class="who">' + E(who) + '</span><i class="leader"></i>' : '') +
        (item.kind ? '<span class="topic">' + E(item.kind) + '</span>' : '') +
      '</span>' +
      (desc ? '<p class="entry-desc">' + E(desc) + '</p>' : '') +
    '</span>' +
    '<span class="entry-flags">' + flags.join('') + '</span>' +
    '<span class="entry-actions">' + saveButton(item) +
      '<button type="button" class="entry-detail" data-detail="' + E(item.id) + '">详情 →</button>' +
    '</span>' +
  '</li>';
}

function entryRow(item) {
  if (isSignal(item)) return signalRow(item);
  if (isCompetitor(item)) return competitorRow(item);
  const author = isAuthor(item);
  const url = C.safeURL(item.url) || '#';
  const who = author ? C.hostname(item.url) : (item.author || C.hostname(item.url));
  const topic = author ? (item.fit || item.category || '') : (item.category || '');
  const desc = String(item.description || item.reason || item.ai_evidence || '').trim();
  const flags = [];

  if (author) {
    if (item.ai) flags.push('<em data-tone="open">AI 实践</em>');
    if (item.bilibili_url) flags.push('<em>B 站</em>');
  } else {
    if (state.view === 'ui-motion' && item.ui_motion_profile) {
      flags.push(`<em>${E(item.ui_motion_profile.kind)}</em>`);
      if (item.ui_motion_profile.fit === '优先精读') flags.push('<em data-tone="open">优先精读</em>');
    } else if (state.view === 'web-cases' && item.web_case_profile) {
      flags.push(`<em>${E(item.web_case_profile.kind)}</em>`);
      if (item.web_case_profile.fit === '标杆必读') flags.push('<em data-tone="open">标杆必读</em>');
    } else if (state.view === 'secops' && item.secops_profile) {
      flags.push(`<em>${E(item.secops_profile.kind)}</em>`);
      if (item.secops_profile.fit === '标杆必读') flags.push('<em data-tone="open">标杆必读</em>');
    } else if (state.view === 'awesome' && item.awesome_profile) {
      flags.push(`<em>${E(item.awesome_profile.group)}</em>`);
      if (item.awesome_profile.fit === '镇馆必藏') flags.push('<em data-tone="open">镇馆必藏</em>');
    } else if (state.view === 'software-craft' && item.software_craft_profile) {
      flags.push(`<em>${E(item.software_craft_profile.platform || item.software_craft_profile.group)}</em>`);
      if (item.software_craft_profile.fit === '殿堂标杆') flags.push('<em data-tone="open">殿堂标杆</em>');
    } else if (state.view === 'aigc' && item.aigc_profile) {
      flags.push(`<em>${E(item.aigc_profile.kind)}</em>`);
      if (item.aigc_profile.fit === '优先看') flags.push('<em data-tone="open">优先看</em>');
    } else if (state.view === 'games' && item.game_profile) {
      flags.push(`<em>${E(item.game_profile.kind)}</em>`);
      if (item.game_profile.fit === '优先看') flags.push('<em data-tone="open">优先看</em>');
    } else if (state.view === 'jiahao-craft' && item.jiahao_craft_profile) {
      flags.push(`<em>${E(item.jiahao_craft_profile.group)}</em>`);
      if (item.jiahao_craft_profile.fit === '嘉豪必看') flags.push('<em data-tone="open">嘉豪必看</em>');
    } else {
      const lic = shortLicense(item.license);
      if (lic) flags.push(`<em>${E(lic)}</em>`);
      if (item.openness === '开源') flags.push('<em data-tone="open">开源</em>');
      if (item.vibe_coded) flags.push('<em data-tone="vibe">Vibe</em>');
      if (item.learning_profile) flags.push('<em data-tone="open">学习资料</em>');
    }
  }
  if (item.round === data.latest_round || item.updated_round === data.latest_round) {
    flags.push('<em data-tone="fresh">本轮新增</em>');
  }

  const current = state.detail === item.id ? ' aria-current="true"' : '';
  return `<li class="entry" data-id="${E(item.id)}"${current}>` +
    `<span class="entry-no">${catalogueNo(item)}</span>` +
    `<span class="entry-body">` +
      `<span class="entry-name"><a href="${E(url)}" target="_blank" rel="noopener noreferrer">${mark(item.name, terms())}<i class="entry-out" aria-hidden="true">↗</i></a></span>` +
      `<span class="entry-meta">` +
        (who ? `<span class="who">${E(who)}</span>` : '') +
        (who && topic ? '<i class="leader"></i>' : '') +
        (topic ? `<span class="topic">${E(topic)}</span>` : '') +
        (!author && item.stars ? `<i class="leader"></i><span class="entry-stars" title="GitHub ${Number(item.stars).toLocaleString('en-US')} stars">★ ${E(formatStars(item.stars))}</span>` : '') +
      `</span>` +
      (desc ? `<p class="entry-desc">${E(desc)}</p>` : '') +
    `</span>` +
    `<span class="entry-flags">${flags.join('')}</span>` +
    `<span class="entry-actions">` +
      saveButton(item) +
      `<button type="button" class="entry-detail" data-detail="${E(item.id)}">详情 →</button>` +
    `</span>` +
  `</li>`;
}

function terms() {
  return String(state.query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
}

function mark(text, words) {
  let html = E(text);
  if (!words.length) return html;
  const pattern = words
    .map(w => E(w).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .filter(Boolean)
    .join('|');
  if (!pattern) return html;
  try {
    html = html.replace(new RegExp(pattern, 'gi'), hit => '<mark>' + hit + '</mark>');
  } catch { /* ignore invalid regex */ }
  return html;
}

/* ==========================================================================
   目录主体 & 滚动进度（纯 WAAPI / <progress>，零 CSSOM style 属性赋值）
   ========================================================================== */

function syncSaved() {
  document.querySelectorAll('[data-save-url]').forEach(b => {
    const yes = favorites.saved.has(b.dataset.saveUrl);
    const isLink = b.classList.contains('link-save');
    b.classList.toggle('saved', yes);
    b.setAttribute('aria-pressed', String(yes));
    b.setAttribute('aria-label', (yes ? '取消收藏' : '收藏') + ' ' + b.dataset.saveName);
    if (isLink) b.textContent = yes ? '已收藏' : '收藏';
    else b.textContent = yes ? '★' : '☆';
  });

  countTo($('#nav-favorites-count'), favorites.saved.size);

  const exportButton = $('#export-favorites');
  if (exportButton) {
    exportButton.textContent = favorites.saved.size ? `导出收藏 · ${favorites.saved.size}` : '导出收藏';
    exportButton.disabled = !favorites.saved.size;
  }

  const warning = favorites.unavailable;
  const status = $('#storage-status');
  if (status) {
    status.hidden = !(warning || state.view === 'favorites');
    status.classList.toggle('warning', warning);
    status.textContent = warning
      ? '当前浏览器不能长期保存收藏。请在关闭前导出收藏文件，下次导入恢复。'
      : '收藏保存在当前浏览器。换域名、设备或离线版本前，先导出，再在新入口导入；只保留你明确收藏的链接。';
  }
}

function hero() {
  let title = '他山之石，<br><em>可以攻玉。</em>';
  let intro = '从值得关注的人出发，发现他们真正做出来的东西。\n沿着来源探索，把认可的入口留给下一次灵感。';

  if (state.view === 'software') {
    title = '好作品，<br><em>值得细看。</em>';
    intro = '独立产品、实用程序与开源仓库。\n从一个好点子，走向可借鉴的实现。';
  }
  if (state.view === 'agents') {
    title = '交给 Agent，<br><em>让想法成形。</em>';
    intro = '用目标和工具定义任务，让 Agent 选择执行路径。\n从创作工作室到影像生成，按真实能力继续探索。';
    if (state.filter === 'studio') {
      title = '从一句想法，<br><em>到创作现场。</em>';
      intro = '以 MiniMax Design 为参照的 Agent 创作工作室。\n拆任务、调工具、管理画布与资产，逐一看清相近点与差异。';
    }
    if (state.filter === 'media') {
      title = '让 Agent，<br><em>完成影像创作。</em>';
      intro = '从简报与分镜，到 AI 图片与视频。\n核对生成方式、人工介入与使用边界。';
    }
  }
  if (state.view === 'signals') {
    title = '信息差，<br><em>在这里平准。</em>';
    intro = '高频更新的 AI 资讯站、价格情报与发布追踪。\n每条都实测过更新节奏，按最近活跃排序。';
  }
  if (state.view === 'learning') {
    title = '沉下去，<br><em>再深一层。</em>';
    intro = '体系化的技术学习资料：计算机体系结构、网络协议、软件工程与安全攻防。\n从入门读本到深入源码，跟着走一遍。';
  }
  if (state.view === 'xhh') {
    title = '从收藏里，<br><em>捡回好项目。</em>';
    intro = '小黑盒的收藏帖与关注博主的 GitHub 推荐。\n顺着帖子链接，回到那些真正值得看的开源项目。';
  }
  if (state.view === 'ui-motion') {
    title = '交互与动效，<br><em>值得拆开细看。</em>';
    intro = '收录动效引擎、无样式组件源码、交互范本、系统课程与设计工具。\n先看真实手感，再读底层实现，把视觉直觉变成可复用的前端能力。';
    if (state.filter === '交互案例与灵感') {
      title = '从真实交互现场，<br><em>拆解好手感。</em>';
      intro = '包含 AIHot Daily 点阵日期交互、Rauno、Emil Kowalski 等一线设计工程标本。\n放慢帧率，看清层级、节奏与状态切换。';
    }
    if (state.filter === '动效库与引擎') {
      title = '掌握动效引擎，<br><em>驾驭物理与时间轴。</em>';
      intro = 'Motion、GSAP、Anime.js、Lenis、Three.js、Rive 与浏览器原生 View Transitions。\n按场景选对工具，既要丝滑也要轻量。';
    }
  }
  if (state.view === 'web-cases') {
    title = '成熟网站设计，<br><em>与商业经营解剖。</em>';
    intro = '精选全球高水准商业产品官网、SaaS 总控台、AI API 算力中转网关与前卫开源设计系统。\n不只看视觉与交互效率，更彻底拆解定价、留存、变现与 PLG 经营飞轮。';
  }
  if (state.view === 'secops') {
    title = '网络安全与运维，<br><em>守住生产底线。</em>';
    intro = '精选 WAF 与边缘防护、爬虫/Bot 流量分析、监控告警、漏洞扫描、零信任与服务器运维面板。\n看清真实攻防指标、面板布局与工程落地方式。';
  }
  if (state.view === 'awesome') {
    title = 'Awesome 精选，<br><em>人手淘出来的地图。</em>';
    intro = '只收全球开发者社区人工审核、高信噪比、持续维护的 Awesome 索引库（如 awesome-zig、awesome-rust、awesome-selfhosted）。\n一图摸清整个语言、框架与垂直赛道的生态全景。';
  }
  if (state.view === 'software-craft') {
    title = '成熟软件设计，<br><em>五维全栈解剖。</em>';
    intro = '拆解桌面端、移动端与跨端殿堂级软件的 UI 质感、交互设计、功能闭环、管理体系与前后端架构（Local-First / CRDT / IPC / 渲染引擎）。';
  }
  if (state.view === 'jiahao-craft') {
    title = '炫酷嘉豪交互设计，<br><em>把前端做到极致。</em>';
    intro = '汇集 WebGL / WebGPU 实时渲染、GLSL Shader、弹簧物理微交互、CSS 滚动驱动与视图过渡、顶级创意工作室官网及空间音画交互实验。';
  }
  if (state.view === 'favorites') {
    title = '亲自看过，<br><em>再留下来。</em>';
    intro = '一份由你认可的开发者与作品清单。\n随时导出带走，下一次继续打磨自己的想法。';
  }

  $('#page-title').innerHTML = title;
  $('#page-intro').textContent = intro;
  countTo($('#stat-authors'), data.counts.authors ?? data.authors.length);
  countTo($('#stat-software'), data.counts.software ?? data.software.length);
  countTo($('#stat-agents'), data.counts.agent_projects);
  countTo($('#stat-learning'), data.counts.learning_projects || 0);
  countTo($('#stat-signals'), data.counts.signals ?? signals.length);
  countTo($('#stat-competitors'), data.counts.competitors ?? competitors.length);
  countTo($('#stat-ui-motion'), data.counts.ui_motion_projects || 0);
  countTo($('#stat-web-cases'), data.counts.web_case_projects || 0);
  countTo($('#stat-secops'), data.counts.secops_projects || 0);
  countTo($('#stat-awesome'), data.counts.awesome_projects || 0);
  countTo($('#stat-software-craft'), data.counts.software_craft_projects || 0);
  countTo($('#stat-jiahao-craft'), data.counts.jiahao_craft_projects || 0);
  $('#folio-round').textContent = 'NO. ' + data.latest_round;
  $('#folio-date').textContent = data.updated;
}

function syncScrollProgress() {
  const max = document.documentElement.scrollHeight - window.innerHeight;
  const ratio = max > 4 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
  const bar = $('#scroll-progress');
  if (bar) bar.value = Math.round(ratio * 1000);
  const thread = $('#thread-progress');
  if (thread && typeof thread.animate === 'function') {
    thread.animate(
      [{ transform: `scaleY(${ratio.toFixed(4)})` }],
      { duration: still() ? 90 : 0, fill: 'forwards', easing: 'linear' }
    );
  }
}

function drawRule(node) {
  if (!node) return;
  node.classList.remove('is-drawn');
  void node.offsetWidth;
  node.classList.add('is-drawn');
}

function sweep(swap) {
  const el = $('#page-wipe');
  if (!still() || !el) { swap(); return; }
  el.dataset.swept = '1';
  const animation = el.animate(
    [
      { transform: 'translateX(-120%)', opacity: 0 },
      { transform: 'translateX(0%)', opacity: 0.72, offset: 0.45 },
      { transform: 'translateX(120%)', opacity: 0 }
    ],
    { duration: 360, easing: 'cubic-bezier(.4,0,.2,1)' });
  setTimeout(swap, 120);
  animation.finished.then(() => {}, () => {});
}

function inkWash(row) {
  if (!still() || !row) return;
  play(row,
    [{ backgroundColor: 'rgba(158,42,34,.16)' }, { backgroundColor: 'rgba(158,42,34,0)' }],
    { duration: 720, easing: 'cubic-bezier(.2,.7,.3,1)' });
}

/* ==========================================================================
   索引渲染
   ========================================================================== */

function renderIndex() {
  const container = $('#results');
  const previous = new Map();
  container.querySelectorAll('.entry').forEach(el => previous.set(el.dataset.id, el.getBoundingClientRect()));

  const saved = [...favorites.saved.values()];
  const rows = C.select(data, state, saved, index);
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  if (state.page > pages) { state.page = pages; history.replaceState(history.state, '', C.route(state)); }

  const start = (state.page - 1) * pageSize;
  const visible = rows.slice(start, start + pageSize);

  const pool = new Map();
  container.querySelectorAll('.entry').forEach(el => pool.set(el.dataset.id, el));
  const ordered = visible.map(x => {
    const existing = pool.get(x.id);
    if (existing) { pool.delete(x.id); return existing; }
    const holder = document.createElement('div');
    holder.innerHTML = entryRow(x);
    return holder.firstElementChild;
  });
  container.replaceChildren(...ordered);

  if (still()) {
    ordered.forEach((el, idx) => {
      const before = previous.get(el.dataset.id);
      const after = el.getBoundingClientRect();
      if (!before) {
        const fromTransform = publicLayout === 'bento' ? 'translateY(10px) scale(.985)' : 'translateX(-8px)';
        play(el,
          [{ opacity: 0, transform: fromTransform }, { opacity: 1, transform: 'none' }],
          { duration: 280, delay: Math.min(idx * 14, 220), easing: EASE, fill: 'backwards' });
        return;
      }
      if (publicLayout === 'index') {
        const dx = before.left - after.left, dy = before.top - after.top;
        if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return;
        play(el,
          [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'none' }],
          { duration: 300, easing: EASE });
      }
    });
  }

  $('#result-count').innerHTML =
    `找到 <strong>${rows.length}</strong> ${state.view === 'authors' ? '位作者' : '项'}` +
    (rows.length ? ` <span>· 第 ${start + 1}–${start + visible.length} 条</span>` : '');

  $('#empty-state').hidden = rows.length > 0;
  const emptyFav = state.view === 'favorites' && !favorites.saved.size;
  $('#empty-title').textContent = emptyFav ? '把认可的入口，留在这里。' : '暂时没有匹配的结果';
  $('#empty-description').textContent = emptyFav
    ? '点条目前的 ☆ 收藏。已有收藏文件，也可以直接导入。'
    : '试试更短的关键词，或重置筛选再看看。';
  $('#empty-action').textContent = emptyFav ? '导入已有收藏' : '查看全部';

  const nums = [...new Set([1, state.page - 1, state.page, state.page + 1, pages].filter(x => x > 0 && x <= pages))].sort((a, b) => a - b);
  $('#pagination').innerHTML = pages > 1
    ? `<span class="page-label">第 ${state.page} / ${pages} 页</span><button type="button" data-page="${state.page - 1}"${state.page === 1 ? ' disabled' : ''}>←</button>`
      + nums.map((n, i) => (i && n - nums[i - 1] > 1 ? '<span>…</span>' : '') + `<button type="button" data-page="${n}"${n === state.page ? ' aria-current="page"' : ''} aria-label="第 ${n} 页">${n}</button>`).join('')
      + `<button type="button" data-page="${state.page + 1}"${state.page === pages ? ' disabled' : ''}>→</button>`
    : '';

  syncSaved();
  syncSelection();
  syncScrollProgress();
}

function syncSelection() {
  document.querySelectorAll('#results .entry').forEach(el => {
    if (el.dataset.id === state.detail) el.setAttribute('aria-current', 'true');
    else el.removeAttribute('aria-current');
  });
}

/* ==========================================================================
   标本卡详情
   ========================================================================== */

function listLinks(rows, owner) {
  const seen = new Set();
  return rows.filter(x => {
    const url = C.safeURL(x.url);
    if (!url || seen.has(url)) return false;
    seen.add(url);
    return true;
  }).map(x => `<li>${link(x.url, x.name || C.hostname(x.url), owner)}</li>`).join('');
}

function section(title, body) {
  return body ? `<section class="detail-section"><h3>${E(title)}</h3>${body}</section>` : '';
}

function facts(rows) {
  return '<dl class="facts">' + rows.filter(x => x[1]).map(([k, v]) =>
    `<div><dt>${E(k)}</dt><i class="leader"></i><dd>${E(v)}</dd></div>`).join('') + '</dl>';
}

function productDetail(p) {
  const related = byURL.get(C.safeURL(p.url));
  return `<li>${link(p.url, p.name, p.name)}${p.repo && C.safeURL(p.repo) !== C.safeURL(p.url) ? link(p.repo, '源码仓库', p.name) : ''}${p.description ? `<small>${E(p.description)}</small>` : ''}${p.status ? `<small>状态：${E(p.status)}</small>` : ''}${p.license ? `<small>许可：${E(p.license)}</small>` : ''}${p.note ? `<small>${E(p.note)}</small>` : ''}${related ? `<button type="button" class="detail-button" data-detail="${E(related.id)}">查看这件作品的详情 →</button>` : ''}</li>`;
}

function detailBody(x) {
  const author = isAuthor(x);
  const signal = isSignal(x);
  const competitor = isCompetitor(x);
  const intro = competitor ? (x.what || '') : (x.description || x.ai_evidence || '');
  let body = `<div class="detail-main-save"><p class="detail-kicker">${author ? 'PEOPLE / 开发者' : (signal ? 'SIGNAL / 信息源' : (competitor ? 'COMPETITOR / 竞品网站' : (x.learning_profile ? 'LEARNING / 学习资料' : 'WORKS / 作品与仓库')))}</p>${saveButton(x, true)}</div><h2 id="detail-title" class="detail-title">${E(x.name)}</h2><p class="detail-intro">${E(intro)}</p><div class="detail-links">`
    + listLinks([{ url: x.url, name: author ? '作者主页' : ((signal || competitor) ? '打开站点' : '打开作品') }, { url: x.bilibili_url, name: 'B 站空间' }, { url: x.portfolio_url, name: '完整作品集' }, { url: x.repo, name: '源码仓库' }], x.name).replace(/<\/?li>/g, '')
    + '</div>';

  if (author) {
    body += section('作品与程序 · ' + x.products.length, x.products.length
      ? '<ul>' + x.products.map(productDetail).join('') + '</ul>'
      : '<p>当前目录未单独拆分其作品，请从作者主页继续探索。</p>');
    body += section('代表视频', (x.videos || []).length ? '<ul>' + listLinks(x.videos.map(v => ({ url: v.url, name: v.title })), x.name) + '</ul>' : '');
    body += section('AI 开发实践', x.ai_evidence ? '<p>' + E(x.ai_evidence) + '</p>' : '');
    body += section('收录说明', [x.notes, x.mapping_notes, x.evidence].filter(Boolean).length
      ? '<p class="pullquote">' + E([x.notes, x.mapping_notes, x.evidence].filter(Boolean).join('\n\n')) + '</p>' : '');
    body += section('核查来源', '<ul>' + listLinks([...(x.evidence_urls || []).map((url, i) => ({ url, name: '来源 ' + (i + 1) + ' · ' + C.hostname(url) })), { url: x.evidence_url, name: '收录依据' }], x.name) + '</ul>');
  } else if (signal) {
    const cadenceText = x.cadence_hours != null ? x.cadence_hours + ' 小时' : '未量到';
    const latest = x.latest_at ? String(x.latest_at).slice(0, 16).replace('T', ' ') + ' UTC' : null;
    const how = x.measure_method === 'rss' ? '订阅源条目时间'
      : x.measure_method === 'sitemap' ? '站点地图 lastmod'
      : x.measure_method === 'html-dates' ? '页面内日期'
      : x.measure_method === 'manual' ? '人工核对（渲染后逐页看过）' : '未取到';
    body += section('更新节奏实测', facts([
      ['类型', x.kind], ['语言', x.language], ['取值方式', how],
      ['样本条数', x.items_total], ['样本覆盖天数', x.span_days],
      ['近 30 天有更新', x.active_days_30d != null ? x.active_days_30d + ' 天' : null],
      ['近 7 天条目', x.items_7d],
      ['每天条数（近 10 条窗口）', x.items_per_day], ['中位间隔', cadenceText],
      ['最新一条', latest],
      ['核查日期', x.verified_date]]));
    body += section('为什么收录', x.note ? '<p class="pullquote">' + E(x.note) + '</p>' : '');
    body += section('订阅与来源', '<ul>' + listLinks([
      { url: x.feed_url, name: '订阅源' },
      { url: x.evidence_url, name: '核查依据' },
      ...(x.evidence_urls || []).map((url, i) => ({ url, name: '来源 ' + (i + 1) + ' · ' + C.hostname(url) }))], x.name) + '</ul>');
    body += section('收录说明', '<p>' + E([x.evidence, x.status].filter(Boolean).join('\n\n')) + '</p>');
  } else if (competitor) {
    const refView = String(x.catalog_ref || '').startsWith('signal-') ? 'signals'
      : String(x.catalog_ref || '').startsWith('author-') ? 'authors' : 'software';
    body += section('竞品档案', facts([
      ['子分类', x.kind], ['语言', x.language], ['运营状态', x.status],
      ['核验到哪一步', x.verified_level], ['体量', x.scale], ['体量依据', x.scale_basis],
      ['本站是否已收', x.already_in_catalog ? '已收录' : '未收录'],
      ['对标优先级', x.priority != null ? '第 ' + x.priority + ' 位' : null],
      ['核查日期', x.verified_date]]));
    body += section('它做什么', x.what ? '<p>' + E(x.what) + '</p>' : '');
    body += section('实访记录', x.evidence ? '<p class="pullquote">' + E(x.evidence) + '</p>' : '');
    body += section('收录说明', x.notes ? '<p>' + E(x.notes) + '</p>' : '');
    body += section('本站交叉引用', x.already_in_catalog && x.catalog_ref
      ? `<p>本站已把它收在「${E(x.catalog_ref_kind || (refView === 'signals' ? '信息差平准' : '作品与仓库'))}」栏目，条目编号 ${E(x.catalog_ref)}。</p><button type="button" class="detail-button" data-goto-view="${refView}" data-goto-detail="${E(x.catalog_ref)}">跳到本站已有条目 →</button>`
      : '<p>本站尚未单独收录它。</p>');
    body += section('核查来源', '<ul>' + listLinks([{ url: x.evidence_url, name: '实访地址 · ' + C.hostname(x.evidence_url) }], x.name) + '</ul>');
  } else {
    const a = x.agent_profile, s = a?.studio, u = x.ui_motion_profile, w = x.web_case_profile, sec = x.secops_profile, aw = x.awesome_profile, sw = x.software_craft_profile, jh = x.jiahao_craft_profile;
    if (x.learning_profile) { const l = x.learning_profile; body += section('学习资料', facts([['方向', l.group], ['形态', l.format], ['深度', l.depth], ['适合谁', l.audience], ['前置要求', l.prereq], ['怎么学', l.how], ['覆盖边界', l.boundary]])); }
    if (x.aigc_profile) { const g = x.aigc_profile; body += section('创作环节', facts([['环节', g.group], ['定位', g.fit], ['星标', g.stars ? Number(g.stars).toLocaleString('en-US') : '非 GitHub 条目按 0 计'], ['取自', g.source === 'bilibili' ? 'B 站公开检索接口' : 'GitHub 公开搜索接口'], ['视图', g.views ? Number(g.views).toLocaleString('en-US') + ' 次播放' : null]])); }
    if (x.game_profile) { const g = x.game_profile; body += section('游戏开发', facts([['方向', g.group], ['细分', g.kind && g.kind !== g.group ? g.kind : null], ['定位', g.fit], ['星标', g.stars ? Number(g.stars).toLocaleString('en-US') : '非 GitHub 条目按 0 计'], ['取自', g.source === 'bilibili' ? 'B 站公开检索接口' : (g.source === 'web' ? '非 GitHub 权威像素资源站' : 'GitHub 公开搜索接口')], ['视图', g.views ? Number(g.views).toLocaleString('en-US') + ' 次播放' : null]])); }
    if (x.xhh_source) { const q = x.xhh_source; body += section('小黑盒来源', facts([['来源帖子', q.post_title], ['推荐博主', q.author], ['帖子板块', q.board], ['发帖时间', q.date], ['入选方式', q.from_favourite ? '我的收藏' : '关注博主推荐'], ['帖子转述星数', q.stars_claimed], ['帖子转述语言', q.claimed_language], ['帖子转述许可', q.claimed_license]]) + '<ul>' + listLinks([{ url: q.post_url, name: '打开原帖 · 小黑盒' }], x.name) + '</ul>'); }
    if (jh) body += section('炫酷嘉豪交互设计拆解', facts([['交互方向', jh.group + ' · ' + jh.fit], ['形态定位', jh.kind], ['视觉与交互亮点', jh.highlight], ['标签与技术栈', jh.stack]]));
    if (sw) body += section('成熟软件五维设计解剖', facts([['软件赛道', sw.group + ' · ' + sw.fit], ['运行平台', sw.platform], ['核心维度', (sw.dimensions || []).join(' / ')], ['UI 视觉工艺', sw.ui_craft], ['交互与设计哲学', sw.design_philosophy], ['杀手级功能闭环', sw.feature_loop], ['管理与配置体系', sw.management_pattern], ['前后端与客户端架构', sw.architecture], ['技术栈与渲染引擎', sw.stack]]));
    if (aw) body += section('Awesome 清单策展拆解', facts([['所属领域', aw.group + ' · ' + aw.fit], ['收录覆盖范围', aw.coverage], ['人工审核与维护标准', aw.maintainer_style], ['为什么值得收藏', aw.why_curated], ['关键词与生态', aw.stack]]));
    if (sec) body += section('网安与运维工程拆解', facts([['所属赛道', sec.group + ' · ' + sec.fit], ['形态定位', sec.kind], ['核心防护/运维能力', sec.capability], ['控制台与可视化设计', sec.dashboard_pattern], ['部署与集成方式', sec.deployment], ['可借鉴落地动作', sec.takeaway], ['技术栈与关键词', sec.stack]]));
    if (w) body += section('成熟网站设计与经营拆解', facts([['案例分类', w.group + ' · ' + w.fit], ['核心维度', (w.dimensions || []).join(' / ') || '综合'], ['形态定位', w.kind], ['前端与视觉亮点', w.design_highlight], ['管理台与授权范式', w.admin_pattern], ['商业与经营模式', w.business_model], ['可直接借鉴动作', w.takeaway], ['技术栈与关键词', w.stack]]));
    if (u) body += section('UI 与动效学习拆解', facts([['学习维度', u.group + ' · ' + u.fit], ['形态定位', u.kind], ['核心亮点', u.highlight], ['建议怎么学', u.study_tip], ['技术栈与关键词', u.stack]]));
    if (s) body += section('与 MiniMax Design 比较', facts([['产品形态', s.mode], ['相近之处', s.common], ['关键差异', s.difference]]) + '<div class="agent-note"><strong>资料对照</strong><p>相似性依据产品资料判断，未逐项完成生成或部署验收。</p></div>');
    if (a) body += section('Agent 怎样完成任务', facts([['项目类型', a.group + ' · ' + a.fit], ['创作能力', a.media?.join(' · ')], ['执行方式', a.execution], ['适合任务', a.use_case], ['接入方式', a.setup], ['触发与持续', a.triggers], ['人工介入', a.human], ['适用边界', a.boundary]]));
    body += section('作品信息', facts([['作者', x.author], ['分类', x.category], ['状态', x.status], ['开放程度', x.openness], ['许可', x.license], ['许可说明', x.license_note], ['收录信号', x.vibe_coded ? '仓库自报 vibe 编程相关 topic' : null], ['核查日期', x.verified_date]]));
    body += section('全部入口', '<ul>' + listLinks([...(x.links || []), { url: x.author_homepage, name: '作者主页' }, { url: x.bilibili_url, name: 'B 站入口' }], x.name) + '</ul>');
    const authors = (x.author_ids || []).map(id => byId.get(id)).filter(Boolean);
    body += section('创造者', authors.length ? '<ul>' + authors.map(a => `<li>${link(a.url, a.name, x.name)}<button type="button" class="detail-button" data-detail="${E(a.id)}">查看作者及其他作品 →</button></li>`).join('') + '</ul>' : '');
    body += section('开发过程', (x.videos || []).length ? '<ul>' + listLinks(x.videos.map(v => ({ url: v.url, name: v.title })), x.name) + '</ul>' : '');
    body += section('来源与许可', `<p>${E([x.evidence, x.notes].filter(Boolean).join('\n\n') || '详见以下来源。')}</p><ul>`
      + listLinks([{ url: x.evidence_url, name: '官方来源' }, ...(x.evidence_urls || []).map((url, i) => ({ url, name: '补充来源 ' + (i + 1) + ' · ' + C.hostname(url) })), { url: x.license_url, name: '许可原文' }], x.name) + '</ul>');
  }
  return body + '<p class="dialog-footer-note">收录是探索线索，核查日期见原始资料。产品可用性、生成质量与部署效果，需要按你的用途进一步检验。</p>';
}

function transferBody() {
  return `<p class="detail-kicker">TAKE YOUR COLLECTION WITH YOU</p><h2 id="detail-title" class="detail-title">收藏，可以带走。</h2><p class="detail-intro">收藏属于你，保存在当前浏览器。导出的 HTML 既是可打开的清单，也能作为恢复文件。</p><div class="transfer-panel"><h3>我的收藏 · ${favorites.saved.size} 个入口</h3><p>仅导出你明确收藏的链接。导入会合并重复入口，保留已有收藏。</p><div class="transfer-actions"><button type="button" class="button ink" data-action="export"${!favorites.saved.size ? ' disabled' : ''}>导出收藏 HTML ↗</button><button type="button" class="button" data-action="import">导入收藏文件 ↑</button></div></div><section class="detail-section"><h3>换域名、设备或离线版本</h3><p>① 在原来的收藏册点击「导出收藏」。\n② 打开新的收藏册，点击「导入 / 导出」。\n③ 导入刚才保存的 HTML 文件，继续审查。\n④ 需要留档时，再用「导出全部书签」保存完整清单。</p></section><section class="detail-section"><h3>这份收藏册如何整理</h3><p class="transfer-fine">${E(data.method || '')}</p></section>`;
}

function aboutBody() {
  return `<p class="detail-kicker">ABOUT THIS COLLECTION</p><h2 id="detail-title" class="detail-title">借鉴，始于细看。</h2><p class="detail-intro">他山之石，可以攻玉。这里整理开发者主页、上线作品、开源仓库与 Agent 项目，帮助你从好作品走向自己的实现。</p>`
    + section('如何阅读', '<p>作者与作品分别收录，来源事实、开放许可和适用边界分开记录。AI 相关实践、多个作品与优先看，都是基于收录资料的分类，不代表已经实际使用验收。未知信息继续保留为未知。</p>')
    + section('如何留下自己的判断', '<p>每个 ☆ 只收藏它旁边的具体入口。收藏作者主页，不会同时收藏他的产品、视频和仓库。你可以在详情逐个打开、核查、再收藏。</p>')
    + section('寻找的起点', '<ul>' + data.references.map(r => `<li>${link(r.url, r.name, r.name)}${r.description || r.notes ? '<small>' + E(r.description || r.notes) + '</small>' : ''}${(r.videos || []).map(v => link(v.url, v.title, r.name)).join('')}</li>`).join('') + '</ul>')
    + section('数据与隐私', '<p>收藏在本浏览器保存，本站不接收个人收藏或搜索记录。没有账号同步、追踪脚本或外部字体。公开版本与单文件版本使用同一份数据和界面。</p><p>资料更新日期：' + E(data.updated) + '。第三方产品与仓库的许可，以各自原文为准。</p>');
}

const MCP_ENDPOINT = 'https://idea.thomasthzh.top/mcp';
const MCP_DISCOVERY = 'https://idea.thomasthzh.top/.well-known/mcp.json';
const MCP_CONFIG_JSON = JSON.stringify({
  mcpServers: {
    'idea-thomasthzh': {
      url: MCP_ENDPOINT
    }
  }
}, null, 2);

function mcpBody() {
  const total = (data.authors.length + data.software.length + signals.length).toLocaleString('en-US');
  return `<p class="detail-kicker">MODEL CONTEXT PROTOCOL · STREAMABLE HTTP</p>`
    + `<h2 id="detail-title" class="detail-title">Agent MCP 接入</h2>`
    + `<p class="detail-intro">本站提供标准只读 MCP（协议 2025-03-26 / 兼容 2024-11-05），允许 AI Agent 直接检索全部公开栏目的 ${total} 条结构化索引（纯只读模式）。</p>`
    + `<div class="transfer-panel"><h3>快速接入配置</h3>`
    + `<pre class="mcp-code-block">${E(MCP_CONFIG_JSON)}</pre>`
    + `<div class="transfer-actions">`
    + `<button type="button" class="button ink" data-action="copy-mcp-config">复制配置 JSON</button>`
    + `<button type="button" class="button" data-action="copy-mcp-url">复制 Endpoint</button>`
    + `<a class="button" href="${E(MCP_DISCOVERY)}" target="_blank" rel="noopener noreferrer">查看 mcp.json ↗</a>`
    + `</div></div>`
    + section('服务地址与协议', facts([
      ['Endpoint', MCP_ENDPOINT],
      ['服务发现', MCP_DISCOVERY],
      ['传输协议', 'Streamable HTTP (POST JSON-RPC 2.0)'],
      ['开放范围', `全部公开栏目（${total} 条，更新于 ${data.updated}）`],
      ['安全边界', '纯只读模式 · 零写入、零鉴权依赖']
    ]))
    + section('可用 Tools（5 项）', '<ul>'
      + '<li><strong>get_catalog_overview</strong><small>获取全站更新时间、最新轮次及 12 个公开栏目统计概览。</small></li>'
      + '<li><strong>search_catalog</strong><small>跨全站或指定栏目（authors / software / agents / learning / signals / ui-motion / web-cases / secops / awesome / software-craft / jiahao-craft 等）全文检索、筛选与分页。</small></li>'
      + '<li><strong>get_item_detail</strong><small>按条目 ID 或精确 URL 拉取完整结构化档案、拆解字段与来源链接。</small></li>'
      + '<li><strong>list_module_filters</strong><small>查询指定公开栏目的全部筛选标签与实时数量。</small></li>'
      + '<li><strong>get_latest_additions</strong><small>获取最新一轮新增或更新的公开条目。</small></li>'
      + '</ul>')
    + section('可用 Resources', '<ul>'
      + '<li><strong>idea://overview</strong><small>全站公开栏目概览 JSON。</small></li>'
      + '<li><strong>idea://module/{view}</strong><small>指定公开栏目的筛选清单与精选条目。</small></li>'
      + '<li><strong>idea://item/{id}</strong><small>单条公开条目的完整档案 JSON。</small></li>'
      + '</ul>');
}

function panelBody(id) {
  if (id === 'mcp') return mcpBody();
  if (id === 'transfer') return transferBody();
  if (id === 'about') return aboutBody();
  const x = byId.get(id);
  if (x) return detailBody(x);
  return '<h2 id="detail-title" class="detail-title">这条资料暂时找不到</h2><p class="detail-empty">可能是链接拼写有误。返回目录继续查找，现有收藏不受影响。</p>';
}

function renderPanel(animate) {
  const id = state.detail;

  if (!id) {
    if (dialog.open) dialog.close('clear');
    if (scrim) scrim.dataset.on = '0';
    card.dataset.state = 'empty';
    card.innerHTML = EMPTY_CARD;
    return;
  }

  const body = panelBody(id);

  if (overlay.matches || id === 'mcp') {
    if (!dialog.open) {
      dialog.showModal();
      play(dialog,
        [{ opacity: 0, transform: 'translateY(14px) scale(.985)' }, { opacity: 1, transform: 'none' }],
        { duration: 260, easing: EASE_SPRING, fill: 'backwards' });
    }
    $('#detail-content').innerHTML = body;
    if (scrim) scrim.dataset.on = '1';
  } else {
    card.dataset.state = 'open';
    card.innerHTML = '<div class="card-panel" data-anim="' + (animate ? '1' : '0') + '">' + body + '</div>';
    card.scrollTop = 0;
  }

  if (animate && still()) {
    const nodes = [...document.querySelectorAll('#inspector .detail-section, #detail-content .detail-section')];
    nodes.forEach((node, idx) => {
      play(node,
        [{ opacity: 0, transform: 'translateX(10px)' }, { opacity: 1, transform: 'none' }],
        { duration: 380, delay: idx * 45, easing: EASE, fill: 'backwards' });
    });
  }
}

function clearDetailState() {
  const url = C.route({ ...state, detail: '' });
  history.replaceState({ ...history.state }, '', url);
  state = C.parseRoute(url);
  renderedDetail = '';
  if (scrim) scrim.dataset.on = '0';
  card.dataset.state = 'empty';
  card.innerHTML = EMPTY_CARD;
  syncSelection();
}

function closePanel() {
  if (dialog.open) {
    dialog.close('button');
  } else {
    clearDetailState();
  }
}

if (dialog) {
  dialog.addEventListener('close', () => {
    if (state.detail) clearDetailState();
  });
}

/* ==========================================================================
   ⌘K 全局命令板（仅覆盖公开目录 + 快捷动作）
   ========================================================================== */

let cmdActiveIdx = 0;
let cmdMatchedActions = [];

function openCmdPalette() {
  if (!cmdDialog) return;
  if (!cmdDialog.open) {
    cmdDialog.showModal();
  }
  const input = $('#cmd-input');
  if (input) {
    input.value = '';
    renderCmdResults('');
    requestAnimationFrame(() => input.focus());
  }
}

function renderCmdResults(rawQ) {
  const box = $('#cmd-results');
  if (!box) return;
  const q = String(rawQ || '').trim().toLowerCase();
  const tokens = q.split(/\s+/).filter(Boolean);
  const items = [];

  // 快捷命令
  const commands = [
    { tag: 'THEME', title: '切换明暗主题（纸 / 墨 / 自动）', sub: `当前：${getThemeMode()}`, run: () => {
      const order = ['light', 'dark', 'auto'];
      const next = order[(order.indexOf(getThemeMode()) + 1) % order.length];
      applyTheme(next, true);
      toast(`已切换主题：${next}`);
    }},
    { tag: 'VIEW', title: `切换排版为 ${publicLayout === 'bento' ? '密集索引表' : 'Bento 展柜'}`, sub: '不改变当前搜索与分页位置', run: () => {
      applyPublicLayout(publicLayout === 'bento' ? 'index' : 'bento', true);
      toast(`已切换为 ${publicLayout === 'bento' ? 'Bento 展柜' : '密集索引表'}`);
    }},
    { tag: 'EXPORT', title: `导出我的收藏 (${favorites.saved.size})`, sub: '生成可携带的 HTML 书签文件', run: exportFavorites },
    { tag: 'SECTION', title: '进入 UI与动效学习 栏目', sub: `动效引擎、组件源码与 AIHot 日期点阵标本 (${data.counts.ui_motion_projects || 0})`, run: () => {
      navigate({ view: 'ui-motion', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 成熟网站设计案例 栏目', sub: `现代前端、SaaS 管理台、AI 网关与商业经营模式拆解 (${data.counts.web_case_projects || 0})`, run: () => {
      navigate({ view: 'web-cases', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 网络安全与运维 栏目', sub: `WAF、Bot流量分析、监控告警、安全审计与运维面板 (${data.counts.secops_projects || 0})`, run: () => {
      navigate({ view: 'secops', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 Awesome 精选 栏目', sub: `全球社区人工审核的高质量 Awesome 生态索引库 (${data.counts.awesome_projects || 0})`, run: () => {
      navigate({ view: 'awesome', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 成熟软件设计 栏目', sub: `桌面/移动/跨端软件的 UI/设计/功能/管理/前后端五维解剖 (${data.counts.software_craft_projects || 0})`, run: () => {
      navigate({ view: 'software-craft', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 炫酷嘉豪交互设计 栏目', sub: `WebGL/Shader 渲染、物理微交互、创意组件与标杆官网 (${data.counts.jiahao_craft_projects || 0})`, run: () => {
      navigate({ view: 'jiahao-craft', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'SECTION', title: '进入 竞品网站 栏目', sub: `与本站争夺同一批「想发现好作品」的站点 (${data.counts.competitors || 0})`, run: () => {
      navigate({ view: 'competitors', filter: 'all', query: '', sort: 'recommended', page: 1, detail: '' });
    }},
    { tag: 'MCP', title: 'Agent MCP 接入说明', sub: '复制 https://idea.thomasthzh.top/mcp 远程配置 JSON（标准只读 MCP）', run: () => {
      selectItem('mcp', true);
    }},
  ];

  for (const cmd of commands) {
    const hay = `${cmd.tag} ${cmd.title} ${cmd.sub}`.toLowerCase();
    if (!tokens.length || tokens.every(t => hay.includes(t))) {
      items.push(cmd);
    }
  }

  // 目录条目匹配
  if (tokens.length) {
    const hits = [];
    for (const x of all) {
      const hay = index.get(x.id) || '';
      if (tokens.every(t => hay.includes(t))) {
        hits.push(x);
        if (hits.length >= 16) break;
      }
    }
    for (const x of hits) {
      const author = isAuthor(x);
      items.push({
        tag: tagOf(x),
        title: x.name,
        sub: x.description || x.category || C.hostname(x.url),
        run: () => {
          const targetView = viewOf(x);
          navigate({ view: targetView, filter: 'all', query: '', sort: 'recommended', page: 1, detail: x.id });
        },
      });
    }
  } else {
    // 无查询词时推荐优先条目
    for (const x of [...data.authors.slice(0, 4), ...data.software.slice(0, 4), ...signals.slice(0, 3), ...competitors.slice(0, 3)]) {
      const author = isAuthor(x);
      items.push({
        tag: tagOf(x),
        title: x.name,
        sub: x.description || x.category || '',
        run: () => {
          const targetView = viewOf(x);
          navigate({ view: targetView, filter: 'all', query: '', sort: 'recommended', page: 1, detail: x.id });
        },
      });
    }
  }

  cmdMatchedActions = items;
  cmdActiveIdx = 0;

  if (!items.length) {
    box.innerHTML = '<div class="cmd-empty">没有找到匹配的开发者、作品或指令。</div>';
    return;
  }

  box.innerHTML = items.map((it, i) => `
    <button type="button" class="cmd-item" role="option" data-cmd-idx="${i}" aria-selected="${i === 0 ? 'true' : 'false'}">
      <span class="cmd-tag">${E(it.tag)}</span>
      <span class="cmd-main">
        <strong>${E(it.title)}</strong>
        <span>${E(it.sub)}</span>
      </span>
      <span class="cmd-hint">↵</span>
    </button>
  `).join('');
}

function runCmdItem(idx) {
  const item = cmdMatchedActions[idx];
  if (!item) return;
  if (cmdDialog?.open) cmdDialog.close('select');
  item.run();
}

/* ==========================================================================
   扉页报头 · Canvas 半调网点日期 / 轮次徽章（参考 aihot.news/daily 日期模块）
   零 CSSOM 内联样式赋值，纯 Canvas 2D 半调网点 + 指针朱砂聚光 + 明暗双色重绘
   ========================================================================== */

const WEEKDAYS_ZH = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
let mastheadDateMode = 'date'; // 'date' | 'round'
let mastheadRaf = 0;
let mastheadPointer = null;
let mastheadBound = false;

function parseCatalogDate() {
  const raw = String(data.updated || '').trim();
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) {
    const now = new Date();
    return {
      year: now.getFullYear(),
      month: now.getMonth() + 1,
      day: String(now.getDate()).padStart(2, '0'),
      weekday: WEEKDAYS_ZH[now.getDay()]
    };
  }
  const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
  const dt = new Date(y, mo - 1, d);
  return {
    year: y,
    month: mo,
    day: String(d).padStart(2, '0'),
    weekday: WEEKDAYS_ZH[dt.getDay()] || ''
  };
}

function drawHalftoneDigits(canvas, text, animate = true) {
  if (!canvas || typeof canvas.getContext !== 'function') return;
  if (mastheadRaf) { cancelAnimationFrame(mastheadRaf); mastheadRaf = 0; }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  const w = canvas.width, h = canvas.height;
  const off = document.createElement('canvas');
  off.width = w;
  off.height = h;
  const octx = off.getContext('2d');
  if (!octx) return;

  octx.clearRect(0, 0, w, h);
  octx.fillStyle = '#000';
  octx.textAlign = 'center';
  octx.textBaseline = 'middle';
  octx.font = '900 88px "Inter", "Segoe UI", system-ui, sans-serif';
  octx.fillText(String(text || ''), w / 2, h / 2 + 4);

  const img = octx.getImageData(0, 0, w, h).data;
  const step = 6;
  const dots = [];
  for (let y = 3; y < h; y += step) {
    for (let x = 3; x < w; x += step) {
      const a = img[(y * w + x) * 4 + 3] / 255;
      if (a > 0.14) {
        const order = ((x / w) * 0.65 + (y / h) * 0.35);
        dots.push({ x, y, a, order });
      }
    }
  }

  const cs = getComputedStyle(document.documentElement);
  const inkColor = (cs.getPropertyValue('--ink') || '#1b1a16').trim();
  const sealColor = (cs.getPropertyValue('--seal') || '#9e2a22').trim();

  const paint = progress => {
    ctx.clearRect(0, 0, w, h);
    for (let i = 0; i < dots.length; i++) {
      const d = dots[i];
      const local = animate && still()
        ? Math.max(0, Math.min(1, (progress * 1.45 - d.order * 0.45)))
        : 1;
      if (local <= 0) continue;
      const eased = 1 - Math.pow(1 - local, 3);
      let boost = 0;
      let useSeal = false;
      if (mastheadPointer) {
        const dx = d.x - mastheadPointer.x;
        const dy = d.y - mastheadPointer.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 42) {
          const factor = 1 - dist / 42;
          boost = factor * 0.85;
          useSeal = factor > 0.42;
        }
      }
      const r = Math.min(step * 0.48, (1.1 + d.a * 1.55 + boost) * eased);
      ctx.fillStyle = useSeal ? sealColor : inkColor;
      ctx.beginPath();
      ctx.arc(d.x, d.y, r, 0, Math.PI * 2);
      ctx.fill();
    }
  };

  if (!animate || !still()) {
    paint(1);
    return;
  }

  const start = performance.now();
  const duration = 380;
  const tick = now => {
    const p = Math.min(1, (now - start) / duration);
    paint(p);
    if (p < 1) mastheadRaf = requestAnimationFrame(tick);
    else mastheadRaf = 0;
  };
  mastheadRaf = requestAnimationFrame(tick);
}

function renderMastheadDateCard(animate = true) {
  const cardEl = $('#masthead-date-card');
  const canvas = $('#masthead-dot-canvas');
  if (!cardEl || !canvas) return;

  if (!mastheadBound) {
    mastheadBound = true;
    cardEl.addEventListener('pointermove', ev => {
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      mastheadPointer = {
        x: ((ev.clientX - rect.left) / rect.width) * canvas.width,
        y: ((ev.clientY - rect.top) / rect.height) * canvas.height,
      };
      const curDigits = $('#masthead-date-sr')?.textContent || '';
      drawHalftoneDigits(canvas, curDigits, false);
    });
    cardEl.addEventListener('pointerleave', () => {
      mastheadPointer = null;
      const curDigits = $('#masthead-date-sr')?.textContent || '';
      drawHalftoneDigits(canvas, curDigits, false);
    });
  }

  const info = parseCatalogDate();
  const latestCount = data.software.filter(
    x => x.round === data.latest_round || x.updated_round === data.latest_round
  ).length;
  const isRound = mastheadDateMode === 'round';
  const digits = isRound ? String(data.latest_round).padStart(2, '0') : info.day;

  const issueEl = $('#masthead-date-issue');
  const ymEl = $('#masthead-date-ym');
  const subEl = $('#masthead-date-sub');
  const srEl = $('#masthead-date-sr');
  if (issueEl) issueEl.textContent = isRound ? 'ARCHIVE ROUND' : `第 ${data.latest_round} 轮`;
  if (ymEl) ymEl.textContent = isRound ? `本轮新增 ${latestCount} 条` : `${info.year} 年 ${info.month} 月`;
  if (subEl) subEl.textContent = isRound ? `${data.updated} · 切回日期` : `${info.weekday} · 切换轮次`;
  if (srEl) srEl.textContent = digits;
  cardEl.dataset.mode = mastheadDateMode;

  drawHalftoneDigits(canvas, digits, animate);
}

window.ArchiveTheme.subscribe(() => {
  renderMastheadDateCard(false);
});

/* ==========================================================================
   路由
   ========================================================================== */

function renderFacets() {
  const saved = [...favorites.saved.values()];
  const box = $('#filters');
  box.innerHTML = C.filters[state.view].map(([v, t]) => {
    const n = C.select(data, { view: state.view, filter: v }, saved, index).length;
    return `<button type="button" data-filter="${E(v)}" class="${state.filter === v ? 'active' : ''}" aria-pressed="${state.filter === v}">${E(t)}<span>${n}</span></button>`;
  }).join('');
  const activeChip = box.querySelector('button.active');
  if (activeChip && typeof activeChip.scrollIntoView === 'function') {
    requestAnimationFrame(() => activeChip.scrollIntoView({ behavior: still() ? 'smooth' : 'auto', inline: 'nearest', block: 'nearest' }));
  }
}

function renderFreshness() {
  const el = $('#freshness');
  if (state.view === 'signals') {
    const daily = signals.filter(x => x.cadence === '小时级' || x.cadence === '每日多次' || x.cadence === '每日').length;
    const withFeed = signals.filter(x => x.feed_url).length;
    el.hidden = false;
    el.innerHTML =
      `<b>信源 ${signals.length} 个</b><span>每日以上 ${daily} 个</span>` +
      `<span>其中 ${withFeed} 个带订阅源</span>` +
      `<span>实测于 ${E(data.updated)}</span>` +
      `<a href="#signals/fast">只看每日以上 →</a>`;
    return;
  }
  if (state.view === 'competitors') {
    const visited = competitors.filter(x => x.verified_level && x.verified_level !== '未实访').length;
    const already = competitors.filter(x => x.already_in_catalog).length;
    const checked = competitors.map(x => x.verified_date).filter(Boolean).sort().pop() || data.updated;
    el.hidden = false;
    el.innerHTML =
      `<b>竞品 ${competitors.length} 个</b><span>实访过首页 ${visited} 个</span>` +
      `<span>本站已收录 ${already} 个</span>` +
      `<span>核验于 ${E(checked)}</span>` +
      `<a href="#competitors/unverified">只看未实访 →</a>`;
    return;
  }
  const linkHref = state.view === 'authors' ? '#authors/latest'
    : state.view === 'software' ? '#software/new'
    : state.view === 'learning' ? '#learning/new'
    : state.view === 'xhh' ? '#xhh/new' : null;
  if (!linkHref) { el.innerHTML = ''; el.hidden = true; return; }
  el.hidden = false;
  const source = state.view === 'authors' ? data.authors : (data.software || []).filter(x => C.matches(x, state.view, 'all', data));
  const fresh = source.filter(x => x.round === data.latest_round || x.updated_round === data.latest_round).length;
  el.innerHTML =
    `<b>第 ${data.latest_round} 轮</b><span>新增 ${fresh} 条</span>` +
    `<span>最近整理 ${E(data.updated)}</span>` +
    `<a href="${linkHref}">只看新增 →</a>`;
}

function applyRoute() {
  const parsed = C.parseRoute(location.hash);
  // 栏目数据按需加载：缺哪一栏的分片就先拉，拉完再渲染。
  const pendingShards = missingShards(parsed.view);
  if (pendingShards.length) {
    const box = $('#results');
    if (box) box.innerHTML = '<div class="card-empty"><p class="head-label">LOADING</p><h3>正在载入这一栏…</h3><p>数据按栏目分片存放，切换栏目时才拉对应的那一份。</p></div>';
    ensureView(parsed.view).then(() => applyRoute(), err => {
      toast('这一栏的数据没拉下来：' + (err && err.message ? err.message : '未知错误'));
    });
    return;
  }
  const base = C.route({ ...parsed, detail: '' });
  const detailChanged = parsed.detail !== renderedDetail;
  const viewChanged = parsed.view !== lastView;

  if (base !== renderedBase) {
    state = parsed;
    const render = () => {
      hero();
      const l = labels[state.view];
      $('#section-number').textContent = l[0];
      $('#section-title').textContent = l[1];
      $('#section-note').textContent = l[2];
      document.querySelectorAll('[data-view]').forEach(a => {
        const yes = a.dataset.view === state.view;
        a.classList.toggle('active', yes);
        if (yes) {
          a.setAttribute('aria-current', 'page');
          if (typeof a.scrollIntoView === 'function') {
            requestAnimationFrame(() => a.scrollIntoView({ behavior: still() ? 'smooth' : 'auto', inline: 'center', block: 'nearest' }));
          }
        } else {
          a.removeAttribute('aria-current');
        }
      });
      $('#search').value = state.query || '';
      $('#search').placeholder = state.view === 'signals'
        ? '搜索信源名称、类型或节奏…'
        : state.view === 'competitors' ? '搜索竞品名称、子分类或实访记录…'
        : '搜索作者、作品、用途或仓库…';
      $('#sort option[value="newest"]').hidden = false;
      $('#sort option[value="oldest"]').hidden = false;
      $('#sort option[value="kind"]').hidden = state.view !== 'signals' && state.view !== 'competitors';
      $('#sort option[value="stars"]').hidden = !['software','authors','aigc','games','agents','learning'].includes(state.view);
      $('#sort').value = state.sort;
      renderMastheadDateCard(viewChanged || !renderedBase);
      renderFacets();
      renderFreshness();
      renderIndex();
      renderedBase = base;
      drawRule(document.querySelector('.section-head'));
      if (viewChanged) {
        play($('#page-title'), [{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }],
          { duration: 420, easing: EASE, fill: 'backwards' });
        lastView = parsed.view;
      }
      syncScrollProgress();
    };
    if (viewChanged && renderedBase) sweep(render); else render();
  } else {
    state = parsed;
  }

  if (detailChanged) {
    renderedDetail = parsed.detail;
    renderPanel(false);
  }
  syncSelection();
}

function navigate(next, { replace = false, scroll = false } = {}) {
  clearTimeout(positionTimer);
  clearTimeout(searchTimer);
  const normalized = C.normalizeState(next);
  const url = C.route(normalized);
  if (url === C.route(state)) return;
  history.replaceState({ ...history.state, scrollY: window.scrollY }, '', location.href);
  const meta = { scrollY: scroll ? 0 : window.scrollY, detailDepth: 0 };
  (replace ? history.replaceState : history.pushState).call(history, meta, '', url);
  applyRoute();
  if (scroll) $('#workspace').scrollIntoView({ behavior: 'instant', block: 'start' });
  savePosition();
}

function selectItem(id, push) {
  const url = C.route({ ...state, detail: id });
  if (url === C.route(state)) return;
  const meta = { scrollY: window.scrollY, detailDepth: (history.state?.detailDepth || 0) + (push ? 1 : 0) };
  (push ? history.pushState : history.replaceState).call(history, meta, '', url);
  state = C.parseRoute(url);
  renderedDetail = state.detail;
  renderPanel(true);
  syncSelection();
}

function savePosition() {
  history.replaceState({ ...history.state, scrollY: window.scrollY }, '', location.href);
}

function currentDraft() {
  return { ...state, query: composing ? state.query : $('#search').value };
}

/* ==========================================================================
   导出与导入
   ========================================================================== */

function toast(text) {
  const element = $('#toast');
  if (!element) return;
  $('#toast-text').textContent = text;
  element.hidden = false;
  requestAnimationFrame(() => { element.dataset.show = '1'; });
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    element.dataset.show = '0';
    setTimeout(() => { element.hidden = true; }, 260);
  }, 3200);
  const timer = element.querySelector('.toast-timer');
  if (timer && still()) {
    timer.getAnimations().forEach(a => a.cancel());
    timer.animate([{ transform: 'scaleX(1)' }, { transform: 'scaleX(0)' }],
      { duration: 3200, easing: 'linear', fill: 'forwards' });
  }
}

function download(raw, type, name) {
  const url = URL.createObjectURL(new Blob([raw], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportFavorites() {
  favorites.read();
  if (!favorites.saved.size) { toast('先点 ☆ 收藏认可的链接，再导出'); return; }
  download(C.bookmarkHTML([...favorites.saved.values()], '我认可的开发者与好作品'), 'text/html;charset=utf-8', '我的开发者与作品收藏.html');
  toast('已导出 ' + favorites.saved.size + ' 个收藏链接');
}

async function allBookmarks() {
  const full = await fullCatalog();
  const pairs = new Map();
  const add = (url, name) => { url = C.safeURL(url); if (url && !pairs.has(url)) pairs.set(url, { url, name }); };
  for (const a of full.authors || []) {
    add(a.url, a.name); add(a.bilibili_url, a.name + ' · B 站'); add(a.portfolio_url, a.name + ' · 作品集');
    (a.evidence_urls || []).forEach(u => add(u, a.name + ' · 来源'));
    for (const p of a.products || []) { add(p.url, p.name); add(p.repo, p.name + ' · 源码'); }
    for (const v of a.videos || []) add(v.url, v.title);
  }
  for (const p of full.software || []) {
    add(p.url, p.name); add(p.repo, p.name + ' · 源码'); add(p.license_url, p.name + ' · 许可');
    add(p.evidence_url, p.name + ' · 来源');
    for (const u of p.evidence_urls || []) add(u, p.name + ' · 来源');
    for (const l of p.links || []) add(l.url, l.name);
  }
  for (const r of full.references || []) {
    add(r.url, r.name); add(r.bilibili_url, r.name + ' · B 站');
    for (const v of r.videos || []) add(v.url, v.title);
  }
  download(C.bookmarkHTML([...pairs.values()], '开发者与作品全部书签', false), 'text/html;charset=utf-8', '开发者与作品全部书签.html');
  toast('已导出全部 ' + pairs.size + ' 个入口');
}

function copyText(text, okMsg) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    navigator.clipboard.writeText(text).then(() => toast(okMsg), () => toast('复制失败，请手动选中复制'));
  } else {
    toast('当前浏览器不支持自动复制，请手动复制');
  }
}

async function exportCatalog() {
  const full = await fullCatalog();
  download(JSON.stringify(full, null, 2), 'application/json;charset=utf-8', '开发者与作品总目录.json');
}

function action(name) {
  if (name === 'export') exportFavorites();
  if (name === 'import') $('#import-file').click();
  if (name === 'data') exportCatalog();
  if (name === 'bookmarks') allBookmarks();
  if (name === 'copy-mcp-config') copyText(MCP_CONFIG_JSON, '已复制 MCP 配置 JSON');
  if (name === 'copy-mcp-url') copyText(MCP_ENDPOINT, '已复制 MCP Endpoint 地址');
}

/* ==========================================================================
   事件监听
   ========================================================================== */

document.addEventListener('click', e => {
  const themeBtn = e.target.closest('[data-theme-set]');
  if (themeBtn) {
    applyTheme(themeBtn.dataset.themeSet, true);
    return;
  }

  const layoutBtn = e.target.closest('[data-layout-opt]');
  if (layoutBtn) {
    applyPublicLayout(layoutBtn.dataset.layoutOpt, true);
    return;
  }

  if (e.target.closest('#open-cmd-palette')) {
    openCmdPalette();
    return;
  }
  if (e.target.closest('#cmd-close')) {
    if (cmdDialog?.open) cmdDialog.close('close');
    return;
  }
  const cmdItem = e.target.closest('[data-cmd-idx]');
  if (cmdItem) {
    runCmdItem(Number(cmdItem.dataset.cmdIdx));
    return;
  }

  const b = e.target.closest('[data-save-url]');
  if (b) {
    const f = C.record({ url: b.dataset.saveUrl, name: b.dataset.saveName, kind: b.dataset.saveKind, description: b.dataset.saveDescription });
    favorites.read();
    const remove = favorites.saved.has(f.url);
    favorites.apply(f, remove);
    syncSaved();
    if (!b.classList.contains('link-save')) {
      play(b, [{ transform: 'scale(1)' }, { transform: 'scale(1.4) rotate(-8deg)' }, { transform: 'scale(1) rotate(0deg)' }],
        { duration: 400, easing: EASE_SPRING });
      inkWash(b.closest('.entry'));
    }
    if (state.view === 'favorites') { renderedBase = ''; applyRoute(); }
    toast((remove ? '已取消收藏：' : '已收藏：') + f.name + (favorites.unavailable ? '；请及时导出' : ''));
    return;
  }

  if (e.target.closest('#masthead-date-card')) {
    mastheadDateMode = mastheadDateMode === 'date' ? 'round' : 'date';
    renderMastheadDateCard(true);
    return;
  }

  const d = e.target.closest('[data-detail]');
  if (d) { selectItem(d.dataset.detail, true); return; }

  const g = e.target.closest('[data-goto-view]');
  if (g) { navigate({ view: g.dataset.gotoView, filter: 'all', query: '', page: 1, detail: g.dataset.gotoDetail || '' }); return; }

  const panel = e.target.closest('[data-panel]');
  if (panel) { selectItem(panel.dataset.panel, true); return; }

  const f = e.target.closest('[data-filter]');
  if (f) { navigate({ ...currentDraft(), filter: f.dataset.filter, page: 1, detail: '' }); return; }

  const p = e.target.closest('[data-page]');
  if (p && !p.disabled) { navigate({ ...currentDraft(), page: Number(p.dataset.page), detail: '' }, { scroll: true }); return; }

  const a = e.target.closest('a[href^="#"]');
  if (a && a.getAttribute('href') !== '#workspace') {
    if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const href = a.getAttribute('href');
    navigate(C.parseRoute(href));
    window.scrollTo({ top: 0, behavior: 'instant' });
    return;
  }

  const act = e.target.closest('[data-action]');
  if (act) { action(act.dataset.action); return; }
});

$('#search').addEventListener('compositionstart', () => { composing = true; clearTimeout(searchTimer); });

function search() {
  clearTimeout(searchTimer);
  if (composing) return;
  searchTimer = setTimeout(() => navigate({ ...state, query: $('#search').value, page: 1, detail: '' }, { replace: true }), 110);
}

$('#search').addEventListener('input', search);
$('#search').addEventListener('compositionend', () => { composing = false; search(); });
$('#search').addEventListener('keydown', e => {
  if (e.key === 'Escape' && $('#search').value) {
    $('#search').value = '';
    navigate({ ...state, query: '', page: 1, detail: '' }, { replace: true });
  }
});

const cmdInput = $('#cmd-input');
if (cmdInput) {
  cmdInput.addEventListener('input', () => renderCmdResults(cmdInput.value));
  cmdInput.addEventListener('keydown', e => {
    if (!cmdMatchedActions.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      cmdActiveIdx = (cmdActiveIdx + 1) % cmdMatchedActions.length;
      document.querySelectorAll('#cmd-results .cmd-item').forEach((el, i) => {
        el.setAttribute('aria-selected', String(i === cmdActiveIdx));
        if (i === cmdActiveIdx) el.scrollIntoView({ block: 'nearest' });
      });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      cmdActiveIdx = (cmdActiveIdx - 1 + cmdMatchedActions.length) % cmdMatchedActions.length;
      document.querySelectorAll('#cmd-results .cmd-item').forEach((el, i) => {
        el.setAttribute('aria-selected', String(i === cmdActiveIdx));
        if (i === cmdActiveIdx) el.scrollIntoView({ block: 'nearest' });
      });
    } else if (e.key === 'Enter') {
      e.preventDefault();
      runCmdItem(cmdActiveIdx);
    }
  });
}

$('#sort').addEventListener('change', e => navigate({ ...currentDraft(), sort: e.target.value, page: 1 }));

function reset() {
  navigate({ ...state, query: '', filter: 'all', sort: 'newest', page: 1, detail: '' });
  $('#search').focus({ preventScroll: true });
}

$('#reset-filters').addEventListener('click', reset);
$('#empty-action').addEventListener('click', () => state.view === 'favorites' && !favorites.saved.size ? action('import') : reset());
$('#export-favorites').addEventListener('click', exportFavorites);
$('#detail-close').addEventListener('click', closePanel);
$('#detail-back').addEventListener('click', () => { if ((history.state?.detailDepth || 0) > 1) history.back(); else closePanel(); });
if (scrim) scrim.addEventListener('click', closePanel);

history.scrollRestoration = 'manual';
window.addEventListener('scroll', () => {
  clearTimeout(positionTimer);
  positionTimer = setTimeout(() => { savePosition(); syncScrollProgress(); }, 60);
}, { passive: true });

window.addEventListener('resize', () => {
  clearTimeout(layoutTimer);
  layoutTimer = setTimeout(() => {
    if (!overlay.matches && dialog.open && state.detail !== 'mcp') dialog.close('resize');
    if (overlay.matches && state.detail) renderPanel(false);
  }, 140);
}, { passive: true });

window.addEventListener('popstate', () => {
  clearTimeout(positionTimer);
  applyRoute();
  window.scrollTo({ top: history.state?.scrollY || 0, behavior: 'instant' });
});
window.addEventListener('hashchange', applyRoute);

window.addEventListener('storage', e => {
  if (e.key === C.KEY || e.key === C.LEGACY || e.key?.startsWith(C.OP)) {
    favorites.read();
    syncSaved();
    if (state.view === 'favorites') { renderedBase = ''; applyRoute(); }
  }
});

window.addEventListener('focus', () => {
  favorites.read();
  syncSaved();
  if (state.view === 'favorites') { renderedBase = ''; applyRoute(); }
});

document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    openCmdPalette();
    return;
  }

  if (e.ctrlKey || e.metaKey || e.altKey) return;

  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName || '');

  if (e.key === '/' && !typing && !dialog.open && !cmdDialog?.open) {
    e.preventDefault();
    $('#search').focus();
    return;
  }

  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !typing && !dialog.open && !cmdDialog?.open) {
    const rows = [...document.querySelectorAll('#results .entry')];
    if (!rows.length) return;
    e.preventDefault();
    const current = rows.findIndex(r => r.dataset.id === state.detail);
    const next = e.key === 'ArrowDown'
      ? Math.min(rows.length - 1, current + 1)
      : Math.max(0, current <= 0 ? 0 : current - 1);
    selectItem(rows[next].dataset.id, false);
    rows[next].scrollIntoView({ block: 'nearest' });
    rows[next].querySelector('a')?.focus({ preventScroll: true });
    return;
  }

  if (e.key === 'Escape' && !dialog.open && !cmdDialog?.open) {
    if (state.detail && !overlay.matches) { clearDetailState(); return; }
    if (!typing && state.query) {
      $('#search').value = '';
      navigate({ ...state, query: '', page: 1, detail: '' }, { replace: true });
    }
  }
});

$('#import-file').addEventListener('change', async e => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    if (file.size > 5 * 1024 * 1024) throw Error('请选择小于 5 MB 的收藏文件');
    const content = await file.text();
    const raw = content.trim().startsWith('<')
      ? new DOMParser().parseFromString(content, 'text/html').querySelector('#builders-favorites-data')?.textContent
      : content;
    if (!raw) throw Error('请选择本收藏册导出的 HTML 或收藏 JSON');
    const rows = C.importRows(JSON.parse(raw));
    const n = favorites.merge(rows);
    syncSaved();
    renderedBase = '';
    applyRoute();
    if (state.detail === 'transfer') { renderedDetail = ''; renderPanel(false); }
    toast('已导入 ' + n + ' 个收藏，重复链接已合并' + (favorites.unavailable ? '；请及时导出' : ''));
  } catch (error) {
    toast(error.message || '收藏文件无法读取');
  } finally {
    e.target.value = '';
  }
});

/* ==========================================================================
   启动
   ========================================================================== */

/* 计数一律读 counts：在线版索引里条目数组是空的，切到哪一栏才把分片拉回来。 */
const totalAuthors = data.counts.authors ?? data.authors.length;
const totalSoftware = data.counts.software ?? data.software.length;
const totalSignals = data.counts.signals ?? signals.length;
const totalCompetitors = data.counts.competitors ?? competitors.length;
const grandTotal = totalAuthors + totalSoftware + totalSignals + totalCompetitors;
$('#footer-count').textContent = `${totalAuthors} 位作者 · ${totalSoftware} 项作品 · ${totalSignals} 个信源 · ${totalCompetitors} 个竞品 · ${data.counts.videos} 条代表视频`;
$('#head-total').textContent = grandTotal.toLocaleString('en-US');
$('#nav-authors').textContent = totalAuthors;
$('#nav-software').textContent = totalSoftware;
$('#nav-agents').textContent = data.counts.agent_projects;
const navLearning = $('#nav-learning');
if (navLearning) navLearning.textContent = data.counts.learning_projects || 0;
const navXhh = $('#nav-xhh');
if (navXhh) navXhh.textContent = data.counts.xhh_projects || 0;
const navSignals = $('#nav-signals');
if (navSignals) navSignals.textContent = totalSignals;
const navCompetitors = $('#nav-competitors');
if (navCompetitors) navCompetitors.textContent = totalCompetitors;
const navUiMotion = $('#nav-ui-motion');
if (navUiMotion) navUiMotion.textContent = data.counts.ui_motion_projects || 0;
const navWebCases = $('#nav-web-cases');
if (navWebCases) navWebCases.textContent = data.counts.web_case_projects || 0;
const navSecops = $('#nav-secops');
if (navSecops) navSecops.textContent = data.counts.secops_projects || 0;
const navAwesome = $('#nav-awesome');
if (navAwesome) navAwesome.textContent = data.counts.awesome_projects || 0;
const navSoftwareCraft = $('#nav-software-craft');
if (navSoftwareCraft) navSoftwareCraft.textContent = data.counts.software_craft_projects || 0;
const navJiahaoCraft = $('#nav-jiahao-craft');
if (navJiahaoCraft) navJiahaoCraft.textContent = data.counts.jiahao_craft_projects || 0;
const navAigc = $('#nav-aigc');
if (navAigc) navAigc.textContent = data.counts.aigc_projects || 0;
const navGames = $('#nav-games');
if (navGames) navGames.textContent = data.counts.game_projects || 0;
$('#colophon').textContent =
  `第 ${data.latest_round} 轮整理 · 收录 ${grandTotal.toLocaleString('en-US')} 条 · 资料更新 ${data.updated} · 收藏只存在你自己的浏览器里`;
$('#foot-round').textContent = `NO. ${data.latest_round} · ${data.updated}`;

function offlineLinks() {
  if (location.protocol === 'file:') {
    document.querySelectorAll('.portable-link').forEach(a => {
      a.removeAttribute('download');
      a.removeAttribute('href');
      a.textContent = '当前为离线册';
      a.setAttribute('aria-disabled', 'true');
    });
  }
}
offlineLinks();
initLayoutMode();

function installHorizontalScroller(el, prevBtn, nextBtn) {
  if (!el) return;
  const syncBtns = () => {
    if (!prevBtn && !nextBtn) return;
    const max = Math.max(0, el.scrollWidth - el.clientWidth);
    if (prevBtn) prevBtn.disabled = el.scrollLeft <= 2;
    if (nextBtn) nextBtn.disabled = el.scrollLeft >= max - 2;
  };
  el.addEventListener('wheel', e => {
    if (el.scrollWidth <= el.clientWidth + 2) return;
    const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
    if (!delta) return;
    e.preventDefault();
    el.scrollLeft += delta;
    syncBtns();
  }, { passive: false });

  let dragging = false, startX = 0, startLeft = 0, moved = false;
  el.addEventListener('pointerdown', e => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    dragging = true;
    moved = false;
    startX = e.clientX;
    startLeft = el.scrollLeft;
    el.classList.add('is-dragging');
  });
  window.addEventListener('pointermove', e => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    if (Math.abs(dx) > 4) moved = true;
    el.scrollLeft = startLeft - dx;
    syncBtns();
  }, { passive: true });
  window.addEventListener('pointerup', () => {
    if (!dragging) return;
    dragging = false;
    el.classList.remove('is-dragging');
    if (moved) {
      const blockClick = ev => { ev.preventDefault(); ev.stopPropagation(); };
      el.addEventListener('click', blockClick, { capture: true, once: true });
      setTimeout(() => el.removeEventListener('click', blockClick, { capture: true }), 80);
    }
  });
  if (prevBtn) prevBtn.addEventListener('click', () => { el.scrollBy({ left: -260, behavior: still() ? 'smooth' : 'auto' }); });
  if (nextBtn) nextBtn.addEventListener('click', () => { el.scrollBy({ left: 260, behavior: still() ? 'smooth' : 'auto' }); });
  el.addEventListener('scroll', syncBtns, { passive: true });
  window.addEventListener('resize', syncBtns, { passive: true });
  requestAnimationFrame(syncBtns);
}

installHorizontalScroller($('#head-nav'), $('#nav-scroll-prev'), $('#nav-scroll-next'));
installHorizontalScroller($('#filters'), null, null);

if (!location.hash) history.replaceState({ scrollY: 0, detailDepth: 0 }, '', C.route(state));
applyRoute();
document.body.classList.remove('is-booting');
document.body.classList.add('is-ready');
window.addEventListener('load', syncScrollProgress);
})();
