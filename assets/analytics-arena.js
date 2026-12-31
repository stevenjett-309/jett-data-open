// Basketball overhead artwork. Court positions always come from the scene.
(function(root){
  'use strict';
  const W=1200,H=672,pi=Math.PI,TAU=2*pi;
  const uniforms=[
    ['#f6faf6','#e4ecf1','#0b595c','#142d3b','#11283b','#57ebc6'],
    ['#6035b3','#49258a','#ffd252','#28164e','#fff5b8','#ffcc36'],
    ['#bd4229','#922b24','#ffe484','#6e2523','#ffffff','#ffcf87'],
    ['#12836e','#0f6858','#c3ffe3','#0c3e39','#ffffff','#9ffbd1'],
    ['#256cc5','#123e83','#cce0ff','#122449','#ffffff','#b0cdff'],
    ['#de881f','#b0581d','#fff0ba','#462e16','#201609','#ffdd94']
  ];
  const unassigned=['#445466','#293849','#d7e1e9','#172b40','#ffffff','#d9e9ff'];
  // Local sprite units relative to the feet. Each possession starts and
  // ends in the hand, independent of seek order, playback speed and zoom.
  function ballPose({from,to,u,duration,side=-1,endSide=-1,videoCue,phase:observed,elapsed,arc}){
    const pass=from!==to;
    const phase=videoCue?observed:pass?0:(u*Math.round(duration*2.1))%1;
    const down=phase<.46;
    const fall=down?phase/.46:(1-phase)/.54;
    const drop=fall*fall;
    const impact=Math.max(0,1-Math.abs(phase-.46)/.045);
    // The wrist drives the first part of the drop, stops short of the
    // floor and meets the rising ball. It never pulls the ball back up.
    const release=.16, travel=.56;
    const extension=Math.max(0,Math.min(travel,drop-release));
    const push=Math.min(drop,release)+extension*(1-extension/(2*travel));
    const reachX=pass?0:1.8*(1-Math.cos(TAU*phase));
    const lift=videoCue?arc:pass?-4*u*(1-u):0;
    const elapsedTime=videoCue?elapsed:u*duration;
    const age=pass?Math.min(elapsedTime,duration-elapsedTime):0;
    const blend=Math.max(0,1-age/Math.min(.19,duration*.5));
    const catching=pass && elapsedTime>duration*.5;
    const hand=catching?endSide:side;
    return {
      handler:catching?to:from, hand, reach:blend*blend*(3-2*blend),
      x:(side+(endSide-side)*u)*(24+reachX), y:-28+19*drop+.85*impact+12*lift,
      handX:hand*(23+reachX), handY:-39.3+19*push,
      push,impact,drop
    };
  }
  const spriteScale=cam=>Math.max(.38,Math.min(1.75,cam.scale/40));
  function projectAction(cam,players,action){
    if(!action)return null;
    const flight=action.videoCue && action.kind==='pass';
    if(!flight && (!players.some(p=>p.id===action.from) || !players.some(p=>p.id===action.to)))return null;
    const anchor=cam.point(action.origin), k=spriteScale(cam);
    const pose=ballPose(action);
    if(flight && !players.some(p=>p.id===pose.handler))pose.reach=0;
    // Keep the trajectory on the wood, clear of the hand and airborne ball.
    return {...pose,anchor,ground:{x:anchor.x+26*pose.hand*k,y:anchor.y+k}};
  }
  function identity(key){
    let h=2166136261;
    for(const c of String(key))h=Math.imul(h^c.charCodeAt(0),16777619);
    h=Math.imul(h^(h>>>16),0x85ebca6b);
    h=(h^(h>>>13))>>>0;
    return {i:h%37,hair:(h>>>8)%7,skin:(h>>>12)%4,band:(h&7)<2,sleeve:(h&48)===16};
  }
  function create(doc){
    let wood=null,g;
    // Faces never depend on the pose. Rasterise at Retina resolution and
    // cap the cache even for long clips with many temporary track IDs.
    const faces=new Map();
    const navy='#11283b',paint='#1c384d',teal='#21cba6',light='#fffcf1',ink='#141b2a';
    const lerp=(a,b,t)=>a+(b-a)*t;
    function box(x,y,w,h,col,r=0){
      g.fillStyle=col;
      if(!r)g.fillRect(x,y,w,h);
      else {g.beginPath();g.roundRect(x,y,w,h,r);g.fill()}
    }
    function end(col,st,w=1){
      if(col){g.fillStyle=col;g.fill()}
      if(st){g.lineWidth=w;g.strokeStyle=st;g.stroke()}
    }
    function oval(x,y,a,b,col,st,w=1){
      g.beginPath();g.ellipse(x,y,a,b,0,0,TAU);end(col,st,w)
    }
    function line(p,col,w=1.5){
      g.beginPath();g.moveTo(p[0],p[1]);
      for(let i=2;i<p.length;i+=2)g.lineTo(p[i],p[i+1]);
      end(null,col,w)
    }
    function poly(p,col,st,w=1){
      g.beginPath();g.moveTo(p[0],p[1]);
      for(let i=2;i<p.length;i+=2)g.lineTo(p[i],p[i+1]);
      g.closePath();end(col,st,w)
    }
    function arc(x,y,r,a,b,col,w){
      g.beginPath();g.arc(x,y,r,a,b);end(null,col,w)
    }
    function text(v,x,y,size,col,weight=800,font='Arial'){
      g.font=weight+' '+size+'px '+font+',sans-serif';
      g.textAlign='center';g.textBaseline='middle';g.fillStyle=col;g.fillText(v,x,y)
    }
    function tracked(v,x,y,s,spacing,col,weight=900){
      g.save();g.translate(x,y);g.scale(1.12,1);
      g.font=weight+' '+s+'px "Helvetica Neue",Arial,sans-serif';
      const lengths=[...v].map(a=>g.measureText(a).width+spacing);
      let u=-(lengths.reduce((a,b)=>a+b)-spacing)/2;
      for(let i=0;i<v.length;i++){
        text(v[i],u+(lengths[i]-spacing)/2,0,s,col,weight,'"Helvetica Neue",Arial');u+=lengths[i]
      }
      g.restore()
    }
    function grad(x,y,u,v,stops){
      const h=g.createLinearGradient(x,y,u,v);
      stops.forEach((c,i)=>h.addColorStop(i/(stops.length-1),c));return h
    }
    function badge(x,y,r,full){
      g.save();g.translate(x,y);g.scale(r/90,r/90);
      oval(0,0,90,90,teal);
      oval(0,0,86,86,navy,light,2.7);
      if(full){
        oval(0,0,65,65,paint,'#7db5ba',1.4);
        for(const [s,reverse] of [['J E T T   D A T A',false],['B A S K E T B A L L',true]]){
          const d=reverse?-1:1;
          for(let i=0;i<s.length;i++){
            g.save();g.rotate(d*(i-(s.length-1)/2)*.121);
            text(s[i],0,-d*75,11.9,light,900);g.restore()
          }
        }
        for(const dir of [-75,75]){
          poly([dir,-6,dir+5,0,dir,6,dir-5,0],teal)
        }
      }
      const f=full ? .181 : .236;
      g.scale(f,f);g.translate(-320,-250);
      const paths=['M183 85H616L572 151H334L183 85Z','M408 182H520L417 341C383 394 329 424 250 424H82L153 352H293C331 352 354 339 373 309L454 183L408 182Z','M112 242H344L326 260H76L112 242Z','M76 287H315L297 304H38L76 287Z'];
      paths.forEach((d,i)=>{g.fillStyle=i<2?light:teal;g.fill(new Path2D(d))});
      g.restore()
    }
    function arena(){
      g=wood.getContext("2d",{alpha:false});
      g.setTransform(wood.width/W,0,0,wood.height/H,0,0);
      g.lineJoin='round';g.lineCap='butt';
      box(0,0,W,H,grad(0,0,0,H,['#172f43','#0c1e32','#132b40']));
      g.lineWidth=1.5;g.strokeStyle='#51cab1';g.strokeRect(5,5,1190,662);
      box(40,36,1120,600,'#e6bc86');
      let seed=6471;
      function rand(){seed=(1664525*seed+1013904223)>>>0;return seed/4294967296}
      g.save();g.beginPath();g.rect(40,36,1120,600);g.clip();
      for(let j=0;j<70;j++){
        let y=36+j*8.75,x=40-rand()*174;
        while(x<1160){
          let w=68+rand()*167, v=Math.round(14*(rand()+rand()-1));
          box(x,y,w,8.75,'rgb('+(229+v)+','+(191+v)+','+(144+v)+')');
          box(x,y,w,.43,'#69380624');box(x,y+.55,w,.4,'#fff4c832');
          box(x,y,.54,8.5,'#6f400a23');
          for(let k=0;k<10;k++){
            let a=x+rand()*w,b=y+rand()*8.7;
            let dx=Math.min(w+x-a,7+rand()*81);
            line([a,b,a+dx*.45,b+rand()*.72-.36,a+dx,b],rand()<.5?'#fff6d624':'#81461212',.16+rand()*.38)
          }
          x+=w;
        }
      }
      const lustre=grad(0,0,W,30,['#aa611120','#ffe5a225','#fff8df59','#ffffff12','#fff1be37','#fff4cf4d','#af6c1030']);
      box(40,36,1120,600,lustre);
      box(40,36,1120,600,grad(0,36,0,636,['#86490b2b','#ffeed817','#fff4dc00','#fff4dc11','#72320626']));
      for(const x of [320,870]){
        g.save();g.translate(x,30);g.transform(1,0,-.24,1,0,0);
        for(let i=0;i<8;i++)box(12*i,0,10,622,grad(0,0,0,610,['#fff8e428','#ffffff08','#fffffa0a','#fff0d423']));
        g.restore()
      }
      g.restore();
      const stripe='#293e47',yc=336;
      for(let k=0;k<2;k++){
        g.save();if(k){g.translate(W,H);g.rotate(pi)}
        const a=Math.asin(264/270),cx=103+Math.sqrt(270*270-264*264);
        g.beginPath();g.moveTo(40,72);g.lineTo(cx,72);g.arc(103,yc,270,-a,a);g.lineTo(40,600);
        end('#ffe3ad22',stripe,2.65);
        box(40,238,232,196,grad(0,238,0,434,['#132c42','#214157','#172f44']));
        box(40,239,232,5,teal);box(40,428,232,5,teal);
        for(let i=0;i<22;i++)box(40,247+8*i,232,3,'#ffffff04');
        line([40,238,272,238,272,434,40,434],light,2.5);
        arc(272,yc,72,-pi/2,pi/2,stripe,2.15);
        g.setLineDash([9,9]);arc(272,yc,72,pi/2,pi*1.5,'#e9f3efc9',2.1);g.setLineDash([]);
        arc(103,yc,52,-pi/2,pi/2,light,2.15);
        for(const dir of [-1,1]){
          line([88,yc+52*dir,103,yc+52*dir],light,2.2);
          for(const x of [110,144,160,194,228])line([x,yc+98*dir,x,yc+108*dir],stripe,x===110?5:2);
          line([373,yc+300*dir,373,yc+268*dir],stripe,2.4);
          line([373,yc+300*dir,373,yc+311*dir],light,2.4)
        }
        g.save();g.translate(454,110);g.transform(1,0,-.15,1,0,0);
        tracked('JETT  ARENA',0,0,13,1.2,'#233b4b');line([-63,10,63,10],'#263d4d',1.2);g.restore();
        badge(92,107,22,false);badge(92,565,22,false);
        g.save();g.translate(21,228);g.rotate(-pi/2);tracked('JETT',0,0,25,2.4,light);g.restore();
        g.save();g.translate(21,447);g.rotate(-pi/2);tracked('DATA',0,0,25,1.7,light);g.restore();
        for(const x of [15,22]){box(x,56,2,81,teal);box(x,535,2,81,teal)}
        for(const y of [17,21]) box(137,y,324,1.5,y===17?teal:'#367978');
        for(const y of [17,21]) box(739,y,324,1.5,y===17?teal:'#367978');
        g.restore();
      }
      line([600,36,600,636],stripe,2.5);
      g.lineWidth=3;g.strokeStyle=light;g.strokeRect(40,36,1120,600);
      tracked('JETT DATA',600,21,20,3,light);tracked('JETT ARENA',600,654,18.5,2.2,light);
      badge(600,336,88,true);
      for(const x of [103,1097]){
        oval(x+4,338,14,7,'#00000035');oval(x,336,3.5,3.5,'#fffbde65')
      }
      for(const side of [-1,1]) hoop(side);
    }
    const skins=[
      ['#ffcc93','#da8653','#ffe2b7'],['#d9854c','#99462c','#ffaf72'],
      ['#ac5b38','#74321e','#df8652'],['#77402d','#52261f','#b96945']
    ];
    function head(p,s,dir,headband){
      const [skin,shade,hi]=s;
      const hair=p.hair===3?'#542f24':'#1a1923',edge='#151622';
      const gleam=p.hair===3?'#8f5734':'#3f3c4b';
      g.save();g.translate(dir*1.55,0);
      if(p.hair===4){
        oval(-dir*8,-10,8,7,hair,edge,2.1);
        oval(-dir*9,-12,5,2.2,gleam);
        line([-dir*12,-8,-dir*5,-11],headband,2);
      }
      for(const sign of [-1,1]){
        oval(10.8*sign,2,2.76,3.2,shade,edge,1.6);
        oval(11*sign,1.6,1.6,1.8,skin)
      }
      oval(0,0,11.8,11.55,shade,edge,2.4);
      oval(dir*1.5,-.55,10.1,10.2,skin);
      oval(dir*4,-1,6,7,hi+'50');
      const front=dir*3.4;
      for(const side of [-1,1]){
        const x=front+side*4.3;
        oval(x,1.7,1.2,1.92,edge);
        oval(x+.28,1.05,.41,.56,'#fff');
        line([x-1.9,-1.45-side*.55,x+1.62,-1.45+side*.55],edge,1.5);
      }
      if(p.hair===1 || p.hair===5){
        g.beginPath();g.moveTo(-10,4);g.quadraticCurveTo(front,12,10,3);
        g.quadraticCurveTo(9,11,1,12);g.quadraticCurveTo(-9,12,-10,4);end(hair);
        line([front-3.2,6.5,front,5.4,front+3,6.25],hair,1.9)
      } else line([front-1.3,6.15,front+1.4,5.9],shade,1.3);
      g.save(); g.scale(dir,1);
      if(p.hair===1) {
        g.beginPath();g.moveTo(-11.5,2);g.bezierCurveTo(-16,-20,10,-14,11.2,-4.8);
        g.quadraticCurveTo(-5,-9,-11.5,2);end('#30232a',edge,1.55);
        arc(0,.1,10.2,3.66,4.71,'#775040',1.5)
      } else {
        g.beginPath();g.moveTo(-11.3,2.4);g.bezierCurveTo(-19,-18,7,-18,11.4,-7);
        g.lineTo(11,-4.1);g.quadraticCurveTo(4,-3.2,-5,-5.1);g.lineTo(-9,2.5);
        end(hair,edge,2.4);
        if(p.hair===2 || p.hair===6){
          for(let j=0;j<9;j++){
            const a=pi+j*pi/8,v=1+.52*Math.sin(j*3);
            oval(-.95+10.2*Math.cos(a),-4+8*Math.sin(a),3.8+v,3.5+v,hair,edge,1.3);
          }
          oval(-2,-8.5,11,5.5,hair);
          for(let k=0;k<5;k++)oval(k*4-9,-10-Math.sin(k*.8)*3.2,1.9,1.55,gleam);
          if(p.hair===6){
            for(let i=0;i<4;i++)line([-11+i*4,-10,-13+i*3,0,-12+i*3,4],hair,2.7)
          }
        } else if(p.hair===0) {
          box(-12,-15,22,10,hair,3);box(-10,-14.4,17,2,gleam,1);
          line([-11,-6,-9,-8],shade,1.2)
        } else if(p.hair===3) {
          poly([-11,-6,-13,-13,-8,-11,-8,-17,-3,-13,4,-17,3,-13,12,-13,9,-6,6,-3,-3,-6],hair,edge,1.75);
          line([-7,-10,0,-12,-2,-9,6,-11],gleam,2)
        } else if(p.hair===5) {
          for(let i=-10;i<=8;i+=4)line([i,-7,i+1,-11,i+4,-12],gleam,1.5)
        } else arc(0,0,11,3.91,4.97,gleam,2.2);
      }
      if(p.band){
        line([-12,-4.3,-4,-5.7,5,-5.5,11.8,-4.7],edge,5.8);
        line([-12,-4.3,-4,-5.7,5,-5.5,11.8,-4.7],headband,3.1)
      }
      g.restore();g.restore()
    }
    function athlete(p){
      const [kit,bottom,trim,dark,num,band]=uniforms[p.teamIndex] || unassigned;
      const home=p.teamIndex===0;
      const s=skins[p.skin], [skin,shade,high]=s;
      const dir=p.dir,cycle=p.cycle;
      const stride=Math.sin(cycle)*p.run;
      const hop=Math.abs(Math.cos(cycle))*p.run*3.3;
      const {reach=0,push=0,hand=-1}=p.touch || {};
      const lean=p.lean+hand*reach*(1.4+push*1.5);
      const crouch=1.7*p.run+reach*(.6+push*3.4);
      g.save();g.translate(0,-hop);
      g.lineCap='round';g.lineJoin='round';
      for(const k of [-1,1]){
        const kneeX=k*(6+stride*4.6)+dir*(1.8+crouch*.58);
        const mid=-11+crouch*.7+2*stride*k;
        const footX=k*(6.8+stride*7)-dir*p.run*1.1;
        const footY=-3.7-Math.max(0,-k*Math.cos(cycle))*p.run*7+hop*.8+Math.min(0,k*stride*3);
        const legLine=[k*5,-19+crouch,kneeX,mid,footX,footY];
        line(legLine,ink,8.1);line(legLine,p.i%3===1?dark:shade,5);
        line([kneeX,mid,footX,footY],p.i%3===1?dark:skin,4.45);
        line([footX,footY-2.2,footX,footY+.24],home?light:trim,4.6);
        g.save();g.translate(footX,footY+.65);g.scale(dir,1);
        g.rotate(stride*k*.32);
        box(-4,-2,12.2,6.8,ink,2.8);
        box(-2.6,-1.05,9.4,3.9,(p.i%2===1)?trim:light,2);
        line([-2,2.6,6,2.6],(p.i%2===1)?light:band,1.2);g.restore();
      }
      g.translate(0,crouch);
      poly([-10,-21,-11.2,-12.4,-2.5,-11.4,.1,-14.7,2.4,-11.6,11.7,-12.2,10,-21.4],bottom,ink,2.25);
      line([-9,-14.35,-3,-13.8],trim,2);line([3,-13.9,9.6,-14.1],trim,2);
      function arm(k){
        const sleeve=p.sleeve && k===-1;
        const x=lean+9.4*k;
        let ex=lean+k*14+stride*k*2,ey=-26+stride*k*3;
        let hx=lean+k*12-stride*k*4,hy=-20-stride*k*8;
        if(k===hand && reach){
          // Cancel the torso transform at the wrist so the stride cannot
          // separate the palm from the ball at the top of a bounce.
          hx=lerp(hx,p.touch.handX,reach);
          hy=lerp(hy,p.touch.handY+hop-crouch,reach);
          ex=lerp(ex,lerp(x,hx,.52)+hand,reach);
          ey=lerp(ey,lerp(-34,hy,.5)+6-7*push,reach);
          p.palm={x:hx,y:hy-hop+crouch};
        }
        const path=[x,-34,ex,ey,hx,hy];
        line(path,ink,8.2);line(path,sleeve?dark:shade,5.4);
        line([x,-34,ex,ey,hx,hy],sleeve?dark:skin,4.12);
        if(!sleeve)line([x-1,-34,ex-.65,ey-1],high+'ad',1.7);
        if(p.band || sleeve)line([lerp(hx,ex,.28),lerp(hy,ey,.28),lerp(hx,ex,.48),lerp(hy,ey,.48)],band,5.2);
        oval(hx,hy,3.35,3.6,skin,ink,1.25)
      }
      arm(-1);arm(1);
      const jersey=[-10,-18.8,lean-12,-34,lean-6.5,-39.4,lean+6.5,-39.4,lean+12,-34,10,-18.8];
      poly(jersey,kit,ink,2.25);
      poly([lean-11,-33,lean-7.7,-32,-6.5,-19,-9.1,-19],trim);
      poly([lean+11,-33,lean+8,-32,6.9,-19,9.2,-19],trim);
      line([lean-5,-37,lean,-33.8,lean+5,-37],trim,1.8);
      line([-9.8,-19.5,9.8,-19.5],dark,2.3);
      g.save();g.translate(lean*.48,-26.65);
      g.font='900 14px Arial,sans-serif';
      g.textAlign='center';g.textBaseline='middle';g.fillStyle=num;
      g.fillText(p.n,0,.45,16);g.restore();
      const key=[p.hair,p.skin,dir,p.band?band:''].join('/');
      let face=faces.get(key);
      if(!face){
        const target=g;
        face=doc.createElement('canvas');face.width=face.height=144;
        g=face.getContext('2d');
        g.setTransform(3,0,0,3,72,72);g.lineCap=g.lineJoin='round';
        head(p,s,dir,band);
        g=target;
        if(faces.size>=96)faces.delete(faces.keys().next().value);
        faces.set(key,face);
      }
      g.drawImage(face,lean-24,-72,48,48);
      g.restore();
    }
    function hoop(side){
      g.save();g.translate(side===1?1097:103,306);g.scale(side,1);
      box(19,-7,64,14,'#0a1320',1.8);
      box(22,-3.3,49,3,'#445165',1);
      box(11,-43,12.7,86,'#0e2132',2.5);
      box(12.9,-42,7.8,84,'#c0d9df',1);
      box(13.2,-41,3,82,light,1.3);
      box(8.5,-20,4.6,40,'#fafbf6',1);
      box(9,-3,7,6,'#e4410c');
      oval(0,2,11.7,8.4,'#1d19222d','#85311e',2.9);
      oval(0,0,11.6,8.65,'#fffaef34','#ff6216',2.9);
      oval(-1,0,9.9,7,null,'#ffd2a0',1);
      g.lineCap='round';
      const drop=19;
      for(let i=0;i<=6;i++){
        const x=i*3.55-10.65;
        const y=7.6*Math.sqrt(Math.max(0,1-(x/11.4)**2));
        for(const delta of [-1,1]){
          const end=Math.max(-6.5,Math.min(6.5,x*.63+delta*3.3));
          line([x,y,end,drop], '#eff7ffe3',1.25)
        }
      }
      oval(0,drop,6.75,1.8,null,'#e3f2f4dc',1.2);
      g.beginPath();g.ellipse(0,0,11.6,8.65,0,0,pi);end(null,'#ff6416',3);
      g.restore();
    }
    function ballPaint(angle){
      const r=10;
      g.save();g.rotate(angle);
      const shine=g.createRadialGradient(-3,-3,0,.8,1,r);
      shine.addColorStop(0,'#ffbe54');shine.addColorStop(.55,'#f67a17');shine.addColorStop(1,'#bb3e10');
      oval(0,0,r,r,shine,'#54240d',1.8);
      g.clip();
      for(const d of [-1,1]){
        g.beginPath();g.moveTo(-r,r*d);g.quadraticCurveTo(0,-r*.21*d,r,r*d);end(null,'#652d14',1.16)
      }
      line([-r,0,r,0],'#63240c',1.28);
      g.beginPath();g.moveTo(.2*r,-r);g.quadraticCurveTo(-.45*r,0,.12*r,r);end(null,'#67280e',1.2);
      arc(0,0,r-1.5,3.4,4.64,'#fff6d5c4',1.6);
      g.restore()
    }
    function floor(ctx,cam,width,height){
      if(!wood){
        wood=doc.createElement('canvas');
        wood.width=W*2;wood.height=H*2;
        arena();
      }
      const centre=cam.world(0,0),scale=cam.scale/40;
      ctx.fillStyle='#0e161f';ctx.fillRect(0,0,width,height);
      ctx.drawImage(wood,centre.x-W*scale/2,centre.y-H*scale/2,W*scale,H*scale);
    }
    function actors(ctx,cam,players,ball,t,pose){
      g=ctx;
      const k=spriteScale(cam);
      const hits=[];
      const poses=players.map(player=>{
        const {x,y}=cam.point(player);
        const style=identity(player.playerId || player.id);
        const dx=player.velocity?.x || 0, dy=player.velocity?.y || 0;
        const speed=Math.hypot(dx,dy);
        // Pose only. The anchor never moves off the source foot position.
        const dir=Math.abs(dx)>.45 ? Math.sign(dx) : (ball && Math.abs(ball.y-player.y)>.02 ?
          Math.sign(ball.y-player.y) : (player.y>.5?-1:1));
        const touch=pose?.handler===player.id?pose:null;
        return {...style,x,y,player,touch,dir:touch?.reach>.5?touch.hand:dir,n:String(player.label || player.id),teamIndex:player.teamIndex,
          lean:Math.max(-4,Math.min(4,dx*.75)),run:Math.min(1,speed/3.8),cycle:t*15+style.i*1.75};
      });
      for(const p of poses){
        g.save();g.translate(p.x,p.y);g.scale(k,k);
        oval(3,2,20,6.2,'#17101e28');oval(2,1,16.7,4.65,'#2b1e1752');oval(0,0,11,3.7,'#23151755');
        if(p.player.selected || p.player.pending){
          const col=p.player.pending?'#ffbf53':p.teamIndex===1?'#ffdb51':'#67f4ca';
          oval(0,0,24,9,col+'42',ink,3.8);
          if(p.player.pending)g.setLineDash([5,4]);
          oval(0,0,24,9,null,col,2.3);
        }
        g.restore();
      }
      for(const p of poses){
        g.save();g.translate(p.x,p.y);g.scale(k,k);
        athlete(p);
        if(p.player.selected){
          const col=p.teamIndex===1?'#ffdb51':'#67f4ca';
          poly([-8,-81,8,-81,0,-72],col,ink,2);
        }
        g.restore();
        hits.push({id:p.player.id,x:p.x,y:p.y,head:p.y-54*k,r:Math.max(8,18*k)});
      }
      if(pose){
        const {x,y,impact,drop,anchor}=pose;
        g.save();g.translate(anchor.x,anchor.y);g.scale(k,k);
        g.save();g.globalAlpha=.17+.35*drop;
        oval(x+1-drop,1,7+3*drop,2.4+.8*drop,'#291811');
        g.restore();
        g.translate(x,y);
        g.scale(1+.065*impact,1-.085*impact);
        ballPaint(-t*4.4-.4*drop);
        g.restore();
        // Fingers overlap the upper edge only while the wrist is in reach.
        if(pose.reach>.5){
          const p=poses.find(p=>p.touch);
          const [skin,shade,high]=skins[p.skin];
          g.save();g.translate(p.x,p.y);g.scale(k,k);
          g.translate(p.palm.x,p.palm.y);g.scale(-pose.hand,1);g.rotate(-.13-.24*pose.push);
          g.globalAlpha=2*pose.reach-1;
          oval(-.8,0,5.2,3.1,skin,ink,1.35);
          line([-4,-.5,-1,-1.3],high,1.3);
          line([-2.5,2,-2.9,.4],shade,1);
          g.restore();
        }
      }else if(ball){
        const pt=cam.point(ball),size=Math.max(.52,k);
        g.save();g.translate(pt.x,pt.y);g.scale(size,size);
        oval(2,6,10,5,'#24181052');
        ballPaint((ball.y*cam.field.length-ball.x*cam.field.width)*3);
        g.restore();
      }
      return hits;
    }
    function destroy(){
      if(wood)wood.width=wood.height=0;
      faces.clear();
      wood=g=null;
    }
    return {floor,actors,projectAction,destroy};
  }
  if(typeof module!=='undefined' && module.exports)module.exports={ballPose,projectAction};
  else root.JETTAnalyticsArena={create};
})(typeof window!=='undefined'?window:globalThis);
