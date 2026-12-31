(() => {
 'use strict';
 // Count active real-world time. Seeking and playback rate never enter this model.
 class ActivityClock {
  constructor(value=0){this.elapsed=Math.max(0,Number(value)||0);this.last=null;this.idle=0;}
  tick(now,active){
   if(this.last!==null){const delta=now-this.last;
    // A large gap means sleep/lock/suspended page, never a burst of work.
    if(delta>0&&delta<=15000){if(active){if(this.idle>=300000)this.elapsed=0;this.elapsed+=delta;this.idle=0;}else{this.idle+=delta;if(this.idle>=300000)this.elapsed=0;}}
    else if(delta>300000){this.elapsed=0;this.idle=0;}
   }this.last=now;return this.elapsed>=1800000;
  }
  reset(){this.elapsed=0;this.last=null;this.idle=0;}
 }
 window.JETTActivityClock=ActivityClock;
 function ready(){
  const M=window.JETTRecordModel,video=document.getElementById('videoPlayer');if(!M||!video)return;
  const storage='jett.recording.activity.v1';let saved={};try{saved=JSON.parse(localStorage.getItem(storage)||'{}');}catch{}
  const clock=new ActivityClock(Date.now()-saved.savedAt<300000?saved.elapsed:0);
  const messages=['已经认真记录半小时了，起身走两步，让肩颈也休息一下。','这段比赛记得很投入。站起来伸伸腰，活动一下身体吧。','半小时过去了，喝口水、看看远处，再继续记录精彩。','数据慢慢记，身体也要照顾好。起来活动两分钟吧。'];
  const dialog=document.createElement('dialog');dialog.id='jettBreakReminder';dialog.setAttribute('aria-labelledby','jettBreakTitle');dialog.innerHTML='<h2 id="jettBreakTitle">活动一下吧</h2><p></p><button type="button">知道了</button>';
  dialog.style.cssText='max-width:380px;width:82vw;padding:28px;border:1px solid #cbd9df;border-radius:18px;background:var(--panel,#fff);color:var(--text,#163141);font:14px/1.8 -apple-system,"PingFang SC",sans-serif';document.body.append(dialog);
  let lastAction=Date.now(),due=false,previous=-1;
  const activity=()=>{lastAction=Date.now();};for(const kind of ['pointerdown','keydown','wheel','input'])document.addEventListener(kind,activity,{capture:true,passive:true});
  document.addEventListener('jett:events',activity);
  const save=()=>localStorage.setItem(storage,JSON.stringify({elapsed:clock.elapsed,savedAt:Date.now()}));
  function step(){
   const visible=!document.hidden&&document.hasFocus(),recording=M.isReady()&&(M.selection().recording||!video.paused);
   const working=visible&&recording&&(!video.paused||Date.now()-lastAction<300000)&&!document.querySelector('#jettPreview[open],#jettMatchFiles[open],#jettFinishDialog[open]');
   due=clock.tick(performance.now(),Boolean(working));
   if(due&&visible&&M.isReady()&&!M.selection().pending&&!document.querySelector('dialog[open]')){
    let next=Math.floor(Math.random()*messages.length);if(next===previous)next=(next+1)%messages.length;previous=next;
    dialog.querySelector('p').textContent=window.JETTI18n?.translate(messages[next])||messages[next];video.pause();dialog.showModal();due=false;clock.reset();
   }save();
  }
  dialog.querySelector('button').onclick=()=>dialog.close();dialog.addEventListener('close',()=>{clock.reset();lastAction=Date.now();save();video.focus();});dialog.addEventListener('keydown',e=>e.stopPropagation());dialog.addEventListener('keyup',e=>e.stopPropagation());
  const timer=setInterval(step,1000);window.addEventListener('pagehide',()=>{clearInterval(timer);save();},{once:true});
  document.addEventListener('visibilitychange',step);
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
