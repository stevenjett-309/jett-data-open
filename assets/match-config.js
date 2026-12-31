(() => {
 'use strict';
 if(typeof buildMatchConfig!=='function')return;
 const native=buildMatchConfig;
 const merge=(a,b)=>{const out={...(a||{})};for(const [k,v]of Object.entries(b||{}))out[k]=v&&typeof v==='object'&&!Array.isArray(v)?merge(out[k],v):v;return out;};
 buildMatchConfig=function(){
  let base={};try{base=JSON.parse(localStorage.getItem(gameID+'_configBase')||'{}');}catch{}
  const generated=native(),config=merge(base,generated);
  // These sections have no editor in the recorder; rebuilding defaults must not
  // overwrite user rules, branding, custom export options or extension fields.
  for(const key of ['rules','brand','output'])config[key]=merge(generated[key],base[key]);
  const m=JSON.parse(localStorage.getItem(gameID+'_meta')||'{}');
  const footage=m.durationSource==='video',oldGame=base.game||{};
  for(const key of ['type','clock_mode','stats_time_basis','video_time_mode'])if(key in oldGame)config.game[key]=oldGame[key];
  const count=Number(oldGame.quarters)||Number(m.matchQuarters),durations=oldGame.period_duration_seconds;
  const oldTotal=Number(oldGame.total_time)||(durations&&typeof durations==='object'?Object.values(durations).reduce((n,v)=>n+Number(v||0),0)/60:Number(durations||oldGame.regular_period_duration_seconds)*count/60);
  if(!footage&&oldTotal>0&&count===Number(m.matchQuarters)&&Math.abs(oldTotal-Number(m.matchDurationMinutes))<.001){
   if('total_time' in oldGame)config.game.total_time=oldGame.total_time;else delete config.game.total_time;
   if('period_duration_seconds' in oldGame)config.game.period_duration_seconds=oldGame.period_duration_seconds;
   else if('regular_period_duration_seconds' in oldGame)delete config.game.period_duration_seconds;
  }
  config.game.duration_source=footage?'video':'configured';
  if(footage){
   config.game.total_time=null;config.game.period_duration_seconds={};config.game.clock_mode='countup';
   const lengths={};for(const row of (window.JETTRecordModel?.events()||[])){
    const p=String(row[2]).match(/^(\d+)\s*-\s*(\d+)\s*:\s*(\d+)$/);
    if(p&&row[3]==='计时结束')lengths[p[1]]=Math.max(lengths[p[1]]||0,Number(p[2])*60+Number(p[3]));
   }
   config.game.recorded_period_seconds=lengths;
  }
  return config;
 };
 const originalExport=exportMatchConfig;
 exportMatchConfig=async function(){
  if(!window.JETTRecordModel?.isReady())return originalExport();
  try{await JETTRecordModel.project();await JETTDesktopBridge.sync(false);
   const files=await JETTRecordModel.request('/api/project/files',{cache:'no-store'});downloadJSON('match_config.json',JSON.parse(files.json.text));
  }catch(error){window.alert(error.message);}
 };
})();
