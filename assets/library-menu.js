/* Library views only. All mutations still run through the original click handlers. */
(() => {
  'use strict';
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const $=id=>document.getElementById(id);
  const make=(tag,cls,text)=>{
    const node=document.createElement(tag);
    if(cls)node.className=cls;
    if(text!=null)node.textContent=text;
    if(tag==='button')node.type='button';
    return node;
  };
  function reveal(elements,delay=0,step=12,duration=180) {
    if(reduced.matches)return;
    Array.from(elements).forEach((node,i)=>{
      node.animate([{opacity:0,translate:'0 -4px'},{opacity:1,translate:'0 0'}],{
        duration,delay:delay+step*Math.min(i,10),easing:'cubic-bezier(.22,.72,.26,1)',fill:'backwards'
      });
    });
  }

  // Same normalized court and hoop as the shot scene. No invented shots for
  // projects without coordinates. Coincident attempts stay at their real location.
  function court(marks){
    const host=make('jett-library-court','jh-court');
    host.innerHTML=`<svg aria-hidden="true" viewBox="0 0 360 180" preserveAspectRatio="xMidYMid meet">
      <defs><pattern id="jhGrid" width="9" height="9" patternUnits="userSpaceOnUse">
        <circle r="1.24" cx="4.5" cy="4.5" fill="currentColor" opacity=".16"/></pattern></defs>
      <rect x="5" width="350" height="178" fill="url(#jhGrid)"/>
      <g fill="none" stroke="currentColor" stroke-opacity=".27" stroke-width="1.08">
        <path d="M15 171V6H345V171M42 6V78C56 183 304 183 318 78V6"/>
        <path d="M118 6V101H242V6M146 101a34 26 0 0 0 68 0M153 6V56H207V6"/>
        <path d="M146 101a34 26 0 0 1 68 0" stroke-dasharray="4 4"/>
        <path d="M113 34h5m-5 17h5m-5 17h5m-5 17h5m124-51h5m-5 17h5m-5 17h5m-5 17h5"/>
        <path d="M162 28h36M180 28v5" stroke-width="2" stroke-opacity=".54"/>
        <circle cx="180" cy="38" r="5" stroke-width="1.6" stroke-opacity=".54"/>
      </g></svg>`;
    const svg=host.firstChild;
    // Project once. The static map and its animation share the very same points.
    host.spots=[];
    for(const mark of marks) {
      if(!Array.isArray(mark))continue;
      const [index,x,y]=mark;
      if(!Number.isInteger(index)||index<0||index>=6)continue;
      if(![x,y].every(n=>Number.isFinite(n)&&n>=0&&n<=100))continue;
      const spot={team:index,x:8+x*3.44,y:y<=64?2+y*2.43:157.52+(y-64)*.51};
      host.spots.push(spot);
      const point=document.createElementNS('http://www.w3.org/2000/svg','circle');
      point.setAttribute('cx',spot.x);
      point.setAttribute('cy',spot.y);
      point.setAttribute('r','3.6');
      point.setAttribute('fill','var(--jh-team-'+'abcdef'[index]+')');
      point.setAttribute('stroke','var(--jh-paper)');
      point.setAttribute('stroke-width','1');
      svg.append(point);
    }
    return host;
  }

  let rowMenu;
  function dismissRow(restore=false){
    if(!rowMenu)return;
    const {menu,trigger}=rowMenu;
    rowMenu=null;
    menu.hidden=true;
    trigger.setAttribute('aria-expanded','false');
    if(restore)trigger.focus({preventScroll:true});
  }
  function more(cell,icon,label) {
    const trigger=make('button','jh-more'),menu=make('div','jh-overflow');
    trigger.innerHTML=icon;
    trigger.setAttribute('aria-label',label);
    trigger.setAttribute('aria-expanded','false');
    menu.hidden=true;
    menu.append(...Array.from(cell.children).slice(1));
    menu.addEventListener('click',()=>dismissRow());
    trigger.onclick=()=>{
      const active=trigger===rowMenu?.trigger;
      dismissRow();
      if(active)return;
      rowMenu={menu,trigger};
      trigger.setAttribute('aria-expanded','true');menu.hidden=false;
      const rect=trigger.getBoundingClientRect();
      menu.style.right=Math.max(8,innerWidth-rect.right)+'px';
      menu.style.top=(rect.bottom+menu.offsetHeight+8>innerHeight?rect.top-menu.offsetHeight-4:rect.bottom+4)+'px';
      reveal(menu.children);
      menu.querySelector('button').focus({preventScroll:true});
    };
    cell.append(trigger,menu);
  }

  function sidebar(page,icon){
    const mobile=matchMedia('(max-width:1080px)');
    const rail=$('jhRail'),unfold=$('jhUnfold'),fold=$('jhFold');
    function setRail(open,focus=true){
      page.classList.toggle('jh-folded',!mobile.matches&&!open);
      page.classList.toggle('jh-floating',mobile.matches&&open);
      rail.inert=!open;
      unfold.setAttribute('aria-expanded',String(open));
      if(focus)(open?fold:unfold).focus({preventScroll:true});
    }
    setRail(!mobile.matches,false);
    mobile.addEventListener('change',()=>setRail(!mobile.matches,false));
    fold.onclick=$('jhShade').onclick=()=>setRail(false);
    unfold.onclick=()=>setRail(true);
    rail.addEventListener('click',event=>{
      if(mobile.matches&&event.target.closest('[data-view]'))setRail(false);
    });
    document.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&page.classList.contains('jh-floating')&&!document.querySelector('dialog[open]'))setRail(false);
    });
    const menus=Array.from(rail.querySelectorAll('[data-quick-sport]'));
    const key='jett.home.quickSport.v1';
    let remembered='basketball';
    try{remembered=localStorage.getItem(key)||remembered}catch{}
    function expand(button,open){
      button.setAttribute('aria-expanded',String(open));
      button.nextElementSibling.inert=!open;
    }
    function wrap(button,nodes,open){
      const wrap=make('div','jh-expand'),inner=make('div','jh-expand-inner');
      button.after(wrap);wrap.append(inner);inner.append(...nodes);
      expand(button,open);
    }
    for(const menu of menus){
      const b=menu.querySelector('.jh-sport-label'),branch=menu.lastElementChild;
      wrap(b,[branch],menu.dataset.quickSport===remembered);
      b.onclick=()=>{
        const opening=b.getAttribute('aria-expanded')!=='true';
        for(const other of menus)expand(other.querySelector('.jh-sport-label'),opening&&other===menu);
        if(opening)try{localStorage.setItem(key,menu.dataset.quickSport)}catch{}
      };
    }
    for(const section of rail.querySelectorAll('.jh-sport-group')){
      const title=section.querySelector('h3'),control=make('button','jh-group-toggle');
      control.append(title);control.insertAdjacentHTML('beforeend',icon('down'));
      section.prepend(control);
      wrap(control,Array.from(section.children).slice(1),true);
      control.onclick=()=>expand(control,control.getAttribute('aria-expanded')!=='true');
    }
  }
  function attach({page,header,records,openFiles,analytics,icon,sportIcon,t}){
    sidebar(page,icon);
    const triggers=Array.from(header.querySelectorAll('.jh-page-actions button'));
    const actions=header.querySelector('.jh-page-actions'),drop=$('jhDrop'),wash=page.querySelector('.jh-wash');
    const shortcuts=Array.from(page.querySelectorAll('[data-quick-sport]'));
    let active=null,enterTimer,leaveTimer,modeTimer,selected=0;
    function col(title,cls=''){
      const n=make('div','jh-col '+cls);
      n.append(make('h3','',t(title)));
      return n;
    }
    function option(parent,graphic,label,run,preserve=false){
      const b=make('button'),title=make('span','',label);
      if(preserve)title.dataset.jettPreserve='';
      b.innerHTML=graphic;b.append(title);
      b.onclick=()=>{if(!page.hasAttribute('aria-busy')){close(true);run()}};
      parent.append(b);
      return b;
    }
    function renderModes(stage){
      const sport=shortcuts[selected];
      const modes=col(window.JETTSports.names[sport.dataset.quickSport]+' · '+t('记录方式'),'jh-col-modes');
      for(const source of sport.querySelectorAll('[data-new],[data-mode]')){
        const graphic=source.querySelector('.jett-sport-mode-icon')?.outerHTML||'';
        option(modes,graphic,source.querySelector('.jh-mode-label')?.textContent||source.textContent.trim(),()=>source.click());
      }
      const old=stage.querySelector('.jh-col-modes');
      if(old)old.replaceWith(modes);else stage.append(modes);
      stage.querySelectorAll('[data-option]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.option===selected)));
      if(old){resize();reveal(modes.children,8)}
    }
    function choose(stage,i,focus=false){
      clearTimeout(modeTimer);
      if(!stage.isConnected||stage.inert)return;
      if(i!==selected){selected=i;drop.classList.add('swap');renderModes(stage)}
      if(focus)stage.querySelector('.jh-col-modes button')?.focus({preventScroll:true});
    }
    function newMatch(stage){
      const groups=[col('团队运动','major'),col('球拍运动','major')];
      stage.append(...groups);
      shortcuts.forEach((sport,i)=>{
        const key=sport.dataset.quickSport,b=make('button');
        b.dataset.option=String(i);
        b.innerHTML=sportIcon(key);
        b.append(make('span','',t(window.JETTSports.names[key])));
        b.insertAdjacentHTML('beforeend',icon('chevron'));
        b.onpointerenter=e=>{
          clearTimeout(modeTimer);
          if(e.pointerType==='mouse')modeTimer=setTimeout(()=>choose(stage,i),124);
        };
        b.onpointerleave=()=>clearTimeout(modeTimer);
        b.onclick=e=>choose(stage,i,!e.detail);
        groups[i<3?0:1].append(b);
      });
      renderModes(stage);
    }
    function files(stage){
      const main=col('比赛文件','major'),list=col('最近打开');
      option(main,icon('folderopen'),t('从文件夹打开旧比赛'),()=>$('jhOpenFolder').click());
      stage.append(main);
      for(const r of records().filter(r=>r.project).slice(0,4)){
        option(list,icon('folder'),r.title,()=>openFiles(r),true);
      }
      if(list.childElementCount>1)stage.append(list);
    }
    function analyze(stage){
      const matches=records().filter(r=>r.project);
      for(const sport of ['basketball','football','volleyball']){
        const list=matches.filter(r=>r.sport===sport).slice(0,4);
        if(!list.length)continue;
        const group=col(window.JETTSports.names[sport],stage.children.length?'':'major');
        for(const r of list)option(group,sportIcon(sport),r.title,()=>analytics(r.project.path),true);
        stage.append(group);
      }
      if(!stage.children.length){
        const demo=col('AI 数据分析','major');
        option(demo,icon('analytics'),t('AI 数据分析'),()=>analytics());
        stage.append(demo);
      }
    }
    function clearTimers(){
      clearTimeout(enterTimer);enterTimer=null;clearTimeout(leaveTimer);clearTimeout(modeTimer);
    }
    function resize(){
      const stage=drop.querySelector('.jh-stage:not([inert])');
      if(stage)drop.style.height=Math.ceil(stage.getBoundingClientRect().height)+'px';
    }
    function retire(){
      const last=drop.querySelector('.jh-stage:not([inert])');
      if(!last)return;
      last.inert=true;
      if(reduced.matches)last.remove();else setTimeout(()=>last.remove(),115);
    }
    function close(restore=false){
      clearTimers();
      if(!active)return;
      const previous=active;active=null;
      if(restore)previous.focus({preventScroll:true});
      previous.setAttribute('aria-expanded','false');
      drop.className='leaving';drop.inert=true;retire();drop.style.height='0px';
      wash.classList.remove('lit');
    }
    function open(trigger,keyboard=false){
      clearTimers();
      if(document.querySelector('dialog[open]')||page.hasAttribute('aria-busy')||!page.isConnected)return;
      if(active!==trigger){
        dismissRow();retire();
        drop.className=active?'present swap':'present';
        if(active)active.setAttribute('aria-expanded','false');
        active=trigger;
        trigger.setAttribute('aria-expanded','true');
        drop.inert=false;drop.setAttribute('aria-labelledby',trigger.id);
        const stage=make('div','jh-stage '+trigger.id+'-grid');
        if(trigger.id==='jhNew')newMatch(stage);
        else if(trigger.id==='jhAnalytics')analyze(stage);
        else files(stage);
        wash.classList.add('lit');drop.append(stage);resize();
        const swap=drop.classList.contains('swap');
        reveal(stage.querySelectorAll('h3,button'),swap?38:104,swap?12:17,swap?170:212);
      }
      if(keyboard)drop.querySelector('.jh-stage:not([inert]) button')?.focus({preventScroll:true});
    }
    function leave(){
      clearTimers();
      if(active&&!drop.querySelector(':focus-visible'))leaveTimer=setTimeout(()=>close(),102);
    }
    for(const b of triggers){
      b.setAttribute('aria-expanded','false');b.setAttribute('aria-controls',drop.id);
      // A closing sheet can uncover a stationary pointer over the trigger.
      // Only an intentional move into the toolbar should open it again.
      b.addEventListener('pointermove',e=>{
        if(e.pointerType!=='mouse'||e.buttons||rowMenu)return;
        clearTimeout(leaveTimer);
        if(active!==b&&!enterTimer)enterTimer=setTimeout(()=>open(b),active?55:115);
      });
      b.addEventListener('pointerleave',()=>{clearTimeout(enterTimer);enterTimer=null});
      // A click or native shortcut still invokes the original action directly.
      b.addEventListener('click',()=>close(),true);
      b.addEventListener('keydown',e=>{
        if(e.key==='ArrowDown'){e.preventDefault();open(b,true)}
        if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
          const next=triggers[(triggers.indexOf(b)+(e.key==='ArrowRight'?1:triggers.length-1))%triggers.length];
          e.preventDefault();next.focus();if(active)open(next);
        }
      });
    }
    for(const node of [actions,drop]){
      node.addEventListener('pointerleave',leave);
      node.addEventListener('pointerenter',()=>clearTimeout(leaveTimer));
    }
    function away(e){
      if(!drop.contains(e.target)&&!actions.contains(e.target))close();
      if(rowMenu&&!rowMenu.menu.contains(e.target)&&!rowMenu.trigger.contains(e.target))dismissRow();
    }
    document.addEventListener('pointerdown',away);
    document.addEventListener('focusin',away);
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&!document.querySelector('dialog[open]')){
        if(rowMenu)dismissRow(true);
        if(active)close(true);
      }
    });
    const clear=()=>{dismissRow();close()};
    window.addEventListener('scroll',clear,{passive:true});
    window.addEventListener('resize',clear);
    window.addEventListener('blur',clear);
    document.addEventListener('jett:settings',clear);
  }
  window.JETTLibrary={attach,court,more,dismissRow,reveal};
})();
