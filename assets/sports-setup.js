(() => {
 'use strict';
 const embedded=new URLSearchParams(location.search).get('embed')==='setup'&&window.parent!==window;
 const send=data=>{if(embedded)parent.postMessage(data,location.origin);};
 const t=key=>window.JETTI18n?.translate(key)||key;
 if(embedded){
  document.documentElement.classList.add('sports-setup-embedded');
  const source=getComputedStyle(parent.document.body);
  for(const [key,from] of Object.entries({'--accent':'--jh-accent','--setup-panel':'--panel','--setup-text':'--text','--setup-line':'--jh-line','--setup-soft':'--jh-soft','--setup-muted':'--jh-muted'})){
   const value=source.getPropertyValue(from).trim();if(value)document.documentElement.style.setProperty(key,value);
  }
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();send({type:'jett:sport-close'});}});
 }
 window.JETTSportSetup={
  busy(value){send({type:'jett:sport-busy',busy:value});},
  created(project){if(!embedded)return false;send({type:'jett:sport-created',project});return true;},
  init(){
   if(!embedded)return;
   const $=id=>document.getElementById(id),form=$('createForm');form.noValidate=true;
   const settings=document.createElement('div'),roster=document.createElement('div');settings.id='setupSettings';roster.id='setupRosterStep';
   const sides=$('setupA').parentElement;
   settings.append(form.querySelector('.fields'),$('formatLabel'),$('rulesTitle'),$('ruleFields'),$('ruleHint'));
   roster.append($('teamCountLabel'),sides,$('extraTeams'));
   const submit=form.querySelector('button[type=submit]'),footer=document.createElement('div');footer.className='setup-actions';
   const back=document.createElement('button'),next=document.createElement('button');back.type=next.type='button';back.textContent=t('返回上一步');next.textContent=t('下一步');next.className='primary';back.id='setupBack';next.id='setupNext';
   footer.append(back,next,submit);form.append(settings,roster,footer);
   const steps=document.createElement('ol');steps.className='setup-steps';
   for(const [i,key] of ['记录方式','球员名单','开始记录'].entries()){
    const li=document.createElement('li'),number=document.createElement('b'),text=document.createElement('span');number.textContent=String(i+1);text.textContent=t(key);li.append(number,text);steps.append(li);
   }
   form.before(steps);
   const valid=container=>{for(const input of container.querySelectorAll('input,select,textarea'))if(input.getClientRects().length&&!input.reportValidity())return false;return true;};
   let stage=0;
   function show(value){stage=value;settings.hidden=value!==0;roster.hidden=value!==1;$('modeChoices').hidden=value!==0;$('modeDescription').hidden=value!==0;back.hidden=value===0;next.hidden=value!==0;submit.hidden=value!==1;[...steps.children].forEach((li,i)=>{li.classList.toggle('complete',i<value);if(i===value)li.setAttribute('aria-current','step');else li.removeAttribute('aria-current');});window.scrollTo(0,0);}
   next.onclick=()=>{if(valid(settings)){show(1);roster.querySelector('input:not([hidden])')?.focus();}};
   back.onclick=()=>{show(0);$('matchName').focus();};
   form.addEventListener('submit',e=>{if(stage===0){e.preventDefault();e.stopImmediatePropagation();next.click();}else if(!valid(roster)){e.preventDefault();e.stopImmediatePropagation();}},true);
   show(0);
  }
 };
})();
