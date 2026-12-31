// Desktop-only, local tactical workspace. Keep match selection and recorder state untouched.
(() => {
  'use strict';
  const M=window.JETTAnalyticsModel;
  const sports={basketball:'篮球',football:'足球',volleyball:'排球'};
  const clamp=(v,l,h)=>Math.max(l,Math.min(v,h));
  const time=n=>{
    const value=Math.max(0,Math.round(n*1000));
    return String(Math.floor(value/60000)).padStart(2,'0')+':'+String(Math.floor(value/1000)%60).padStart(2,'0')+'.'+String(value%1000).padStart(3,'0');
  };
  const text=(el,s)=>{if(el.textContent!==s) el.textContent=s;};
  const icon=d=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  const playIcon=icon('M6 4v16l13-8z'), pauseIcon=icon('M7 5v14M17 5v14');
  function option(select,value,label,disabled=false) {
    const o=new Option(label,value);
    o.disabled=disabled;
    select.add(o);
    return o;
  }
  function button(label,action) {
    const b=document.createElement('button');
    b.type='button'; b.textContent=label; b.onclick=action;
    return b;
  }
  const layout=`
    <div class="ja-head">
      <h2 id="jaTitle"><img alt="" src="/assets/brand/jett-symbol.svg">AI 数据分析</h2>
      <nav aria-label="分析模块">
        <button id="jaCapture">${icon('M3 9V5q0-2 2-2h4m6 0h4q2 0 2 2v4m0 6v4q0 2-2 2h-4m-6 0H5q-2 0-2-2v-4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0')}数据采集</button>
        <button id="jaResults">${icon('M4 20h16M6 16v-5m6 5V4m6 12V8')}表现分析</button>
        <button id="jaReplay">${icon('M3 11a9 9 0 1 1 2.6 7.4M3 5v6h6m1-3 6 4-6 4z')}战术复盘</button>
      </nav>
      <button id="jaClose" class="ja-icon" aria-label="关闭分析">${icon('M6 6l12 12M18 6 6 18')}</button>
    </div>
    <div class="ja-body">
      <div class="ja-sources">
        <select id="jaProject" aria-label="选择比赛" title="选择比赛"></select>
        <select id="jaSource" aria-label="原始录像" hidden></select>
        <select id="jaSaved" aria-label="已保存的片段" hidden></select>
        <span class="ja-space"></span>
        <select id="jaExport" aria-label="导出轨迹"><option value="">导出轨迹</option><option value="json">JSON</option><option value="csv">CSV</option></select>
        <button id="jaCopy" hidden>另存为新片段</button>
        <button class="ja-main" id="jaSave">保存片段</button>
      </div>
      <div id="jaNotice" role="status" hidden></div>
      <div id="jaEmpty" hidden>
        ${icon('M3 6q0-2 2-2h9q2 0 2 2v12q0 2-2 2H5q-2 0-2-2zM16 10l5-3v10l-5-3')}
        <strong>这场比赛还没有可用的录像</strong>
        <span>请先关联录像，或选择其他比赛。</span>
        <button id="jaOpenDemo">查看篮球演示</button>
      </div>
      <div id="jaWork" hidden>
        <div class="ja-row" id="jaRange" hidden>
          <strong>原片范围</strong>
          <label>从 <input type="number" min="0" step="0.001" id="jaStart"> 秒</label>
          <label>到 <input type="number" min="0" step="0.001" id="jaEnd"> 秒</label>
          <button id="jaApply">新建片段</button>
          <span class="ja-space"></span>
          <button id="jaSimulate" title="新建最多 12 秒的虚构跑位，和画面内容无关">试用模拟轨迹</button>
        </div>
        <div class="ja-stage">
          <div class="ja-view" id="jaOriginal">
            <div class="ja-bar"><strong>原始录像</strong><span id="jaOrigin"></span><span class="ja-space"></span>
              <span id="jaSync">同步</span></div>
            <div id="jaMedia"></div>
          </div>
          <aside id="jaDemo">
            <strong>半场进攻</strong>
            <small>模拟片段 · 12 秒</small>
            <div id="jaSteps"></div>
          </aside>
          <div class="ja-view" id="jaBoard">
            <div class="ja-bar"><strong>战术板</strong>
              <span class="ja-space"></span>
              <button id="jaInset" hidden aria-pressed="true" title="显示或隐藏同步录像">原片</button>
              <button id="jaFollow" hidden aria-label="跟随所选球员或球场上的球" title="跟随所选球员或球场上的球" aria-pressed="false">${icon('M12 2v4m0 12v4M2 12h4m12 0h4M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0')}<span>跟随</span></button>
              <div class="ja-views"><button id="jaOrbit">3D</button><button id="jaTop">俯视</button></div>
              <button id="jaMinus" aria-label="缩小">−</button>
              <button id="jaPlus" aria-label="放大">＋</button>
              <button id="jaReset" aria-label="重置视角">${icon('M4 10a8 8 0 1 1 1 8M4 4v6h6')}</button>
              <button id="jaExpand" hidden aria-label="放大战术板" aria-pressed="false">${icon('M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6')}</button>
            </div>
            <div class="ja-court">
              <canvas id="jaCanvas" aria-label="篮球战术示意图，可拖动旋转、滚轮缩放、点选球员"></canvas>
              <span id="jaHint"></span>
            </div>
          </div>
        </div>
        <div class="ja-transport">
          <button id="jaPlay" aria-label="播放">${playIcon}</button>
          <button id="jaPrevious" title="前一个采样点" aria-label="上一个点">${icon('M6 5v14M18 5v14L8 12z')}</button>
          <button id="jaNext" title="后一个采样点" aria-label="下一个点">${icon('M18 5v14M6 5v14l10-7z')}</button>
          <output id="jaTime"></output>
          <div class="ja-slider">
            <input id="jaSeek" type="range" min="0" step="0.001" value="0" aria-label="片段时间轴">
            <div id="jaTicks"></div>
          </div>
          <output id="jaDuration"></output>
          <select id="jaRate" aria-label="播放速度"><option>0.25×</option><option>0.5×</option><option>0.75×</option><option selected>1×</option><option>1.25×</option><option>1.5×</option><option>2×</option></select>
        </div>
        <div class="ja-row ja-players">
          <div id="jaTracks"></div>
          <span class="ja-space"></span>
          <label><input type="checkbox" id="jaSolo">仅看所选</label>
          <button id="jaEdit">修正轨迹</button>
        </div>
        <div id="jaEventsRow" class="ja-row">
          <select id="jaEvents" aria-label="跳转比赛事件"></select>
          <select id="jaActions" hidden aria-label="跳转录像推断动作" title="按原片时间定位，动作仅供复盘，不计入统计"></select>
          <label><span id="jaBasis">投篮点示意</span> <select id="jaSide" aria-label="投篮点参考半场"><option value="left">左篮</option><option value="right">右篮</option></select></label>
          <span id="jaShot"></span>
          <span class="ja-space"></span>
          <button id="jaExplain" hidden>战术解读</button>
        </div>
        <div id="jaTools" hidden>
          <div class="ja-row">
            <button id="jaAdd">＋ 球员</button><button id="jaBall">＋ 球</button>
            <select id="jaTeam" aria-label="队伍"></select>
            <select id="jaBind" aria-label="绑定名单"></select>
            <span class="ja-space"></span>
            <button id="jaGap">标为缺失</button><button id="jaRemove">删除此点</button>
            <button id="jaDrop">移除轨迹</button>
          </div>
          <div class="ja-row">
            <strong id="jaCurrent"></strong><span id="jaCoords"></span>
            <button id="jaStep">前进 0.5 秒</button>
            <span class="ja-space"></span>
            <label><input type="checkbox" id="jaPlace">在场上点选位置</label>
          </div>
        </div>
        <div id="jaSummary" hidden></div>
        <div class="ja-foot"><span id="jaLegend"></span><span id="jaState"></span></div>
      </div>
    </div>`;

  function open(projects, preferred) {
    const existing=document.getElementById('jaDialog');
    if(existing){
      if(!existing.open)existing.showModal();
      const picker=document.getElementById('jaProject');
      if(preferred && !picker.disabled && picker.value!==preferred && [...picker.options].some(o=>o.value===preferred)){
        picker.value=preferred;
        picker.dispatchEvent(new Event('change'));
      }
      delete document.getElementById('jhAnalytics').dataset.task;
      return;
    }
    const dlg=document.createElement('dialog');
    dlg.id='jaDialog'; dlg.dataset.jettPreserve='';
    dlg.setAttribute('aria-labelledby','jaTitle');
    dlg.innerHTML=layout;
    document.body.appendChild(dlg);
    const $=name=>dlg.querySelector('#ja'+name);
    let project='demo', ctx, video=null, duration=12, clip, selected='', tab='Replay', dirty=false;
    let running=false, anchor=0, tick=0, seq=0, pending=false, loading=false;
    let segmentEvents=[], marks=[];
    let actions=[],actionHint='',baseHint='';
    const demo=()=>project==='demo';
    const track=()=>clip?.tracks.find(r=>r.id===selected);
    const span=()=>M.ms(clip.end-clip.start);
    const speed=()=>parseFloat($('Rate').value);
    let kits=new Map(), expanded=false, imageFollow=false;
    let activeMark=-1;
    const color=team=>{
      if (!team) return '#758da8';
      if(clip?.sport==='basketball' && $('Top').getAttribute('aria-pressed')==='true')
        return ['#0c837c','#7142bf','#bd4229','#12836e','#256cc5','#de881f'][kits.get(team)] || '#53667b';
      const k=Object.keys(ctx.teamNames).findIndex(key=>team===key || team===ctx.teamNames[key]);
      return ['#267cf5','#f26343','#27a787','#af67da'][k%4] || (team==='B'?'#f26343':'#267cf5');
    };
    const api=(name,params={},scope=project)=>desktopApi('/api/analytics/'+name,{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project:scope,...params})
    });
    const vision=window.JETTVision.attach({
      $,api,ask,pause,seek,notify,select,changed,draw,
      state:()=>({clip,video,selected,tab,dirty,project}),
      setBusy(busy){pending=busy;lock();},
      fork(data){apply(data); changed();},
    });
    $('Explain').onclick=()=>{
      if(loading || pending || !clip || clip.simulated || !video)return;
      pause();
      window.JETTExplain.open({dlg,clip,api,seek,time,notify});
    };
    const scene=window.JETTAnalyticsScene.create($('Canvas'),{
      onSelect(id){if(!loading && clip) select(id);},
      onPlace(x,y){
        if (!canEdit() || !$('Place').checked || !track()) return;
        mark(M.courts[clip.sport].position(x,y));
      },
      onViewChange(view){
        $('Top').setAttribute('aria-pressed',view.mode==='top');
        $('Orbit').setAttribute('aria-pressed',view.mode!=='top');
        text($('Hint'),view.mode==='top' && actionHint || baseHint);
        $('Follow').setAttribute('aria-pressed',imageFollow || !!view.following);
        if(clip?.sport==='basketball') {
          const buttons=$('Tracks').children;
          clip.tracks.forEach((tr,i)=>{
            if(tr.kind==='player')buttons[i]?.style.setProperty('--ja-dot',color(tr.team));
          });
        }
      }
    });
    function notify(message='',error=false){
      $('Notice').hidden=!message;
      $('Notice').textContent=message;
      $('Notice').classList.toggle('ja-error',error);
    }
    function status(){
      $('State').textContent=dirty?'有未保存的修改':clip?.revision?'已保存在本机':'尚未保存';
      $('State').classList.toggle('ja-dirty',dirty);
    }
    function canEdit(){return !loading && !pending && !!clip && tab==='Capture';}
    function changed(){
      dirty=true; status(); notify();
      refreshActions();
      render();
    }
    function ask(message, action) {
      pause();
      const question=document.createElement('dialog');
      question.className='ja-question';
      const description=document.createElement('p');
      description.textContent=message;
      const cancel=button('取消',()=>question.close('stay'));
      const accept=button(action,()=>question.close('discard'));
      accept.className='ja-main';
      question.append(description,cancel,accept);
      dlg.append(question);
      question.oncancel=e=>{e.preventDefault();question.close('stay');};
      return new Promise(resolve=>{
        question.onclose=()=>{question.remove();resolve(question.returnValue==='discard');};
        question.showModal();
      });
    }
    async function confirmLeave(){
      if (pending) return false;
      if (!dirty) return true;
      return ask('当前片段还有未保存的修改。要放弃这些修改吗？','放弃修改');
    }
    const modules=['Capture','Results','Replay'];
    function lock(){
      const empty=!clip;
      dlg.toggleAttribute('data-empty',empty);
      for(const key of modules) $(key).disabled=empty || loading;
      for(const key of ['Save','Copy','Export']) $(key).disabled=loading || pending || empty;
      $('Close').disabled=pending;
      $('Project').disabled=pending;
      $('Source').disabled=pending || loading;
      $('Saved').disabled=pending || loading || !ctx?.clips?.length;
      $('Explain').disabled=loading || pending;
      const analysing=!$('Job').hidden;
      $('Work').inert=loading || (pending && !analysing);
      // While the project selector is switching, never show the previous
      // project's video or sample positions under the new name.
      $('Work').style.visibility=loading?'hidden':'';
      // Scrubbing and viewing the current result remain available during inference.
      for(const key of ['Range','Vision','EventsRow','Tools','Ticks']) $(key).inert=analysing;
    }
    function disposeVideo(){
      if(!video) return;
      const old=video;
      video=null;
      old.pause(); old.removeAttribute('src'); old.load(); old.remove();
    }
    async function close(){
      if (!await confirmLeave()) return;
      ++seq; pause(); mediaSize.disconnect(); disposeVideo(); vision.destroy(); scene.destroy();
      window.removeEventListener('beforeunload',unload);
      dlg.close(); dlg.remove();
    }
    function unload(e){if(dirty||pending){e.preventDefault();e.returnValue='';}}
    window.addEventListener('beforeunload',unload);
    $('Close').onclick=close;
    dlg.oncancel=e=>{e.preventDefault();if(expanded)expand(false);else close();};
    dlg.onkeydown=e=>{
      e.stopPropagation();
      if(e.key==='Escape' && expanded && e.target.closest('dialog')===dlg && !e.target.closest('select')){
        e.preventDefault();
        if(!e.repeat)expand(false);
        return;
      }
      if (loading || pending || !clip || e.target.closest('select,input,video,button')) return;
      if(e.code==='Space'){e.preventDefault();toggle();}
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        e.preventDefault(); pause(); seek(clip.playhead+(e.key==='ArrowLeft'?-.5:.5));
      }
    };
    function setTab(name){
      if(name!=='Replay'){
        if(imageFollow)followVideo(false);
        if(expanded)expand(false);
        if($('Follow').getAttribute('aria-pressed')==='true')scene.setView('top');
      }
      tab=name;
      dlg.dataset.view=name;
      for (const n of modules) $(n).setAttribute('aria-pressed',n===name);
      if(name==='Capture') pause();
      $('Range').hidden=demo() || name!=='Capture';
      $('Tools').hidden=name!=='Capture';
      $('Summary').hidden=name!=='Results';
      $('Edit').textContent=name==='Capture'?'完成修正':'修正轨迹';
      $('Place').checked=name==='Capture' && !!track() && !track().review;
      if(clip) render();
    }
    for (const [i,n] of modules.entries()) {
      $(n).onclick=()=>setTab(n);
      $(n).onkeydown=e=>{
        const delta={ArrowLeft:-1,ArrowRight:1}[e.key];
        if(!delta || e.altKey || e.metaKey || e.ctrlKey)return;
        e.preventDefault();
        const next=modules[(i+delta+modules.length)%modules.length];
        $(next).focus({preventScroll:true});
        setTab(next);
      };
    }
    $('Edit').onclick=()=>setTab(tab==='Capture'?'Replay':'Capture');
    $('Orbit').onclick=()=>scene.setView('orbit');
    $('Top').onclick=()=>scene.setView('top');
    $('Minus').onclick=()=>scene.zoom(1/1.18);
    $('Plus').onclick=()=>scene.zoom(1.18);
    $('Reset').onclick=()=>{
      if(imageFollow)followVideo(false);
      scene.setView('reset');
    };
    // Automatic ball detections live in the video plane. Follow them by
    // moving the video and its observation overlay as a single viewport.
    function followVideo(on){
      imageFollow=on;
      $('Follow').setAttribute('aria-pressed',on);
      if(on){
        $('BallTrail').checked=true;
        dlg.removeAttribute('data-hide-inset');
        $('Inset').setAttribute('aria-pressed','true');
      }
      if(video)video.controls=!on;
      if(!on)$('Media').style.transform='';
      dlg.toggleAttribute('data-ball-focus',on);
    }
    function focusObservation(observation){
      if(!observation || observation.method==='partial' || !video?.videoWidth){
        $('Media').style.transform='';
        return;
      }
      const [l,t,r,b]=observation.box;
      const w=video.clientWidth,h=video.clientHeight;
      const fit=Math.min(w/video.videoWidth,h/video.videoHeight);
      const width=fit*video.videoWidth,height=fit*video.videoHeight;
      const scale=2.15;
      const dx=clamp(width*(1-l-r)*scale/2,-width*(scale-1)/2,width*(scale-1)/2);
      const dy=clamp(height*(1-t-b)*scale/2,-height*(scale-1)/2,height*(scale-1)/2);
      $('Media').style.transform='translate('+dx+'px,'+dy+'px) scale('+scale+')';
    }
    $('Follow').onclick=()=>{
      if(track()?.kind==='ball' && track().review){
        followVideo(!imageFollow);
        draw();
      }else scene.follow($('Follow').getAttribute('aria-pressed')!=='true');
    };
    function expand(on){
      expanded=on;
      dlg.toggleAttribute('data-expanded',expanded);
      $('Expand').setAttribute('aria-pressed',on);
      $('Expand').setAttribute('aria-label',on?'退出大屏':'放大战术板');
      $('Expand').innerHTML=icon(on?'M9 3v6H3m18 0h-6V3m0 18v-6h6M3 15h6v6':'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6');
      $('Inset').hidden=!expanded || demo();
      dlg.scrollTop=0;
    }
    $('Expand').onclick=()=>expand(!expanded);
    $('Inset').onclick=()=>{
      const off=dlg.toggleAttribute('data-hide-inset');
      $('Inset').setAttribute('aria-pressed',!off);
      if(off && imageFollow)followVideo(false);
    };
    $('BallTrail').addEventListener('change',()=>{if(imageFollow && !$('BallTrail').checked)followVideo(false);});
    const mediaSize=new ResizeObserver(()=>{
      if(imageFollow && video && clip)focusObservation(vision.ballPoint(track(),clip.playhead,clip.analysis));
    });
    mediaSize.observe($('Media'));
    $('Place').onchange=()=>{pause(); draw();};
    $('Side').onchange=()=>{clip.side=$('Side').value;changed();};

    // Source video is the only clock during media playback. The wall clock is
    // used exclusively for the no-video demo. Neither clock mutates events.
    function displayPlay(){
      $('Play').innerHTML=running?pauseIcon:playIcon;
      $('Play').setAttribute('aria-label',running?'暂停':'播放');
      $('Sync').textContent=running?'同步播放':'已暂停';
    }
    function pause(){
      cancelAnimationFrame(tick);
      running=false;
      if(video && !video.paused) video.pause();
      displayPlay();
    }
    function seek(relative,writeVideo=true){
      clip.playhead=clamp(M.ms(relative),0,span());
      if(video && writeVideo && video.readyState>=1){
        video.currentTime=M.ms(clip.start+clip.playhead);
      }
      if(!video && running) anchor=performance.now()-clip.playhead*1000/speed();
      draw();
    }
    function readVideo(){
      if(!clip || !video || loading || video.readyState<1) return;
      const elapsed=video.currentTime-clip.start;
      if(elapsed<-.002 || elapsed>span()+.002) {
        pause(); seek(elapsed);
      } else {
        seek(elapsed,false);
        if(elapsed>=span()-.0005 && running) pause();
      }
    }
    function animate(now){
      if(!running) return;
      if(video) readVideo();
      else {
        clip.playhead=clamp(M.ms((now-anchor)*speed()/1000),0,span());
        if(clip.playhead>=span()) pause();
        draw();
      }
      if(running) tick=requestAnimationFrame(animate);
    }
    function run(){
      if(running || !clip || loading || pending) return;
      if(clip.playhead>=span()) seek(0);
      running=true; $('Place').checked=false;
      anchor=performance.now()-clip.playhead*1000/speed();
      tick=requestAnimationFrame(animate); displayPlay();
    }
    function toggle(){
      if(running){
        pause();
        // The media pause event is queued. Freeze this frame at the actual
        // stop time immediately, even when the previous paint was delayed.
        if(video)readVideo();
        return;
      }
      if(!video){run();return;}
      if(clip.playhead>=span()) seek(0);
      const current=video;
      current.play().catch(e=>{if(current===video && e.name!=='AbortError') notify('无法开始播放，请检查录像格式。',true);});
    }
    $('Play').onclick=toggle;
    $('Rate').onchange=()=>{
      if(video) video.playbackRate=speed();
      else if(running) anchor=performance.now()-clip.playhead*1000/speed();
    };
    $('Seek').oninput=()=>{pause();seek(Number($('Seek').value));};
    function jumpPoint(next){
      const tr=track(), points=tr?.points || [];
      let i=M.lower(points,clip.playhead);
      if(next && points[i]?.t===clip.playhead) i++;
      if(!next) i--;
      if(tr?.kind==='ball' && tr.review){
        while(points[i]?.source==='tracking' && !points[i].box)i+=next?1:-1;
      }
      pause(); seek(points[i]?.t ?? (next?span():0));
    }
    $('Previous').onclick=()=>jumpPoint(false);
    $('Next').onclick=()=>jumpPoint(true);
    $('Step').onclick=()=>{pause();seek(clip.playhead+.5);};

    function refreshSaved(){
      $('Saved').replaceChildren();
      $('Saved').hidden=!ctx.clips.length;
      option($('Saved'),'',ctx.clips.length?'打开存档…':'暂无存档');
      ctx.clips.forEach((c,i)=>{
        const v=ctx.videos.find(v=>v.id===c.videoId);
        const label=`${v?.name||'录像已变更'} · ${time(c.start)} – ${time(c.end)} · ${c.simulated?'模拟':'实录'} · #${ctx.clips.length-i}`;
        option($('Saved'),c.id,label,!v);
      });
      $('Saved').value=clip?.id||'';
    }
    async function media(scope,id){
      const node=document.createElement('video');
      node.controls=true; node.playsInline=true; node.preload='metadata';
      node.disablePictureInPicture=true;
      const q=new URLSearchParams({project:scope,name:id,token:desktopBridgeState.token});
      await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>fail(),20000);
        const fail=()=>{
          clearTimeout(timer);
          node.onerror=node.onloadedmetadata=null;
          node.removeAttribute('src'); node.load();
          reject(new Error('无法读取原片，请检查录像文件和当前播放器支持的编码。'));
        };
        node.onerror=fail;
        node.onloadedmetadata=()=>{
          if(!Number.isFinite(node.duration)||node.duration<.001){fail();return;}
          node.onloadedmetadata=null;
          clearTimeout(timer); resolve();
        };
        node.src='/api/analytics/video?'+q;
      });
      return node;
    }
    function bindMedia(node){
      video=node; $('Media').replaceChildren(node);
      const listen=(name,fn)=>node.addEventListener(name,()=>{if(video===node && !loading) fn();});
      node.onerror=()=>{if(video===node){pause();notify('录像中断。请检查原始录像是否已变更。',true);}};
      listen('play',run);
      listen('pause',()=>{pause();readVideo();});
      listen('ended',pause);
      for(const e of ['seeking','seeked','timeupdate']) listen(e,()=>{if(!running)readVideo();});
      listen('ratechange',()=>{
        const rate=node.playbackRate+'×';
        if(!Array.from($('Rate').options).some(o=>o.value===rate)) option($('Rate'),rate,rate);
        $('Rate').value=rate;
      });
      node.playbackRate=speed();
    }
    function around(id,t){
      const start=M.ms(Math.max(0,t-5));
      const result=M.empty(id,start,M.ms(Math.min(duration,t+4)),ctx.sport);
      result.playhead=M.ms(t-start);
      return result;
    }
    function restoreSelectors(){
      $('Project').value=project;
      $('Source').value=clip?.videoId||'';
      $('Saved').value=clip?.id||'';
      $('Events').value='';
    }
    async function load(scope,source='',saved='',event=null){
      if(!await confirmLeave()){restoreSelectors();return;}
      pause();
      const key=++seq;
      loading=true; lock(); notify('正在读取本机片段…');
      let candidate=null;
      try{
        const data=await api('context',{},scope);
        if (key!==seq) return;
        if(scope==='demo') data.events=M.demoEvents;
        // The project scopes the query. An explicit event, video or archive
        // always wins over recency. A demo can only be opened deliberately.
        const recent=scope!=='demo' && data.sport==='basketball' && !saved && !event &&
          data.clips.find(c=>!c.simulated && (!source || c.videoId===source) && data.videos.some(v=>v.id===c.videoId));
        let stored=null;
        if(saved || recent){
          try{
            stored=await api('load',{id:saved || recent.id},scope);
            if(recent && (stored.simulated || stored.videoId!==recent.videoId || stored.sport!==data.sport))
              throw new Error('片段与当前录像不匹配。');
          }catch(err){
            if(saved)throw err;
            stored=null;
            data.warnings.push('未载入最近片段。'+err.message);
          }
        }
        if (key!==seq) return;
        let id=stored?.videoId || source || data.videos[0]?.id;
        const sourceInfo=data.videos.find(v=>v.id===id);
        if(id && !sourceInfo) throw new Error('找不到原始录像，未重新关联轨迹。');
        let unsupported=false;
        if(scope!=='demo' && id){
          try {candidate=await media(scope,id);}
          catch(e){
            // Never let an undecodable first file hide the other source choices.
            if(saved || event || source || data.videos.length<2) throw e;
            unsupported=true; stored=null;id=null; data.warnings.push(e.message);
          }
        }
        if(key!==seq) return;
        const length=candidate ? Math.floor(candidate.duration*1000)/1000 : 12;
        if(event && event.videoTime>length) throw new Error('事件超出了原始录像时长。');
        if(stored && stored.end>length+.001){
          if(saved)throw new Error('存档超出了原始录像时长。');
          stored=null;data.warnings.push('最近片段超出了原始录像时长。');
        }
        if(imageFollow)followVideo(false);
        if(expanded)expand(false);
        disposeVideo();
        project=scope; ctx=data; duration=length;
        if(candidate) bindMedia(candidate);
        $('Project').value=scope;
        $('Source').replaceChildren();
        if(unsupported) option($('Source'),'','选择其他原片',true);
        for(const v of data.videos) option($('Source'),v.id,v.name);
        $('Source').value=id||'';
        $('Source').hidden=demo() || !data.videos.length;
        $('Empty').hidden=!!id || unsupported; $('Work').hidden=!id;
        loading=false;
        if(id) {
          const fresh=demo()?M.simulation():event?around(id,event.videoTime):M.empty(id,0,Math.min(12,duration),ctx.sport);
          apply(stored||fresh);
          if(event && stored) seek(event.videoTime-stored.start);
        } else {
          clip=null; dirty=false; refreshSaved();
        }
        const warnings=data.warnings.filter(message=>$('Empty').hidden || message!=='未找到可用的原始录像。');
        notify(warnings.join(' '));
      }catch(e){
        if(key===seq) {
          restoreSelectors();
          notify(e.message,true);
        }
      }finally{
        if(candidate && candidate!==video){candidate.removeAttribute('src');candidate.load();}
        if(key===seq){loading=false;lock();}
      }
    }
    function apply(data){
      pause();
      if(imageFollow)followVideo(false);
      clip=data; dirty=false; vision.reset();
      if($('Follow').getAttribute('aria-pressed')==='true')scene.setView('reset');
      $('Copy').hidden=true;
      selected=clip.tracks[0]?.id || '';
      $('Solo').checked=false;
      $('Start').value=clip.start; $('End').value=clip.end;
      $('Start').max=$('End').max=duration;
      const basketball=clip.sport==='basketball';
      const basis=basketball?'投篮点示意':clip.sport==='football'?'向右进攻':'位于下方';
      $('Basis').textContent=basis;
      $('Side').setAttribute('aria-label',basis);
      $('Side').options[0].textContent=basketball?'左篮':'对局 A 方';
      $('Side').options[1].textContent=basketball?'右篮':'对局 B 方';
      $('Side').value=clip.side;
      $('Canvas').setAttribute('aria-label',sports[clip.sport]+'战术示意图，可拖动旋转、滚轮缩放、点选球员');
      $('Explain').hidden=demo() || clip.simulated || !video;
      $('Simulate').hidden=!basketball;
      $('DetectBall').checked=clip.analysis ? clip.analysis.ball===true : basketball && !clip.simulated && !clip.revision;
      if(clip.analysis){
        $('Preset').value=clip.analysis.preset;
        $('Device').value=clip.analysis.device;
      }
      $('Original').hidden=demo(); $('Demo').hidden=!demo();
      $('Work').classList.toggle('ja-demo',demo());
      $('EventsRow').hidden=demo();
      $('Seek').max=span(); $('Duration').textContent=time(span());
      const activeEvents=ctx.events.filter(e=>e.videoId===clip.videoId && Number.isFinite(e.videoTime));
      segmentEvents=activeEvents.filter(e=>e.videoTime>=clip.start && e.videoTime<=clip.end).sort((a,b)=>a.videoTime-b.videoTime);
      refreshSaved(); renderEvents(); refreshActions(); setTab(tab); seek(clip.playhead); status();
    }
    $('OpenDemo').onclick=()=>load('demo');
    $('Project').onchange=()=>{
      if(loading || !ctx || $('Project').value!==project)load($('Project').value);
    };
    $('Source').onchange=()=>load(project,$('Source').value);
    $('Saved').onchange=()=>{
      if($('Saved').value) load(project,'',$('Saved').value);
      else restoreSelectors();
    };
    $('Apply').onclick=async()=>{
      const a=$('Start').valueAsNumber, b=$('End').valueAsNumber;
      if(!Number.isFinite(a)||!Number.isFinite(b)||a<0||b>duration||M.ms(b)<=M.ms(a)||b-a>120.00001){
        notify('请输入原片范围，最长 120 秒。当前录像共 '+duration+' 秒。',true);return;
      }
      if(await confirmLeave()){notify(); apply(M.empty(clip.videoId,M.ms(a),M.ms(b),ctx.sport));}
    };
    $('Simulate').onclick=async()=>{
      if(!await confirmLeave()) return;
      apply(M.simulation(clip.videoId,clip.start,clip.end));
      setTab('Replay'); notify();
    };
    async function jump(event){
      if(!event.videoId || !Number.isFinite(event.videoTime)) return;
      pause();
      const match=ctx.clips.find(c=>c.videoId===event.videoId && !c.simulated && c.start<=event.videoTime && c.end>=event.videoTime);
      if(event.videoId!==clip.videoId){load(project,event.videoId,match?.id,event);return;}
      if(event.videoTime>duration){notify('此事件超出原始录像时长。',true);return;}
      const inside=event.videoTime>=clip.start && event.videoTime<=clip.end;
      const emptyDraft=!dirty && !clip.revision && !clip.tracks.length;
      if(!inside || (clip.simulated && !event.demo) || (emptyDraft && match)){
        if(match){load(project,event.videoId,match.id,event);return;}
        if(!await confirmLeave())return;
        apply(around(clip.videoId,event.videoTime));
      }
      seek(event.videoTime-clip.start);
    }
    function eventLabel(e){
      const unit=ctx.sport==='football'?'阶段':ctx.sport==='volleyball'?'局':'节';
      const team=ctx.sport==='basketball'?'':ctx.teamNames[e.team];
      return [e.fixture,e.period?'第'+e.period+unit:'',e.clock,team,e.player,e.type,e.object,e.info].filter(Boolean).join(' ');
    }
    function renderEvents(){
      activeMark=-1;
      $('Events').replaceChildren(); $('Steps').replaceChildren(); $('Ticks').replaceChildren();
      option($('Events'),'',`比赛事件 · ${ctx.events.length}`);
      ctx.events.forEach((e,i)=>{
        const valid=!!e.videoId && Number.isFinite(e.videoTime);
        const label=(valid?time(e.videoTime):'未关联')+'  '+eventLabel(e);
        option($('Events'),String(i),label,!valid);
      });
      $('Events').onchange=()=>{
        const event=ctx.events[$('Events').value]; $('Events').value='';
        if(event)jump(event);
      };
      marks=segmentEvents.map(e=>{
        const b=button('',()=>jump(e));
        b.title=time(e.videoTime)+'  '+eventLabel(e);
        b.setAttribute('aria-label',b.title);b.style.left=((e.videoTime-clip.start)/span()*100)+'%';
        $('Ticks').append(b);
        if(demo()){
          const a=button(e.type,()=>jump(e)), s=document.createElement('small');
          s.textContent=time(e.videoTime).slice(0,5); a.prepend(s); $('Steps').append(a);
        }
        return {button:b,t:M.ms(e.videoTime-clip.start)};
      });
    }
    function actionLabel(a){
      const name=id=>{
        const tr=clip.tracks.find(p=>p.id===id);
        return tr?.review==='accepted' && roster(tr.playerId)?.name || id;
      };
      return a.kind==='dribble' ? name(a.from)+' 运球' :
        (a.floor!=null?'击地传球':'传球')+' · '+name(a.from)+' → '+name(a.to);
    }
    // Build once per load/edit, never once per animation frame. These local
    // cues must not enter the clip, event list, save request or export.
    function refreshActions(){
      actions=video && !demo() ? window.JETTPossession.build(clip,video.videoWidth/video.videoHeight) : [];
      const list=$('Actions');
      list.replaceChildren();
      if(!actions.length)return;
      option(list,'','录像动作 · '+actions.length);
      actions.forEach((a,i)=>option(list,String(i),
        time(clip.start+a.start)+' – '+time(clip.start+a.end)+'  '+actionLabel(a)));
    }
    $('Actions').onchange=()=>{
      const a=actions[$('Actions').value];
      $('Actions').value='';
      if(!a || loading || pending)return;
      pause();
      $('Solo').checked=false;
      scene.setView('top');
      select(a.from,true);
      seek(a.start);
    };
    function draw(){
      if(!clip) return;
      const t=clip.playhead;
      const editing=canEdit() && $('Place').checked && !!track() && !running;
      const frame=M.frame(clip,{selected,solo:$('Solo').checked,editing,events:segmentEvents,color});
      if(clip.sport==='basketball'){
        for(const player of frame.players)player.teamIndex=kits.get(player.team);
        frame.followBall=track()?.kind==='ball';
        if(actions.length && tab==='Replay' && !$('Solo').checked)
          frame.videoAction=window.JETTPossession.at(actions,frame);
      }
      scene.render(frame);
      vision.paint();
      $('Seek').value=t;
      text($('Time'),time(t));
      text($('Origin'),time(clip.start+t));
      const tr=track(), ball=vision.ballPoint(tr,t,clip.analysis);
      if(imageFollow)focusObservation(ball);
      const ballReview=tr?.kind==='ball' && tr.review;
      const ballHint=ball?.method==='partial'?'仅标出可见区域 · 球心未知':'球迹仅在原片显示';
      baseHint=editing?'点选场上位置 · '+track().label:!clip.tracks.length && tab==='Replay'?
        (clip.sport==='basketball'?'前往「数据采集」校准球场并识别轨迹':'在「数据采集」中添加轨迹'):
        ballReview && !frame.ball?ballHint:'';
      actionHint=frame.videoAction?'推测 · '+actionLabel(frame.videoAction):'';
      text($('Hint'),$('Top').getAttribute('aria-pressed')==='true' && actionHint || baseHint);
      text($('Shot'),frame.shot?'已记录投篮点':frame.location?.label||'');
      // Mark and playhead times are integer milliseconds. Keep the existing
      // inclusive 1 ms tolerance, including events with identical timestamps.
      const index=M.lower(marks,M.ms(t+.002))-1;
      if(index!==activeMark){
        for(const i of [activeMark,index]){
          if(i<0)continue;
          marks[i].button.classList.toggle('ja-on',i===index);
          if(demo())$('Steps').children[i]?.classList.toggle('ja-on',i===index);
        }
        activeMark=index;
      }
      if(tab==='Capture'){
        const p=tr?M.at(M.courts[clip.sport],tr,t):null;
        const point=tr?.points[M.lower(tr.points,t)];
        const exact=point?.t===t;
        // Empty detector samples are timing boundaries, not manual gap edits.
        const missed=ballReview && exact && point.source==='tracking' && !point.box;
        $('Remove').disabled=!exact || !!missed;
        if(missed){
          text($('Coords'),'未检测到球');
          return;
        }
        if(ball){
          const method=({model:'模型',motion:'运动',hybrid:'融合',appearance:'外观复核',
            stationary:'静止球复核',partial:'局部可见'})[ball.method]||'检测';
          // Evidence tiers are not continuous similarity measurements.
          const graded=ball.method!=='partial' && ball.method!=='stationary';
          const score=graded && Number.isFinite(ball.score)?' · 匹配分 '+Math.round(ball.score*100)+'/100':'';
          text($('Coords'),'画面采样 '+time(ball.t)+' · '+method+score);
          return;
        }
        const pos=p && M.courts[clip.sport].position(p.x,p.y);
        const decimals=clip.sport==='basketball'?1:3;
        text($('Coords'),p?((p.estimated?'估算 · ':'')+'X '+pos.x.toFixed(decimals)+'   Y '+pos.y.toFixed(decimals)):(exact?'已标为缺失':'暂无位置'));
      }
    }

    function select(id, keepTime=false){
      selected=id;
      if(!id) $('Solo').checked=false;
      const target=track();
      if(target?.review){
        $('Place').checked=false;
        if(!keepTime && target.kind==='ball'){
          pause();
          // Reopening a manual correction must not jump past it to the next box.
          const at=target.points[M.lower(target.points,clip.playhead)];
          const now=at?.t===clip.playhead && at.source==='manual'?at:
            vision.ballPoint(target,clip.playhead,clip.analysis);
          const p=now || target.points.find(x=>x.box && x.t>=clip.playhead) || target.points.find(x=>x.box);
          if(p){$('BallTrail').checked=true;seek(p.t);}
        }else if(!keepTime && !running && !M.at(M.courts[clip.sport],target,clip.playhead)){
          const p=target.points.find(x=>x.visibility==='visible');
          if(p)seek(p.t);
        }
      }
      render();
    }
    function roster(id){return id && ctx.players.find(p=>p.id===id);}
    function render(){
      const tr=track(), player=tr?.kind==='player';
      const board=clip.sport==='basketball' && tab==='Replay';
      $('Expand').hidden=$('Follow').hidden=!board;
      $('Actions').hidden=!board || !actions.length;
      const videoBall=board && tr?.kind==='ball' && tr.review && video;
      if(imageFollow && !videoBall)followVideo(false);
      $('Follow').disabled=!tr || !tr.points.some(p=>videoBall?p.box && p.method!=='partial':p.visibility==='visible');
      const title=videoBall?'在原片中跟随篮球':player?'跟随所选球员':'跟随球场上的球';
      $('Follow').title=title;
      $('Follow').setAttribute('aria-label',title);
      $('Follow').querySelector('span').textContent=videoBall?'追球':'跟随';
      if(($('Follow').disabled || videoBall) && !imageFollow && $('Follow').getAttribute('aria-pressed')==='true')
        scene.setView('top');
      kits=new Map();
      let slot=0;
      for(const [key,name] of Object.entries(ctx.teamNames)){
        kits.set(key,slot);if(name && !(name in ctx.teamNames))kits.set(name,slot);
        slot++;
      }
      for(const item of clip.tracks)if(item.team && !kits.has(item.team))
        kits.set(item.team,slot++);
      const list=$('Tracks');
      list.replaceChildren();
      for (const item of clip.tracks){
        const label=roster(item.playerId)?.name || item.label;
        const ball=item.kind==='ball' && item.review;
        const b=button(ball?'球迹':label,()=>select(item.id));
        b.dataset.kind=item.kind;
        if(item.review) b.dataset.review=item.review;
        b.title=ball?'查看画面中的球，使用上一点和下一点逐帧核对':item.id+' · '+(item.team||'')+' '+label;
        b.style.setProperty('--ja-dot',item.kind==='ball'?'#f8a746':color(item.team));
        b.setAttribute('aria-pressed',item===tr);
        list.append(b);
      }
      if(!tr) list.textContent='尚无轨迹';
      $('Solo').disabled=!tr;
      $('Ball').disabled=clip.tracks.length>=256 || clip.tracks.some(t=>t.kind==='ball');
      $('Add').disabled=clip.tracks.length>=256;
      $('Edit').textContent=tab==='Capture'?'完成修正':tr?'修正轨迹':'添加轨迹';
      $('Place').disabled=$('Drop').disabled=$('Gap').disabled=!tr;
      $('Current').textContent=tr?.kind==='ball'?'球':tr?tr.id+' · '+(roster(tr.playerId)?.name||tr.label):'选中球员后在场上标点';
      $('Team').hidden=!player;
      $('Team').disabled=!!tr?.playerId;
      $('Bind').hidden=!player || clip.simulated;
      $('Team').replaceChildren(); option($('Team'),'','待定队伍');
      const teams=new Set([...ctx.players.map(p=>p.team),...clip.tracks.map(t=>t.team).filter(Boolean)]);
      for (const [key,value] of Object.entries(ctx.teamNames)) {
        if(!teams.has(value))teams.add(key);
      }
      for(const team of teams) option($('Team'),team,ctx.teamNames[team]||team);
      $('Team').value=tr?.team||'';
      $('Bind').replaceChildren(); option($('Bind'),'','未绑定名单');
      for(const p of ctx.players) option($('Bind'),p.id,
        [ctx.teamNames[p.team]||p.team,p.number,p.name].filter(Boolean).join(' · '),
        clip.tracks.some(t=>t!==tr && t.playerId===p.id));
      if(tr?.playerId && !roster(tr.playerId)) option($('Bind'),tr.playerId,'原球员已不在名单',true);
      $('Bind').value=tr?.playerId||'';
      $('Legend').textContent=clip.simulated?(demo()?'模拟轨迹 · 不计入比赛':'模拟轨迹与录像无关 · 不计入比赛'):
        '人工标点 · 虚线为估算，缺失处留空';
      if(clip.sport!=='basketball' && !clip.tracks.length && tab==='Capture')
        $('Legend').textContent=clip.calibration?'已校准 · 可开始识别':
          clip.sport==='football'?'足球 · 远景建议用高档识别':'排球 · 请选地面场线校准';
      vision.render();
      if(tab==='Results') results();
      draw();
    }
    function results(){
      const el=$('Summary');
      const header=document.createElement('strong');
      header.textContent=clip.simulated?'模拟跑位 · 仅演示计算':'片段跑位 · 仅统计相邻可信点';
      el.replaceChildren(header);
      const table=document.createElement('table');
      const head=table.createTHead().insertRow();
      for(const s of ['球员','可见点','连续区间','估算距离','关联事件']) {
        const th=document.createElement('th'); th.textContent=s; head.append(th);
      }
      const body=table.createTBody();
      const players=clip.tracks.filter(t=>t.kind==='player' && t.review!=='pending' && (!$('Solo').checked || t.id===selected));
      for(const p of players){
        const row=body.insertRow(), detail=M.summary(clip,p);
        const name=roster(p.playerId)?.name || p.label;
        const player=button(name,()=>select(p.id));
        player.title=name;
        player.style.setProperty('--ja-dot',color(p.team));
        player.setAttribute('aria-pressed',String(selected===p.id));
        row.insertCell().append(player);
        const count=p.playerId?segmentEvents.filter(e=>e.playerId===p.playerId || e.objectId===p.playerId).length:'—';
        for(const value of [detail.observed,detail.covered.toFixed(2)+' s',detail.metres===null?'—':detail.metres.toFixed(2)+' m',count])
          row.insertCell().textContent=value;
      }
      if(players.length) el.append(table);
      else {
        const message=document.createElement('p');
        message.textContent='请先在「数据采集」确认候选或标注位置。';
        el.append(message);
      }
    }
    $('Solo').onchange=()=>{draw();if(tab==='Results') results();};
    function add(ball){
      if(!canEdit()) return;
      pause();
      let n=1;
      while(clip.tracks.some(t=>t.id==='T'+n)) n++;
      const id=ball?'ball':'T'+n;
      clip.tracks.push({id,kind:ball?'ball':'player',playerId:null,team:null,label:ball?'球':id,points:[]});
      selected=id; $('Place').checked=true;
      changed();
    }
    $('Add').onclick=()=>add(false); $('Ball').onclick=()=>add(true);
    $('Drop').onclick=async()=>{
      const tr=track();
      if(!tr || (tr.points.length && !await ask('移除所选轨迹的全部点位？','移除轨迹')))return;
      clip.tracks=clip.tracks.filter(t=>t!==tr);
      selected=clip.tracks[0]?.id||''; $('Solo').checked=false;
      changed();
    };
    $('Bind').onchange=()=>{
      const tr=track(), p=roster($('Bind').value);
      tr.playerId=p?.id||null; tr.team=p?.team||tr.team;
      tr.label=p?.number||p?.name.slice(0,3)||tr.id;
      if(tr.review)tr.review='pending';
      changed();
    };
    $('Team').onchange=()=>{track().team=$('Team').value||null;if(track().review) track().review='pending';changed();};
    function mark(position){
      pause();
      if(track()?.review && clip.analysis?.stop && clip.playhead>=clip.analysis.stop.t){
        notify('已越过原镜头的截止时间。请从新镜头另建片段并重新校准。',true);
        return;
      }
      M.put(clip,track(),position);
      afterPointEdit(track());
    }
    function afterPointEdit(tr){
      if(tr.kind==='ball' && tr.review){
        // Removing a box or gap must not create a new link across the edit.
        const i=M.lower(tr.points,clip.playhead);
        const next=tr.points[tr.points[i]?.t===clip.playhead?i+1:i];
        if(next?.source==='tracking')next.breakBefore=true;
        if(tr.points.some(p=>p.box))tr.review='pending';
        else{
          tr.points=tr.points.filter(p=>p.source==='manual');
          delete tr.review;
        }
      }
      changed();
    }
    $('Gap').onclick=()=>mark(null);
    $('Remove').onclick=()=>{
      pause();
      const tr=track();
      tr.points=tr.points.filter(p=>p.t!==clip.playhead);
      afterPointEdit(tr);
    };
    async function persist(format,copy=false){
      if(!clip||pending||loading) return;
      pause(); pending=true; lock();
      notify(format?'请选择导出位置…':'正在保存…');
      try{
        if(format){
          const r=await api('export',{format,clip});
          notify(r.cancelled?'已取消导出。':'已导出至 '+r.path);
        }else{
          const r=await api('save',{clip:copy?{...clip,revision:0}:clip});
          clip.id=r.id; clip.revision=r.revision;
          $('Copy').hidden=true;
          ctx.clips=r.clips; dirty=false; refreshSaved(); status(); notify();
        }
      }catch(e){
        if(!format && clip.revision) $('Copy').hidden=false;
        notify(e.message,true);
      }
      finally{pending=false; lock();}
    }
    $('Save').onclick=()=>persist();
    $('Copy').onclick=()=>persist(null,true);
    $('Export').onchange=()=>{const fmt=$('Export').value;$('Export').value='';if(fmt)persist(fmt);};
    option($('Project'),'demo','篮球演示 · 模拟轨迹');
    projects.forEach(p=>option($('Project'),p.path,(sports[p.sport||'basketball']||'')+' · '+(p.name||p.path)));
    dlg.showModal();
    scene.setView('reset');
    const first=projects.find(p=>p.videos?.some(v=>v.available!==false)) || projects[0];
    load(preferred || first?.path || 'demo');
  }
  window.JETTAnalytics={open};
})();
