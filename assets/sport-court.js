/* Shared, offline court geometry. Coordinates are actor-relative, not tracking. */
(() => {
 'use strict';
 const NS='http://www.w3.org/2000/svg';
 const profiles={
  football:{title:'射门起点',kind:'origin',orientation:'统一向右进攻；记录起脚位置',w:660,h:428},
  volleyball:{title:'球的落点 / 救球位置',kind:'landing',orientation:'事件所属方在下方，对手在上方；救球记录发生位置',w:288,h:576},
  badminton:{title:'球的落点',kind:'landing',orientation:'事件所属方在下方，对手在上方',w:288,h:632},
  tabletennis:{title:'球在球台上的落点',kind:'landing',orientation:'事件所属方在下方，对手在上方',w:288,h:518},
  tennis:{title:'球的落点',kind:'landing',orientation:'事件所属方在下方，对手在上方',w:288,h:624}
 };
 const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const palette=['#365fe5','#cf762f','#8660be','#278a7e','#bf5578','#6e7e2d'];
 function geometry(sport){const p=profiles[sport];if(!p)throw Error('不支持的场地。');const mx=p.w*.17+18,my=p.h*.17+24;return {...p,x:mx,y:my,width:p.w+mx*2,height:p.h+my*2};}
 function point(value){const p=value.location?{...value,...value.location}:value;return Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=-.15&&p.x<=1.15&&p.y>=-.15&&p.y<=1.15?p:null;}
 function outcome(p){if(p.outcome)return p.outcome;if(p.result)return p.result;if(['goal','penalty_goal','point','attack','block','ace','smash','net','winner'].includes(p.code))return 'score';if(['error','double_fault','unforced_error','forced_error'].includes(p.code))return 'error';if(['shot_on','shot_off','shot_blocked','attack_attempt'].includes(p.code))return 'miss';return 'action';}
 function svg(sport,options={}){
  const g=geometry(sport),{x,y,w,h}=g;const line=(a,b,c,d,extra='')=>`<line x1="${x+a*w}" y1="${y+b*h}" x2="${x+c*w}" y2="${y+d*h}" ${extra}/>`;
  const rect=(a,b,c,d)=>`<rect x="${x+a*w}" y="${y+b*h}" width="${c*w}" height="${d*h}"/>`;
  const ellipse=(a,b,rx,ry)=>`<ellipse cx="${x+a*w}" cy="${y+b*h}" rx="${rx*w}" ry="${ry*h}"/>`;
  let court='';
  if(sport==='football'){
   court=rect(0,0,1,1)+line(.5,0,.5,1)+ellipse(.5,.5,.087,.134)+rect(0,.204,.157,.592)+rect(.843,.204,.157,.592)+rect(0,.365,.052,.27)+rect(.948,.365,.052,.27);
   court+=`<path d="M ${x+.157*w} ${y+.37*h} Q ${x+.25*w} ${y+.5*h} ${x+.157*w} ${y+.63*h}"/><path d="M ${x+.843*w} ${y+.37*h} Q ${x+.75*w} ${y+.5*h} ${x+.843*w} ${y+.63*h}"/>`;
   court+=ellipse(.105,.5,.004,.006)+ellipse(.895,.5,.004,.006)+ellipse(.5,.5,.004,.006);
  }else if(sport==='volleyball')court=rect(0,0,1,1)+line(0,.5,1,.5)+line(0,1/3,1,1/3)+line(0,2/3,1,2/3);
  else if(sport==='badminton')court=rect(0,0,1,1)+line(.076,0,.076,1)+line(.924,0,.924,1)+line(0,.5,1,.5)+line(0,.358,1,.358)+line(0,.642,1,.642)+line(0,.057,1,.057)+line(0,.943,1,.943)+line(.5,0,.5,.358)+line(.5,.642,.5,1);
  else if(sport==='tabletennis')court=rect(0,0,1,1)+line(.5,0,.5,1)+line(0,.5,1,.5);
  else if(sport==='tennis')court=rect(0,0,1,1)+line(.125,0,.125,1)+line(.875,0,.875,1)+line(0,.5,1,.5)+line(.125,.231,.875,.231)+line(.125,.769,.875,.769)+line(.5,.231,.5,.769)+line(.5,0,.5,.025)+line(.5,.975,.5,1);
  const points=(options.points||[]).map(point).filter(Boolean);
  let marks=points.map((p,i)=>{const color=options.colors?.[p.side]||palette[Math.max(0,'ABCDEF'.indexOf(p.side||'A'))%palette.length],cx=x+p.x*w,cy=y+p.y*h,o=outcome(p),solid=o==='score',radius=options.markerRadius||(sport==='football'?10:14);const label=options.pointLabel?options.pointLabel(p):`${p.player||p.side||''} ${p.label||p.code||''}`.trim();return `<g class="sport-court-mark" data-point-index="${i}" ${options.clickable?'role="button" tabindex="0"':''} aria-label="${escape(label)}"><title>${escape(label)}</title><circle cx="${cx}" cy="${cy}" r="${radius}" fill="${solid?color:'#fff'}" stroke="${solid?'#fff':color}" stroke-width="2.5" vector-effect="non-scaling-stroke"/>${solid?'':`<circle cx="${cx}" cy="${cy}" r="3.2" fill="#233244"/>`}${o==='error'?`<path d="M ${cx-4} ${cy-4} L ${cx+4} ${cy+4} M ${cx+4} ${cy-4} L ${cx-4} ${cy+4}" stroke="${color}" stroke-width="1.8"/>`:''}</g>`;}).join('');
  const selected=options.selection&&point(options.selection);if(selected){const cx=x+selected.x*w,cy=y+selected.y*h;marks+=`<g class="sport-court-selection"><circle cx="${cx}" cy="${cy}" r="13" fill="#365fe5" fill-opacity=".14" stroke="#365fe5" stroke-width="2.5" vector-effect="non-scaling-stroke"/><path d="M ${cx-7} ${cy} H ${cx+7} M ${cx} ${cy-7} V ${cy+7}" stroke="#233244" stroke-width="2.4" vector-effect="non-scaling-stroke"/></g>`;}
  const labels=options.labels===false?'':sport==='football'?`<text x="${x+w/2}" y="${y-28}" text-anchor="middle">分析视角 · 进攻统一朝右 →</text>`:`<text x="${x+w/2}" y="${y-27}" text-anchor="middle">分析视角 · 对手一侧</text><text x="${x+w/2}" y="${y+h+45}" text-anchor="middle">事件所属方</text><text x="${x+w+15}" y="${y+h/2+5}" data-jett-i18n="网">网</text>`;
  return `<svg xmlns="${NS}" class="sport-court-svg" data-sport="${sport}" viewBox="0 0 ${g.width} ${g.height}" role="img" aria-label="${escape(options.label||g.title)}"><style>.sport-court-lines>*{vector-effect:non-scaling-stroke}</style><rect width="${g.width}" height="${g.height}" fill="#f4f6fa"/><rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#e7edf4"/><g class="sport-court-lines" fill="none" stroke="#647a92" stroke-width="2.5" vector-effect="non-scaling-stroke">${court}</g><g fill="#53677e" font-family="-apple-system,PingFang SC,Microsoft YaHei,sans-serif" font-size="17">${labels}</g>${marks}</svg>`;
 }
 function render(container,options){
  const g=geometry(options.sport),points=(options.points||[]).map(point).filter(Boolean);container.innerHTML=svg(options.sport,{...options,clickable:Boolean(options.onPoint)});const image=container.querySelector('svg');
  if(options.interactive){image.setAttribute('tabindex','0');image.setAttribute('role','button');image.setAttribute('aria-label',options.label||g.title+'；点击选点，方向键移动，回车确认');image.classList.add('sport-court-pickable');}
  function pick(x,y){const min=options.sport==='football'?0:-.15,max=options.sport==='football'?1:1.15;const value={x:Math.round(Math.max(min,Math.min(max,x))*10000)/10000,y:Math.round(Math.max(min,Math.min(max,y))*10000)/10000,kind:g.kind};focus={...value};const focused=document.activeElement===image;options.onPick?.(value);if(focused)container.querySelector('svg')?.focus();}
  image.addEventListener('click',event=>{const mark=event.target.closest('[data-point-index]');if(mark){options.onPoint?.(points[Number(mark.dataset.pointIndex)]);return;}if(!options.interactive)return;const cursor=image.createSVGPoint();cursor.x=event.clientX;cursor.y=event.clientY;const matrix=image.getScreenCTM();if(!matrix)return;const p=cursor.matrixTransform(matrix.inverse());const nx=(p.x-g.x)/g.w,ny=(p.y-g.y)/g.h;const min=options.sport==='football'?0:-.15,max=options.sport==='football'?1:1.15;if(nx>=min&&nx<=max&&ny>=min&&ny<=max)pick(nx,ny);});
  let focus=options.selection?{...options.selection}:{x:.5,y:.5};image.addEventListener('keydown',event=>{const mark=event.target.closest('[data-point-index]');if(mark&&['Enter',' '].includes(event.key)){event.preventDefault();options.onPoint?.(points[Number(mark.dataset.pointIndex)]);return;}if(!options.interactive)return;const delta={ArrowLeft:[-.02,0],ArrowRight:[.02,0],ArrowUp:[0,-.02],ArrowDown:[0,.02]}[event.key];if(delta){event.preventDefault();focus.x+=delta[0];focus.y+=delta[1];pick(focus.x,focus.y);}else if(['Enter',' '].includes(event.key)){event.preventDefault();pick(focus.x,focus.y);}});
  return image;
 }
 window.JETTSportCourt={profile:sport=>({...profiles[sport]}),svg,render,point,outcome};
})();
