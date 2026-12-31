(() => {
 'use strict';
 function stats(rows,team,player,rules={}){
  const s={points:0,twoMade:0,twoAttempts:0,threeMade:0,threeAttempts:0,freeMade:0,freeAttempts:0,assists:0,steals:0,blocks:0,rebounds:0,fouls:0,turnovers:0};
  for(const r of rows){if(r[0]!==team)continue;const actor=r[1]===player,kind=r[3],made=['进球','命中'].includes(r[4]);
   if(actor&&['2分球出手','3分球出手','罚球出手','罚球'].includes(kind)){const key=kind==='2分球出手'?'two':kind==='3分球出手'?'three':'free',value=key==='two'?2:key==='three'?3:1;s[key+'Attempts']++;if(made){s[key+'Made']++;s.points+=value;}}
   if(actor){const key={'助攻':'assists','抢断':'steals','盖帽':'blocks','篮板':'rebounds','犯规':'fouls','失误':'turnovers'}[kind];if(key)s[key]++;}
   if(kind==='助攻'&&r[5]===player&&['2分','3分'].includes(r[4])){const key=r[4]==='2分'?'two':'three';s.points+=key==='two'?2:3;if(rules.assist_counts_field_goal!==false){s[key+'Made']++;s[key+'Attempts']++;}}
  }return s;
 }
 if(typeof module!=='undefined'&&module.exports){module.exports={stats};return;}
 async function ready(){
  const M=window.JETTRecordModel;if(!M||!document.body.classList.contains('personal-system')||window.JETTPersonal)return;
  const t=s=>window.JETTI18n?.translate(s)||s,link=document.createElement('link');link.rel='stylesheet';link.href='/assets/personal.css';document.head.append(link);
  const positions=await fetch('/assets/player-positions.json').then(r=>r.json()).then(c=>c.basketball);
  const container=document.querySelector('.team-container');container.hidden=true;
  const identity=document.createElement('section');identity.id='jettPersonalIdentity';identity.innerHTML='<strong>记录球员</strong><div class="jett-personal-identity-value" data-jett-preserve></div><button type="button" id="jettEditPersonalPlayer">编辑球员信息</button><label class="jett-personal-legacy" hidden>记录球员<select id="jettPersonalPlayerChoice"></select></label>';container.before(identity);
  const panel=document.createElement('section');panel.id='jettPersonalStats';panel.setAttribute('aria-label','个人实时数据');panel.innerHTML='<div class="jett-personal-stats-heading"><span>个人实时数据</span><strong data-jett-preserve></strong><small>命中／出手</small></div><div class="jett-personal-metrics"></div>';document.querySelector('.jett-player-hud').append(panel);
  const metrics=[['points','得分'],['two','2分'],['three','3分'],['free','罚球'],['assists','助攻'],['steals','抢断'],['blocks','盖帽'],['rebounds','篮板'],['fouls','犯规'],['turnovers','失误']];
  for(const [id,label]of metrics){const cell=document.createElement('div');cell.dataset.stat=id;const title=document.createElement('span');title.textContent=label;const value=document.createElement('strong');value.textContent=['two','three','free'].includes(id)?'0/0':'0';cell.append(title,value);panel.querySelector('.jett-personal-metrics').append(cell);}
  const editor=document.createElement('dialog');editor.id='jettPersonalEditor';editor.className='jett-record-dialog';editor.innerHTML='<form><h2>编辑球员信息</h2><div class="jett-record-grid"><label>位置（选填）<select name="position"><option value=""></option></select></label><label>姓名<input name="displayName" required></label><label>号码<input name="number"></label><label>代号<input name="code"></label></div><p class="jett-editor-error" role="status"></p><div class="jett-record-actions"><button type="button">取消</button><button type="submit">确定</button></div></form>';document.body.append(editor);editor.addEventListener('keydown',e=>e.stopPropagation());editor.addEventListener('keyup',e=>e.stopPropagation());editor.querySelector('[type=button]').onclick=()=>editor.close();
  for(const [id,label]of positions.options)editor.querySelector('[name=position]').append(new Option(id+' · '+label,id));
  let index=0,initialised=false,busy=false;
  const selected=()=>M.roster().A?.[index]||M.roster().A?.[0];
  function actor(){const p=selected();if(!p)return;event_team=M.names().A;event_player=p.name;playerButtonSelectedFlag=true;}
  function refresh(){const p=selected();if(!p)return;const label=[p.displayName||p.name,p.number,p.code].filter(Boolean).join(' · ');identity.querySelector('.jett-personal-identity-value').textContent=label;panel.querySelector('.jett-personal-stats-heading strong').textContent=p.displayName||p.name;const s=stats(M.events(),M.names().A,p.name);for(const [id]of metrics){const n=['two','three','free'].includes(id)?s[id+'Made']+'/'+s[id+'Attempts']:String(s[id]),value=panel.querySelector('[data-stat='+id+'] strong');if(value.textContent!==n)value.textContent=n;}window.JETTI18n?.setNames([p.name,p.displayName||'']);}
  function initialize(){if(initialised||!gameID)return;initialised=true;const roster=M.roster().A||[];if(!roster.length){const known=[...new Set(M.events().filter(r=>r[0]===M.names().A&&r[1]&&r[3]!=='换人').map(r=>r[1]))];const name=known.length===1?known[0]:'个人球员';M.savePlayer('A',null,{displayName:name,number:'',code:''});}const meta=JSON.parse(localStorage.getItem(gameID+'_meta')||'{}');index=Math.max(0,M.roster().A.findIndex(p=>p.name===meta.personalPlayer));
   const all=M.roster().A;if(all.length>1){const wrap=identity.querySelector('.jett-personal-legacy'),choice=document.getElementById('jettPersonalPlayerChoice');wrap.hidden=false;for(const [i,p]of all.entries()){const o=document.createElement('option');o.value=i;o.textContent=p.displayName||p.name;o.setAttribute('data-preserve','');choice.append(o);}choice.value=index;choice.onchange=()=>{index=Number(choice.value);const latest=JSON.parse(localStorage.getItem(gameID+'_meta')||'{}');latest.personalPlayer=selected().name;localStorage.setItem(gameID+'_meta',JSON.stringify(latest));initCenteredButtons();refresh();saveDataToLocalStorage();};}
   rostersConfirmed=true;loadedGameFlag=true;actor();refresh();saveDataToLocalStorage();
  }
  const oldInit=initCenteredButtons;initCenteredButtons=function(){const r=oldInit.apply(this,arguments);actor();refresh();return r;};
  const oldScores=calculateAndDisplayScores;calculateAndDisplayScores=function(){const r=oldScores.apply(this,arguments);refresh();return r;};
  identity.querySelector('button').onclick=()=>{const p=normalizePlayerRecord(selected());for(const k of ['position','displayName','number','code'])editor.querySelector('[name='+k+']').value=p[k]||'';editor.querySelector('.jett-editor-error').textContent='';editor.showModal();editor.querySelector('input').focus();};
  editor.querySelector('form').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const submit=editor.querySelector('[type=submit]');submit.disabled=true;try{const fields=editor.querySelector('form').elements;M.savePlayer('A',index,{displayName:fields.displayName.value,number:fields.number.value,code:fields.code.value,position:fields.position.value});const meta=JSON.parse(localStorage.getItem(gameID+'_meta')||'{}');meta.personalPlayer=selected().name;localStorage.setItem(gameID+'_meta',JSON.stringify(meta));await window.JETTDesktopBridge.sync(false);actor();refresh();editor.close();}catch(error){editor.querySelector('.jett-editor-error').textContent=t(error.message);}finally{busy=false;submit.disabled=false;}};
  document.addEventListener('jett:events',refresh);document.addEventListener('jett:settings',refresh);window.addEventListener('load',initialize,{once:true});if(document.readyState==='complete')initialize();
  window.JETTPersonal={stats,refresh,get player(){return selected();}};
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
