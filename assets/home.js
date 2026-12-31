(() => {
  'use strict';
  if (!document.getElementById('desktopPanel') || !desktopBridgeState.enabled) return;
  document.body.classList.add('jett-home');
  const $ = id => document.getElementById(id);
  const t = text => window.JETTI18n?.translate(text) || text;
  const el = (tag,text='',cls='') => {const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
  const paths={
    analytics:'M4 20V5M4 20h17M7 14l4-4 4 3 5-7m-5 0h5v5',
    ball:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M5.3 5.3l13.4 13.4M5.3 18.7 18.7 5.3M10 2.9q1.7 9 11.1 11.1M2.9 10q9 1.7 11.1 11.1',
    soccer:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 7l5 3.7-2 5.7H9l-2-5.7zM12 7V3M7 10.7 3.1 9M9 16.4l-2.6 3M15 16.4l2.6 3M17 10.7 21 9',
    volleyball:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M12 12q-1-6-5-8M12 12q-4.5 4-9 3M12 12q6 1.5 8 5M12 3q4 4 4.6 10.7M18 19.2q-6-4.2-10.5-4.5M6 19q4.5.2 8.4-4',
    badminton:'m4 15 4.6 4.6a3.25 3.25 0 0 1-4.6-4.6zM4 15l5-12q.6-1.5 2-.6l2.8 1.8 3.4.8 1.8 1.8.9 3.4 1.7 2.8q.7 1.2-.6 2L8.6 19.6M6.4 14l7.4-9.8M9.6 17l10.3-6.8',
    tabletennis:'M8 18c3.8-1.5 6.4 3.8 11.7-2.3A8 8 0 0 0 8.3 4.4C2 9.7 7 12.4 5.7 15.4L2 19l3 3zM5.1 10.5l8.5 8.4M22 20a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
    tennis:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M3 14A9 9 0 0 0 14 3M10 21A9 9 0 0 1 21 10',
    grid:'M3 4.5A1.5 1.5 0 0 1 4.5 3h4A1.5 1.5 0 0 1 10 4.5v4A1.5 1.5 0 0 1 8.5 10h-4A1.5 1.5 0 0 1 3 8.5zM14 4.5A1.5 1.5 0 0 1 15.5 3h4A1.5 1.5 0 0 1 21 4.5v4A1.5 1.5 0 0 1 19.5 10h-4A1.5 1.5 0 0 1 14 8.5zM3 15.5a1.5 1.5 0 0 1 1.5-1.5h4A1.5 1.5 0 0 1 10 15.5v4A1.5 1.5 0 0 1 8.5 21h-4A1.5 1.5 0 0 1 3 19.5zM14 15.5a1.5 1.5 0 0 1 1.5-1.5h4a1.5 1.5 0 0 1 1.5 1.5v4a1.5 1.5 0 0 1-1.5 1.5h-4a1.5 1.5 0 0 1-1.5-1.5z',
    chevron:'m9 6 6 6-6 6',
    clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6.8v5.5l3.5 2.1',
    history:'M3 11a9 9 0 1 1 1.7 6M3 5.5V11h5.2M12 7.5v5l3.1 1.8',
    folder:'M2.5 7.5V6q0-2 2-2h5l2.6 2.6h7.4q2 0 2 2V18q0 2-2 2h-15q-2 0-2-2zM3 10h18',
    folderopen:'M3 19 5.8 11q.3-1 1.5-1h13.5q1.6 0 1.1 1.4l-2.6 7.2q-.4 1.1-1.8 1.1H4q-2 0-2-2V6a2 2 0 0 1 2-2h5l2.5 2.6H18a2 2 0 0 1 2 2V10',
    plus:'M5 12h14M12 5v14',
    close:'M6 6l12 12M6 18 18 6',
    settings:'m9.8 2-.6 2.3-2.1 1.2-2.3-.6-2.2 3.8L4.3 10v3.8l-1.7 1.5 2.2 3.8 2.4-.6 2 1.2.6 2.3h4.4l.6-2.3 2.1-1.2 2.3.6 2.2-3.8-1.7-1.5V10l1.7-1.3-2.2-3.8-2.3.6-2.1-1.2-.6-2.3zM15.6 12a3.6 3.6 0 1 1-7.2 0 3.6 3.6 0 1 1 7.2 0',
    check:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0m-13 0 2.8 2.8 5.5-5.6',
    search:'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0zM16 16l5 5',
    more:'M5 12h.01M12 12h.01M19 12h.01',
    play:'M6.5 5.2Q6.5 3 8.4 4l11.3 6.9q1.7 1 0 2.2L8.4 20q-1.9 1-1.9-1.2z',
    chart:'M4 19.5h16M6.5 15V9M12 15V4m5.5 11v-4',
    offvideo:'m3 3 18 18M8.5 6H14q2 0 2 2v5.5m0-3.5 5-3v10l-1.5-.9M4 6q-2 0-2 2v8q0 2 2 2h10q1.2 0 1.7-.8',
    collapse:'m12 7-5 5 5 5m6-10-5 5 5 5',
    panel:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M9 4v16',
    down:'m6 9 6 6 6-6',
    completed:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0m-13 0 2.8 2.8 5.5-5.6',
    ready:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
    in_progress:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6h5',
    saved:'M4 4h12l4 4v12H4zM8 4v6h8V4M8 20v-6h8v6',
    local:'M4 5h16v11H4zM2 19h20',
    sort:'M12 4v16m-6-6 6 6 6-6',
    video:'M4 6h10q2 0 2 2v8q0 2-2 2H4q-2 0-2-2V8q0-2 2-2M16 10l5-3v10l-5-3'
  };
  const icon=name=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${name==='more'?3.6:1.7}" aria-hidden="true"><path d="${paths[name]||''}"/></svg>`;
  const sportIcon=id=>icon(({basketball:'ball',football:'soccer'})[id]||id);
  const quickMenu=(id,name,image,racket=false)=>{const modes=racket?[['personal','个人表现'],['singles','单打'],['doubles','双打'],['rotation','轮转对局']]:[['personal','个人表现'],['match','双队比赛'],['rotation','多队轮转']];return `<div class="jh-sport-menu" data-quick-sport="${id}"><button type="button" class="jh-sport-label" aria-expanded="false">${sportIcon(image)}<span data-jett-i18n="${name}">${name}</span><span class="jh-disclosure">${icon('chevron')}</span></button><div class="jh-sport-modes">${modes.map(([mode,label])=>`<button type="button" data-sport="${id}" data-mode="${mode}">${window.JETTSportModeIcons.markup(id,mode)}<span class="jh-mode-label" data-jett-i18n="${label}">${label}</span></button>`).join('')}</div></div>`;};
  const preserve=value=>{const n=el('span',String(value??''));n.dataset.jettPreserve='';return n;};
  const header=$('jettHomeHeader'),layout=document.querySelector('.layout'),modePanel=document.querySelector('.type-panel');
  const page=el('div','','jh-shell');page.id='jettHome';
  page.innerHTML=`
    <button type="button" id="jhShade" aria-label="关闭" tabindex="-1"></button>
    <aside class="jh-sidebar" id="jhRail">
      <div class="jh-brand"><img src="/assets/brand/jett-symbol.svg" alt=""><strong data-jett-preserve>JETT <span>DATA</span></strong><button type="button" id="jhFold" aria-label="关闭" aria-controls="jhRail">${icon('collapse')}</button></div>
      <div class="jh-scroll">
      <nav class="jh-nav" aria-label="比赛导航">
        <button type="button" data-view="all" class="active" aria-pressed="true">${icon('grid')}<span>比赛库</span><span id="jhCount">0</span></button>
        <button type="button" data-view="recent" aria-pressed="false">${icon('clock')}<span>最近打开</span></button>
        <button type="button" data-view="completed" aria-pressed="false">${icon('check')}<span>已完成</span></button>
      </nav>
      <div class="jh-quick" aria-label="按运动快速开始">
        <section class="jh-sport-group" aria-labelledby="jhTeamSports">
          <h3 id="jhTeamSports">团队运动</h3>
          <div class="jh-basketball" data-quick-sport="basketball">
            <button type="button" class="jh-sport-label" aria-expanded="false">${icon('ball')}<span>篮球</span><span class="jh-disclosure">${icon('chevron')}</span></button>
            <div class="jh-basketball-modes">
              <button type="button" data-new="personal">${window.JETTSportModeIcons.markup('basketball','personal')}个人记录</button>
              <button type="button" data-new="friendly">${window.JETTSportModeIcons.markup('basketball','friendly')}双队对抗</button>
              <button type="button" data-new="pickup">${window.JETTSportModeIcons.markup('basketball','pickup')}多队轮转</button>
            </div>
          </div>
          ${quickMenu('football','足球','soccer')}${quickMenu('volleyball','排球','volleyball')}
        </section>
        <section class="jh-sport-group" aria-labelledby="jhRacketSports">
          <h3 id="jhRacketSports">球拍运动</h3>
          ${quickMenu('badminton','羽毛球','badminton',true)}${quickMenu('tabletennis','乒乓球','tabletennis',true)}${quickMenu('tennis','网球','tennis',true)}
        </section>
      </div>
      </div><div class="jh-bottom"></div>
    </aside>
    <div class="jh-page"><div class="jh-wash" aria-hidden="true"></div>
      <p id="jhError" class="jh-error" role="status"></p>
      <section id="jhHeroSection" aria-label="最近打开"><div id="jhHero" class="jh-resume"></div></section>
      <section class="jh-library" aria-labelledby="jhLibraryTitle">
        <div class="jh-listbar">
          <h2 id="jhLibraryTitle">全部比赛</h2>
          <div class="jh-filters">
            <label class="jh-filter"><span class="jh-sr">状态</span><select id="jhStatus" aria-label="状态">
              <option value="all">全部状态</option><option value="in_progress">进行中</option><option value="completed">已完成</option>
              <option value="saved">已保存</option><option value="ready">待开始</option><option value="local">本地记录</option>
            </select></label>
            <label class="jh-filter"><span class="jh-sr">记录方式</span><select id="jhMode" aria-label="记录方式">
              <option value="all">全部运动 / 模式</option><option value="sport:football">足球</option><option value="sport:volleyball">排球</option>
              <option value="sport:badminton">羽毛球</option><option value="sport:tabletennis">乒乓球</option><option value="sport:tennis">网球</option>
              <option value="personal">个人记录</option><option value="friendly">双队对抗</option><option value="pickup">轮转活动</option>
              <option value="singles">单打</option><option value="doubles">双打</option>
            </select></label>
            <label class="jh-search">${icon('search')}<input id="jhSearch" type="search" placeholder="搜索比赛" aria-label="搜索比赛"><kbd data-jett-preserve>⌘ K</kbd></label>
          </div>
        </div>
        <div class="jh-sheet">
          <table class="jh-table">
            <thead><tr>
              <th scope="col">比赛</th><th scope="col" class="jh-mode-cell">记录方式</th>
              <th scope="col" class="jh-number">事件</th><th scope="col" class="jh-number">节次</th><th scope="col" class="jh-number">录像</th>
              <th scope="col" class="jh-state-cell">状态</th><th scope="col" class="jh-date-cell"><button type="button" id="jhSort">最近更新${icon('sort')}</button></th><th scope="col" class="jh-row-actions">操作</th>
            </tr></thead>
            <tbody id="jhMatches"></tbody>
          </table>
          <div id="jhEmpty" class="jh-empty" hidden></div>
        </div>
        <footer class="jh-list-footer">
          <button type="button" class="jh-text-btn" id="jhOpenOld">${icon('folderopen')}从文件夹打开旧比赛</button>
          <span class="jh-keyhint"><kbd>↑</kbd><kbd>↓</kbd><span>选择</span><kbd>↵</kbd><span>继续记录</span><kbd data-jett-preserve>⌘K</kbd><span>快速查找</span></span>
          <span id="jhRowCount"></span>
        </footer>
      </section>
    </div>`;
  const settingsButton=$('jettSettingsButton');
  header.after(page);
  page.querySelector('.jh-page').prepend(header);
  header.innerHTML=`<button id="jhUnfold" type="button" aria-label="比赛导航" aria-controls="jhRail">${icon('panel')}</button><h1 id="jhTitle">比赛库</h1>
    <div class="jh-page-actions">
      <button type="button" class="jh-btn" id="jhOpenFolder">${icon('folder')}打开文件夹</button>
      <button type="button" class="jh-btn" id="jhAnalytics">${icon('analytics')}<span data-jett-preserve></span></button>
      <button type="button" class="jh-btn jh-primary" id="jhNew">${icon('plus')}新建比赛 <kbd data-jett-preserve>⌘N</kbd></button>
    </div><section id="jhDrop" inert></section>`;
  if(!window.JETTAnalytics)$('jhAnalytics').remove();
  else {
    const label=$('jhAnalytics').querySelector('span');
    const translateAnalytics=()=>{label.textContent=window.JETTI18n?.language==='en'?'AI Analytics':'AI 数据分析'};
    translateAnalytics();
    document.addEventListener('jett:settings',translateAnalytics);
  }
  // The settings script may initialize at DOMContentLoaded. Keep its bound button.
  function placeSettings(){
    const button=settingsButton||$('jettSettingsButton');
    if(!button)return;
    button.title='设置';
    button.innerHTML=icon('settings');
    button.append(el('span','设置'));
    page.querySelector('.jh-bottom').append(button);
  }
  if(settingsButton)placeSettings();
  else document.addEventListener('DOMContentLoaded',placeSettings,{once:true});
  const drawer=el('dialog','','jh-drawer');drawer.id='jhDrawer';drawer.setAttribute('aria-labelledby','jhDrawerTitle');
  drawer.innerHTML=`<div class="jh-drawer-head"><h2 id="jhDrawerTitle">新建比赛</h2><button type="button" id="jhClose" class="jh-icon-btn" aria-label="关闭">${icon('close')}</button></div><div class="jh-drawer-body"><ol class="jh-steps"><li id="jhStepOne" aria-current="step"><b>1</b>视频与设置</li><li id="jhStepTwo"><b>2</b>球员名单</li><li><b>3</b>开始记录</li></ol><div id="jhModes"></div><div id="jhFolder" class="jh-folder">${icon('folder')}<strong id="jhFolderName" data-jett-preserve></strong><p id="jhFolderHint">视频只在原位置保存，比赛名称单独填写</p><div id="jhFolderControls"></div></div><div id="jhFormSlot"></div></div>`;
  document.body.append(drawer);$('jhModes').append(modePanel);$('jhFolderControls').append($('desktopPanel'));$('jhFormSlot').append(layout);
  const sportsFrame=el('iframe');sportsFrame.id='jhSportsSetup';sportsFrame.title=t('新建比赛');sportsFrame.hidden=true;drawer.append(sportsFrame);
  let sportsBusy=false;
  function openSport(sport,mode){if(busy||drawer.open)return;lastFocus=document.activeElement;drawer.dataset.sport=sport;drawer.querySelector('.jh-drawer-body').hidden=true;sportsFrame.hidden=false;sportsFrame.src='/sports.html?'+new URLSearchParams({new:sport,mode:mode||'',embed:'setup'});drawer.showModal();$('jhClose').focus();}
  window.addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==sportsFrame.contentWindow||!drawer.open||!drawer.dataset.sport)return;const data=e.data;if(data?.type==='jett:sport-busy'){sportsBusy=data.busy===true;$('jhClose').disabled=sportsBusy;}else if(data?.type==='jett:sport-close')closeDrawer();else if(data?.type==='jett:sport-created'&&typeof data.project==='string'&&data.project)location.href='/sports.html?project='+encodeURIComponent(data.project);});
  drawer.addEventListener('cancel',e=>{if(sportsBusy)e.preventDefault();});
  drawer.addEventListener('close',()=>{sportsBusy=false;$('jhClose').disabled=false;delete drawer.dataset.sport;sportsFrame.hidden=true;sportsFrame.removeAttribute('src');drawer.querySelector('.jh-drawer-body').hidden=false;});
  const hiddenPreview=$('jettPreviewButton');if(hiddenPreview)hiddenPreview.hidden=true;
  for(const b of modePanel.querySelectorAll('.type-button[data-type]:not(.history-button)')){
    const title=b.textContent;
    b.setAttribute('aria-label',title);
    const image=el('canvas','','jh-mode-motion');
    image.setAttribute('aria-hidden','true');
    const label=el('strong');
    label.innerHTML=window.JETTSportModeIcons.markup('basketball',b.dataset.type);
    label.append(el('span',title));
    b.replaceChildren(image,label);
    b.addEventListener('click',()=>sync());
  }
  const modeMotion=window.JETTModeMotion.attach(modePanel);
  drawer.addEventListener('close',()=>modeMotion.stop());
  let dateOrder=0;
  let view='all',busy=false,selected='',visible=[],lastFocus;
  let recent={};try{recent=JSON.parse(localStorage.getItem('jett.home.recent.v2')||'{}');if(!recent||typeof recent!=='object'||Array.isArray(recent))recent={};}catch{}
  function remember(r){recent[r.key]=new Date().toISOString();const latest=Object.entries(recent).sort((a,b)=>b[1].localeCompare(a[1])).slice(0,100);recent=Object.fromEntries(latest);try{localStorage.setItem('jett.home.recent.v2',JSON.stringify(recent));}catch{}}
  const label=mode=>({personal:'个人记录',friendly:'双队对抗',pickup:'多队轮转'})[mode]||'比赛资料';
  const recordLabel=r=>r.sport&&r.sport!=='basketball'?(window.JETTSports?.names[r.sport]||r.sport)+' · '+(r.project?.recording_mode==='personal'?'个人表现':r.project?.recording_mode==='rotation'?'轮转 · 胜场':r.project?.format==='team'?'双队比赛':r.project?.format==='doubles'?'双打':'单打'):label(r.mode);
  const statusLabel=status=>({in_progress:'进行中',completed:'已完成',saved:'已保存',ready:'待开始',local:'本地记录'})[status]||'已保存';
  function records(){const projects=desktopBridgeState.projects.filter(p=>p.has_events||p.has_draft||p.has_config||p.source_game_id||p.videos?.length),active=desktopBridgeState.project;if(active?.active){const i=projects.findIndex(p=>p.path===active.path);if(i>=0)projects[i]=active;else projects.unshift(active);}const ids=new Set(projects.map(p=>p.source_game_id).filter(Boolean));const result=projects.map(p=>({key:p.path,project:p,title:p.name,date:p.match_date,updated:p.updated_at,sport:p.sport||'basketball',mode:p.system_type,status:p.recording_status||'saved',count:p.event_count,quarter:p.current_quarter,videos:p.videos?.length,sort:p.updated_at||p.match_date||''}));for(const g of collectSavedGames())if(!ids.has(g.gameID))result.push({key:g.gameID,game:g,title:g.title,date:g.date,mode:g.systemType,status:'local',count:g.eventCount,quarter:g.quarter,sort:g.sortKey||g.date||''});return result.sort((a,b)=>(recent[b.key]||b.sort).localeCompare(recent[a.key]||a.sort));}
  function dateText(value){if(!value)return '—';const d=new Date(value);return Number.isNaN(d.getTime())?String(value):d.toLocaleDateString(window.JETT_LANGUAGE_CONFIG?.[window.JETTI18n?.language]?.locale||'zh-CN',{year:'numeric',month:'2-digit',day:'2-digit'});}
  function button(text,cls,action){const b=el('button',text,cls);b.type='button';b.onclick=action;return b;}
  const measures=[['count','条事件'],['quarter','节'],['videos','个视频']];
  function stats(r){
    const n=el('div','','jh-stats');
    for(const [field,unit] of measures){
      if(r[field]==null)continue;
      const group=el('span');
      group.append(preserve(r[field]),' ',el('span',unit));
      n.append(group);
    }
    return n;
  }
  async function openRecord(r,preview=false){if(busy)return;busy=true;$('jhError').textContent='';page.setAttribute('aria-busy','true');page.querySelectorAll('button').forEach(b=>b.disabled=true);closeDrawer();try{if(r.project){const p=await desktopApi('/api/projects/activate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:r.project.path})});updateDesktopProject(p);remember(r);if(p.sport&&p.sport!=='basketball'){location.href='/sports.html?project='+encodeURIComponent(p.path)+(preview?'&view=stats':'');return;}if(p.recording_status==='ready'&&!p.has_config&&!p.source_game_id){busy=false;openDrawer(r.mode||state.type,true);return;}if(preview)await window.JETTPreview.open();else{await resumeDesktopProject();if($('desktopProjectStatus')?.classList.contains('error'))throw Error($('desktopProjectStatus').textContent);}}else {remember(r);await openSavedGame(r.game);}}catch(e){$('jhError').textContent=t('打开比赛失败：')+e.message;}finally{busy=false;page.removeAttribute('aria-busy');page.querySelectorAll('button').forEach(b=>b.disabled=false);}}
  async function openFiles(r){if(busy)return;busy=true;try{const p=await desktopApi('/api/projects/activate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:r.project.path})});updateDesktopProject(p);if(p.sport&&p.sport!=='basketball'){location.href='/sports.html?project='+encodeURIComponent(p.path)+'&view=files';return;}await window.JETTMatchFiles.open(p.path);}catch(e){$('jhError').textContent=e.message;}finally{busy=false;}}
  function selectRow(key){selected=key;for(const row of $('jhMatches').children){const yes=row.dataset.key===key;row.classList.toggle('selected',yes);row.setAttribute('aria-selected',String(yes));row.tabIndex=yes?0:-1;}}
  // Older, browser-only matches have no project summary. Use their own event
  // rows, never a detached shot cache that may predate an edit or deletion.
  function localCourtMarks(id){
    if(!id)return [];
    const rows=readStoredArray(id+'_events')||[];
    const meta=readStoredObject(id+'_meta')||{};
    const names=teamKeys.map(key=>String(meta['team'+key+'Name']||'').trim());
    const marks=[];
    for(const row of rows){
      if(!Array.isArray(row))continue;
      const [team,player,,event,info,object,description]=row.map(value=>String(value??'').trim());
      const made=player && ['2分球出手','3分球出手'].includes(event) && ['进球','命中'].includes(info);
      const assisted=event==='助攻' && object && ['2分','3分'].includes(info);
      if(!team || !(made||assisted))continue;
      const point=description?.match(/(?:投篮点|投篮坐标|shot\s*(?:point|coordinate)?)\s*[:：]?\s*[（(]?\s*([\d.]+)\s*[,，]\s*([\d.]+)/i);
      if(!point)continue;
      let index=names.indexOf(team);
      if(index<0)index=teamKeys.findIndex(key=>[key,key+'队','Team '+key].includes(team));
      if(index<0)index=names.indexOf('');
      if(index<0)continue;
      if(!names[index])names[index]=team;
      marks.push([index,Number(point[1]),Number(point[2])]);
    }
    return marks;
  }
  function renderHero(all){
    // The list may still flag the previous project until the next status poll.
    const active=desktopBridgeState.project;
    const r=(active?.active && all.find(n=>n.project?.path===active.path)) || all[0];
    $('jhHeroSection').hidden=!r;
    if(!r){$('jhHero').replaceChildren();return;}
    const root=$('jhHero'),content=el('div','','jh-hero-copy'),meta=el('div','','jh-hero-meta');
    root.classList.toggle('jh-basketball-court',!r.sport||r.sport==='basketball');
    const recentLabel=el('span','','jh-recent-label');
    recentLabel.innerHTML=icon('history');
    recentLabel.append(el('span','最近打开'));
    meta.append(recentLabel,el('span',recordLabel(r)),preserve(dateText(r.date||r.updated)));
    if(r.project){
      const ok=r.project.videos?.some(v=>v.available!==false);
      const video=el('span','','jh-video-state'+(ok?' connected':''));
      video.innerHTML=icon(ok?'video':'offvideo');
      video.tabIndex=0;
      video.setAttribute('aria-label',t(ok?'视频已连接':'视频未连接'));
      video.title=video.getAttribute('aria-label');
      meta.append(video);
    }
    const title=el('h2'),actions=el('div','','jh-hero-actions');
    title.append(preserve(r.title));
    title.title=measures.filter(([key])=>r[key]!=null).map(([key,unit])=>r[key]+' '+t(unit)).join(' · ');
    actions.append(button(r.status==='ready'?'开始记录':'继续记录','jh-btn',()=>openRecord(r)));
    if(r.project&&(r.project.has_events||r.project.has_draft))actions.append(button('查看数据','jh-hero-secondary',()=>openRecord(r,true)));
    if(r.project)actions.append(button('比赛文件','jh-hero-secondary',()=>openFiles(r)));
    for(const action of actions.children){
      action.insertAdjacentHTML('afterbegin',icon(action===actions.firstElementChild?'play':action.textContent==='查看数据'?'chart':'folder'));
    }
    content.append(meta,title,actions);

    const score=el('div','','jh-hero-score'),board=r.project?.scoreboard||[];
    if(board.some(team=>String(team.points).length>2))score.classList.add('jh-wide-score');
    if(board.length){
      for(const team of board.slice(0,6)){
        const item=el('div');
        item.append(/^Team [A-F]$/.test(team.team)?el('span',team.team.slice(-1)+'队'):preserve(team.team),el('strong',String(team.points)));
        score.append(item);
      }
    }else if(r.count!=null){
      const item=el('div');
      item.append(el('span','事件'),el('strong',String(r.count)));
      score.append(item);
    }
    const parts=[content,score];
    if(root.classList.contains('jh-basketball-court')){
      const points=r.project ? r.project.court_marks || [] : localCourtMarks(r.game?.gameID);
      if(board.length<=2 || points.length)parts.push(window.JETTLibrary.court(points));
    }
    root.replaceChildren(...parts);
  }
  function matchesMode(r,mode){if(mode==='all')return true;if(mode.startsWith('sport:'))return r.sport===mode.slice(6);if(!r.sport||r.sport==='basketball')return r.mode===mode;const scope=r.project?.recording_mode||'match';if(mode==='personal')return scope==='personal';if(mode==='pickup')return scope==='rotation';if(mode==='friendly')return scope==='match'&&r.project?.format==='team';return scope==='match'&&r.project?.format===mode;}
  function render(){window.JETTLibrary.dismissRow();const all=records(),query=$('jhSearch').value.trim().toLocaleLowerCase(),status=$('jhStatus').value,mode=$('jhMode').value;visible=all.filter((r,i)=>(view!=='completed'||r.status==='completed')&&(view!=='recent'||i<5)&&(status==='all'||r.status===status)&&matchesMode(r,mode)&&[r.title,r.date,t(recordLabel(r))].join(' ').toLocaleLowerCase().includes(query));$('jhCount').textContent=String(all.length);$('jhTitle').textContent=t(({all:'比赛库',recent:'最近打开',completed:'已完成'})[view]);$('jhMatches').replaceChildren();$('jhEmpty').hidden=visible.length>0;
    if(dateOrder)visible.sort((a,b)=>dateOrder*a.sort.localeCompare(b.sort));
    page.querySelector('.jh-table').hidden=!visible.length;
    $('jhLibraryTitle').textContent=view==='all'?'全部比赛':'比赛';
    if(!visible.length){$('jhEmpty').replaceChildren();const image=el('span');image.innerHTML=icon('folder');$('jhEmpty').append(image,el('strong',all.length?'没有找到符合条件的比赛':'还没有比赛记录'),button(all.length?'清除筛选':'新建比赛','jh-btn',()=>{if(all.length){$('jhSearch').value='';$('jhStatus').value='all';$('jhMode').value='all';view='all';updateNav();render();}else openDrawer();}));}
    if(!visible.some(r=>r.key===selected))selected=visible[0]?.key||'';
    visible.forEach((r,index)=>{
      const row=el('tr','','jh-match');
      row.dataset.key=r.key;
      if(r.project)row.dataset.projectPath=r.project.path;
      row.setAttribute('aria-selected',String(selected===r.key));
      row.tabIndex=selected===r.key?0:-1;
      row.classList.toggle('selected',selected===r.key);
      const nameCell=el('td'),nameWrap=el('div','','jh-record-title'),image=el('span','','jh-record-icon');
      const sport=r.sport||'basketball';
      image.innerHTML=sport==='basketball'?icon('ball'):sportIcon(sport==='football'?'soccer':sport);
      image.title=window.JETTSports?.names[sport]||sport;
      const copy=el('div'),name=el('h3');
      name.append(preserve(r.title));
      copy.append(name,stats(r),el('span',statusLabel(r.status),'jh-status jh-mobile-status '+r.status));
      nameWrap.append(image,copy);
      nameCell.append(nameWrap);
      row.append(nameCell,el('td',recordLabel(r),'jh-mode-cell'));
      for(const [field] of measures){
        const cell=el('td','','jh-number');
        cell.append(preserve(r[field]??'—'));
        row.append(cell);
      }
      const statusCell=el('td','','jh-state-cell'),dateCell=el('td','','jh-date-cell');
      const tag=el('span',statusLabel(r.status),'jh-status '+r.status);
      tag.insertAdjacentHTML('afterbegin',icon(r.status));
      statusCell.append(tag);
      dateCell.append(preserve(dateText(r.updated||r.date)));
      const actions=el('td','','jh-row-actions');
      actions.append(button(r.status==='completed'&&r.project?'查看数据':r.status==='ready'?'开始记录':'继续记录','jh-row-action',()=>openRecord(r,r.status==='completed'&&Boolean(r.project))));
      if(r.project&&(r.project.has_events||r.project.has_draft)&&r.status!=='completed')actions.append(button('查看数据','jh-text-btn',()=>openRecord(r,true)));
      if(r.project)actions.append(button('比赛文件','jh-text-btn',()=>openFiles(r)));
      if(actions.children.length>1)window.JETTLibrary.more(actions,icon('more'),t('操作'));
      row.append(statusCell,dateCell,actions);
      row.onclick=e=>{if(!e.target.closest('button'))selectRow(r.key);};row.ondblclick=e=>{if(!e.target.closest('button'))openRecord(r);};row.onkeydown=e=>{if(e.target!==row)return;if(e.key==='Enter'){e.preventDefault();openRecord(r);}if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();const next=Math.max(0,Math.min(visible.length-1,index+(e.key==='ArrowDown'?1:-1)));selectRow(visible[next].key);$('jhMatches').children[next].focus();}};$('jhMatches').append(row);});
    $('jhRowCount').replaceChildren(preserve(visible.length),' ',el('span','场比赛'));page.dataset.total=String(all.length);page.dataset.filtered=String(visible.length);renderHero(all);window.JETTI18n?.applyLanguage(window.JETTI18n.language);
  }
  function updateNav(){page.querySelectorAll('[data-view]').forEach(b=>{const yes=b.dataset.view===view;b.classList.toggle('active',yes);b.setAttribute('aria-pressed',String(yes));});}
  function openDrawer(mode,reuse=false,basketball=false){if(!reuse&&!basketball&&window.JETTSports){window.JETTSports.choose(sport=>sport==='basketball'?openDrawer(mode,false,true):openSport(sport));return;}if(busy||drawer.open)return;lastFocus=document.activeElement;desktopBridgeState.newMatchRequested=!reuse;desktopBridgeState.liveSetup=false;desktopBridgeState.liveProject=null;if(!reuse){for(const id of ['matchName','personalName','teamAName','teamBName','matchLocation','matchTime'])$(id).value='';state.info=null;state.roster=null;$('rosterStep').hidden=true;$('infoStep').hidden=false;}if(mode&&mode!==state.type)setType(mode);sync();drawer.showModal();$('jhClose').focus();}
  function closeDrawer(){if(drawer.open&&!sportsBusy){drawer.close();lastFocus?.focus();}}
  $('jhNew').onclick=()=>openDrawer();$('jhClose').onclick=closeDrawer;drawer.addEventListener('click',e=>{if(e.target===drawer){const r=drawer.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeDrawer();}});
  drawer.addEventListener('close',()=>lastFocus?.focus());
  for(const b of page.querySelectorAll('[data-new]'))b.onclick=()=>openDrawer(b.dataset.new,false,true);
  for(const b of page.querySelectorAll('[data-sport]'))b.onclick=()=>openSport(b.dataset.sport,b.dataset.mode);
  const showList=()=>{
    render();
    window.JETTLibrary.reveal($('jhMatches').children);
  };
  for(const b of page.querySelectorAll('[data-view]'))b.onclick=()=>{view=b.dataset.view;updateNav();showList();};
  $('jhSort').onclick=()=>{
    dateOrder=dateOrder===-1?1:-1;
    $('jhSort').parentElement.setAttribute('aria-sort',dateOrder===1?'ascending':'descending');
    showList();
  };
  $('jhSearch').oninput=render;$('jhStatus').onchange=showList;$('jhMode').onchange=showList;
  $('jhOpenFolder').onclick=$('jhOpenOld').onclick=()=>$('desktopOpenOldProject').click();
  const analytics=preferred=>window.JETTAnalytics.open(records().filter(r=>['basketball','football','volleyball'].includes(r.sport)&&r.project).map(r=>r.project),preferred);
  if($('jhAnalytics'))$('jhAnalytics').onclick=()=>analytics();
  window.JETTLibrary.attach({page,header,records,openFiles,analytics,icon,sportIcon,t});
  document.addEventListener('keydown',e=>{if(!document.getElementById('jettHome')||$('jettSettingsDialog')?.open||$('jettPreview')?.open||!(e.metaKey||e.ctrlKey))return;if(e.key.toLowerCase()==='n'){e.preventDefault();openDrawer();}if(e.key.toLowerCase()==='k'&&!drawer.open){e.preventDefault();$('jhSearch').focus();$('jhSearch').select();}});
  $('desktopLiveMatch').onclick=()=>{
    desktopBridgeState.liveSetup=!desktopBridgeState.liveSetup;
    $('matchLocation').required=false;
    $('matchLocation').placeholder=t('选填');
    sync();
    if(desktopBridgeState.liveSetup)$('matchName').focus();
  };
  function sync(){const p=desktopBridgeState.project,active=Boolean(p?.active)&&!desktopBridgeState.newMatchRequested,existing=active&&(p.has_events||p.has_draft||p.source_game_id);
    const live=Boolean(desktopBridgeState.liveSetup);
    $('desktopLiveMatch').setAttribute('aria-pressed',String(live));
    layout.hidden=!live&&(!active||Boolean(existing));modePanel.hidden=false;$('desktopPanel').hidden=false;const forSetup=!live&&active&&!existing;$('jhFolderName').textContent=forSetup?(p.video_folder?.split('/').pop()||p.name):'';$('jhFolderName').hidden=!forSetup;$('jhFolderHint').textContent=t(live?'进入记录页后连接摄像头、采集卡或网络直播。录像随比赛保存在本机。':forSetup?'已关联视频文件夹，比赛名称请在下方填写':'视频只在原位置保存，比赛名称单独填写');$('desktopChooseMatchFolder').textContent=t(forSetup?'选择其他视频文件夹':'选择本地视频文件夹');$('desktopFolderSummary').hidden=true;$('desktopResumeProject').hidden=true;modePanel.querySelectorAll('[data-type]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.type===state.type)));modeMotion.refresh();render();}
  const observer=new MutationObserver(()=>{const roster=!$('rosterStep').hidden;$('jhStepOne').classList.toggle('complete',roster);$('jhStepOne').toggleAttribute('aria-current',!roster);$('jhStepTwo').toggleAttribute('aria-current',roster);if(!roster)$('jhStepOne').setAttribute('aria-current','step');else $('jhStepTwo').setAttribute('aria-current','step');$('jhModes').hidden=roster;$('jhFolder').hidden=roster;drawer.scrollTop=0;});observer.observe($('rosterStep'),{attributes:true,attributeFilter:['hidden']});
  window.addEventListener('jett:project',()=>queueMicrotask(sync));window.addEventListener('storage',render);document.addEventListener('jett:settings',sync);
  let refreshNumber=0;
  async function refreshList(){
    const request=++refreshNumber, active=desktopBridgeState.project;
    try{
      const data=await desktopApi('/api/status',{cache:'no-store'});
      if(request!==refreshNumber)return;
      desktopBridgeState.projects=data.projects||[];
      // records() gives the active project precedence. Refresh its paired score
      // and marks together, without letting a late response switch matches.
      if(active?.active && active===desktopBridgeState.project && data.current_project?.path===active.path){
        active.scoreboard=data.current_project.scoreboard;
        active.court_marks=data.current_project.court_marks;
      }
      sync();
    }catch(e){$('jhError').textContent=t('读取比赛列表失败：')+e.message;}
  }
  window.addEventListener('focus',()=>{if(desktopBridgeState.token&&!drawer.open&&!busy)refreshList();});
  window.JETTHome={refresh:refreshList,openNew:openDrawer,openSport};sync();
})();
