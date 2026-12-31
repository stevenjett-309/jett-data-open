(() => {
 'use strict';
 const d=JSON.parse(document.getElementById('page-data').textContent),team=d.cover_type==='team',p=team?(d.team||{}):(d.player||{}),profiles=d.rating_profiles||{};
 const t=s=>window.JETTI18n?.translate(s)||s,esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const key=x=>String(x['球队名']||'')+'::'+String(x['球员名']||'');
 let profile=profiles[key(p)];
 if(team){
  const members=(d.players||[]).filter(x=>x['球队名']===p['球队名']).map(x=>profiles[key(x)]).filter(x=>x?.metrics?.status==='ok');
  profile={metrics:{rating:members.length?members.reduce((s,x)=>s+x.metrics.rating,0)/members.length:null},axes:[]};
  if(members.length)profile.axes=(members[0].axes||[]).map((axis,i)=>{const valid=members.map(m=>m.axes[i]?.index).filter(n=>n!==null&&n!==undefined);return {...axis,index:valid.length?Math.round(valid.reduce((a,b)=>a+b,0)/valid.length):null}});
 }
 const m=profile?.metrics||{},axes=profile?.axes||[];
 document.getElementById('rating-number').textContent=Number.isFinite(m.rating)?m.rating.toFixed(1):'—';
 document.getElementById('rating-note').textContent=t(team?'球员评分均值':'综合表现 · 10分制')+(m.small_sample?' · '+t('样本较少'):'');
 const advancedRows=team?null:[['EFF','效率值','累计效率',m.eff===undefined?'—':String(m.eff)],['eFG','终结效率','eFG%',m.efg==null?'—':(m.efg*100).toFixed(1)+'%'],['TOV','失误占比','TOV%',m.turnover_ratio==null?'—':(m.turnover_ratio*100).toFixed(1)+'%'],['+/−','正负值',m.plus_minus==null?'本场不可确认':'在场比分变化',m.plus_minus==null?'—':(m.plus_minus>0?'+':'')+m.plus_minus]];
 if(advancedRows){
  document.getElementById('performers-title').textContent=t('进阶表现');document.getElementById('performers-subtitle').textContent=t('由本场记录计算');
  document.getElementById('leader-list').innerHTML=advancedRows.map(r=>`<div class="leader-row"><div class="leader-icon">${esc(r[0])}</div><div class="leader-label">${esc(t(r[1]))}</div><div class="leader-name">${esc(t(r[2]))}</div><div class="leader-value">${esc(r[3])}</div></div>`).join('');
 }
 const specs=[['得分','PTS'],['篮板','REB'],['助攻','AST'],['抢断','STL'],['盖帽','BLK'],['失误','TOV']];
 document.getElementById('data-bar').innerHTML=specs.map(([field,abbr])=>`<div class="regular-stat"><div class="regular-label"><b>${esc(t(field))}</b><small>${abbr}</small></div><strong class="regular-number">${p[field]==null||p[field]===''?'—':esc(p[field])}</strong></div>`).join('');
 const labels=['效率','终结','组织','防守事件','球权保护'],cx=100,cy=82,r=43;
 const xy=(i,f)=>[cx+r*f*Math.cos(-Math.PI/2+i*2*Math.PI/5),cy+r*f*Math.sin(-Math.PI/2+i*2*Math.PI/5)];
 const points=f=>Array.from({length:5},(_,i)=>xy(i,f).join(',')).join(' ');
 let svg='<svg id="rating-radar" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 190 182" role="img" aria-label="'+esc(t('多维表现'))+'"><g fill="none" stroke="#c7c9c6" stroke-opacity=".25" stroke-width=".7">';
 for(const f of [.25,.5,.75,1])svg+='<polygon points="'+points(f)+'"/>';
 for(let i=0;i<5;i++)svg+='<path d="M100 82L'+xy(i,1).join(' ')+'"/>';
 svg+='</g>';
 const enough=axes.length===5&&axes.every(a=>a.index!==null&&a.index!==undefined);
 if(enough){const poly=axes.map((a,i)=>xy(i,a.index/100));svg+='<polygon points="'+poly.map(a=>a.join(',')).join(' ')+'" fill="#ff5a1f" fill-opacity=".2" stroke="#ff793f" stroke-width="1.2"/>';for(const[x,y]of poly)svg+=`<circle cx="${x}" cy="${y}" r="1.9" fill="#fff"/>`;}
 const positions=[[100,16,'middle'],[155,66,'start'],[143,146,'middle'],[59,146,'middle'],[44,66,'end']];
 const intl=!['zh','zh-TW','ja','ko'].includes(d.language||'zh');if(intl)document.body.classList.add('cover-international');
 for(let i=0;i<5;i++){const[x,y,anchor]=positions[i];svg+=`<text x="${x}" y="${y}" text-anchor="${anchor}" fill="#d4d6d2" font-size="${intl?8:10}" font-weight="700">${esc(t(labels[i]))}</text><text x="${x}" y="${y+13}" text-anchor="${anchor}" fill="#fff" font-size="11" font-weight="800">${axes[i]?.index??'—'}</text>`;}
 svg+='<text x="100" y="178" text-anchor="middle" fill="#8e969b" font-size="9">'+esc(t(enough?'本场相对指数 · 0–100':'同场样本不足'))+'</text></svg>';
 const graph=document.createElement('div');graph.id='rating-radar-wrap';graph.innerHTML=svg;document.querySelector('.glass-card').append(graph);
})();
