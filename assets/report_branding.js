(() => {
 'use strict';
 const d=JSON.parse(document.getElementById('page-data').textContent),logos=d.team_branding||{};
 window.JETTBrandingReady=(async()=>{
  await document.fonts.ready;
  const kind=d.cover_type?'cover':(document.getElementById('match-team')?'player':document.getElementById('run-team-name')?'team':'match');
  const textBoxes=()=>{const boxes=[],walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;while(n=walker.nextNode()){if(!n.textContent.trim()||n.parentElement.closest('script,style,svg'))continue;const range=document.createRange();range.selectNodeContents(n);for(const r of range.getClientRects())if(r.width&&r.height)boxes.push(r);}return boxes;};
  const boxes=textBoxes(),placed=[];
  const overlap=(a,b)=>a.x<b.x+b.width+5&&a.x+a.width>b.x-5&&a.y<b.y+b.height+4&&a.y+a.height>b.y-4;
  async function place(name,region,candidates,maxSize){
   if(!logos[name]||!region)return;
   const r=region.getBoundingClientRect();
   for(const size of [maxSize,Math.min(48,maxSize),32,24])for(const candidate of candidates){
    const[x,y]=candidate(r,size),rect={x,y,width:size,height:size};
    if(x<r.left||y<r.top||x+size>r.right||y+size>r.bottom||boxes.some(b=>overlap(rect,b))||placed.some(b=>overlap(rect,b)))continue;
    const image=new Image();image.src=logos[name];image.alt=name;image.className='jett-output-team-logo';image.dataset.team=name;
    image.style.cssText=`position:fixed;left:${x}px;top:${y}px;width:${size}px;height:${size}px;object-fit:contain;z-index:20;pointer-events:none`;
    document.body.append(image);placed.push(rect);await image.decode().catch(()=>{});return;
   }
  }
  if(kind==='player'){
   const e=document.getElementById('match-team'),name=d.player?.['球队名'],r=e?.getBoundingClientRect(),parent=e?.parentElement?.parentElement;
   if(e&&logos[name]){
    const region=parent;
    await place(name,region,[(box,s)=>[r.right+12,r.y+(r.height-s)/2]],30);
   }
  }else if(kind==='cover'){
   const e=document.querySelector('.brand-row'),name=(d.player||d.team||{})['球队名'];
   await place(name,e,[(r,s)=>[r.right-s-16,r.y+(r.height-s)/2]],64);
  }else if(kind==='team'){
   const e=document.querySelector('body.run .run-team-identity');
   if(e)await place(d.team?.['球队名'],e,[(r,s)=>[r.right-s-28,r.y+(r.height-s)/2]],72);
   else{
    await place(d.team?.['球队名'],document.querySelector('.team-card.primary'),[(r,s)=>[r.right-s-20,r.top+16]],64);
    await place(d.opponent_team?.['球队名'],document.querySelector('.team-card.opponent'),[(r,s)=>[r.right-s-20,r.top+16]],64);
   }
  }else{
   const cards=[...document.querySelectorAll('.run-team-card')];
   if(cards.length)for(let i=0;i<cards.length;i++)await place(d.teams?.[i]?.['球队名'],cards[i],[(r,s)=>[r.right-s-34,r.top+22]],60);
   else for(let i=0;i<2;i++)await place(d.teams?.[i]?.['球队名'],document.querySelectorAll('.team-card')[i],[(r,s)=>[r.right-s-20,r.top+16]],60);
  }
 })();
})();
