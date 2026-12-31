/* Click-only stick-figure scenes. No network, timers at rest, or match-data changes. */
(() => {
  'use strict';
  window.JETTModeMotion = {
    attach(root) {
      const buttons=Array.from(root.querySelectorAll('[data-type]')).filter(b=>b.querySelector('canvas'));
      const settings={duration:1.8,sceneLines:true};
      const reduce=matchMedia('(prefers-reduced-motion: reduce)');
      const colors={};let selected='',frame=0,start=0,playing='',finished=false,destroyed=false;
      function updateColors(){
        const style=getComputedStyle(root),active=buttons.find(b=>b.classList.contains('active'));
        colors.text=style.color;
        colors.blue=active?getComputedStyle(active).color:style.getPropertyValue('--jh-accent').trim();
        colors.muted=style.getPropertyValue('--jh-muted').trim();
        colors.ground=style.getPropertyValue('--jh-line').trim();
      }
  const clamp=v=>Math.max(0,Math.min(1,v));
  const ease=v=>{v=clamp(v);return v*v*(3-2*v);};
  const lerp=(a,b,t)=>a+(b-a)*t;
  const at=(t,a,b)=>ease((t-a)/(b-a));
  function path(ctx,points,color,width=2.2,opacity=1){ctx.save();ctx.strokeStyle=color;ctx.lineWidth=width;ctx.globalAlpha=opacity;ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.stroke();ctx.restore();}
  function circle(ctx,x,y,r,color,width=2.2,opacity=1,fill=false){ctx.save();ctx.globalAlpha=opacity;ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=width;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);if(fill)ctx.fill();else ctx.stroke();ctx.restore();}
  function person(ctx,x,y,scale,pose,color,opacity=1){
    ctx.save();ctx.translate(x,y);ctx.scale(scale,scale);
    circle(ctx,0,-43,5,color,2.1,opacity);
    path(ctx,[[0,-37],[0,-19]],color,2.2,opacity);
    const legs=pose.legs||[[-9,0],[0,-19],[9,0]];path(ctx,legs,color,2.2,opacity);
    path(ctx,pose.left||[[0,-33],[-9,-24],[-11,-15]],color,2.2,opacity);
    path(ctx,pose.right||[[0,-33],[9,-24],[11,-15]],color,2.2,opacity);
    if(pose.vee){
      const [vx,vy]=pose.vee;
      path(ctx,[[vx-3,vy-6],[vx,vy],[vx+3,vy-6]],color,1.7,opacity);
    }
    ctx.restore();
  }
  function ball(ctx,x,y,r,color){circle(ctx,x,y,r,color,1.7);path(ctx,[[x-r*.8,y],[x+r*.8,y]],color,1.1);ctx.save();ctx.strokeStyle=color;ctx.lineWidth=1.1;ctx.beginPath();ctx.ellipse(x,y,r*.4,r*.88,0,0,Math.PI*2);ctx.stroke();ctx.restore();}
  function floor(ctx){if(settings.sceneLines)path(ctx,[[18,117],[222,117]],colors.ground,1.1,.65);}
  function personal(ctx,t,active){
    const c=active?colors.blue:colors.text;floor(ctx);
    if(settings.sceneLines){path(ctx,[[180,28],[198,28],[198,56]],colors.muted,1.4,.55);path(ctx,[[175,44],[202,44]],colors.ground,1.2,.5);}
    path(ctx,[[174,39],[174,57]],c,2.1);path(ctx,[[174,51],[196,51]],c,2.1);
    const net=.8*Math.sin(t*28)*Math.sin(Math.PI*clamp((t-.6)/.3));
    path(ctx,[[178,53],[181+net,62],[190-net,62],[193,53]],c,1.2,.45);
    const crouch=5*Math.sin(Math.PI*clamp(t/.35));const rise=10*Math.sin(Math.PI*clamp((t-.24)/.4));
    const arm=at(t,.12,.34);const release=at(t,.31,.75);
    person(ctx,72,116+crouch-rise,1.15,{
      legs:[[-10,0],[-3,-11-crouch*.4],[0,-19],[5,-10-crouch*.4],[11,0]],
      left:[[0,-33],[lerp(10,3,arm),lerp(-32,-48,arm)],[lerp(18,13,arm),lerp(-39,-57,arm)]],
      right:[[0,-33],[lerp(17,13,arm),lerp(-29,-43,arm)],[lerp(22,21,arm),lerp(-39,-54,arm)]]
    },c);
    if(t<.32){ball(ctx,lerp(100,94,arm),lerp(71,48,arm)+crouch-rise,5,c);}
    else if(t<.79){
      const u=clamp((t-.32)/.43);const x=lerp(96,185,u);const y=lerp(45,52,u)-38*4*u*(1-u);
      ball(ctx,x,y,4.6,c);
      if(settings.sceneLines&&u>.1){ctx.save();ctx.setLineDash([1.5,5]);ctx.strokeStyle=c;ctx.globalAlpha=.2;ctx.lineWidth=1.1;ctx.beginPath();ctx.moveTo(96,45);ctx.quadraticCurveTo(140,-29,x,y);ctx.stroke();ctx.restore();}
    }else if(t<.96){ball(ctx,185,lerp(55,108,at(t,.79,.96)),4.4,c);}
  }
  function friendly(ctx,t,active){
    floor(ctx);const left=active?colors.blue:colors.text;const right=colors.text;
    if(settings.sceneLines){ctx.save();ctx.strokeStyle=colors.ground;ctx.globalAlpha=.7;ctx.lineWidth=1.1;ctx.beginPath();ctx.ellipse(120,117,31,8,0,0,Math.PI*2);ctx.stroke();ctx.restore();}
    for(let i=0;i<4;i++){
      const x=25+i*20,y=107+(i%2)*7;
      person(ctx,x,y,.6,{left:[[0,-33],[-7,-28],[-7,-20]],right:[[0,-33],[7,-28],[7,-20]]},left,.32);
      person(ctx,215-i*20,y,.6,{left:[[0,-33],[-7,-28],[-7,-20]],right:[[0,-33],[7,-28],[7,-20]]},right,.32);
    }
    const up=Math.sin(Math.PI*clamp((t-.17)/.58));
    const jump=up*23,reach=at(t,.15,.42)*(1-at(t,.65,.93));
    person(ctx,101,116-jump,1.04,{
      left:[[0,-33],[-10,-25],[-13,-17]],right:[[0,-33],[11,lerp(-30,-43,reach)],[18,lerp(-25,-58,reach)]],
      legs:[[-8,0],[-3,-9],[0,-19],[8,-10],[12,-2]]
    },left);
    person(ctx,139,116-jump*.92,1.04,{
      left:[[0,-33],[-11,lerp(-30,-44,reach)],[-18,lerp(-25,-58,reach)]],right:[[0,-33],[10,-25],[13,-17]],
      legs:[[-12,-2],[-8,-10],[0,-19],[3,-9],[8,0]]
    },right);
    let bx=120,by=64;
    if(t<.5)by=64-44*Math.sin(clamp(t/.5)*Math.PI/2);
    else if(t<.64)by=20+14*at(t,.5,.64);
    else{bx=lerp(120,170,at(t,.64,.98));by=34+64*at(t,.64,.98);}
    ball(ctx,bx,by,4.2,left);
    if(settings.sceneLines&&t>.63&&t<.85){const pulse=Math.sin(Math.PI*clamp((t-.63)/.22));path(ctx,[[126,30],[132+4*pulse,26]],left,1.4,.5);}
  }
  function pickup(ctx,t,active){
    floor(ctx);const c=active?colors.blue:colors.text;
    const gather=at(t,0,.34);const wave=at(t,.25,.62);const bounce=2*Math.sin(t*16)*(1-at(t,.66,1))*wave;
    for(let i=0;i<8;i++){
      const x=36+i*24+(i<4?-1:1)*9*(1-gather);
      const y=116+(i%2?-1:0)+bounce*(i%2?1:-1);
      const size=.83+(i%3)*.04;const sign=i%2?1:-1;const a=clamp(wave-(i%3)*.08);
      const handX=sign*16,handY=lerp(-16,-52,a);
      person(ctx,x,y,size,{
        left:sign<0?[[0,-33],[-13,lerp(-25,-38,a)],[handX,handY]]:[[0,-33],[-10,-29],[-13,-20]],
        right:sign>0?[[0,-33],[13,lerp(-25,-38,a)],[handX,handY]]:[[0,-33],[10,-29],[13,-20]],
        vee:a>.72?[handX,handY]:null,
        legs:[[-7,0],[0,-19],[7,0]]
      },c,i%2?.74:1);
    }
    const flash=at(t,.7,.77)*(1-at(t,.85,.95));
    if(flash>0){for(const [x,y]of[[20,35],[220,35]]){path(ctx,[[x-3,y],[x+3,y]],c,1.3,flash*.7);path(ctx,[[x,y-3],[x,y+3]],c,1.3,flash*.7);}}
  }

      function draw(button,t){
        if(!button.isConnected)return;
        const canvas=button.querySelector('canvas'),rect=canvas.getBoundingClientRect();if(!rect.width||!rect.height)return;
        const dpr=Math.min(devicePixelRatio||1,2),w=Math.round(rect.width*dpr),h=Math.round(rect.height*dpr);
        if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
        const ctx=canvas.getContext('2d');if(!ctx)return;
        ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,w,h);
        const scale=Math.min(rect.width/240,rect.height/140);
        ctx.setTransform(scale*dpr,0,0,scale*dpr,(rect.width-240*scale)*dpr/2,(rect.height-140*scale)*dpr/2);
        ctx.lineCap='round';ctx.lineJoin='round';
        ({personal,friendly,pickup})[button.dataset.type](ctx,t,button.dataset.type===selected);
      }
      function drawAll(){buttons.forEach(b=>draw(b,finished&&b.dataset.type===selected?1:0));}
      function stop(){cancelAnimationFrame(frame);frame=0;playing='';finished=false;drawAll();}
      function refresh(){
        if(destroyed)return;
        if(!root.isConnected){destroy();return;}
        const active=buttons.find(b=>b.classList.contains('active'))?.dataset.type||'personal';
        if(active!==selected){cancelAnimationFrame(frame);playing='';finished=false;selected=active;}
        updateColors();
        if(playing){const t=clamp((performance.now()-start)/(settings.duration*1000));buttons.forEach(b=>draw(b,b.dataset.type===playing?t:0));}
        else drawAll();
      }
      function tick(now){
        if(!root.isConnected){destroy();return;}
        const t=clamp((now-start)/(settings.duration*1000)),b=buttons.find(b=>b.dataset.type===playing);
        if(!b)return;
        draw(b,t);
        if(t<1)frame=requestAnimationFrame(tick);else{frame=0;finished=true;playing='';drawAll();}
      }
      function play(event){
        // Existing recording-mode listeners have already applied the selection.
        refresh();cancelAnimationFrame(frame);finished=false;playing=event.currentTarget.dataset.type;start=performance.now();drawAll();
        if(reduce.matches){playing='';finished=true;drawAll();}else frame=requestAnimationFrame(tick);
      }
      function onReduce(){if(reduce.matches){cancelAnimationFrame(frame);playing='';finished=true;drawAll();}}
      function onVisibility(){if(document.hidden)stop();}
      buttons.forEach(b=>b.addEventListener('click',play));
      const resize=new ResizeObserver(refresh);resize.observe(root);
      const theme=new MutationObserver(refresh);theme.observe(document.documentElement,{attributes:true,attributeFilter:['data-jett-theme','data-jett-palette','style']});
      document.addEventListener('jett:settings',refresh);
      document.addEventListener('visibilitychange',onVisibility);
      reduce.addEventListener('change',onReduce);
      function destroy(){if(destroyed)return;destroyed=true;cancelAnimationFrame(frame);resize.disconnect();theme.disconnect();buttons.forEach(b=>b.removeEventListener('click',play));document.removeEventListener('jett:settings',refresh);document.removeEventListener('visibilitychange',onVisibility);reduce.removeEventListener('change',onReduce);}
      refresh();return {refresh,stop,destroy};
    }
  };
})();
