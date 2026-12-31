(() => {
 'use strict';
 function ready(){
  const M=window.JETTRecordModel,video=document.getElementById('videoPlayer');
  if(!M||!video||M.metadata().systemType==='personal'||window.JETTGameClock?.enabled())return;
  let changes=null,initial=null,scheduled=false;
  const parse=s=>{const p=String(s).match(/^(\d+)\s*-\s*(\d+)\s*:\s*(\d+)$/);return p?{period:Number(p[1]),seconds:Number(p[2])*60+Number(p[3])}:null;};
  function build(){
   initial={};changes=[];
   const names=M.names(),roster=M.roster();
   for(const [i,row]of M.events().entries()){
    if(row[3]!=='换人')continue;const at=parse(row[2]);if(!at)continue;
    if(!row[1]&&row[5]&&at.period===1&&at.seconds===0){(initial[row[0]]||=[]).push(row[5]);continue;}
    if(row[1]&&row[5]){let target;try{target=M.target(i);}catch{continue;}changes.push({row,target,i});}
   }
   for(const [key,name]of Object.entries(names)){
    if(!initial[name])continue;initial[name]=[...new Set(initial[name])].slice(0,Math.min(5,(roster[key]||[]).length));
   }
   changes.sort((a,b)=>a.target.period-b.target.period||a.target.start-b.target.start||a.i-b.i);
  }
  function replay(){scheduled=false;if(!M.isReady()||!video.currentSrc)return;if(!changes)build();
   const frame=M.clock(),active=Object.fromEntries(Object.entries(initial).map(([t,n])=>[t,new Set(n)]));
   for(const {row,target}of changes){
    if(target.period>frame.period||target.period===frame.period&&(target.video!==frame.video||target.start>frame.start+.001))continue;
    const own=active[row[0]];if(!own||!own.has(row[1])||own.has(row[5]))continue;own.delete(row[1]);own.add(row[5]);
   }
   const names=M.names(),roster=M.roster(),lineups={};
   for(const [key,name]of Object.entries(names)){
    const list=roster[key]||[],own=active[name],count=Math.min(5,list.length);
    if(!count||!own||own.size!==count||[...own].some(n=>!list.some(p=>p.name===n)))continue;
    if(list.slice(0,count).some(p=>!own.has(p.name)))lineups[name]=[...own];
   }
   if(Object.keys(lineups).length)M.setClockLineup(lineups);
  }
  function schedule(){if(scheduled)return;scheduled=true;requestAnimationFrame(replay);}
  for(const kind of ['timeupdate','seeked','loadedmetadata'])video.addEventListener(kind,schedule);
  for(const kind of ['jett:events','jett:period'])document.addEventListener(kind,()=>{changes=null;schedule();});
  window.addEventListener('load',schedule,{once:true});schedule();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
