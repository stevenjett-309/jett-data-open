(() => {
  'use strict';
  async function ready() {
    const M=window.JETTRecordModel;if(!M||window.JETTRosters||document.body.classList.contains('personal-system'))return;
    const link=document.createElement('link');link.rel='stylesheet';link.href='/assets/rosters.css';document.head.append(link);
    const t=text=>window.JETTI18n?.translate(text)||text;
    const feedback=(text,error=false)=>{const status=document.getElementById('jettRecordFeedback');if(status){status.textContent=t(text);status.dataset.error=String(error);}};
    const positions=await fetch('/assets/player-positions.json').then(r=>r.json()).then(c=>c.basketball);
    const editors=new Map();
    function positionSelect(value=''){const s=document.createElement('select');s.name='position';s.setAttribute('aria-label','位置（选填）');s.append(new Option('', ''));for(const [id,label]of positions.options)s.append(new Option(id+' · '+label,id));if(value&&!positions.options.some(p=>p[0]===value))s.append(new Option(value,value));s.value=value;s.title=positions.hint;return s;}
    const pickup=new URLSearchParams(location.search).get('screen')==='pickup';
    const colours=['#0e877b','#3975c7','#8762bd','#bb7741','#b65783','#467f92'];
    function font(node,size){node.style.setProperty('--jett-base-font',size+'px');}
    function button(text,action){const b=document.createElement('button');b.type='button';b.textContent=text;b.onclick=action;return b;}
    function cancel(key){const draft=editors.get(key);if(!draft)return;editors.delete(key);draft.row.classList.remove('jett-roster-editing');if(draft.index===null)draft.row.remove();else if(draft.row.isConnected){draft.row.replaceChildren(...draft.cells);} }
    function editKey(key,index=null){
      const table=document.getElementById('team'+key+'Table');if(!table||table.closest('.team-section')?.hidden)return;
      cancel(key);
      const original=index===null?null:M.roster()[key]?.[index];if(index!==null&&!original)return;
      const row=index===null?table.insertRow():table.rows[index+1];if(!row)return;
      const oldCells=[...row.children];row.replaceChildren();row.classList.add('jett-roster-editing');
      const inputs={position:positionSelect(original?.position||'')};row.insertCell().append(inputs.position);
      for(const[name,label,value]of [['displayName','姓名',original?normalizePlayerRecord(original).displayName:''],['number','号码',original?normalizePlayerRecord(original).number:''],['code','代号',original?.code||'']]){
        const cell=row.insertCell(),input=document.createElement('input');input.type='text';input.name=name;input.value=value;input.placeholder=label;input.setAttribute('aria-label',label);input.autocomplete='off';if(name==='displayName')input.required=true;cell.append(input);inputs[name]=input;
      }
      row.insertCell().textContent=index===null?'':oldCells[4]?.textContent||'';
      const actions=row.insertCell();
      const abort=()=>{cancel(key);row.classList.remove('jett-roster-editing');feedback('');};
      const save=async()=>{
        if(confirm.disabled)return;
        if(!inputs.displayName.value.trim()){inputs.displayName.setCustomValidity(t('请填写球员姓名。'));inputs.displayName.reportValidity();return;}
        if(original && M.roster()[key]?.[index]!==original){feedback('球员名单已变更，请重新编辑。',true);abort();return;}
        confirm.disabled=true;
        try{
          const values=Object.fromEntries(Object.entries(inputs).map(([name,input])=>[name,input.value]));
          M.savePlayer(key,index,values);editors.delete(key);if(index===null)row.remove();
          await window.JETTDesktopBridge.sync(false);feedback('名单已保存。');
        }catch(error){feedback(error.message,true);}finally{confirm.disabled=false;}
      };
      const confirm=button('确定',save),dismiss=button('取消',abort);confirm.className='jett-roster-confirm';dismiss.className='jett-roster-cancel';actions.append(confirm,dismiss);
      row.addEventListener('keydown',event=>{event.stopPropagation();if(event.key==='Escape'){event.preventDefault();abort();}else if(event.key==='Enter'){event.preventDefault();if(event.target===dismiss)abort();else save();}});
      inputs.displayName.oninput=()=>inputs.displayName.setCustomValidity('');editors.set(key,{row,index,cells:oldCells});inputs.displayName.focus();inputs.displayName.select();
    }
    function dictPosition(value){return positions.options.find(p=>p[0]===value)?.[1]||value;}
    function enhance(){
      for(const[key,name]of Object.entries(M.names())){
        const table=document.getElementById('team'+key+'Table');if(!table)continue;
        const section=table.closest('.team-section');if(!section)continue;
        section.classList.add('jett-roster-card');section.dataset.rosterTeam=key;
        section.style.setProperty('--roster-accent',colours['ABCDEF'.indexOf(key)]);
        const grid=section.closest('.team-container');grid?.classList.add('jett-roster-grid');
        if(document.body.classList.contains('personal-system'))grid?.classList.add('jett-roster-personal');
        let heading=section.querySelector('.jett-roster-heading');
        if(!heading){
          heading=document.createElement('div');heading.className='jett-roster-heading';
          const badge=document.createElement('span');badge.className='jett-roster-badge';badge.textContent=key;
          const identity=document.createElement('div');identity.className='jett-roster-identity';
          const title=section.querySelector('h1');if(title){title.classList.add('jett-roster-title');title.querySelectorAll('br').forEach(br=>br.remove());font(title,22);title.querySelectorAll('label').forEach(label=>font(label,22));identity.append(title);}
          const count=document.createElement('p');count.className='jett-roster-count';identity.append(count);
          heading.append(badge,identity);section.prepend(heading);
          const wrapper=document.createElement('div');wrapper.className='jett-roster-scroll';table.before(wrapper);wrapper.append(table);
        }
        const rotate=document.getElementById('jettRotate'+key);if(rotate&&rotate.parentElement!==heading)heading.append(rotate);
        font(heading.querySelector('.jett-roster-badge'),24);if(rotate)font(rotate,13);
        const players=M.roster()[key]||[],on=Math.min(players.length,pickup?6:5);
        const count=heading.querySelector('.jett-roster-count');
        font(count,13);
        const description=players.length+' '+t('位球员')+' · '+on+' '+t('人在场')+' · '+(players.length-on)+' '+t('人替补');
        if(count.textContent!==description)count.textContent=description;
        table.classList.add('jett-roster-table');
        const header=table.rows[0];if(header&&!header.querySelector('.jett-position-heading')){const cell=document.createElement('th');cell.className='jett-position-heading';cell.textContent='位置';header.prepend(cell);}
        for(const [i,row]of [...table.rows].slice(1).entries()){if(row.classList.contains('jett-roster-editing'))continue;if(!row.querySelector('.jett-position-cell')){const cell=row.insertCell(0);cell.className='jett-position-cell';cell.setAttribute('data-jett-preserve','');const value=players[i]?.position||'';cell.textContent=value;cell.title=dictPosition(value);}}
        for(const cell of table.rows[0]?.cells||[])font(cell,13);
        for(const [index,row]of [...table.rows].slice(1).entries()){
          if(row.classList.contains('jett-roster-editing'))continue;
          row.dataset.rosterStatus=index<on?'on':'bench';
          [...row.cells].forEach((cell,col)=>{font(cell,14);cell.classList.toggle('jett-roster-empty',col>0&&col<4&&!cell.textContent.trim());});
          const state=row.cells[4];if(state){
            let badge=state.querySelector('.jett-roster-status');
            if(!badge){badge=document.createElement('span');badge.className='jett-roster-status';state.replaceChildren(badge);}
            const text=t(index<on?'在场':'替补');if(badge.textContent!==text)badge.textContent=text;font(badge,12);
          }
          const actions=row.cells[5];if(actions){
            for(const b of actions.querySelectorAll('button')){
              font(b,12);const action=(b.getAttribute('onclick')||'').split('(')[0];b.dataset.rosterAction=action;
            }
            // Keep row identity and the existing handlers, only change visual order.
            const deletion=actions.querySelector('[data-roster-action="deletePlayer"]');
            if(deletion&&deletion!==actions.lastElementChild)actions.append(deletion);
          }
        }
        let add=document.getElementById('jettAddPlayer'+key);
        if(!add){add=button('',()=>editKey(key));add.id='jettAddPlayer'+key;add.className='jett-roster-add';add.dataset.team=key;table.after(add);}
        if(add.dataset.teamName!==name){add.dataset.teamName=name;add.replaceChildren();const title=document.createElement('span');title.textContent='新增球员 · ';const team=document.createElement('span');team.textContent=key+'队';add.append(title,team);if(name!=='Team '+key&&name!==key+'队'){const actual=document.createElement('span');actual.textContent=' · '+name;actual.setAttribute('data-jett-preserve','');add.append(actual);}}
      }
    }
    // Capture edit actions by the row's table identity, including names with quotes.
    document.addEventListener('click',event=>{
      const b=event.target.closest('button[onclick^="editPlayer("]');if(!b)return;const row=b.closest('tr'),table=row.closest('table'),key=table.id.match(/^team([ABCDEF])Table$/)?.[1];if(!key)return;
      event.preventDefault();event.stopImmediatePropagation();editKey(key,row.rowIndex-1);
    },true);
    const observer=new MutationObserver(enhance);for(const table of document.querySelectorAll('table[id^="team"][id$="Table"]'))observer.observe(table,{childList:true,subtree:true});
    document.addEventListener('jett:selection',enhance);document.addEventListener('jett:settings',enhance);window.addEventListener('load',enhance,{once:true});enhance();
    window.JETTRosters={edit:(name,index)=>{const key=Object.keys(M.names()).find(key=>M.names()[key]===name);if(key)editKey(key,index);}};
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
