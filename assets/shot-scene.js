(() => {
 'use strict';
 const hoop={x:50,y:15,z:18};
 // Projection changes presentation only. Stored shot coordinates remain untouched.
 function project(x,y,z=0,view={}){
  const yaw=(view.flat?0:(view.yaw??-16))*Math.PI/180,elevation=(view.flat?90:(view.elevation??55))*Math.PI/180;
  const wx=x-50,wy=y-49,rx=wx*Math.cos(yaw)-wy*Math.sin(yaw),ry=wx*Math.sin(yaw)+wy*Math.cos(yaw);
  const flat=view.flat===true,depth=flat?0:ry*Math.cos(elevation)+z*Math.sin(elevation),scale=3.65*240/(240-depth);
  return {x:360+rx*scale,y:305+(ry*Math.sin(elevation)-(flat?0:z)*Math.cos(elevation))*scale};
 }
 function trajectory(shot){
  const target=shot.made?hoop:{x:hoop.x,y:hoop.y+3,z:hoop.z},height=14+Math.hypot(shot.x-hoop.x,shot.y-hoop.y)*.25,points=[];
  for(let i=0;i<=48;i++){const t=i/48;points.push({x:shot.x+(target.x-shot.x)*t,y:shot.y+(target.y-shot.y)*t,z:10+(target.z-10)*t+4*height*t*(1-t)});}
  if(shot.made)points.push({x:hoop.x,y:hoop.y,z:10});
  else{
   // A miss reaches the front rim, then rebounds a short distance into court.
   const dx=shot.x-target.x,dy=shot.y-target.y,length=Math.hypot(dx,dy)||1,ux=dx/length,uy=length===1&&dx===0&&dy===0?1:dy/length;
   for(let i=1;i<=18;i++){const t=i/18;points.push({x:target.x+ux*6*t,y:target.y+uy*6*t,z:target.z+24*t*(1-t)-6*t});}
  }
  return points;
 }
 const api={project,trajectory,hoop};
 if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
 const S=(tag,attrs={})=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,String(v));return n;};
 function marker(x,y,made,r=6){
  const g=S('g',{transform:`translate(${x} ${y})`,class:'jett-shot-marker '+(made?'is-made':'is-missed'),'data-result':made?'made':'missed'});
  g.append(S('circle',{r:r+4,fill:'transparent',class:'jett-shot-hit'}));
  if(made)g.append(S('circle',{r:r-1,fill:'#fff',stroke:'#087f72','stroke-width':2.5,class:'jett-shot-glyph'}),S('circle',{r:1.7,fill:'#087f72'}));
  else{const d=`M${-r+1} ${-r+1} L${r-1} ${r-1} M${r-1} ${-r+1} L${-r+1} ${r-1}`;g.append(S('path',{d,stroke:'#fff','stroke-width':5,fill:'none','stroke-linecap':'round'}),S('path',{d,stroke:'#c74642','stroke-width':2.6,fill:'none','stroke-linecap':'round',class:'jett-shot-glyph'}));}
  return g;
 }
 // Sample the existing brand silhouette once, then project it onto the court plane.
 const brandContours=["M183 85H616L572 151H334L183 85Z", "M408 182H520L417 341C383 394 329 424 250 424H82L153 352H293C331 352 354 339 373 309L454 183L408 182Z", "M112 242H344L326 260H76L112 242Z", "M76 287H315L297 304H38L76 287Z"].map(d=>{const source=S('path',{d}),length=source.getTotalLength(),count=Math.max(24,Math.ceil(length/5));return Array.from({length:count},(_,i)=>{const p=source.getPointAtLength(length*i/count);return {x:43+(p.x-38)*14/578,y:87.9+(p.y-85)*8.2/339};});});
 let sceneId=0;
 function create(host,shots,{interactive,entries,translate=s=>s,controls:externalControls}={}){
  const id='jettScene'+(++sceneId),t=translate,view={yaw:-16,elevation:55,flat:false},positioned=shots.filter(s=>Number.isFinite(s.x)&&Number.isFinite(s.y));let active=null,drag=null,frame=0,disposed=false;
  host.replaceChildren();host.classList.add('jett-shot-scene');
  const toolbar=document.createElement('div');toolbar.className='jett-shot-toolbar';const title=document.createElement('strong');title.textContent=t('立体投篮图');toolbar.append(title);
  const controls=externalControls||document.createElement('div');
  if(externalControls)controls.replaceChildren();else toolbar.append(controls);
  controls.className='jett-shot-controls';
  function button(text,fn){const b=document.createElement('button');b.type='button';b.textContent=t(text);b.onclick=fn;controls.append(b);return b;}
  const three=button('立体',()=>{view.flat=false;draw();}),flat=button('俯视',()=>{view.flat=true;draw();});button('重置视角',()=>{Object.assign(view,{yaw:-16,elevation:55,flat:false});draw();});
  const svg=S('svg',{viewBox:'74 42 572 548',class:'jett-preview-court jett-shot-scene-svg','aria-label':t('立体投篮图')});
  const legend=document.createElement('div');legend.className='jett-shot-key';
  for(const [made,label]of [[true,'命中'],[false,'未命中']]){const item=document.createElement('span'),icon=S('svg',{viewBox:'-10 -10 20 20','aria-hidden':'true'});icon.append(marker(0,0,made,6));item.append(icon,document.createTextNode(t(label)));legend.append(item);}
  const hint=t('拖动球场调整视角；悬停查看示意轨迹，点击定位视频。');
  svg.setAttribute('aria-description',hint);
  if(externalControls)host.title=hint;else host.append(toolbar);
  const note=document.createElement('p');note.className='jett-shot-empty';note.hidden=positioned.length>0;note.textContent=t('当前筛选没有已记录的投篮点位。');host.append(svg,legend,note);
  if(!externalControls){const help=document.createElement('p');help.className='jett-shot-help';help.textContent=hint;host.append(help);}
  const pp=(p,z)=>project(p.x,p.y,z??p.z??0,view),path=points=>points.map((p,i)=>{const q=pp(p);return(i?'L':'M')+q.x.toFixed(2)+' '+q.y.toFixed(2);}).join(' ');
  function line(parent,points,klass='jett-court-line',closed=false){const n=S('path',{d:path(points)+(closed?' Z':''),class:klass});parent.append(n);return n;}
  const rect=(x,y,w,h,z=0)=>[{x,y,z},{x:x+w,y,z},{x:x+w,y:y+h,z},{x,y:y+h,z}];
  function circle(x,y,r,z=0,start=0,end=2*Math.PI){return Array.from({length:65},(_,i)=>({x:x+r*Math.cos(start+(end-start)*i/64),y:y+r*Math.sin(start+(end-start)*i/64),z}));}
  let trajectoryLayer;
  function paintTrajectory(){
   trajectoryLayer.replaceChildren();svg.dataset.activeEvent=active===null?'':String(active);const shot=positioned.find(s=>s.event_index===active);if(!shot)return;
   const points=trajectory(shot),d=path(points),curve=S('path',{d:shot.made?d:path(points.slice(0,49)),class:'jett-shot-trajectory '+(shot.made?'is-made':'is-missed'),'data-result':shot.made?'made':'missed'});trajectoryLayer.append(curve);
   if(!shot.made)trajectoryLayer.append(S('path',{d:path(points.slice(48)),class:'jett-shot-trajectory is-missed jett-shot-rebound','stroke-dasharray':'3 3'}));
   const start=pp({x:shot.x,y:shot.y,z:0}),release=pp(points[0]);trajectoryLayer.append(S('line',{x1:start.x,y1:start.y,x2:release.x,y2:release.y,class:'jett-shot-release'}));
   const ball=S('g',{class:'jett-trajectory-ball'});ball.append(S('circle',{r:5.5,fill:'#fff',stroke:'#17202a','stroke-width':1.5}),S('path',{d:'M-5 0H5M0-5V5M-4-4Q2 0-4 4',stroke:'#17202a','stroke-width':1,fill:'none'}));
   if(!matchMedia('(prefers-reduced-motion: reduce)').matches&&!document.hidden){
    const attrs={begin:'indefinite',dur:shot.made?'1.8s':'2.1s',repeatCount:'indefinite',path:d,calcMode:'paced'};
    if(!shot.made){const projected=points.map(p=>pp(p));let total=0,approach=0;for(let i=1;i<projected.length;i++){const length=Math.hypot(projected[i].x-projected[i-1].x,projected[i].y-projected[i-1].y);total+=length;if(i<=48)approach+=length;}Object.assign(attrs,{calcMode:'linear',keyTimes:'0;0.72;0.94;1',keyPoints:'0;'+(approach/total).toFixed(6)+';1;1'});
     const contact=pp(points[48]),impact=S('circle',{cx:contact.x,cy:contact.y,r:3,fill:'none',stroke:'#c74642','stroke-width':1.3,opacity:0,class:'jett-rim-impact'});
     impact.append(S('animate',{begin:'indefinite',attributeName:'r',values:'3;3;11;11',keyTimes:'0;0.72;0.94;1',dur:'2.1s',repeatCount:'indefinite'}),S('animate',{begin:'indefinite',attributeName:'opacity',values:'0;0;0.7;0',keyTimes:'0;0.71;0.73;1',dur:'2.1s',repeatCount:'indefinite'}));trajectoryLayer.append(impact);
    }
    ball.append(S('animateMotion',attrs));
   }else ball.setAttribute('transform',`translate(${release.x} ${release.y})`);
   trajectoryLayer.append(ball);for(const animation of trajectoryLayer.querySelectorAll('animate,animateMotion'))animation.beginElement?.();const caption=S('text',{x:90,y:70,class:'jett-trajectory-caption'});caption.textContent=t('示意轨迹')+' · '+t(shot.made?'命中':'未命中');trajectoryLayer.append(caption);
  }
  function draw(){
   if(disposed)return;svg.replaceChildren();svg.dataset.view=view.flat?'flat':'3d';three.setAttribute('aria-pressed',String(!view.flat));flat.setAttribute('aria-pressed',String(view.flat));
   const defs=S('defs');defs.innerHTML=`<linearGradient id="${id}Floor" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#f9fcfc"/><stop offset="1" stop-color="#dcebe9"/></linearGradient><radialGradient id="${id}Glow"><stop stop-color="#1c6d6550"/><stop offset="1" stop-color="#1c6d6500"/></radialGradient>`;svg.append(defs,S('ellipse',{cx:360,cy:480,rx:255,ry:56,fill:`url(#${id}Glow)`}));
   const floor=rect(2,2,96,96);if(!view.flat){line(svg,[...floor.map(p=>({...p,z:-3})),...floor.slice().reverse()],'jett-court-edge',true);}
   const platform=line(svg,floor,'jett-court-floor',true);platform.setAttribute('fill',`url(#${id}Floor)`);
   const ground=S('g');svg.append(ground);line(ground,rect(32,2,36,38),'jett-court-paint',true);
   for(let y=10;y<98;y+=8)line(ground,[{x:2,y},{x:98,y}],'jett-court-grain');
   line(ground,floor,'jett-court-line',true);line(ground,rect(32,2,36,38),'jett-court-line',true);line(ground,rect(42,2,16,21),'jett-court-line',true);line(ground,circle(50,40,10),'jett-court-line');
   const threePoints=[{x:10,y:2},{x:10,y:31}];for(let i=1;i<=64;i++){const a=i/64,b=1-a;threePoints.push({x:b*b*b*10+3*b*b*a*14+3*b*a*a*86+a*a*a*90,y:b*b*b*31+3*b*b*a*74+3*b*a*a*74+a*a*a*31});}threePoints.push({x:90,y:2});line(ground,threePoints,'jett-court-line');line(ground,circle(50,98,14,0,Math.PI,2*Math.PI),'jett-court-line');
   const brand=S('g',{class:'jett-court-brand',role:'img','aria-label':'JETT logo'});for(const contour of brandContours)line(brand,contour,'',true);ground.append(brand);
   const markers=S('g',{class:'jett-shot-markers'});svg.append(markers);
   for(const shot of positioned){const p=pp({x:shot.x,y:shot.y,z:.5}),g=marker(p.x,p.y,shot.made);interactive?.(g,shot.event_index,entries?.(shot)||[]);markers.append(g);}
   if(!view.flat){line(svg,[{x:50,y:7,z:0},{x:50,y:7,z:22}],'jett-hoop-post');line(svg,[{x:41,y:11,z:17},{x:59,y:11,z:17},{x:59,y:11,z:27},{x:41,y:11,z:27}],'jett-backboard',true);line(svg,rect(46,11,8,0,18).map((p,i)=>({...p,z:i<2?18:23})),'jett-backboard-target',true);}
   line(svg,circle(50,15,3,view.flat?0:18),'jett-hoop-rim');if(!view.flat){for(const x of [47,50,53])line(svg,[{x,y:15,z:18},{x:50+(x-50)*.65,y:15,z:12}],'jett-hoop-net');line(svg,circle(50,15,2,12),'jett-hoop-net');}
   trajectoryLayer=S('g',{class:'jett-shot-flight','pointer-events':'none'});svg.append(trajectoryLayer);paintTrajectory();
  }
  svg.addEventListener('pointerdown',e=>{if(view.flat||e.button!==0||e.target.closest('[data-event-index]'))return;drag={x:e.clientX,y:e.clientY,yaw:view.yaw,elevation:view.elevation};svg.setPointerCapture(e.pointerId);svg.classList.add('is-dragging');});
  svg.addEventListener('pointermove',e=>{if(!drag)return;view.yaw=Math.max(-48,Math.min(48,drag.yaw+(e.clientX-drag.x)*.25));view.elevation=Math.max(35,Math.min(76,drag.elevation-(e.clientY-drag.y)*.18));if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw();});});
  for(const type of ['pointerup','pointercancel','lostpointercapture'])svg.addEventListener(type,()=>{drag=null;svg.classList.remove('is-dragging');});
  draw();return {select(index){if(active===index)return;active=index;paintTrajectory();},dispose(){disposed=true;cancelAnimationFrame(frame);trajectoryLayer.replaceChildren();},get view(){return {...view};}};
 }
 window.JETTShotScene={...api,create,marker};
})();
