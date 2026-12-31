/* Sport-specific, click-only line scenes. Capture no data and make no requests. */
(() => {
  'use strict';
  const supported=new Set(['football','volleyball','badminton','tabletennis','tennis']);
  const pendingKey='jett.sport.modeMotion.v1';
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const instances=new Map();
  const duration=1550;
  let pending=null,observer,scheduled=false;
  try {pending=JSON.parse(sessionStorage.getItem(pendingKey)||'null');sessionStorage.removeItem(pendingKey);}catch{}
  if(!pending||!supported.has(pending.sport)||typeof pending.mode!=='string'||!Number.isFinite(pending.at)||Math.abs(Date.now()-pending.at)>30000)pending=null;
  const clamp=v=>Math.max(0,Math.min(1,v));
  const ease=v=>{v=clamp(v);return v*v*(3-2*v);};
  const lerp=(a,b,t)=>a+(b-a)*t;
  const phase=(t,a,b)=>ease((t-a)/(b-a));

  function line(c,points,width=2.1,alpha=1){c.save();c.globalAlpha=alpha;c.lineWidth=width;c.beginPath();points.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.stroke();c.restore();}
  function circle(c,x,y,r,width=2,alpha=1,fill=false){c.save();c.globalAlpha=alpha;c.lineWidth=width;c.beginPath();c.arc(x,y,r,0,Math.PI*2);fill?c.fill():c.stroke();c.restore();}
  function person(c,x,y,size=1,pose={},alpha=1){
    c.save();c.translate(x,y);c.scale(size,size);
    circle(c,0,-43,5,2,alpha);
    line(c,[[0,-37],[0,-20]],2.1,alpha);
    line(c,pose.legs||[[-8,0],[0,-20],[9,0]],2.1,alpha);
    line(c,pose.left||[[0,-32],[-10,-25],[-13,-17]],2.1,alpha);
    line(c,pose.right||[[0,-32],[10,-24],[13,-17]],2.1,alpha);
    if(pose.vee){const [a,b]=pose.vee;line(c,[[a-3,b-5],[a,b],[a+3,b-5]],1.4,alpha);}
    c.restore();
  }
  function ball(c,x,y,sport,r=4){
    if(sport==='badminton'){
      circle(c,x,y,1.8,1.4);line(c,[[x+1,y-1],[x+7,y-7],[x+9,y-3],[x+3,y+2],[x+1,y-1]],1.2);
      line(c,[[x+3,y],[x+7,y-5]],.9);return;
    }
    circle(c,x,y,r,1.6,1,sport==='tabletennis');
    if(sport==='football'){line(c,[[x-r*.3,y-r*.4],[x+r*.4,y-r*.2],[x+r*.4,y+r*.4],[x-r*.3,y+r*.4],[x-r*.5,y]],.8);}
    if(sport==='volleyball'){line(c,[[x-r*.7,y-r*.4],[x,y],[x+r*.7,y-r*.5]],.9);line(c,[[x,y],[x,y+r*.8]],.9);}
    if(sport==='tennis'){c.save();c.lineWidth=.8;c.beginPath();c.arc(x-r*.8,y,r*.75,-1.2,1.2);c.stroke();c.restore();}
  }
  function racket(c,x,y,sport,angle=0,alpha=1){
    c.save();c.translate(x,y);c.rotate(angle);c.globalAlpha=alpha;
    line(c,[[0,0],[0,-8]],1.6);
    const rx=sport==='tabletennis'?5:6,ry=sport==='tabletennis'?6:9;
    c.lineWidth=1.6;c.beginPath();c.ellipse(0,-8-ry,rx,ry,0,0,Math.PI*2);c.stroke();
    if(sport!=='tabletennis')for(const xoff of [-2,2])line(c,[[xoff,-9-ry*1.6],[xoff,-8-ry*.35]],.7,.5);
    c.restore();
  }
  function floor(c){line(c,[[18,113],[222,113]],1,.22);}
  function net(c,sport){
    if(sport==='tabletennis'){
      line(c,[[55,83],[181,83],[203,96],[34,96],[55,83]],1.2,.5);
      line(c,[[61,96],[56,112]],1.2,.5);line(c,[[177,96],[184,112]],1.2,.5);
      line(c,[[119,72],[119,95]],1.6,.8);line(c,[[112,76],[128,76]],1,.5);return;
    }
    const y=sport==='volleyball'?49:77;
    line(c,[[122,y-5],[122,113]],1.8,.65);
    line(c,[[115,y],[130,y],[130,y+15],[115,y+15]],1.1,.5);
    for(let i=1;i<3;i++)line(c,[[115,y+i*5],[130,y+i*5]],.7,.25);
  }
  function goal(c){
    line(c,[[195,111],[195,56],[222,56],[222,111]],1.8,.65);
    line(c,[[195,56],[207,48],[230,48],[222,56]],1.1,.35);
    for(let x=201;x<222;x+=7)line(c,[[x,57],[x,110]],.7,.2);
    for(let y=68;y<110;y+=10)line(c,[[195,y],[222,y]],.7,.2);
  }
  function football(c,t,mode){
    floor(c);
    if(mode==='rotation'){group(c,t,'football');return;}
    if(mode==='personal'){
      goal(c);const kick=Math.sin(Math.PI*phase(t,.1,.52));
      person(c,67,112,1.05,{legs:[[-9,0],[0,-20],[9+15*kick,-2-17*kick]],right:[[0,-32],[12,-33],[19,-39]]});
      const u=phase(t,.25,.88);ball(c,lerp(86,209,u),105-26*Math.sin(u*Math.PI*.75),'football',4.5);
    }else{
      c.save();c.lineWidth=1;c.globalAlpha=.3;c.beginPath();c.ellipse(120,112,30,7,0,0,Math.PI*2);c.stroke();c.restore();
      for(const x of [28,46,196,214])person(c,x,108,.6,{},.3);
      const k=Math.sin(Math.PI*phase(t,.08,.52));
      person(c,82,112,1,{legs:[[-8,0],[0,-20],[10+12*k,-12*k]]});
      person(c,160,112,1,{left:[[0,-32],[-12,-27],[-20,-31]]});
      ball(c,lerp(99,143,phase(t,.3,.82)),107,'football',4.2);
    }
  }
  function volleyball(c,t,mode){
    floor(c);net(c,'volleyball');
    if(mode==='rotation'){group(c,t,'volleyball');return;}
    if(mode==='match')for(const [x,y] of [[32,110],[58,106],[181,109],[208,112]])person(c,x,y,.66,{left:[[0,-32],[-9,-28],[-12,-25]],right:[[0,-32],[9,-28],[12,-25]]},.38);
    const jump=18*Math.sin(Math.PI*phase(t,.1,.7)),swing=phase(t,.1,.5);
    person(c,86,111-jump,1,{left:[[0,-32],[-11,-36],[-16,-45]],right:[[0,-32],[13,lerp(-38,-49,swing)],[lerp(13,24,swing),lerp(-56,-43,swing)]],legs:[[-8,0],[-3,-11],[0,-20],[8,-12],[13,-3]]});
    if(mode==='match')person(c,160,112-10*Math.sin(Math.PI*phase(t,.38,.87)),.93,{left:[[0,-32],[-6,-47],[-6,-57]],right:[[0,-32],[6,-47],[6,-57]]});
    const u=phase(t,.35,.93);ball(c,lerp(105,204,u),lerp(37,106,u)-17*Math.sin(Math.PI*u),'volleyball',4.3);
  }
  function racketPlayer(c,x,y,sport,t,reverse=false,size=1,alpha=1){
    const swing=Math.sin(Math.PI*phase(t,.12,.65));const sign=reverse?-1:1;
    person(c,x,y,size,{left:[[0,-32],[-10,-28],[-14,-22]],right:[[0,-32],[sign*11,-27],[sign*(16+7*swing),-27-9*swing]]},alpha);
    racket(c,x+sign*(16+7*swing)*size,y+(-27-9*swing)*size,sport,sign*(.5-1.05*swing),alpha);
  }
  function rackets(c,t,mode,sport){
    floor(c);net(c,sport);
    if(mode==='rotation'){group(c,t,sport);return;}
    const ping=sport==='tabletennis',base=ping?119:113;
    if(mode==='doubles'){
      racketPlayer(c,49,107,sport,t,false,.73,.45);racketPlayer(c,188,107,sport,t,true,.73,.45);
      racketPlayer(c,79,base,sport,t,false,.95);racketPlayer(c,158,base,sport,t,true,.95);
    }else{
      racketPlayer(c,ping?35:61,base,sport,t,false,1);
      if(mode!=='personal')racketPlayer(c,ping?203:182,base,sport,t,true,1);
      else{line(c,[[192,109],[203,109],[198,99],[192,109]],1.4,.35);circle(c,198,65,10,1.2,.25);}
    }
    let u=phase(t,.22,.87),bx=lerp(mode==='doubles'?100:ping?54:82,mode==='doubles'?146:ping?187:164,u);
    const by=ping?73+8*Math.abs(Math.sin(u*Math.PI*2)):sport==='badminton'?54-29*Math.sin(Math.PI*u):78-18*Math.sin(Math.PI*u);
    ball(c,bx,by,sport,sport==='tabletennis'?2.5:3.6);
  }
  function group(c,t,sport){
    const gather=phase(t,0,.35),wave=phase(t,.22,.72);
    const count=sport==='football'?6:5;
    for(let i=0;i<count;i++){
      const x=35+i*(170/(count-1))+(i<(count-1)/2?-8:8)*(1-gather),y=113-(i%2)*4;
      const hand=(i%2?1:-1)*16,handY=lerp(-17,-52,wave);
      const pose={left:i%2?[[0,-32],[-10,-27],[-14,-20]]:[[0,-32],[-10,-39],[hand,handY]],right:i%2?[[0,-32],[10,-39],[hand,handY]]:[[0,-32],[10,-27],[14,-20]]};
      if(wave>.85)pose.vee=[hand,handY];
      person(c,x,y,.76+(i%2)*.07,pose,i%2?.62:1);
      if(['badminton','tabletennis','tennis'].includes(sport))racket(c,x+12,y-12,sport,.4,.55);
    }
    if(sport==='football')ball(c,120,107,sport,4.7);
    if(sport==='volleyball')ball(c,207,53,sport,4);
  }
  function draw(item,t){
    const {button,canvas,sport,mode}=item;if(!button.isConnected)return;
    const box=canvas.getBoundingClientRect();if(!box.width||!box.height)return;
    const dpr=Math.min(devicePixelRatio||1,2),w=Math.round(box.width*dpr),h=Math.round(box.height*dpr);
    if(canvas.width!==w)canvas.width=w;if(canvas.height!==h)canvas.height=h;
    const c=canvas.getContext('2d');if(!c)return;
    c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,w,h);
    const scale=Math.min(box.width/240,box.height/130);
    c.setTransform(scale*dpr,0,0,scale*dpr,(box.width-240*scale)*dpr/2,(box.height-130*scale)*dpr/2);
    c.lineCap='round';c.lineJoin='round';c.strokeStyle=getComputedStyle(button).color;c.fillStyle=c.strokeStyle;
    if(sport==='football')football(c,t,mode);else if(sport==='volleyball')volleyball(c,t,mode);else rackets(c,t,mode,sport);
    item.t=t;
  }
  function stop(item,end=false){cancelAnimationFrame(item.frame);item.frame=0;item.playing=false;item.button.dataset.motionState='still';draw(item,end?1:0);}
  function play(item){
    for(const other of instances.values())if(other!==item&&other.playing)stop(other);
    cancelAnimationFrame(item.frame);item.frame=0;item.playing=true;item.started=performance.now();item.button.dataset.motionState='playing';
    if(reduced.matches){draw(item,1);item.playing=false;item.button.dataset.motionState='still';return;}
    function tick(now){
      if(!item.button.isConnected||document.hidden){stop(item);return;}
      const t=clamp((now-item.started)/duration);draw(item,t);
      if(t<1)item.frame=requestAnimationFrame(tick);else{item.frame=0;item.playing=false;item.button.dataset.motionState='still';}
    }
    item.frame=requestAnimationFrame(tick);
  }
  function attach(button,sport,compact=false){
    if(instances.has(button)||!supported.has(sport))return;
    const mode=button.dataset.mode;if(!['personal','match','singles','doubles','rotation'].includes(mode))return;
    if(!button.hasAttribute('aria-label'))button.setAttribute('aria-label',button.textContent.trim());
    const canvas=document.createElement('canvas');canvas.className='sport-mode-scene';canvas.setAttribute('aria-hidden','true');
    button.classList.add(compact?'sport-mode-shortcut':'sport-mode-choice');
    if(compact)button.append(canvas);else{const copy=document.createElement('span');copy.className='sport-mode-copy';while(button.firstChild)copy.append(button.firstChild);button.append(canvas,copy);}
    button.dataset.motionSport=sport;button.dataset.motionState='still';
    const item={button,canvas,sport,mode,frame:0,playing:false,t:0,compact};instances.set(button,item);
    if(!compact)button.addEventListener('click',()=>play(item));
    draw(item,0);
    if(!compact&&pending?.sport===sport&&pending.mode===mode){pending=null;requestAnimationFrame(()=>play(item));}
  }
  function currentSport(root){return root?.dataset.sport||new URLSearchParams(location.search).get('new');}
  function refresh(root=document,sport){
    for(const [button,item] of instances)if(!button.isConnected){cancelAnimationFrame(item.frame);instances.delete(button);}
    const choices=root.id==='modeChoices'?root:root.querySelector?.('#modeChoices');
    if(choices)for(const b of choices.querySelectorAll('button[data-mode]'))attach(b,sport||currentSport(choices));
    for(const b of root.querySelectorAll?.('.jh-sport-modes button[data-sport][data-mode]')||[])attach(b,b.dataset.sport,true);
    for(const item of instances.values())if(!item.playing)draw(item,item.t);
  }
  document.addEventListener('click',event=>{
    const button=event.target.closest?.('.jh-sport-modes button[data-sport][data-mode]');
    if(!button||button.disabled||!supported.has(button.dataset.sport))return;
    try{sessionStorage.setItem(pendingKey,JSON.stringify({sport:button.dataset.sport,mode:button.dataset.mode,at:Date.now()}));}catch{}
  },true);
  document.addEventListener('toggle',event=>{if(event.target.matches?.('[data-quick-sport]'))refresh(event.target);},true);
  function schedule(){if(scheduled)return;scheduled=true;queueMicrotask(()=>{scheduled=false;refresh();});}
  function start(){
    refresh();observer=new MutationObserver(records=>{
      if(records.some(r=>[...r.addedNodes].some(n=>n.nodeType===1&&(n.matches?.('#modeChoices,[data-mode],.jh-sport-modes')||n.querySelector?.('#modeChoices,.jh-sport-modes')))))schedule();
    });observer.observe(document.body,{subtree:true,childList:true});
    const resize=new ResizeObserver(()=>{for(const item of instances.values())if(!item.playing)draw(item,item.t);});
    resize.observe(document.body);
  }
  new MutationObserver(()=>{for(const item of instances.values())draw(item,item.t);}).observe(document.documentElement,{attributes:true,attributeFilter:['data-jett-theme','data-jett-palette','style']});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)for(const item of instances.values())stop(item);});
  reduced.addEventListener('change',()=>{if(reduced.matches)for(const item of instances.values())if(item.playing){stop(item,true);item.button.dataset.motionState='still';}});
  window.JETTSportModeMotion={refresh,attach(root,sport){root.dataset.sport=sport;refresh(root,sport);},stop(){for(const item of instances.values())stop(item);}};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();
})();
