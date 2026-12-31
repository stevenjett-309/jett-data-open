(function () {
  'use strict';
  function attach() {
    const video = document.getElementById('videoPlayer'), picker = document.getElementById('jettDesktopVideoPicker');
    if (!video || !picker || document.getElementById('jettPlaybackSpeed')) return;
    const link=document.createElement('link');link.rel='stylesheet';link.href='/assets/player.css';document.head.append(link);
    const storageKey='jett.playbackRate.v1';let chosenRate=1;
    const playbackStatus=document.createElement('span');playbackStatus.id='jettPlaybackStatus';playbackStatus.setAttribute('role','status');picker.append(playbackStatus);
    const playback=window.JETTPlayback?.attach(video,text=>{if(playbackStatus.textContent!==text)playbackStatus.textContent=text;});
    try{const saved=Number(localStorage.getItem(storageKey));if(Number.isFinite(saved)&&saved>=1&&saved<=5)chosenRate=Math.round(saved*10)/10;}catch(_){}
    const label=document.createElement('label');label.id='jettPlaybackSpeedLabel';label.textContent='播放速度';
    const wrap=document.createElement('div');wrap.className='jett-speed-control';
    const trigger=document.createElement('button');trigger.type='button';trigger.id='jettPlaybackSpeed';trigger.setAttribute('role','combobox');trigger.setAttribute('aria-labelledby',label.id);trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-controls','jettSpeedOptions');trigger.setAttribute('aria-expanded','false');
    const menu=document.createElement('div');menu.id='jettSpeedOptions';menu.className='jett-speed-menu';menu.setAttribute('role','listbox');menu.setAttribute('aria-labelledby',label.id);menu.hidden=true;
    function restore(){video.defaultPlaybackRate=chosenRate;video.playbackRate=chosenRate;}
    function select(rate,persist=!window.JETTLive?.active){chosenRate=rate;restore();trigger.textContent=rate.toFixed(1)+'×';for(const option of menu.children)option.setAttribute('aria-selected',String(Number(option.dataset.rate)===rate));if(persist)try{localStorage.setItem(storageKey,String(rate));}catch(_){}close();}
    function close(){menu.hidden=true;trigger.setAttribute('aria-expanded','false');}
    function open(){menu.hidden=false;trigger.setAttribute('aria-expanded','true');const selected=menu.querySelector('[aria-selected=true]');selected?.scrollIntoView({block:'nearest'});selected?.focus();}
    for(let i=10;i<=50;i++){const option=document.createElement('button');option.type='button';option.setAttribute('role','option');option.dataset.rate=String(i/10);option.textContent=(i/10).toFixed(1)+'×';option.onclick=()=>{select(i/10);video.focus({preventScroll:true});};menu.append(option);}
    trigger.onclick=()=>menu.hidden?open():close();wrap.append(trigger,menu);
    wrap.addEventListener('keydown',event=>{
      const key=event.key;
      if(menu.hidden&&!['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(key))return;
      if(!['Escape','ArrowDown','ArrowUp','Home','End','Enter',' '].includes(key)){close();return;}
      event.stopPropagation();
      if(menu.hidden&&['Enter',' '].includes(key)){event.preventDefault();open();return;}
      if(key==='Escape'){event.preventDefault();close();trigger.focus();return;}
      if(['ArrowDown','ArrowUp','Home','End'].includes(key)){event.preventDefault();if(menu.hidden){open();return;}const options=[...menu.children],index=options.indexOf(document.activeElement);const next=key==='Home'?0:key==='End'?options.length-1:Math.max(0,Math.min(options.length-1,index+(key==='ArrowDown'?1:-1)));options[next].focus();options[next].scrollIntoView({block:'nearest'});}
    });wrap.addEventListener('keyup',event=>{if(!menu.hidden&&['Escape','ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key))event.stopPropagation();});
    document.addEventListener('pointerdown',event=>{if(!wrap.contains(event.target))close();});
    const feedback=document.getElementById('jettDesktopVideoFeedback');picker.insertBefore(label,feedback);picker.insertBefore(wrap,feedback);
    select(chosenRate);

    const container=video.parentElement, viewport=document.createElement('div');viewport.className='jett-video-viewport';video.before(viewport);viewport.append(video);video.controls=false;video.tabIndex=0;
    const stage=document.createElement('div');stage.className='jett-player-stage';viewport.before(stage);stage.append(viewport);
    let inputHidden=false;
    const tools=document.createElement('div');tools.id='jettPlayerTools';tools.className='jett-player-tools jett-record-controls';
    const shotLabel=document.createElement('label');shotLabel.className='jett-shot-toggle';shotLabel.innerHTML='<input type="checkbox" id="jettRecordShotPoints" aria-label="是否记录投篮点位"> <span>投篮点位</span>';
    const layerButton=document.createElement('button');layerButton.type='button';layerButton.id='jettToggleInputLayer';layerButton.textContent='隐藏录入层';layerButton.setAttribute('aria-pressed','false');
    tools.append(shotLabel,layerButton);stage.before(tools);
    function refreshShotPolicy(){const enabled=window.JETTRecordModel?.pointsEnabled()!==false;shotLabel.querySelector('input').checked=enabled;stage.dataset.shotPoints=String(enabled);}
    shotLabel.querySelector('input').onchange=async event=>{video.focus({preventScroll:true});try{await window.JETTRecordModel.setPointsEnabled(event.target.checked);}catch(error){recordFeedback(error.message);}refreshShotPolicy();};
    layerButton.onclick=()=>{inputHidden=!inputHidden;stage.dataset.entryHidden=String(inputHidden);layerButton.textContent=inputHidden?'显示录入层':'隐藏录入层';layerButton.setAttribute('aria-pressed',String(inputHidden));selectionStatus.hidden=inputHidden;applyDisplay(display);};
    document.addEventListener('jett:shot-policy',refreshShotPolicy);refreshShotPolicy();
    const leftRail=document.createElement('aside'),rightRail=document.createElement('aside');
    leftRail.className='jett-player-rail jett-rail-left';rightRail.className='jett-player-rail jett-rail-right';
    stage.prepend(leftRail);stage.append(rightRail);
    // All recording controls share the actual picture bounds, including a narrow
    // or rotated viewport. The outer container can be wider than the picture.
    const overlay=container.querySelector('.jett-video-buttons');
    const court=container.querySelector('.shot-chart-overlay');
    if(overlay){overlay.classList.add('jett-player-overlay');viewport.append(overlay);}
    if(court)viewport.append(court);
    const hud=document.createElement('div');hud.className='jett-player-hud';
    const timer=document.getElementById('currentQuarterTime'),score=document.getElementById('pickupScoreboard')||document.getElementById('scoreOverlay');
    if(timer)hud.append(timer);if(score)hud.append(score);viewport.append(hud);
    for(const [action,id,side] of [['startTimer','jettTimerStart','left'],['endTimer','jettTimerEnd','right']]){
      const button=document.querySelector('button[onclick="'+action+'()"]');
      if(button){const parent=button.parentElement;button.id=id;button.classList.add('jett-timer-action','jett-timer-'+side);viewport.append(button);button.addEventListener('click',()=>video.focus());if(parent.classList.contains('timer')&&!parent.children.length)parent.remove();}
    }
    const groups=overlay?[...overlay.querySelectorAll('.left-button-container,.right-button-container,.left-bottom-button-container,.right-bottom-button-container,.left-extra-button-container,.right-extra-button-container')]:[];
    function arrangeControls(){
      const pickup=Boolean(document.getElementById('showTeamF'));
      const outside=display.roster_layout==='outside';
      const count=pickup?document.querySelectorAll('input[id^="showTeam"]:checked').length:groups.length;
      const bands=Math.max(1,Math.ceil(count/2)),height=viewport.clientHeight,top=Math.max(78,hud.offsetHeight+16),available=Math.max(45,height-top-8);
      groups.forEach((group,index)=>{
        group.classList.add('jett-roster-column');
        const slot=pickup?Number(group.dataset.jettSlot):index;
        if(!pickup && group.dataset.jettSlot!==String(index))group.dataset.jettSlot=String(index);
        const parent=outside&&slot>=0?(slot%2===0?leftRail:rightRail):overlay;
        if(group.parentElement!==parent)parent.append(group);
        let heading=group.querySelector('.jett-roster-heading');
        if(!heading){heading=document.createElement('div');heading.className='jett-roster-heading';group.prepend(heading);}
        const key=pickup?pickupTeams().find(team=>team.buttons[0]===group.querySelector('button'))?.key:(index===0?'A':'B');
        const name=window.JETTRecordModel?.names()[key]||('Team '+key);
        if(heading.dataset.teamName!==name){heading.dataset.teamName=name;heading.textContent=name;if(/^Team [ABCDEF]$/.test(name))heading.removeAttribute('data-jett-preserve');else heading.setAttribute('data-jett-preserve','');}
        const band=Math.max(0,Math.floor(slot/2));
        group.style.setProperty('--jett-roster-top',(top+band*available/bands)+'px');
        group.style.setProperty('--jett-roster-height',Math.max(35,available/bands-8)+'px');
        for(const button of group.querySelectorAll('button')){
          button.classList.add('jett-roster-button');
          if(!button.querySelector('.jett-player-name')){
            const text=button.textContent, name=document.createElement('span');name.className='jett-player-name';name.textContent=text;name.setAttribute('data-jett-preserve','');button.replaceChildren(name);
          }
          const text=button.textContent;if(button.title!==text)button.title=text;
        }
      });
      if(outside){for(const rail of [leftRail,rightRail]){
        const ordered=[...rail.children].sort((a,b)=>Number(a.dataset.jettSlot)-Number(b.dataset.jettSlot));
        ordered.forEach((group,index)=>{if(rail.children[index]!==group)rail.insertBefore(group,rail.children[index]||null);});
      }}
      viewport.classList.toggle('jett-player-compact',viewport.clientWidth<700);
      const actions=overlay?.querySelector('.center-button-container');
      if(actions){overlay.style.setProperty('--jett-actions-top',top+'px');overlay.style.setProperty('--jett-info-top',(top+10+actions.offsetHeight)+'px');}
      const info=overlay?.querySelector('.info-button-container'),highlights=overlay?.querySelector('.highlight-button-container'),infoBottom=top+(actions?.offsetHeight||0)+10+(info?.offsetHeight||0);
      if(highlights)overlay.style.setProperty('--jett-highlights-top',(infoBottom+10)+'px');
      if(court){const bottom=infoBottom+(highlights?.offsetHeight?highlights.offsetHeight+10:0),courtTop=Math.max(height*.34,bottom+10),size=Math.max(24,Math.min(viewport.clientWidth*.24,height*.4,height-courtTop-32));court.style.width=size+'px';court.style.left='calc(50% - '+size/2+'px)';court.style.top=courtTop+'px';}
    }
    if(overlay){const observer=new MutationObserver(arrangeControls);for(const group of groups)observer.observe(group,{subtree:true,childList:true,attributes:true,attributeFilter:['data-jett-slot','hidden']});}
    const controlsResize=new ResizeObserver(arrangeControls);controlsResize.observe(hud);for(const group of overlay?.querySelectorAll('.center-button-container,.info-button-container,.highlight-button-container')||[])controlsResize.observe(group);
    const controls=document.createElement('div');controls.className='jett-media-controls';
    controls.innerHTML='<button type="button" id="jettMediaPlay">播放／暂停</button><label for="jettMediaSeek">视频进度</label><input id="jettMediaSeek" type="range" min="0" value="0" step="0.1"><span id="jettMediaClock">0:00 / 0:00</span><label for="jettMediaVolume">音量</label><input id="jettMediaVolume" type="range" min="0" max="1" step="0.05" value="1"><button type="button" id="jettMediaFullscreen">全屏</button>';
    stage.after(controls);const seek=controls.querySelector('#jettMediaSeek'),clock=controls.querySelector('#jettMediaClock');
    const selectionStatus=document.createElement('div');selectionStatus.id='jettSelectionStatus';selectionStatus.className='jett-selection-status';selectionStatus.setAttribute('role','status');selectionStatus.setAttribute('aria-live','polite');stage.after(selectionStatus);
    let lastSelection='';
    function refreshSelection(){
      const state=window.JETTRecordModel?.selection?.();if(!state)return;
      const signature=JSON.stringify(state);if(signature===lastSelection)return;lastSelection=signature;selectionStatus.removeAttribute('data-error');selectionStatus.replaceChildren();
      const add=(text,preserve=false)=>{const span=document.createElement('span');span.textContent=text;if(preserve)span.setAttribute('data-jett-preserve','');selectionStatus.append(span);};
      if(state.player||state.event){add('当前选择：');if(state.player){add(state.team,!/^Team [ABCDEF]$/.test(state.team));add(' · ');add(state.player,true);}else add('待选球员');if(state.event){add(' · ');add(state.event);}if(state.info){add(' · ');add(state.info);}if(state.object){add(' · 关联球员：');add(state.object,true);}}
      else add('请选择球员和事件。');
      add(state.recording?' · 记录计时中':' · 可直接播放回看；开始计时后可新增事件。');
      for(const button of [...(overlay?.querySelectorAll('.center-button-container button,.info-button-container button')||[])])button.setAttribute('aria-pressed',String(button.classList.contains('active2')||button.classList.contains('active4')));
    }
    function recordFeedback(text){selectionStatus.replaceChildren();const span=document.createElement('span');span.textContent=text;selectionStatus.append(span);selectionStatus.dataset.error='true';}
    if(overlay)new MutationObserver(refreshSelection).observe(overlay,{subtree:true,attributes:true,attributeFilter:['class']});
    document.addEventListener('jett:selection',()=>{lastSelection='';selectionStatus.removeAttribute('data-error');refreshSelection();});
    refreshSelection();
    const format=time=>Math.floor((time||0)/60)+':'+Math.floor((time||0)%60).toString().padStart(2,'0');
    const updateClock=()=>{seek.max=Number.isFinite(video.duration)?video.duration:0;seek.value=video.currentTime||0;const text=format(video.currentTime)+' / '+format(Number.isFinite(video.duration)?video.duration:0);if(clock.textContent!==text)clock.textContent=text;};
    controls.querySelector('#jettMediaPlay').onclick=()=>{if(video.paused)video.play().catch(()=>{});else video.pause();};
    seek.oninput=()=>{if(Number.isFinite(video.duration))video.currentTime=Number(seek.value);};
    controls.querySelector('#jettMediaVolume').oninput=event=>{video.volume=Number(event.target.value);video.muted=false;};
    controls.querySelector('#jettMediaFullscreen').onclick=()=>{if(!document.fullscreenElement)viewport.requestFullscreen?.().catch(()=>{});else document.exitFullscreen?.();};
    let display={rotation:0,aspect:'auto',width:100,max_height:720,custom_width:16,custom_height:9,fit:'contain',roster_layout:'inside'};
    function applyDisplay(value){
      display={...display,...value};const turn=Number(display.rotation)%180!==0;
      const outside=display.roster_layout==='outside'&&!inputHidden;stage.dataset.rosterLayout=display.roster_layout;
      container.style.width='100%';container.style.maxWidth='100%';container.style.display='block';container.style.marginLeft='auto';container.style.marginRight='auto';
      container.style.overflowX=outside?'auto':'visible';
      let ratio=(video.videoWidth||16)/(video.videoHeight||9);if(turn)ratio=1/ratio;
      if(display.aspect==='custom')ratio=display.custom_width/display.custom_height;
      else if(display.aspect!=='auto'){const [a,b]=display.aspect.split(':').map(Number);ratio=a/b;}
      const outerWidth=outside?Math.max(660,container.clientWidth):container.clientWidth;
      const railWidth=Math.min(230,Math.max(132,outerWidth*.2));
      stage.style.setProperty('--jett-rail-width',railWidth+'px');
      const maxWidth=(outside?outerWidth-railWidth*2-24:(container.clientWidth||document.documentElement.clientWidth))*display.width/100;
      const width=Math.min(maxWidth,display.max_height*ratio),height=width/ratio;
      viewport.style.width=width+'px';viewport.style.height=height+'px';
      stage.style.width=(outside?width+railWidth*2+24:width)+'px';
      leftRail.style.height=rightRail.style.height=height+'px';
      if(court){const size=Math.min(width*.24,height*.4);court.style.width=size+'px';court.style.left='calc(50% - '+size/2+'px)';court.style.top=Math.max(120,height*.34)+'px';}
      video.style.width=(turn?height:width)+'px';video.style.height=(turn?width:height)+'px';video.style.objectFit=display.fit;
      video.style.transform='translate(-50%, -50%) rotate('+display.rotation+'deg)';
      arrangeControls();
    }
    video.addEventListener('loadedmetadata',()=>{restore();applyDisplay(display);updateClock();});video.addEventListener('timeupdate',updateClock);video.addEventListener('durationchange',updateClock);
    new ResizeObserver(()=>applyDisplay(display)).observe(container);
    document.addEventListener('fullscreenchange',()=>{if(document.fullscreenElement===viewport){const [a,b]=[innerWidth,innerHeight];video.style.width=(display.rotation%180?b:a)+'px';video.style.height=(display.rotation%180?a:b)+'px';}else applyDisplay(display);});
    window.JETTLoading?.attachVideo(video,viewport);
    window.JETTPlayer={restoreSpeed:restore,applyDisplay,setSpeed:select,get speed(){return chosenRate;},playback,recordFeedback};
    applyDisplay(window.JETTSettings?.preferences.player||display);restore();refreshShotPolicy();
    window.addEventListener('load',refreshShotPolicy,{once:true});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',attach);else attach();
})();
