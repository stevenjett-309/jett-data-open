/* Local, optional city artwork. The original report layout remains untouched. */
(() => {
 'use strict';
 const host=document.getElementById('jettReportCity');if(!host)return;
 const overlap=(a,b)=>a.left<b.right+5&&a.right>b.left-5&&a.top<b.bottom+5&&a.bottom>b.top-5;
 function blockers(){
  const result=[],walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let text;
  while((text=walker.nextNode())){
   if(!text.textContent.trim()||text.parentElement.closest('script,style,svg,#jettReportCity,[hidden]'))continue;
   const range=document.createRange();range.selectNodeContents(text);
   for(const r of range.getClientRects())if(r.width&&r.height&&r.top<250)result.push(r);
  }
  for(const el of document.querySelectorAll('img,svg'))if(!el.closest('#jettReportCity')){const r=el.getBoundingClientRect();if(r.width&&r.height&&r.top<250)result.push(r);}
  return result;
 }
 function colorAt(x,y){
  const elements=document.elementsFromPoint(x,y).filter(e=>!e.closest('#jettReportCity'));
  for(const el of elements){
   const style=getComputedStyle(el),colors=[...style.backgroundImage.matchAll(/rgba?\(([^)]+)\)/g)].map(m=>m[1]);colors.push(style.backgroundColor.replace(/^rgba?\(|\)$/g,''));
   for(const raw of colors){const values=raw.split(',').map(Number);if(values.length<3||values.some(v=>!Number.isFinite(v))||(values.length===4&&values[3]<.5))continue;const l=(values[0]*.2126+values[1]*.7152+values[2]*.0722)/255;return l<.42?'#c6d9e9':'#516d85';}
  }
  return '#516d85';
 }
 function layout(){
  host.style.display='none';
  const header=document.querySelector('.report-header,.header,.report-top,.top,.brand-row,.showcase>header'),r=header?.getBoundingClientRect()||{top:0,bottom:120};
  const sheet=header?.closest('.sheet');
  const paperTop=sheet && sheet.getBoundingClientRect().top+sheet.clientTop;
  const boxes=blockers(),limit=Math.min(220,r.bottom),center=innerWidth/2;
  for(const width of [...new Set([270,240,210,180,150,120,90].map(w=>Math.min(w,innerWidth*.32)))]){
   const height=width*102/420,preferred=Math.max(2,r.bottom-7-height);
   const positions=[preferred,Math.max(2,r.top+4),2];for(let y=2;y+height<=limit;y+=3)positions.push(y);
   positions.sort((a,b)=>Math.abs(a-preferred)-Math.abs(b-preferred));
   // Some themes leave a generous margin above a contrasting title band.
   if(sheet && r.top-paperTop>=height+8)positions.unshift((paperTop+r.top-height)/2);
   for(const top of positions){const rect={left:center-width/2,right:center+width/2,top,bottom:top+height};
    if(rect.bottom>limit||rect.left<8||rect.right>innerWidth-8||boxes.some(b=>overlap(rect,b)))continue;
    if(sheet && rect.top<r.top && rect.bottom>r.top)continue;
    // Use the paper colour where the skyline straddles the sheet's top rule.
    const crossesPaper=sheet && top<paperTop && rect.bottom>paperTop;
    const sampleY=crossesPaper ? paperTop+1 : top+height/2;
    host.style.cssText=`display:block;left:${rect.left}px;top:${top}px;width:${width}px;height:${height}px;color:${colorAt(center,sampleY)}`;
    host.classList.toggle('on-paper',Boolean(crossesPaper));
    host.classList.toggle('compact',width<=150);
    host.dataset.placement=top<r.top?'top-margin':'header';host.dataset.layoutReady='true';return rect;
   }
  }
  host.dataset.layoutReady='false';return null;
 }
 window.JETTLayoutCity=layout;
 window.JETTCityReady=(async()=>{
  if(window.JETTNamesReady)await window.JETTNamesReady;
  if(window.JETTBrandingReady)await window.JETTBrandingReady;
  await document.fonts.ready;await new Promise(resolve=>requestAnimationFrame(resolve));return layout();
 })();
 let frame;addEventListener('resize',()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(layout);});
})();
