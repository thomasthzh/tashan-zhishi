/* Shared pure contracts. No network, DOM, or dependency is required. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.DirectoryCore = api;
})(typeof window === 'object' ? window : globalThis, function () {
  'use strict';
  const KEY = 'builders-favorites-v1', LEGACY = 'builders-saved-v1', OP = 'builders-favorites-op-v1:';
  const filters = {
    authors: [['all','全部作者'],['chinese','中文圈'],['ai','AI 实践'],['bilibili','B 站作者'],['multi','多个作品'],['latest','最近发现']],
    software: [['all','全部作品'],['repo','有源码'],['open','已核实开源'],['vibe','Vibe 编程'],['new','最近发现与更新']],
    agents: [['all','全部 Agent'],['media','图片与视频'],['studio','类似 MiniMax Design'],['strong','优先看'],['selfhost','可自托管'],['通用执行','通用执行'],['业务自动化','业务自动化'],['运行平台','运行平台'],['开发框架','开发框架'],['邻近方向','邻近方向']],
    learning: [['all','全部资料'],['体系结构与硬件','体系结构与硬件'],['网络与协议','网络与协议'],['安全与攻防','安全与攻防'],['编程语言与编译','编程语言与编译'],['系统与内核','系统与内核'],['软件工程','软件工程'],['算法与数据结构','算法与数据结构'],['数据库与分布式','数据库与分布式'],['编码与解码','编码与解码'],['Agent 与智能体','Agent 与智能体'],['知识体系与课程','知识体系与课程'],['new','最近发现']],
    xhh: [['all','全部来源'],['favourite','我的收藏'],['blogger','博主推荐'],['体系结构与硬件','体系结构与硬件'],['网络与协议','网络与协议'],['安全与攻防','安全与攻防'],['编程语言与编译','编程语言与编译'],['系统与内核','系统与内核'],['软件工程','软件工程'],['算法与数据结构','算法与数据结构'],['数据库与分布式','数据库与分布式'],['编码与解码','编码与解码'],['Agent 与智能体','Agent 与智能体'],['知识体系与课程','知识体系与课程'],['new','最近发现']],
    signals: [['all','全部信源'],['fast','每日以上'],['zh','中文源'],['feed','有订阅源'],['AI 日报 / 聚合','AI 日报'],['官方发布源','官方发布'],['价格 / 成本情报','价格情报'],['基础设施 / 价格雷达','基础设施雷达'],['工具目录 / 排行','工具目录'],['社区 / 热榜','社区热榜'],['模型发布 / Changelog','模型 Changelog'],['优惠 / 折扣情报','优惠情报'],['漏洞 / 安全情报','漏洞安全'],['论文 / 研究速递','论文速递'],['榜单 / 评测','榜单评测'],['数据集 / 模型库','数据集模型库'],['域名 / 证书情报','域名证书']],
    aigc: [['all','全部收录'],['strong','优先看'],['new','最近发现'],['AI 图片生成','图片生成'],['短视频创作','短视频'],['电影与影视创作','电影影视'],['字幕与转写','字幕转写'],['剪辑与自动成片','剪辑成片'],['配音与语音合成','配音合成'],['语音克隆','语音克隆'],['图生视频','图生视频'],['成本与开支平衡','成本平衡'],['稳定输出策略','稳定输出'],['真人质感','真人质感'],['低成本高质量视频生成','低价高质量视频'],['Skill 与 Agent Harness','Skill 与 Harness'],['open','开源可学源码']],
    games: [['all','全部收录'],['strong','优先看'],['new','最近发现'],['工具与引擎','工具与引擎'],['教程与路线','教程路线'],['美术资产','美术资产'],['玩法与关卡','玩法关卡'],['模组与插件','模组插件'],['性能与优化','性能优化'],['发行与商业化','发行商业化'],['AI 与游戏开发','AI 与游戏'],['open','开源可学源码']],
    competitors: [['all','全部竞品'],['new','最近发现'],['zh','中文站'],['en','英文站'],['already','本站已收录'],['unverified','未实访'],['AI 工具目录（海外）','海外 AI 目录'],['AI 工具导航（中文）','中文 AI 导航'],['AI 榜单与对比','AI 榜单'],['GitHub 与开源发现','GitHub 与开源'],['产品发布与发现','产品发布'],['清单聚合与导航','清单聚合'],['设计灵感与案例库','设计灵感'],['中文社区与独立开发','中文社区']],
    'ui-motion': [['all','全部收录'],['strong','优先精读'],['交互案例与灵感','交互案例与灵感'],['动效库与引擎','动效库与引擎'],['组件与微交互','组件与微交互'],['系统教程与指南','系统教程与指南'],['设计系统与工具','设计系统与工具'],['open','开源可学源码']],
    'web-cases': [['all','全部案例'],['strong','标杆必读'],['审美','审美'],['交互','交互'],['管理','管理'],['布局','布局'],['AI API中转与算力网关','AI中转与网关'],['SaaS管理后台与控制台','SaaS管理台'],['前卫官网与营销着陆页','前卫官网'],['开源设计系统与后台模板','开源模板/组件'],['成熟商业产品与经营模式','商业产品与经营'],['开发者平台与文档站','开发者平台'],['open','开源可学源码']],
    secops: [['all','全部收录'],['strong','标杆必读'],['WAF与边缘防护','WAF与防护'],['流量分析与Bot识别','流量与Bot'],['监控告警与可观测','监控可观测'],['漏洞扫描与安全审计','安全审计'],['服务器与容器运维','运维面板'],['零信任与身份安全','零信任IAM'],['open','开源可学源码']],
    awesome: [['all','全部清单'],['strong','镇馆必藏'],['编程语言与系统','语言与系统'],['AI与大模型','AI与大模型'],['前端与设计交互','前端与设计'],['后端与架构数据','后端与架构'],['安全运维与云原生','安全与运维'],['工具效率与独立开发','效率与独立开发']],
    'software-craft': [['all','全部软件'],['strong','殿堂标杆'],['UI','UI'],['设计','设计'],['功能','功能'],['管理','管理'],['前后端设计','前后端设计'],['桌面效率与开发工具','开发与效率'],['创意影音与设计软件','创意与影音'],['笔记协作与知识软件','笔记与协作'],['系统工具与终端网络','系统与终端'],['移动与跨端旗舰应用','移动与跨端'],['open','开源可学源码']],
    'jiahao-craft': [['all','全部精选'],['strong','嘉豪必看'],['WebGL与Shader渲染','WebGL与Shader'],['微交互与物理动效','微交互与物理'],['CSS与矢量动效','CSS与矢量'],['标杆创意官网','标杆官网'],['空间与音画实验','空间与音画'],['创意组件与游乐场','创意组件'],['open','开源可学源码']],
    favorites: [['all','全部收藏'],['authors','开发者'],['software','作品'],['links','独立链接']]
  };
  function safeURL(value) { try {const u = new URL(value); return /^https?:$/.test(u.protocol) ? u.href : '';} catch {return '';} }
  function hostname(value) { try {return new URL(value).hostname.replace(/^www\./,'');} catch {return '';} }
  function escapeHTML(value) {return String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
  function searchText(x) {if(typeof x==='string')return x.toLowerCase(); if(Array.isArray(x))return x.map(searchText).join(' '); if(x&&typeof x==='object')return Object.values(x).map(searchText).join(' '); return '';}
  function record(x) {
    if(!x || typeof x!=='object')return null;
    const url=safeURL(x.url); if(!url)return null;
    return {id:'link:'+url,url,name:String(x.name||hostname(url)).slice(0,500),kind:['authors','software','links'].includes(x.kind)?x.kind:'links',description:String(x.description||'').slice(0,2000)};
  }
  function normalizeState(s={}) {
    const view=filters[s.view]?s.view:'authors';
    const validSort=['newest','oldest','name','recommended','kind','stars'].includes(s.sort)&&!(view!=='signals'&&view!=='competitors'&&s.sort==='kind');
    return {view,filter:filters[view].some(x=>x[0]===s.filter)?s.filter:'all',query:String(s.query||'').slice(0,500),sort:validSort?s.sort:(view==='competitors'?'recommended':'newest'),page:Math.max(1,Math.min(10000,parseInt(s.page,10)||1)),detail:String(s.detail||'').slice(0,150)};
  }
  function parseRoute(hash) {
    try {const [path,query='']=hash.replace(/^#/,'').split('?'); const [view,filter]=path.split('/').map(decodeURIComponent);const q=new URLSearchParams(query);return normalizeState({view,filter,query:q.get('q'),sort:q.get('sort'),page:q.get('page'),detail:q.get('detail')});} catch {return normalizeState();}
  }
  function route(input) {
    const s=normalizeState(input),q=new URLSearchParams();
    if(s.query)q.set('q',s.query);if(s.sort!=='newest')q.set('sort',s.sort);if(s.page>1)q.set('page',s.page);if(s.detail)q.set('detail',s.detail);
    return '#'+s.view+(s.filter!=='all'?'/'+encodeURIComponent(s.filter):'')+(q.size?'?'+q:'');
  }
  function matches(x,view,f,data) {
    if(view==='authors')return f==='all'||f==='chinese'&&x.chinese||f==='ai'&&x.ai||f==='bilibili'&&x.bilibili_url||f==='multi'&&x.multi||f==='latest'&&x.round===(data.latest_author_round??data.latest_round);
    if(view==='software')return f==='all'||f==='repo'&&x.repo||f==='open'&&x.openness==='开源'||f==='vibe'&&x.vibe_coded||f==='new'&&(x.round===data.latest_round||x.updated_round===data.latest_round);
    if(view==='agents')return !!x.agent_profile&&(f==='all'||f==='media'&&x.agent_profile.media?.length||f==='studio'&&x.agent_profile.studio||f==='strong'&&x.agent_profile.fit==='优先看'||f==='selfhost'&&x.agent_profile.self_host||f===x.agent_profile.group);
    if(view==='learning')return !!x.learning_profile&&(f==='all'||f==='new'&&(x.round===data.latest_round||x.updated_round===data.latest_round)||f===x.learning_profile.group);
    if(view==='xhh')return !!x.xhh_source&&(f==='all'||f==='favourite'&&x.xhh_source.from_favourite===true||f==='blogger'&&x.xhh_source.from_favourite!==true||f==='new'&&(x.round===data.latest_round||x.updated_round===data.latest_round)||f===x.learning_profile?.group);
    if(view==='signals')return f==='all'||f==='fast'&&(x.cadence==='小时级'||x.cadence==='每日多次'||x.cadence==='每日')||f==='zh'&&x.language==='中文'||f==='feed'&&!!x.feed_url||f===x.kind;
    if(view==='ui-motion')return !!x.ui_motion_profile&&(f==='all'||f==='strong'&&x.ui_motion_profile.fit==='优先精读'||f==='open'&&x.openness==='开源'||f===x.ui_motion_profile.group);
    if(view==='web-cases')return !!x.web_case_profile&&(f==='all'||f==='strong'&&x.web_case_profile.fit==='标杆必读'||f==='open'&&x.openness==='开源'||['审美','交互','管理','布局'].includes(f)&&(x.web_case_profile.dimensions||[]).includes(f)||f===x.web_case_profile.group);
    if(view==='secops')return !!x.secops_profile&&(f==='all'||f==='strong'&&x.secops_profile.fit==='标杆必读'||f==='open'&&x.openness==='开源'||f===x.secops_profile.group);
    if(view==='awesome')return !!x.awesome_profile&&(f==='all'||f==='strong'&&x.awesome_profile.fit==='镇馆必藏'||f===x.awesome_profile.group);
    if(view==='software-craft')return !!x.software_craft_profile&&(f==='all'||f==='strong'&&x.software_craft_profile.fit==='殿堂标杆'||f==='open'&&x.openness==='开源'||['UI','设计','功能','管理','前后端设计'].includes(f)&&(x.software_craft_profile.dimensions||[]).includes(f)||f===x.software_craft_profile.group);
    if(view==='aigc')return !!x.aigc_profile&&(f==='all'||f==='strong'&&x.aigc_profile.fit==='优先看'||f==='open'&&x.openness==='开源'||f==='new'&&(x.round===data.latest_round||x.updated_round===data.latest_round)||f===x.aigc_profile.group);
    if(view==='games')return !!x.game_profile&&(f==='all'||f==='strong'&&x.game_profile.fit==='优先看'||f==='open'&&x.openness==='开源'||f==='new'&&(x.round===data.latest_round||x.updated_round===data.latest_round)||f===x.game_profile.group);
    if(view==='jiahao-craft')return !!x.jiahao_craft_profile&&(f==='all'||f==='strong'&&x.jiahao_craft_profile.fit==='嘉豪必看'||f==='open'&&x.openness==='开源'||f===x.jiahao_craft_profile.group);
    if(view==='competitors')return f==='all'||f==='new'&&x.round===data.latest_round||f==='zh'&&x.language==='中文'||f==='en'&&x.language==='英文'||f==='already'&&x.already_in_catalog||f==='unverified'&&x.verified_level==='未实访'||f===x.kind;
    return f==='all'||f===x.kind;
  }
  function select(data,state,favorites=[],index=new Map()) {
    const s=normalizeState(state),terms=s.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const source=s.view==='authors'?data.authors:s.view==='favorites'?favorites:s.view==='signals'?(data.signals||[]):s.view==='competitors'?(data.competitors||[]):data.software;
    const favPos=s.view==='favorites'?new Map(favorites.map((x,i)=>[x.id,i])):null;
    const dateKey=x=>String(x.verified_date||x.latest_at||'');
    return source.filter(x=>matches(x,s.view,s.filter,data)&&terms.every(t=>(index.get(x.id)||searchText(x)).includes(t))).sort((a,b)=>{
      if(s.sort==='name')return a.name.localeCompare(b.name,'zh-CN');
      if(s.sort==='stars')return (b.stars||0)-(a.stars||0)||a.name.localeCompare(b.name,'zh-CN');
      if(s.sort==='newest'){
        if(favPos)return (favPos.get(b.id)??0)-(favPos.get(a.id)??0);
        return ((b.updated_round||b.round||0)-(a.updated_round||a.round||0))||dateKey(b).localeCompare(dateKey(a))||b.id.localeCompare(a.id,undefined,{numeric:true});
      }
      if(s.sort==='oldest'){
        if(favPos)return (favPos.get(a.id)??0)-(favPos.get(b.id)??0);
        return ((a.round||a.updated_round||0)-(b.round||b.updated_round||0))||dateKey(a).localeCompare(dateKey(b))||a.id.localeCompare(b.id,undefined,{numeric:true});
      }
      if(s.view==='agents')return s.filter==='studio'?(a.agent_profile.studio.rank??100)-(b.agent_profile.studio.rank??100):(a.agent_profile.priority??100)-(b.agent_profile.priority??100);
      if(s.view==='learning')return (a.learning_profile.priority??100)-(b.learning_profile.priority??100);
      if(s.view==='xhh')return (a.learning_profile?.priority??100)-(b.learning_profile?.priority??100);
      if(s.view==='signals')return s.sort==='kind'?(a.kind||'').localeCompare(b.kind||'','zh-CN')||(b.active_days_30d||0)-(a.active_days_30d||0)||a.name.localeCompare(b.name,'zh-CN'):(b.active_days_30d||0)-(a.active_days_30d||0)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='aigc')return (a.aigc_profile.priority??100)-(b.aigc_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='games')return (a.game_profile.priority??100)-(b.game_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='ui-motion')return (a.ui_motion_profile.priority??100)-(b.ui_motion_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='web-cases')return (a.web_case_profile.priority??100)-(b.web_case_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='secops')return (a.secops_profile.priority??100)-(b.secops_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='awesome')return (a.awesome_profile.priority??100)-(b.awesome_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='software-craft')return (a.software_craft_profile.priority??100)-(b.software_craft_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='jiahao-craft')return (a.jiahao_craft_profile.priority??100)-(b.jiahao_craft_profile.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      if(s.view==='competitors')return s.sort==='kind'?(a.kind||'').localeCompare(b.kind||'','zh-CN')||(a.priority??100)-(b.priority??100):(a.priority??100)-(b.priority??100)||a.name.localeCompare(b.name,'zh-CN');
      return s.view==='favorites'?0:(a.rank??80)-(b.rank??80);
    });
  }
  function bookmarkHTML(rows,title,backup=true) {
    return '<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">\n<TITLE>'+escapeHTML(title)+'</TITLE>\n<H1>'+escapeHTML(title)+'</H1>\n<p>共 '+rows.length+' 个链接。可导入浏览器书签'+(backup?'，或在收藏册中导入恢复。':'。')+'</p>\n<DL><p>\n'+rows.map(x=>'<DT><A HREF="'+escapeHTML(x.url)+'">'+escapeHTML(x.name)+'</A>').join('\n')+'\n</DL><p>\n'+(backup?'<script id="builders-favorites-data" type="application/json">'+JSON.stringify({version:1,favorites:rows}).replace(/</g,'\\u003c')+'<\/script>':'');
  }
  function importRows(parsed) {
    const rows=Array.isArray(parsed)?parsed:parsed?.favorites;
    if(!Array.isArray(rows))throw new Error('文件中未找到收藏列表');
    const valid=rows.map(record).filter(Boolean);
    if(rows.length&&!valid.length)throw new Error('文件中没有有效的 HTTP(S) 收藏链接');
    return valid;
  }
  class Favorites {
    constructor(storage,items=[]) {this.storage=storage;this.items=new Map(items.map(x=>[x.id,x]));this.saved=new Map();this.pending=new Map();this.unavailable=false;this.read();}
    read() {
      try {
        const raw=this.storage.getItem(KEY),next=new Map();
        if(raw!==null) {const rows=JSON.parse(raw);if(!Array.isArray(rows))throw Error('INVALID_STORAGE');for(const x of rows){const f=record(x);if(f)next.set(f.url,f);}}
        else {for(const id of JSON.parse(this.storage.getItem(LEGACY)||'[]')){const x=this.items.get(id);if(x){const f=record({...x,kind:id.startsWith('author-')?'authors':'software'});if(f)next.set(f.url,f);}}}
        for(let i=0;i<this.storage.length;i++){const key=this.storage.key(i);if(!key?.startsWith(OP))continue;try{const url=safeURL(decodeURIComponent(key.slice(OP.length))),op=JSON.parse(this.storage.getItem(key));if(!url)continue;if(op.record===null)next.delete(url);else{const f=record(op.record);if(f&&f.url===url)next.set(url,f);}}catch{/* An invalid independent operation cannot discard other favorites. */}}
        for(const [url,f] of this.pending)f===null?next.delete(url):next.set(url,f);
        this.saved=next;this.unavailable=this.pending.size>0;
      } catch {this.unavailable=true;}
      return this.saved;
    }
    apply(x,remove=false) {
      const f=record(x);if(!f)return false;
      this.read();
      this.pending.set(f.url,remove?null:f);
      remove?this.saved.delete(f.url):this.saved.set(f.url,f);
      try {
        // A distinct storage item per URL avoids lost concurrent changes in other tabs.
        for(const [url,pending] of this.pending){this.storage.setItem(OP+encodeURIComponent(url),JSON.stringify({record:pending}));this.pending.delete(url);}
        this.read();
        this.storage.setItem(KEY,JSON.stringify([...this.saved.values()]));this.unavailable=false;
      }catch{this.unavailable=true;}
      return true;
    }
    merge(rows) {this.read();let added=0;for(const f of rows){if(!this.saved.has(f.url)){this.apply(f);added++;}}return added;}
  }
  return {KEY,LEGACY,OP,filters,safeURL,hostname,escapeHTML,searchText,record,normalizeState,parseRoute,route,matches,select,bookmarkHTML,importRows,Favorites};
});
