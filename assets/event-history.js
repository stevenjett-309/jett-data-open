(() => {
 'use strict';
 function ready(){
  const M=window.JETTRecordModel,fold=document.getElementById('jettEventList');
  if(!M||!fold||window.JETTEventHistory)return;
  const gameId=new URLSearchParams(location.search).get('gameID')||M.gameId(),key=gameId+'_deletedEvents';
  let history=[];try{history=JSON.parse(localStorage.getItem(key)||'[]').filter(v=>Array.isArray(v.row)&&v.row.length===7);}catch{}
  const t=s=>window.JETTI18n?.translate(s)||s,summary=fold.querySelector('summary');
  const title=document.createElement('span');title.id='jettEventCount';title.textContent=summary.textContent;summary.replaceChildren(title);
  const undo=document.createElement('button');undo.type='button';undo.id='jettUndoDelete';summary.append(undo);for(const kind of ['keydown','keyup'])undo.addEventListener(kind,e=>e.stopPropagation());
  const dialog=document.createElement('dialog');dialog.id='jettDeletedEvents';dialog.className='jett-record-dialog';
  dialog.innerHTML='<h2>恢复误删事件</h2><p>恢复后会同步更新比分、个人数据、投篮点及原有时间校准。已恢复的事件不会重复添加。</p><div class="jett-deleted-rows"></div><div class="jett-record-actions"><button type="button">关闭</button></div><p class="jett-editor-error" role="status"></p>';
  document.body.append(dialog);dialog.querySelector('.jett-record-actions button').onclick=()=>dialog.close();
  for(const kind of ['keydown','keyup'])dialog.addEventListener(kind,e=>e.stopPropagation());
  function paint(){undo.textContent=t('误删恢复')+' · '+history.length;undo.disabled=!history.length;undo.title=t('查看并恢复已删除事件');}
  function save(){localStorage.setItem(key,JSON.stringify(history));paint();}
  const clone=v=>JSON.parse(JSON.stringify(v)),same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function render(){
   const list=dialog.querySelector('.jett-deleted-rows');list.replaceChildren();
   if(!history.length){list.textContent=t('没有待恢复的事件。');return;}
   for(const entry of [...history].reverse()){
    const row=document.createElement('div');row.className='jett-deleted-row';
    const info=document.createElement('span');info.textContent=[entry.row[2],entry.row[0],entry.row[1],entry.row[3],entry.row[4]].filter(Boolean).join(' · ');info.setAttribute('data-jett-preserve','');
    const restore=document.createElement('button');restore.type='button';restore.textContent=t('恢复此事件');restore.onclick=async()=>{
     restore.disabled=true;try{
      const at=history.findIndex(v=>v.id===entry.id);if(at<0)return;
      const events=M.events(),clockEvents=window.JETTGameClock?.snapshot()?.events||[];let index=entry.after_id?clockEvents.findIndex(e=>e.id===entry.after_id):-1;
      if(index<0&&entry.before_id){const before=clockEvents.findIndex(e=>e.id===entry.before_id);if(before>=0)index=before+1;}
      if(index<0&&entry.after){const choices=events.map((r,i)=>same(r,entry.after)?i:-1).filter(i=>i>=0);choices.sort((a,b)=>Math.abs(a-entry.index)-Math.abs(b-entry.index));index=choices[0]??-1;}
      if(index<0&&entry.before){const before=events.map((r,i)=>same(r,entry.before)?i:-1).filter(i=>i>=0);before.sort((a,b)=>Math.abs(a-(entry.index-1))-Math.abs(b-(entry.index-1)));if(before.length)index=before[0]+1;}
      if(index<0)index=Math.min(entry.index,events.length);
      // Remove the trash entry before refresh triggers project persistence.
      history.splice(at,1);save();
      try{M.restoreEvent(index,entry.row,entry.clock);}catch(error){history.splice(at,0,entry);save();throw error;}
      render();await window.JETTDesktopBridge.sync(false);
     }catch(error){dialog.querySelector('.jett-editor-error').textContent=t(error.message);}finally{restore.disabled=false;}
    };
    row.append(info,restore);list.append(row);
   }
  }
  undo.onclick=e=>{e.preventDefault();e.stopPropagation();render();dialog.querySelector('.jett-editor-error').textContent='';dialog.showModal();};
  const nativeDelete=deleteEvent;
  deleteEvent=function(control){
   const row=control.closest('tr'),index=Number(row?.dataset.eventIndex),events=M.events(),values=events[index];
   if(!row||!Number.isInteger(index)||!values)return nativeDelete.apply(this,arguments);
   const entry={id:crypto.randomUUID(),row:values.slice(),index,before:events[index-1]?.slice()||null,after:events[index+1]?.slice()||null,deleted_at:new Date().toISOString(),clock:window.JETTGameClock?.enabled()?clone(window.JETTGameClock.prepareUpdate(index,values)):null};
   const clockEvents=window.JETTGameClock?.snapshot()?.events||[];entry.before_id=clockEvents[index-1]?.id;entry.after_id=clockEvents[index+1]?.id;
   history.push(entry);save();
   try{return nativeDelete.apply(this,arguments);}catch(error){history=history.filter(v=>v.id!==entry.id);save();throw error;}
  };
  window.JETTEventHistory={snapshot:()=>clone(history)};paint();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
