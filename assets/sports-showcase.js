(() => {
 'use strict';
 const d=window.JETTSportShowcaseData,c=d.config,a=d.report,sport=c.sport,$=id=>document.getElementById(id);
 const profiles={football:{en:'FOOTBALL',title:'足球比赛报告',map:'射门分布',note:'每队单独展示 · 统一朝右为分析视角，非整场真实方向',composition:'射门结果',parts:[['goals','进球'],['shot_on','射正未进'],['shot_off','射偏'],['shot_blocked','射门被挡']],metrics:['shots','on_target','goals','assists','tackle','save'],table:['goals','assists','shots','on_target','tackle','save'],trend:'进球进程'},volleyball:{en:'VOLLEYBALL',title:'排球比赛报告',map:'落点与动作位置',note:'进攻方视角 · 区分落点与动作位置',composition:'直接得分构成',parts:[['attack','扣球得分'],['block','拦网得分'],['ace','发球得分'],['point','其他回合得分']],metrics:['attack','block','ace','dig','error'],table:['points','attack','block','ace','dig','error'],trend:'逐局比分'},badminton:{en:'BADMINTON',title:'羽毛球比赛报告',map:'回合终结落点',note:'击球方视角 · 标记为回合终结落点',composition:'得分方式',parts:[['smash','杀球得分'],['net','网前得分'],['ace','发球得分'],['point','其他回合得分']],metrics:['points','smash','net','ace','error'],table:['points','smash','net','ace','error'],trend:'逐局比分'},tabletennis:{en:'TABLE TENNIS',title:'乒乓球比赛报告',map:'回合终结落点',note:'击球方视角 · 台面落点及出界位置',composition:'得分方式',parts:[['attack','进攻得分'],['ace','发球得分'],['point','其他回合得分']],metrics:['points','attack','ace','error'],table:['points','attack','ace','error'],trend:'逐局比分'},tennis:{en:'TENNIS',title:'网球比赛报告',map:'回合终结落点',note:'击球方视角 · 显示单打线与双打线',composition:'直接得分与失误',parts:[['winner','制胜分'],['ace','ACE'],['double_fault','双误'],['unforced_error','非受迫失误']],metrics:['winner','ace','double_fault','unforced_error','forced_error'],table:['points','winner','ace','double_fault','unforced_error','forced_error'],trend:'逐盘局分'}};
 $('report').dataset.sport=sport;
 const p=profiles[sport],E=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
 const ns='http://www.w3.org/2000/svg',S=(tag,attr={})=>{const e=document.createElementNS(ns,tag);for(const[k,v]of Object.entries(attr))e.setAttribute(k,String(v));return e;};
 const metric=key=>a.metrics.find(m=>m[0]===key)?.[1]||key;
 $('brand').src=d.logo_uri;$('sportEn').textContent=p.en;$('pageTitle').textContent=p.title;$('matchName').textContent=c.name;$('matchMeta').textContent=[c.date,c.venue].filter(Boolean).join(' · ');
 for(let i=0;i<2;i++){if(i===1){const score=E('div');const n=E('div',undefined,'score-number');n.append(E('span',a.display_score[0]),E('small',':'),E('span',a.display_score[1]));score.append(n,E('div',a.score_unit,'score-unit'));$('score').append(score);}const t=E('div',undefined,'score-team');t.append(E('span',i?'SIDE B':'SIDE A','score-side'),E('span',a.teams[i].name));$('score').append(t);}
 if(a.completed_sets.length){const strip=E('div',undefined,'set-strip');a.completed_sets.forEach((v,i)=>{const chip=E('div',undefined,'set-chip');chip.append(E('span','第'+(i+1)+(sport==='tennis'?'盘':'局')),E('b',v.score.join(' : ')));strip.append(chip);});$('score').append(strip);}
 $('mapTitle').textContent=p.map;
 const locations=a.spatial?.locations||[];
 $('coverage').textContent='已标注 '+locations.length+' 个点';
 try{
  const colors={A:'#315cff',B:'#738091'};
  {const pair=E('div',undefined,'court-pair');for(const team of a.teams){const cell=E('div',undefined,'court-cell');cell.append(E('div',team.name,'court-team'));const map=E('div');map.innerHTML=window.JETTSportCourt.svg(sport,{points:locations.filter(v=>v.side===team.side),label:team.name+' · '+p.map,colors});cell.append(map);pair.append(cell);}$('court').append(pair);}
 }catch(error){$('court').append(E('p',error.message,'error'));throw error;}
 $('mapNote').textContent=p.note+'；点位均为手动示意标注';
 const home=a.teams[0].stats,away=a.teams[1].stats;
 const observed=a.spatial?.teams?.find(t=>t.side===a.teams[0].side)?.metrics||[];
 let picks=observed.slice(0,2).map(m=>({label:m.label,value:m.value===null?'—':String(m.value)+(m.unit==='%'?'%':''),context:m.denominator?' / '+m.denominator+' 次记录':''}));
 if(!picks.length){if(sport==='football')picks=[{label:'射正率',value:home.shots?Math.round((home.on_target||0)/home.shots*100)+'%':'—'},{label:'射门进球率',value:home.shots?Math.round((home.goals||0)/home.shots*100)+'%':'—'}];else picks=[{label:metric(p.metrics[1]),value:home[p.metrics[1]]||0},{label:metric(p.metrics.at(-1)),value:home[p.metrics.at(-1)]||0}];}
 for(const m of picks){const row=E('div',undefined,'insight');row.append(E('span',m.label,'insight-label'));const value=E('strong',m.value);if(m.context)value.append(E('small',m.context));row.append(value);$('insights').append(row);}
 const coverage=E('div',undefined,'insight');coverage.append(E('span','图中点位','insight-label'),E('strong',locations.length));$('insights').append(coverage);
 $('compositionTitle').textContent=a.teams[0].name+' · '+p.composition;
 const compositionCounts=sport==='football'?{...home,goals:d.events.filter(e=>!e.deleted&&e.side===a.teams[0].side&&['goal','penalty_goal'].includes(e.code)).length}:home;
 const compositionMax=Math.max(1,...p.parts.map(([k])=>compositionCounts[k]||0));for(const[key,label]of p.parts){const row=E('div',undefined,'composition-row'),track=E('div',undefined,'track'),bar=E('div',undefined,'bar');bar.style.width=((compositionCounts[key]||0)/compositionMax*100)+'%';track.append(bar);row.append(E('span',label),track,E('b',compositionCounts[key]||0));$('composition').append(row);}
 for(const t of a.teams){const legend=E('span');legend.append(E('i'),E('span',t.name));$('teamLegend').append(legend);}
 for(const key of p.metrics){const x=home[key]||0,y=away[key]||0,max=Math.max(1,x,y),row=E('div',undefined,'compare-row');row.append(E('b',x));const left=E('div',undefined,'track reverse'),right=E('div',undefined,'track right');for(const[track,n]of[[left,x],[right,y]]){const bar=E('div',undefined,'bar');bar.style.width=(n/max*100)+'%';track.append(bar);}row.append(left,E('span',metric(key),'label'),right,E('b',y));$('compare').append(row);}
 $('progressTitle').textContent=p.trend;
 if(sport==='football'){
  $('progressUnit').textContent='横轴：比赛分钟 · 纵轴：进球数';
  const width=1000,height=190,svg=S('svg',{viewBox:'0 0 '+width+' '+height,role:'img','aria-label':'双方进球走势'}),max=Math.max(1,...a.score),minutes=c.rules.periods*c.rules.minutes;
  const scores=[0,0],series=[[[42,150]],[[42,150]]];
  for(const e of d.events){if(e.deleted||!['goal','penalty_goal','own_goal'].includes(e.code))continue;const side=e.code==='own_goal'?1-'AB'.indexOf(e.side):'AB'.indexOf(e.side),x=42+Math.min(minutes,((e.period-1)*c.rules.minutes+(e.clock||0)/60))/minutes*916;
   series[side].push([x,150-scores[side]/max*120]);scores[side]++;series[side].push([x,150-scores[side]/max*120]);}
  for(let i=0;i<=max;i++){const y=150-i/max*120;svg.append(S('line',{x1:42,x2:958,y1:y,y2:y,stroke:'#e4e9ef'}));const text=S('text',{x:25,y:y+4,fill:'#7a8695','font-size':11,'text-anchor':'end'});text.textContent=i;svg.append(text);}
  for(let i=0;i<2;i++){series[i].push([958,150-scores[i]/max*120]);svg.append(S('polyline',{points:series[i].map(v=>v.join(',')).join(' '),fill:'none',stroke:i?'#738091':'#315cff','stroke-width':3}));}
  for(const minute of[0,c.rules.minutes,minutes]){const text=S('text',{x:42+minute/minutes*916,y:178,fill:'#7a8695','font-size':11,'text-anchor':'middle'});text.textContent=minute+'′';svg.append(text);}$('progress').append(svg);
 }else{
  $('progressUnit').textContent=sport==='tennis'?'横轴：盘次 · 纵轴：局数':'横轴：局次 · 纵轴：得分';
  const sets=a.completed_sets,svg=S('svg',{viewBox:'0 0 1000 190',role:'img','aria-label':p.trend}),max=Math.max(1,...sets.flatMap(s=>s.score));
  for(let n=0;n<4;n++){const y=145-n/3*112;svg.append(S('line',{x1:42,x2:970,y1:y,y2:y,stroke:'#e4e9ef'}));const label=S('text',{x:24,y:y+4,fill:'#7a8695','font-size':11,'text-anchor':'end'});label.textContent=Math.round(n/3*max);svg.append(label);}
  sets.forEach((v,i)=>{const x=42+(i+.5)/sets.length*928;v.score.forEach((score,j)=>{const h=score/max*112;svg.append(S('rect',{x:x+(j?-1:-47),y:145-h,width:40,height:h,fill:j?'#738091':'#315cff'}));const text=S('text',{x:x+(j?19:-27),y:135-h,fill:'#263547','font-size':13,'font-weight':700,'text-anchor':'middle'});text.textContent=score;svg.append(text);});const name=S('text',{x:x,y:178,fill:'#7a8695','font-size':11,'text-anchor':'middle'});name.textContent='第'+(i+1)+(sport==='tennis'?'盘':'局');svg.append(name);});$('progress').append(svg);
 }
 const table=E('table');if(a.players.some(p=>p.position))table.className='has-positions';const head=E('thead'),tr=E('tr');for(const text of[...(a.players.some(p=>p.position)?['位置']:[]),'球员','队伍',...p.table.map(k=>k==='points'?'主动得分':metric(k))])tr.append(E('th',text));head.append(tr);table.append(head);const tbody=E('tbody');for(const player of a.players){const row=E('tr');for(const value of[...(a.players.some(p=>p.position)?[player.position||'']:[]),player.name,player.team,...p.table.map(k=>player.stats[k]||0)])row.append(E('td',value));tbody.append(row);}table.append(tbody);$('playerTable').append(table);$('playerNote').textContent=sport==='football'?'统计来自示例事件记录':'对方失误送分计入双方比分，不归给某名球员';
 document.documentElement.dataset.showcaseReady='true';
})();
