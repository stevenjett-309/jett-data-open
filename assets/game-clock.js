(() => {
 'use strict';
 function ready(){
  const M=window.JETTRecordModel;
  if(!M||M.metadata().systemType!=='friendly'||document.getElementById('jettOfficialClock'))return;
  const gameId=new URLSearchParams(location.search).get('gameID')||M.gameId();
  if(!gameId){window.addEventListener('load',ready,{once:true});return;}
  const key=gameId+'_officialClock',oldCount=JSON.parse(localStorage.getItem(gameId+'_events')||'[]').length;
  let data,legacyTargets=[];try{data=JSON.parse(localStorage.getItem(key)||'null');legacyTargets=JSON.parse(localStorage.getItem(gameId+'_legacyVideoTargets')||'[]');}catch{}
  let active=Boolean(data?.version===1)||oldCount===0;
  if(!data||data.version!==1)data={version:1,periods:{},segments:[],events:[]};
  const bound=new WeakMap();let restored=false,rowsDirty=true,paintStamp='',paintScheduled=false,queued=false,suppressQueue=false,lineupChanges=null;
  const t=s=>window.JETTI18n?.translate(s)||s;
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text)n.textContent=t(text);if(cls)n.className=cls;return n;};
  const button=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=async()=>{try{await fn();}catch(error){message(error.message,true);}};return b;};
  const panel=el('section',null,'jett-official-clock');panel.id='jettOfficialClock';
  const heading=el('div',null,'jett-clock-heading'),badge=el('span'),periodSlot=el('div',null,'jett-clock-period-selector'),stateLabel=el('div',null,'jett-clock-state'),actions=el('div',null,'jett-clock-actions'),notice=el('p'),segments=el('div',null,'jett-clock-segments');
  const records=el('details',null,'jett-clock-records'),recordTitle=el('summary');records.append(recordTitle,segments);
  heading.append(el('strong','比赛节次'),badge);
  const clockTools=el('div',null,'jett-clock-tools');
  clockTools.append(stateLabel,actions,records);
  panel.append(heading,periodSlot,clockTools,notice);document.getElementById('jettDesktopVideoPicker').append(panel);
  const style=el('link');style.rel='stylesheet';style.href='/assets/game-clock.css';document.head.append(style);
  function message(text,error=false){notice.textContent=t(text);notice.dataset.error=String(error);}
  function length(){const m=M.metadata();if(m.durationSource==='video')return null;return Math.round((Number(m.periodDurationMinutes)||Number(m.matchDurationMinutes)/(Number(m.matchQuarters)||4)||10)*60);}
  function parse(stamp){const m=String(stamp).match(/^(\d+)\s*-\s*(\d+)\s*:\s*(\d+)$/);return m?{period:+m[1],seconds:+m[2]*60+(+m[3])}:null;}
  function clockText(seconds){return Math.floor(seconds/60)+':'+Math.floor(seconds%60).toString().padStart(2,'0');}
  function period(){return Number(M.clock().period)||1;}
  function currentSegment(frame=M.clock()){return data.segments.filter(s=>s.period===frame.period&&s.video===frame.video&&s.video_start<=frame.start).sort((a,b)=>b.video_start-a.video_start)[0];}
  function same(a,b){return JSON.stringify(a?.map(String))===JSON.stringify(b?.map(String));}
  function attach(row,index,fresh=false,captured){
   if(bound.has(row))return bound.get(row);const saved=data.events[index];
   if(saved&&same(saved.row,row)){bound.set(row,saved);return saved;}
   const p=parse(row[2])?.period||period(),frame=captured||M.clock(),segment=currentSegment(frame);
   const item={id:crypto.randomUUID(),row:row.slice(),period:p,elapsed:null,verified:false,segment_id:null,video_seconds:null,initial:row[3]==='换人'&&!row[1]&&parse(row[2])?.seconds===0};
   if(fresh&&segment&&p===frame.period){item.segment_id=segment.id;item.video_seconds=frame.start;}
   bound.set(row,item);return item;
  }
  function hydrate(){if(restored)return;const list=M.events();for(let i=0;i<Math.min(list.length,oldCount);i++)attach(list[i],i,false);if(list.length>=oldCount)restored=true;}
  function snapshot(){hydrate();if(!restored&&M.events().length<oldCount)return JSON.parse(JSON.stringify(data));return {...data,events:M.events().map((row,i)=>({...attach(row,i,false),row:row.slice()}))};}
  function adoptLegacyPositions(){M.events().forEach((row,i)=>{const target=legacyTargets[i],item=attach(row,i,false);if(!target||!same(target.row,row)||Number.isFinite(item.video_seconds))return;const choices=data.segments.filter(s=>s.period===target.period&&s.video===target.video&&s.video_start<=target.start).sort((a,b)=>b.video_start-a.video_start);if(choices.length){item.segment_id=choices[0].id;item.video_seconds=target.start;}});}
  function persist(){lineupChanges=null;adoptLegacyPositions();rowsDirty=true;data=snapshot();localStorage.setItem(key,JSON.stringify(data));M.saveClock();paint();}
  function schedulePaint(){if(paintScheduled)return;paintScheduled=true;requestAnimationFrame(()=>{paintScheduled=false;paint();});}
  function capture(captured){
   lineupChanges=null;if(!active)return;hydrate();const list=M.events();if(!restored&&list.length<oldCount)return;let next=null;
   for(let i=0;i<list.length;i++)if(!bound.has(list[i])){
    const row=list[i],kind=row[3],timer=kind==='计时开始'||kind==='计时结束';
    const frame=timer?{...M.clock(),start:Number(row[4])}:captured;
    attach(row,i,true,frame);
    if(kind==='计时开始'&&!data.periods[period()]?.started)next='start';
    if(kind==='计时结束')next='end';
   }
   adoptLegacyPositions();rowsDirty=true;data=snapshot();localStorage.setItem(key,JSON.stringify(data));schedulePaint();
   if(next&&!queued&&!suppressQueue){queued=true;setTimeout(()=>{queued=false;if(!dialog.open)open(next).catch(e=>message(e.message,true));},0);}
  }
  const dialog=el('dialog',null,'jett-clock-dialog');dialog.id='jettClockDialog';
  dialog.innerHTML='<form><h2></h2><p class="jett-clock-help"></p><p class="jett-clock-target"></p><button type="button" class="jett-clock-rebind">使用播放器当前画面</button><p class="jett-clock-error" role="status"></p><div class="jett-clock-actions"><button type="button" class="cancel">取消</button><button type="submit">确认</button></div></form>';
  document.body.append(dialog);dialog.addEventListener('keydown',e=>e.stopPropagation());dialog.addEventListener('keyup',e=>e.stopPropagation());
  const form=dialog.querySelector('form');let edit=null;
  function targetLabel(){dialog.querySelector('.jett-clock-target').textContent=edit.frame.video?'比赛第'+edit.frame.period+'节 · 录像文件：'+edit.frame.video+' · 文件位置 '+clockText(edit.frame.start):'请先选择录像文件并定位画面。';}
  async function open(kind,id=null,nextPeriod=null){
   if(!active||!M.canRecord())return;
   const video=document.getElementById('videoPlayer');
   const resume=kind==='start'&&!id&&window.JETTLive?.active&&!video.paused;
   video.pause();const frame={...M.clock()};
   const row=id?M.events().find((r,i)=>attach(r,i,false).id===id):null,item=row&&bound.get(row);
   if(item){frame.period=item.period;const s=data.segments.find(s=>s.id===item.segment_id);if(s&&Number.isFinite(item.video_seconds)){frame.video=s.video;frame.start=item.video_seconds;}}
   const p=frame.period,boundary=data.periods[p];
   const liveStart=kind==='start'&&!id&&!boundary?.started&&M.liveStart();
   if(liveStart)frame.start=liveStart.anchor;
   if(kind==='start'&&!frame.video){const first=data.segments.find(s=>s.period===p&&s.order===0);if(first){frame.video=first.video;frame.start=first.video_start;}}
   if(kind==='end'&&!id&&!frame.video&&boundary?.end_video){const s=data.segments.find(s=>s.id===boundary.end_video.segment_id);if(s){frame.video=s.video;frame.start=boundary.end_video.video_seconds;}}
   if(!liveStart&&frame.video&&(M.clock().video!==frame.video||Math.abs(M.clock().start-frame.start)>.5)){const s=data.segments.find(s=>s.period===p&&s.video===frame.video);await M.seek({period:p,video:frame.video,start:frame.start,anchor:s?.video_start||0});}
   edit={kind,id,frame,nextPeriod,resume};dialog.querySelector('h2').textContent=nextPeriod?'切换前确认第'+p+'节结束':'第'+p+'节 · '+t({start:'确认本节开始',end:'确认本节结束',segment:'关联本节录像片段',event:'关联事件录像位置'}[kind]);
   dialog.querySelector('.jett-clock-help').textContent=kind==='start'?'将录像定位到本节开始画面。名单沿用已确认名单和换人记录，无需填写记分牌时间。':kind==='end'?'将录像定位到本节结束画面。系统根据换人位置自动计算上场时间，无需填写记分牌时间。':kind==='event'?'选择正确的录像画面后确认，将更新该事件的录像位置。':'将当前录像片段关联到本节。多个片段按关联顺序衔接，不需要填写记分牌时间。';
   dialog.querySelector('.cancel').textContent=t(nextPeriod?'稍后确认并切节':'取消');dialog.querySelector('.jett-clock-error').textContent='';targetLabel();if(!dialog.open)dialog.showModal();
  }
  function close(){dialog.close();edit=null;}
  dialog.querySelector('.cancel').onclick=()=>{const next=edit?.nextPeriod;close();if(next)movePeriod(next);};
  dialog.querySelector('.jett-clock-rebind').onclick=()=>{const frame={...M.clock()};if(frame.period!==edit.frame.period){dialog.querySelector('.jett-clock-error').textContent=t('请先切换到该事件所属的比赛节次。');return;}edit.frame=frame;targetLabel();};
  form.onsubmit=e=>{e.preventDefault();try{
   if(!M.canRecord())throw Error('现场画面正在加载，请稍后再确认。');
   const {kind,id,frame,nextPeriod,resume}=edit,p=frame.period,boundary=data.periods[p]||{},alreadyStarted=Boolean(boundary.started);
   if(!frame.video||!Number.isFinite(frame.start))throw Error('请先选择录像文件并定位画面。');
   let openingLineups=null;if(kind==='start'&&!boundary.lineups){const roster=M.roster(),names=M.names();openingLineups={};for(const team of ['A','B']){const list=(roster[team]||[]).slice(0,5).map(v=>v.name);if(new Set(list).size!==5)throw Error('请先确认双方各5名开场球员。');openingLineups[names[team]]=list;}}
   let segment=currentSegment(frame);
   if(kind==='start'||kind==='segment'){
    const previous=data.segments.filter(s=>s.period===p),first=kind==='start'&&previous.find(s=>s.order===0);
    if(first){if(first.video!==frame.video)throw Error('本节已有录像，请使用关联本节录像片段添加其他文件。');first.video_start=frame.start;segment=first;}
    else{segment={id:crypto.randomUUID(),period:p,video:frame.video,video_start:frame.start,start_elapsed:0,order:previous.length,gap_confirmed:true};data.segments.push(segment);}
    const duration=Number(document.getElementById('videoPlayer').duration);if(!window.JETTLive?.active&&Number.isFinite(duration)&&M.clock().video===frame.video)segment.video_duration=duration;
   }
   if(!segment)throw Error('请先确认本节开始，或关联当前录像片段。');
   data.periods[p]=boundary;
   if(kind==='start'){
    boundary.started=true;
    if(openingLineups)boundary.lineups=openingLineups;
    if(!alreadyStarted&&!M.selection().recording){suppressQueue=true;try{startTimer();}finally{suppressQueue=false;}}
    M.events().forEach((row,i)=>{const item=attach(row,i,false);if(item.period===p&&item.initial){item.segment_id=segment.id;item.video_seconds=frame.start;item.elapsed=0;item.verified=true;}});
   }
   if(kind==='end'){
    if(frame.start<=segment.video_start)throw Error('本节结束必须晚于开始位置。');
    boundary.end_elapsed=length();boundary.end_video={segment_id:segment.id,video_seconds:frame.start};
    if(M.selection().recording){suppressQueue=true;try{endTimer();}finally{suppressQueue=false;}}
   }
   if(kind==='event'){const row=M.events().find((r,i)=>attach(r,i,false).id===id);if(!row)throw Error('事件已变更，请重新打开。');Object.assign(bound.get(row),{segment_id:segment.id,video_seconds:frame.start,period:p});}
   if(kind==='start'||kind==='end')M.events().forEach((row,i)=>{const item=attach(row,i,false);if(item.period===p&&row[3]===(kind==='start'?'计时开始':'计时结束')&&(item.video_seconds===null||Math.abs(item.video_seconds-frame.start)<.5)){Object.assign(item,{segment_id:segment.id,video_seconds:frame.start,elapsed:kind==='start'?0:length(),verified:true});}});
   close();persist();message('第'+p+'节录像位置已保存，换人时间自动参与计算。');if(nextPeriod)movePeriod(nextPeriod);
   if(resume&&window.JETTLive?.name===frame.video)document.getElementById('videoPlayer').play().catch(()=>{});
  }catch(error){dialog.querySelector('.jett-clock-error').textContent=t(error.message);}};
  function paintVideoClock(){if(!active)return;const clock=document.getElementById('currentQuarterTime');if(clock){const text=clockText(Number(document.getElementById('videoPlayer').currentTime)||0);if(clock.textContent!==text)clock.textContent=text;clock.title='当前录像文件的播放位置。';clock.setAttribute('aria-label','录像文件播放时间');}}
  function rememberDuration(){if(!active||window.JETTLive?.active)return;const frame=M.clock(),duration=Number(document.getElementById('videoPlayer').duration);if(!Number.isFinite(duration)||duration<=0)return;let changed=false;for(const s of data.segments)if(s.video===frame.video&&s.video_duration!==duration){s.video_duration=duration;changed=true;}if(changed&&M.isReady())persist();}
  for(const kind of ['timeupdate','seeked','loadedmetadata'])document.getElementById('videoPlayer').addEventListener(kind,paintVideoClock);
  document.getElementById('videoPlayer').addEventListener('loadedmetadata',rememberDuration);
  function syncRecordedLineup(){
   if(!restored||!M.isReady())return;
   const first=Object.entries(data.periods).sort((a,b)=>Number(a[0])-Number(b[0])).find(([p,b])=>b.lineups&&Object.keys(b.lineups).length===2);
   if(!first)return;const initial=first[1].lineups,active=Object.fromEntries(Object.entries(initial).map(([t,n])=>[t,new Set(n)]));
   const changes=lineupChanges||(lineupChanges=M.events().map((row,i)=>({row,item:attach(row,i,false),i})).filter(v=>v.row[3]==='换人'&&v.row[1]&&v.row[5]).sort((a,b)=>a.item.period-b.item.period||(data.segments.find(s=>s.id===a.item.segment_id)?.order||0)-(data.segments.find(s=>s.id===b.item.segment_id)?.order||0)||(Number(a.item.video_seconds)||0)-(Number(b.item.video_seconds)||0)||a.i-b.i));
   const frame=M.clock(),video=document.getElementById('videoPlayer'),segment=currentSegment(frame);
   const loaded=Boolean(video.currentSrc||video.getAttribute('src'));
   const at=({item})=>!loaded||item.period<frame.period||(item.period===frame.period&&segment&&
    ((data.segments.find(s=>s.id===item.segment_id)?.order??Infinity)<segment.order||
     (item.segment_id===segment.id&&Number.isFinite(item.video_seconds)&&item.video_seconds<=frame.start+.001)));
   for(const {row}of changes.filter(at)){const own=active[row[0]];if(!own||!own.has(row[1])||own.has(row[5]))return;own.delete(row[1]);own.add(row[5]);}
   const names=M.names(),roster=M.roster();if(['A','B'].some(k=>!active[names[k]]||active[names[k]].size!==5||[...active[names[k]]].some(n=>!roster[k].some(p=>p.name===n))))return;
   if(['A','B'].some(k=>roster[k].slice(0,5).some(p=>!active[names[k]].has(p.name))))M.setClockLineup(Object.fromEntries(Object.entries(active).map(([t,n])=>[t,[...n]])));
  }
  let replayFrame=false;
  function followPeriod(){
   if(!active||!M.isReady()||dialog.open||M.selection().pending)return;
   const f=M.clock(),candidates=data.segments.filter(s=>{
    if(s.video!==f.video||f.start<s.video_start)return false;
    const next=data.segments.find(n=>n.period===s.period&&n.order===s.order+1),ending=data.periods[s.period]?.end_video;
    const end=next?.video===s.video?next.video_start:ending?.segment_id===s.id?ending.video_seconds:window.JETTLive?.name===s.video?window.JETTLive.duration:s.video_duration;
    return Number.isFinite(end)&&f.start<=end;
   });
   const periods=new Set(candidates.map(s=>s.period));
   if(periods.size===1){const s=candidates.sort((a,b)=>b.video_start-a.video_start)[0];M.followReplayPeriod(s.period,s.video_start);}
  }
  document.getElementById('videoPlayer').addEventListener('seeked',followPeriod);
  function replay(){if(replayFrame)return;replayFrame=true;requestAnimationFrame(()=>{replayFrame=false;syncRecordedLineup();});}
  for(const kind of ['timeupdate','seeked','loadedmetadata'])document.getElementById('videoPlayer').addEventListener(kind,replay);
  document.addEventListener('jett:period',replay);
  function paintRows(){for(const row of document.querySelectorAll('#eventTable tr[data-event-index]')){
   const index=Number(row.dataset.eventIndex),event=M.events()[index];if(!event||row.cells.length<8)continue;const item=attach(event,index,false);let control=row.querySelector('.jett-clock-event');
   const kind=event[3]==='计时开始'?'start':event[3]==='计时结束'?'end':event[3]==='换人'&&!item.initial?'sub':null;
   if(!kind){control?.remove();continue;}
   const passive=kind==='sub'&&Number.isFinite(item.video_seconds);
   if(control&&((control.tagName==='SPAN')!==passive)){control.remove();control=null;}
   if(!control){control=passive?el('span'):button('',()=>{const i=Number(row.dataset.eventIndex),r=M.events()[i];if(r)return open(kind==='sub'?'event':kind,attach(r,i,false).id);});control.className='jett-clock-event';row.lastElementChild.append(control);}
   const text=t(kind==='sub'?(passive?'自动计时 · 录像 '+clockText(item.video_seconds):'关联录像位置'):kind==='start'?'核对本节开始':'核对本节结束');if(control.textContent!==text)control.textContent=text;
  }}
  function paint(){
   document.documentElement.toggleAttribute('data-jett-official-clock',active);paintVideoClock();const p=period(),boundary=data.periods[p]||{},list=data.segments.filter(s=>s.period===p);
   if(rowsDirty){paintRows();syncRecordedLineup();rowsDirty=false;}const stamp=JSON.stringify([p,active,boundary,list]);if(stamp===paintStamp)return;paintStamp=stamp;
   badge.textContent=active?'当前记录 · 第'+p+'节 · 自动计时':t('历史计时方式');actions.replaceChildren();segments.replaceChildren();
   stateLabel.textContent=active?(boundary.started?'开始已确认 · '+(boundary.end_video?'结束已确认':'结束待确认'):'请选择本节开始画面并确认。'):'';
   stateLabel.title=active?t('只确认每节开始和结束；换人自动计时，名单跟随换人延续。'):'';
   recordTitle.textContent='第'+p+'节录像关联 · '+list.length+' 个片段';records.hidden=!active;
   if(!active){actions.append(button('启用自动计时',()=>{active=true;restored=true;M.events().forEach((r,i)=>attach(r,i,false));persist();document.dispatchEvent(new Event('jett:clock-mode'));message('原始记录已保留。请确认各节录像开始、结束位置。');}));return;}
   actions.append(button(boundary.started?'核对本节开始':'确认本节开始',()=>open('start')),button('关联本节录像片段',()=>open('segment')),button(boundary.end_video?'核对本节结束':'确认本节结束',()=>open('end')));
   for(const s of list){const row=el('div',null,'jett-clock-segment');row.append(el('span','片段 '+(s.order+1)+' · '+s.video+' · 从录像 '+clockText(s.video_start)+' 开始'),button('定位',()=>M.seek({period:p,video:s.video,start:s.video_start,anchor:s.video_start})));segments.append(row);}
   badge.title=t('每节确认起止位置后，系统根据换人记录自动计算上场时间。比赛节次与录像文件分别选择。');
   for(const [id,text]of[['jettTimerStart','开始本节记录'],['jettTimerEnd','结束本节记录']]){const b=document.getElementById(id);if(b&&b.textContent!==t(text))b.textContent=t(text);}
  }
  const nativeSelect=selectQuarter;
  function movePeriod(n){timerActive=false;nativeSelect(n);saveDataToLocalStorage();message('现在记录比赛第'+n+'节。录像文件保持不变，请定位本节开始画面。');}
  selectQuarter=function(value){const n=Number(value);if(!active||!Number.isSafeInteger(n)||n<1||n===period())return nativeSelect.apply(this,arguments);document.getElementById('videoPlayer').pause();const boundary=data.periods[period()];if(M.selection().recording||(boundary?.started&&!boundary.end_video)){open('end',null,n).catch(e=>message(e.message,true));return;}movePeriod(n);};
  const nativeStart=startTimer;
  startTimer=function(){if(!M.canRecord())return;if(active&&!rostersConfirmed){const roster=M.roster();if(['A','B'].some(t=>(roster[t]||[]).length<5)){message('请先录入双方各5名球员。',true);return;}confirmStartingLineup();loadedGameFlag=true;}return nativeStart.apply(this,arguments);};
  window.JETTGameClock={recordNew:capture,currentSegment,followPeriod,renamePlayer:(team,oldName,newName)=>{if(active)for(const b of Object.values(data.periods))if(b.lineups?.[team])b.lineups[team]=b.lineups[team].map(n=>n===oldName?newName:n);},snapshot:()=>active?snapshot():null,
   config:config=>{if(active){config.game.clock_timeline=snapshot();config.game.stats_time_basis='video_estimated';config.game.clock_mode='countup';config.game.video_time_mode='explicit';}return config;},
   prepareUpdate:(index,row)=>{const old=M.events()[index],item={...attach(old,index,false)},before=parse(old[2]),after=parse(row[2]);if(old[2]!==row[2]){item.verified=false;item.elapsed=null;item.period=after?.period||item.period;if(before&&after&&before.period===after.period&&Number.isFinite(item.video_seconds))item.video_seconds+=after.seconds-before.seconds;else{item.video_seconds=null;item.segment_id=null;}}item.row=row.slice();return item;},
   bindUpdate:(row,item)=>{if(active&&item)bound.set(row,item);},target:index=>{if(!active)return null;const row=M.events()[index],item=row&&attach(row,index,false),s=item&&data.segments.find(s=>s.id===item.segment_id);if(!s||!Number.isFinite(item.video_seconds))throw Error('该事件尚未关联录像位置。');return {period:item.period,video:s.video,start:item.video_seconds,anchor:s.video_start};},enabled:()=>active};
  document.addEventListener('jett:events',()=>capture());document.addEventListener('jett:period',schedulePaint);document.addEventListener('jett:selection',schedulePaint);
  window.addEventListener('load',()=>{hydrate();paint();},{once:true});hydrate();paint();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
