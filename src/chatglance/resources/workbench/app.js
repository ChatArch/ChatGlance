'use strict';
(() => {
  const $ = sel => document.querySelector(sel);
  const state = JSON.parse($('#bootstrap').content.textContent);
  const {signedIn, key, modules, custom, summary, bookmarks, layout} = state;
  const titles = {home:'工作台',server:'Server',projects:'项目',sites:'网站服务','account-limits':'订阅详情',
    settings:'工作台设置',bookmarks:'常用链接',link:'快捷链接',note:'便签'};
  const paths = {
    home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
    server:'M3 4h18v6H3zM3 14h18v6H3zM7 7h.1M7 17h.1',
    projects:'M4 3h13v18H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M2 17h15M7 3v8l3-2 3 2V3M20 6v13',
    sites:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20',
    'account-limits':'M4 4h14v4H4a2 2 0 0 1 0-4M2 6v12q0 2 2 2h17V8h-3m3 4h-5v4h5',
    plus:'M5 12h14M12 5v14', close:'M6 6l12 12M18 6 6 18',
    note:'M4 3h16v12l-6 6H4zM14 21v-6h6M8 8h8M8 12h4',
    link:'M13 5h6v6M19 5 9 15M10 5H4v15h15v-6',
    bookmarks:'M5 3h14v18l-7-5-7 5z',
    settings:'M4 7h4m4 0h8M8 5h4v4H8zM4 17h8m4 0h4m-8-2h4v4h-4z',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
    moon:'M21 14A10 10 0 0 1 10 3 9.5 9.5 0 1 0 21 14Z',
    sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
    logout:'M11 4H4v16h7M10 12h11m-5-5 5 5-5 5',arrow:'M4 12h16m-6-6 6 6-6 6',
    edit:'M4 16 17 3l4 4L8 20l-5 1zM14 6l4 4',menu:'M3 6h18M3 12h18M3 18h18',
    down:'M5 9l7 7 7-7',up:'M5 15l7-7 7 7',check:'M5 12l5 5L20 6'
  };
  const icon = name => '<svg class="glyph" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
  const esc = val => String(val ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const here = id => id === 'home' ? '/' : '/p/'+id;
  const url = id => id === 'server' ? '/server/' : '/'+id;
  const page = (key === 'home' || custom) && layout?.pages.find(p => p.id === key);
  const title = page ? page.title : titles[key];
  const action = (cmd, label, glyph, cls='') => '<button type="button" class="wb-btn '+cls+'" data-action="'+cmd+'">'+(glyph?icon(glyph):'')+esc(label)+'</button>';
  const mini = (cmd,label,glyph) => '<button type="button" class="wb-btn mini" aria-label="'+label+'" title="'+label+'" data-action="'+cmd+'">'+icon(glyph)+'</button>';
  const outside = (href,text) => href ? '<a href="'+esc(href)+'" '+(href.startsWith('/')?'':'target="_blank" rel="noopener noreferrer"')+'>'+text+'</a>' : text;
  const nav = (href, label, glyph, active) => '<a class="navlink" href="'+href+'" '+(active?'aria-current="page"':'')+'>'+icon(glyph)+'<span>'+esc(label)+'</span></a>';
  const visible = modules.filter(k=>!layout?.hidden.includes(k));
  const now = new Date();
  const date = now.toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});
  const login = '<a class="wb-btn primary" href="/login?next='+encodeURIComponent(location.pathname)+'">登录'+icon('arrow')+'</a>';
  const dialog = $('#dialog');
  const root = document.documentElement;
  function theme(mode) {
    root.dataset.theme = mode;
    $('#mode').innerHTML=mini('theme','切换主题',mode==='light'?'moon':'sun');
  }
  document.title=title+' · Glance';
  $('#rail').innerHTML='<a class="brand" href="/"><img width="32" height="32" src="/workbench-assets/logo.svg" alt="">Glance</a>'+
    '<nav>'+nav('/',layout?.pages[0].title||'首页','home',!custom&&key==='home')+
    visible.map(k=>nav(url(k),signedIn?titles[k]:'公开项目',k,!custom&&key===k)).join('')+
    (signedIn?'<div class="nav-title">我的页面</div>'+layout.pages.slice(1).map(p=>nav(here(p.id),p.title,'note',custom&&p.id===key)).join('')+
      action('new','新建页面','plus','add-page'):'')+'</nav><div class="bottom">'+
    (signedIn?nav('/settings','工作台设置','settings',!custom&&key==='settings')+action('logout','退出登录','logout','quiet'):'<span>ChatArch</span>')+'</div>';
  $('#header').innerHTML=mini('menu','打开导航','menu')+'<a class="mobile-brand" href="/">Glance</a>'+
    '<button class="find" data-action="search">'+icon('search')+'<span>搜索页面和链接</span><kbd>⌘ K</kbd></button>'+
    '<span class="today">'+esc(date)+'</span><span id="mode"></span>'+(signedIn?'<a class="avatar" aria-label="工作台设置" href="/settings">我</a>':login);
  theme(localStorage.getItem('glance-mode') || (matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'));
  const publicHome=!signedIn&&key==='home';
  $('#heading').innerHTML=publicHome?
    '<section class="vista"><div class="eyebrow">CHATARCH</div><h1>Glance</h1><p>浏览公开项目和常用链接</p><a class="wb-btn primary" href="/login">进入我的工作台'+icon('arrow')+'</a></section>':
    '<h1>'+esc(title)+'</h1>'+(page?action('edit','编辑页面','edit','primary'):'');
  function stamp(val,brief=false) {
    const t = new Date(val);
    if (!val||!Number.isFinite(+t)) return '暂无时间';
    const mins=Math.floor((Date.now()-t)/60000);
    if(!brief&&mins>=0&&mins<60) return mins?mins+' 分钟前':'刚刚';
    return t.toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})+(brief?'':' '+t.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}));
  }
  const cards=$('#work-content');
  const meter = n => Number.isFinite(n)?'<span class="meter"><i style="--p:'+Math.min(100,Math.round(n))+'%" class="'+(n>85?'warn':'')+'"></i>'+Math.round(n)+'%</span>':'<span>—</span>';
  const items = rows => '<div class="shortcut">'+rows.map((r,i)=>outside(r.url,'<span class="badge b'+(i%4)+'">'+esc((r.title||r.name).slice(0,1).toUpperCase())+'</span><span>'+esc(r.title||r.name)+'</span>'+icon('link'))).join('')+'</div>';
  function subscriptions(data) {
    if (!data) return '<p>订阅快照暂不可用</p>';
    const {ok,total,issues}=data.health;
    const stat='<div class="stat"><strong>'+ok+'<small> / '+total+'</small></strong> 项订阅正常</div>';
    if (!issues.length) return stat+'<p>'+data.resources.map(esc).join(' · ')+'</p>';
    return stat+'<div class="sub-health"><strong>'+issues.length+' 项需检查</strong><ul>'+
      issues.map(item=>'<li><a href="/account-limits#'+esc(item.anchor)+'">'+esc(item.label)+'</a>'+
        '<span>'+esc(item.reason)+'</span><small>'+esc(item.timing)+'</small></li>').join('')+'</ul></div>';
  }
  function widget(w) {
    const k=w.kind, data=summary[k], linked=modules.includes(k);
    let name = w.title||({server:'服务器概览',projects:'最近更新',bookmarks:signedIn?'常用链接':'快速访问'}[k]||titles[k]);
    let body='';
    if (k==='bookmarks') body=items(bookmarks);
    else if (k==='note') body='<div class="memo">'+esc(w.text)+'</div>';
    else if (k==='link') body=outside(w.url,esc(w.url)+' '+icon('link'));
    else if (k==='account-limits') body='<div data-sub-summary aria-live="polite">'+subscriptions(data)+'</div>';
    else if (!data) body='<p>快照暂不可用</p>';
    else if (k==='server') {
      body='<div class="stat"><strong>'+data.online+'<small> / '+data.total+'</small></strong> 台在线<a href="/server/tasks">服务任务 '+icon('arrow')+'</a></div>'+
       '<div class="metrics"><span>主机</span><span>CPU</span><span>内存</span>'+
       data.rows.map(r=>'<span><b class="dot '+(r.online?'':'warn')+'"></b>'+esc(r.name)+'</span>'+(r.online?meter(r.cpu)+meter(r.ram):'<span>采集异常</span><span>—</span>')).join('')+'</div>';
    } else if (k==='projects') body='<div class="stat"><strong>'+data.total+'</strong> '+(signedIn?'个仓库':'个公开仓库')+'<small>'+data.prs+' 个开放 PR</small></div>'+
      '<div class="recent">'+data.rows.map(r=>outside(r.url,icon('projects')+'<span>'+esc(r.name)+'</span><time>'+stamp(r.date,true)+'</time>')).join('')+'</div>';
    else if (k==='sites') body='<div class="stat"><strong>'+data.total+'</strong> 个站点<small>'+data.healthy+' 个健康</small></div>'+items(data.rows);
    return '<article class="tile '+(w.wide?'wide':'')+'"><div class="tile-head">'+icon(k)+
      (linked?'<a href="'+url(k)+'">'+esc(name)+icon('arrow')+'</a>':'<strong>'+esc(name)+'</strong>')+
      (data?.stamp?'<time title="'+esc(data.stamp)+'">'+stamp(data.stamp)+'</time>':'')+'</div>'+body+'</article>';
  }
  function available(k) {return modules.includes(k)||['bookmarks','note','link'].includes(k)}
  function settings(){
    return '<article class="tile wide"><h2>导航栏</h2><p>选择侧栏显示的模块。隐藏入口后，已有组件和访问权限保持不变。</p>'+
     modules.map(k=>'<label class="setting">'+icon(k)+'<strong>'+titles[k]+'</strong><span>'+url(k)+'</span><input type="checkbox" value="'+k+'" '+(visible.includes(k)?'checked':'')+'></label>').join('')+
     action('nav','保存导航','check','primary')+'</article><article class="tile wide"><h2>模块与环境</h2><p>Glance '+esc(state.version)+' · '+esc(location.host)+'</p>'+
     modules.map(k=>'<div class="setting">'+icon(k)+'<a href="'+url(k)+'">'+titles[k]+'</a><span>'+(k==='server'?'ChatServe · 只读':k==='projects'?'公开与私有':'仅自己')+'</span><time>'+ (summary[k]?stamp(summary[k].stamp):'暂无快照')+'</time></div>').join('')+
     '<p>ChatLogin 管理会话。Local 和 Public 使用同一份个人布局，需分别登录。服务凭据由各模块的 ChatEnv 配置管理。</p></article>';
  }
  if (page||publicHome) {
    const widgets=page?page.widgets.filter(w=>available(w.kind)):[...(modules.includes('projects')?[{kind:'projects'}]:[]),{kind:'bookmarks'}];
    cards.className='board';
    cards.innerHTML=widgets.map(widget).join('')||'<article class="tile wide empty">还没有组件。'+action('edit','添加组件','plus')+'</article>';
  } else if (key==='settings') {
    cards.className='board';
    cards.innerHTML=settings();
  }
  const subscriptionTiles = cards.querySelectorAll('[data-sub-summary]');
  if (signedIn && subscriptionTiles.length && /^https?:$/.test(location.protocol)) {
    let busy=false;
    async function updateSubscriptions() {
      if (busy || document.hidden) return;
      busy=true;
      try {
        const response=await fetch('/api/workbench/subscriptions',{cache:'no-store',signal:AbortSignal.timeout(10000)});
        if (response.status===401 || response.status===403) {
          location.reload();
          return;
        }
        if (!response.ok) throw Error('snapshot unavailable');
        const data=await response.json();
        const changed=JSON.stringify(data)!==JSON.stringify(summary['account-limits']);
        const html=subscriptions(data);
        for (const tile of subscriptionTiles) {
          if (changed || tile.querySelector('[data-sub-disconnected]')) {
            tile.innerHTML=html;
          }
          const time=tile.parentElement.querySelector('.tile-head time');
          if (time && data.stamp) {
            time.title=data.stamp;
            time.textContent=stamp(data.stamp);
          }
        }
        summary['account-limits']=data;
      } catch {
        for (const tile of subscriptionTiles) {
          if (!tile.querySelector('[data-sub-disconnected]')) {
            tile.insertAdjacentHTML('afterbegin','<strong data-sub-disconnected>订阅更新失败，以下为上次读取的内容。</strong>');
          }
        }
      } finally { busy=false; }
    }
    setInterval(updateSubscriptions,60000);
    document.addEventListener('visibilitychange',updateSubscriptions);
    window.addEventListener('pageshow',event=>{if(event.persisted) updateSubscriptions();});
  }
  function openDialog(heading,content,footer=''){
    dialog.innerHTML='<div class="popup-head"><h2>'+esc(heading)+'</h2>'+mini('close','关闭','close')+'</div>'+
      '<div class="popup-body">'+content+'</div><div class="popup-foot"><span role="alert"></span>'+footer+'</div>';
    if(!dialog.open) dialog.showModal();
  }
  function find(){
    const rows=[{title:layout?.pages[0].title||'首页',url:'/'},...modules.map(k=>({title:titles[k],url:url(k)})),
      ...(layout?.pages.slice(1).map(p=>({title:p.title,url:here(p.id)}))||[]),...bookmarks,
      ...(layout?.pages.flatMap(p=>p.widgets.filter(w=>w.kind==='link'))||[])];
    openDialog('搜索','<input id="query" type="search" aria-label="搜索" placeholder="页面名称或网址" autofocus><div id="results"></div>');
    const input=$('#query');
    input.oninput=()=>{
      const q=input.value.trim().toLowerCase();
      $('#results').innerHTML=rows.filter(r=>(r.title+' '+r.url).toLowerCase().includes(q))
        .map(r=>outside(r.url,esc(r.title)+icon('arrow'))).join('')||'<p>没有匹配的结果</p>';
    };
    input.onkeydown=e=>{if(e.key==='Enter')$('#results a')?.click()};
    input.oninput();
  }
  function message(text) {
    if(dialog.open) $('#dialog [role=alert]').textContent=text;
    else {$('#toast').hidden=false;$('#toast').textContent=text;setTimeout(()=>{$('#toast').hidden=true},4000)}
  }
  let busy=false;
  async function persist(next, path, logout=false) {
    if(busy) return;
    busy=true;
    try {
      const session=await (await fetch('/auth/session')).json();
      if (!session.authenticated) throw Error('登录已过期，请重新登录');
      const r=await fetch(logout?'/auth/logout':'/api/workbench/layout',{
        method:logout?'POST':'PUT',headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf_token},
        body:JSON.stringify(next)
      });
      if(!r.ok) throw Error(r.status===413?'页面内容太多，请精简后再保存':(await r.json()).detail||'保存失败');
      location.assign(path);
    } catch(e) {message(e.message);busy=false}
  }
  let draft, isNew;
  function editor() {
    const entries=draft.widgets;
    const choices=[...modules,'bookmarks','note','link'].filter(k=>available(k)&&
      (['note','link'].includes(k)||!entries.some(w=>w.kind===k)));
    openDialog(isNew?'新建页面':'编辑页面',
      '<label>页面名称<input id="name" maxlength="36" value="'+esc(draft.title)+'" placeholder="例如 开发看板"></label>'+
      (isNew?'<label>页面路径　/p/<input id="slug" maxlength="32" value="'+esc(draft.id)+'"></label>':'')+
      '<h3>页面组件</h3><div id="entries">'+entries.map((w,i)=>
        '<div class="entry" data-index="'+i+'"><div class="entry-head">'+icon(w.kind)+'<strong>'+titles[w.kind]+'</strong>'+
        action('width',w.wide?'整行':'半行',null,'size')+(i?mini('up','上移','up'):'')+(i<entries.length-1?mini('down','下移','down'):'')+
        mini('remove','移除','close')+'</div>'+
        (w.kind==='link'||w.kind==='note'?'<input data-field="title" aria-label="组件标题" placeholder="标题" maxlength="36" value="'+esc(w.title)+'">'+
        (w.kind==='link'?'<input data-field="url" aria-label="网址" placeholder="https://" maxlength="2048" value="'+esc(w.url)+'">':
        '<textarea data-field="text" rows="3" maxlength="1600" aria-label="便签内容" placeholder="写下想记住的内容">'+esc(w.text)+'</textarea>'):'')+'</div>').join('')+'</div>'+
      '<h3>添加组件</h3><div class="choices">'+choices.map(k=>action('add-'+k,titles[k],k)).join('')+'</div>',
      (!isNew&&custom?action('delete','删除页面',null,'danger'):'')+action('close','取消')+action('save',isNew?'创建':'保存', 'check','primary'));
    $('#name').oninput=e=>draft.title=e.target.value;
    if(isNew) $('#slug').oninput=e=>draft.id=e.target.value;
    $('#entries').oninput=e=>{
      const i=Number(e.target.closest('.entry').dataset.index);
      draft.widgets[i][e.target.dataset.field]=e.target.value;
    };
  }
  function change(cmd,el){
    if (cmd==='new'||cmd==='edit') {
      isNew=cmd==='new';
      let i=1;
      while(layout.pages.some(p=>p.id==='page-'+i)) i++;
      draft=isNew?{id:'page-'+i,title:'',widgets:[]}:structuredClone(page);
      editor();$('#name').focus();return;
    }
    if(cmd==='nav'){
      const hidden=[...cards.querySelectorAll('input:not(:checked)')].map(e=>e.value);
      return persist({...layout,hidden},'/settings');
    }
    if(cmd==='delete'){
      if(confirm('删除当前页面及其组件？此操作无法撤销。'))
        persist({...layout,pages:layout.pages.filter(p=>p.id!==key)},'/');
      return;
    }
    if(cmd==='save'){
      draft.title=draft.title.trim();
      if(!draft.title)return message('请填写页面名称');
      if(isNew&&(!/^[a-z][a-z0-9-]{0,31}$/.test(draft.id)||layout.pages.some(p=>p.id===draft.id)))
        return message('路径不能重复，请用小写字母开头，可含数字和短横线');
      const pages=isNew?[...layout.pages,draft]:layout.pages.map(p=>p.id===key?draft:p);
      return persist({...layout,pages},here(draft.id));
    }
    const widgets=draft.widgets;
    const i=Number(el.closest('.entry')?.dataset.index);
    const scroll=$('.popup-body').scrollTop;
    if(cmd.startsWith('add-')){
      if(widgets.length>=24)return message('每页最多 24 个组件');
      widgets.push({kind:cmd.slice(4),wide:false});
    }
    if(cmd==='remove')widgets.splice(i,1);
    if(cmd==='width')widgets[i].wide=!widgets[i].wide;
    if(cmd==='up'||cmd==='down'){
      const j=i+(cmd==='up'?-1:1);
      [widgets[i],widgets[j]]=[widgets[j],widgets[i]];
    }
    editor();
    $('.popup-body').scrollTop=cmd.startsWith('add-')?$('.popup-body').scrollHeight:scroll;
  }
  document.addEventListener('click',e=>{
    const cmdEl=e.target.closest('[data-action]');
    const cmd=cmdEl?.dataset.action;
    if(cmd==='menu')return root.classList.toggle('menu-open');
    if(!e.target.closest('#rail')||cmd)root.classList.remove('menu-open');
    if(!cmd)return;
    if(cmd==='theme'){
      const mode=root.dataset.theme==='light'?'dark':'light';
      localStorage.setItem('glance-mode',mode);return theme(mode);
    }
    if(cmd==='search')return find();
    if(cmd==='close')return dialog.close();
    if(cmd==='logout')return persist({},'/',true);
    if(signedIn)change(cmd,cmdEl);
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape')root.classList.remove('menu-open');
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&!dialog.open){e.preventDefault();find()}
  });
  addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
})();
