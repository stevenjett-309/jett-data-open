(() => {
 'use strict';
 function ready(){
  const M=window.JETTRecordModel;
  if(!M&&!document.getElementById('desktopPanel'))return;
  const t=s=>window.JETTI18n?.translate(s)||s;
  const el=(tag,text)=>{const n=document.createElement(tag);if(text)n.textContent=t(text);return n;};
  const b=(text,action)=>{const n=el('button',text);n.type='button';n.onclick=action;return n;};
  const dialog=el('dialog');dialog.id='jettMatchFiles';dialog.setAttribute('aria-labelledby','jettFilesTitle');
  dialog.innerHTML='<header><div><h2 id="jettFilesTitle">比赛文件</h2><p class="jett-files-name" data-jett-preserve></p></div><button type="button" aria-label="关闭">关闭</button></header><p class="jett-files-status" role="status"></p><nav aria-label="文件类型"></nav><p class="jett-files-path" data-jett-preserve></p><div class="jett-files-body"></div><footer><button type="button" class="jett-files-download">下载当前文件</button><button type="button" class="jett-files-folder">打开比赛文件夹</button></footer>';
  document.body.append(dialog);
  const style=el('style');style.textContent='#jettMatchFiles{box-sizing:border-box;width:min(960px,94vw);max-height:88vh;padding:26px;border:1px solid #cedae4;border-radius:18px;background:var(--panel,#fff);color:var(--text,#182d3b);font:14px/1.65 -apple-system,"PingFang SC",sans-serif}#jettMatchFiles::backdrop{background:#10243770}#jettMatchFiles header{display:flex;align-items:start;justify-content:space-between;gap:16px}#jettMatchFiles h2{margin:0;font-size:24px}#jettMatchFiles button{font:inherit;padding:8px 14px;border:1px solid #cedae4;background:var(--panel,#fff);color:inherit;border-radius:9px;cursor:pointer}#jettMatchFiles nav,#jettMatchFiles footer{display:flex;gap:8px;flex-wrap:wrap}#jettMatchFiles nav button[aria-selected=true]{background:#eaf4f2;border-color:#0f766e;color:#0f766e}#jettMatchFiles p{margin:8px 0 14px}#jettMatchFiles .jett-files-path{overflow-wrap:anywhere;font-size:12px;color:var(--muted,#647887)}#jettMatchFiles .jett-files-body{min-height:220px;max-height:48vh;overflow:auto;border:1px solid #d8e2e8;border-radius:10px;margin-bottom:16px;padding:14px;background:var(--bg,#f7f9fa)}#jettMatchFiles pre{margin:0;white-space:pre;font:12px/1.75 ui-monospace,monospace;color:inherit}#jettMatchFiles table{border-collapse:collapse;width:100%;font-size:13px}#jettMatchFiles td,#jettMatchFiles th{padding:7px 10px;text-align:left;border-bottom:1px solid #d8e2e8;overflow-wrap:anywhere}#jettMatchFiles .jett-files-name{margin:4px 0 16px;font-weight:600}#jettMatchFiles [hidden]{display:none!important}';document.head.append(style);
  const status=dialog.querySelector('[role=status]'),body=dialog.querySelector('.jett-files-body'),path=dialog.querySelector('.jett-files-path'),download=dialog.querySelector('.jett-files-download');
  let data=null,tab='csv',busy=false,serial=0;
  const titles={csv:'CSV 事件记录',json:'JSON 比赛条件',conditions:'条件核对'};
  for(const [id,text]of Object.entries(titles)){const button=b(text,()=>{tab=id;render();});button.dataset.tab=id;button.setAttribute('role','tab');dialog.querySelector('nav').append(button);}
  function render(){if(!data)return;for(const n of dialog.querySelectorAll('[data-tab]'))n.setAttribute('aria-selected',String(n.dataset.tab===tab));body.replaceChildren();download.hidden=tab==='conditions';path.textContent=tab==='conditions'?data.project:data[tab].path;
   if(tab!=='conditions'){const pre=el('pre');pre.dataset.jettPreserve='';pre.textContent=data[tab].text||t('尚未保存记录。');body.append(pre);return;}
   const c=data.conditions;body.append(el('strong',c.message));
   body.append(el('p',c.origin==='creation'?'对照创建比赛时保存的条件。':c.origin==='existing'?'历史比赛以本次更新后的首次保存为核对基准。':''));
   const game=JSON.parse(data.json.text).game||{},m=data.metadata;
   const values=[['比赛名称',game.match_name],['记录方式',({friendly:'双队对抗',pickup:'多队轮转',personal:'个人记录'})[m.systemType]||game.recording_scope],['比赛节数',game.quarters],['计时方式',game.duration_source==='video'?'录像时长':'设置的比赛时长'],['比赛总时长',game.duration_source==='video'?'随录像记录计算':game.total_time!=null?game.total_time+' 分钟':''],['投篮点位',game.record_shot_points===false?'不记录':'记录']];
   const table=el('table');for(const [k,v]of values){const tr=el('tr');tr.append(el('th',k));const td=el('td');td.dataset.jettPreserve='';td.textContent=v??'—';tr.append(td);table.append(tr);}body.append(table);
   for(const field of c.missing)body.append(el('p','缺少条件：'+field));
   for(const change of c.changes){const p=el('p');p.dataset.jettPreserve='';p.textContent=change.field+'：'+JSON.stringify(change.initial)+' → '+JSON.stringify(change.current);body.append(p);}
   if(data.initial_config){const details=el('details'),summary=el('summary','查看核对基准的完整 JSON'),pre=el('pre');pre.dataset.jettPreserve='';pre.textContent=JSON.stringify(data.initial_config,null,2);details.append(summary,pre);body.append(details);}
  }
  async function request(url,options){if(M)return M.request(url,options);const boot=await(await fetch('/api/bootstrap',{cache:'no-store'})).json();const r=await fetch(url,{...options,headers:{'Content-Type':'application/json','X-JETT-Token':boot.token,...options?.headers}});const result=await r.json();if(!r.ok)throw Error(result.error);return result;}
  async function open(expected=''){
   if(busy)return;busy=true;const seq=++serial;data=null;body.replaceChildren();status.textContent=t('正在读取比赛文件…');download.disabled=true;if(!dialog.open)dialog.showModal();
   try{if(M){await M.project();if(!M.isReady())throw Error('记录页面尚未载入，请稍后再试。');await window.JETTDesktopBridge.sync(false);}
    const result=await request('/api/project/files'+(expected?'?project='+encodeURIComponent(expected):''),{cache:'no-store'});if(seq!==serial)return;data=result;dialog.querySelector('.jett-files-name').textContent=result.name;status.textContent=t(result.draft?'显示当前保存的草稿；完成记录后写入正式 CSV 和 JSON。':'CSV 和 JSON 已保存在本场比赛文件夹。');render();download.disabled=false;
   }catch(e){status.textContent=t(e.message);}finally{busy=false;}
  }
  dialog.querySelector('header button').onclick=()=>dialog.close();
  dialog.querySelector('.jett-files-folder').onclick=async()=>{try{if(!data)return;await request('/api/open',{method:'POST',body:JSON.stringify({target:'project',project:data.project})});}catch(e){status.textContent=t(e.message);}};
  download.onclick=async()=>{
   if(!data||!data[tab])return;download.disabled=true;
   try{const result=await request('/api/project/files/export',{method:'POST',body:JSON.stringify({project:data.project,kind:tab})});
    if(!result.cancelled){status.textContent=t('已另存：')+result.path;status.dataset.jettPreserve='';}
   }catch(e){status.textContent=t(e.message);}finally{download.disabled=false;}
  };
  dialog.addEventListener('keydown',e=>e.stopPropagation());dialog.addEventListener('keyup',e=>e.stopPropagation());
  if(M){const entry=b('比赛文件',()=>open());entry.id='jettMatchFilesButton';document.getElementById('jettDesktopFinish')?.before(entry);}
  const preview=document.getElementById('jettPreviewRefresh');if(preview){const entry=b('比赛文件',()=>open());entry.id='jettPreviewFiles';preview.before(entry);}
  window.JETTMatchFiles={open};
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
