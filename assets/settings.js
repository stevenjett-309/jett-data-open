(() => {
  'use strict';
  if(window.JETTSettings) return;
  const I=window.JETTI18n;
  const definitions=[
    {id:'clear',label:'清空当前选择',code:'Escape',legacy:27,group:'记录操作'},
    {id:'previous',label:'重新选择上一项',code:'Tab',legacy:9,group:'记录操作'},
    {id:'confirm',label:'确认当前事件',code:'Enter',legacy:13,group:'记录操作'},
    ...Array.from({length:10},(_,i)=>({id:'event'+(i+1),label:'操作 '+(i+1),code:'Digit'+((i+1)%10),legacy:48+(i+1)%10,button:'centeredButton'+(i+1),group:'记录操作'})),
    ...['Q','W','A','S','D'].map((key,i)=>({id:'left'+(i+1),label:'左侧球员 '+(i+1),code:'Key'+key,legacy:key.charCodeAt(0),button:'leftButton'+(i+1),group:'选择球员'})),
    ...['I','O','J','K','L'].map((key,i)=>({id:'right'+(i+1),label:'右侧球员 '+(i+1),code:'Key'+key,legacy:key.charCodeAt(0),button:'rightButton'+(i+1),group:'选择球员'})),
    ...['Q','W','E','A','S','D'].map((key,i)=>({id:'pickup_left'+(i+1),label:'左侧球员 '+(i+1),code:'Key'+key,legacy:key.charCodeAt(0),button:'lButton'+(i+1),group:'选择球员'})),
    ...['U','I','O','J','K','L'].map((key,i)=>({id:'pickup_right'+(i+1),label:'右侧球员 '+(i+1),code:'Key'+key,legacy:key.charCodeAt(0),button:'rButton'+(i+1),group:'选择球员'})),
    {id:'play',label:'播放／暂停',code:'Space',legacy:32,group:'视频操作'},
    {id:'forward',label:'视频快进',code:'ArrowRight',legacy:39,group:'视频操作'},
    {id:'rewind',label:'视频快退',code:'ArrowLeft',legacy:37,group:'视频操作'}
  ];
  const personalMode=new URLSearchParams(location.search).get('screen')==='personal';
  const pickupMode=new URLSearchParams(location.search).get('screen')==='pickup';
  const activeDefinitions=definitions.filter(d=>!(personalMode&&(d.id==='event8'||(/^(left|right)\d+$/.test(d.id)&&d.id!=='left1')))).filter(d=>d.id.startsWith('pickup_')?pickupMode:/^(left|right)\d+$/.test(d.id)?!pickupMode:true);
  const playerDefaults={rotation:0,aspect:'auto',width:100,max_height:720,custom_width:16,custom_height:9,fit:'contain',roster_layout:'inside'};
  const defaults={player:{...playerDefaults},language:'zh',theme:'light',font_scale:1,bindings:Object.fromEntries(definitions.map(d=>[d.id,d.code]))};
  let settings={...defaults,player:{...playerDefaults},bindings:{...defaults.bindings}};
  try {const old=JSON.parse(localStorage.getItem('jett.settings.v1')||'null');if(old)settings={...settings,...old,bindings:{...defaults.bindings,...old.bindings}};}catch{}
  let saved=structuredClone(settings),draft=null,token='',capturing=null,dialog=null;
  const media=matchMedia('(prefers-color-scheme: dark)');
  const fontSelector='h1,h2,h3,h4,p,label,button,input,select,textarea,th,td,span,strong,small,legend,summary,li,output,text,.badge,.desktop-panel-status,.jett-desktop-status,.settings-help,kbd';
  function cacheFonts(root=document) {
    const roots=Array.isArray(root)?root:[root],elements=[...new Set(roots.flatMap(node=>node.nodeType===1&&node.matches(fontSelector)?[node,...node.querySelectorAll(fontSelector)]:Array.from(node.querySelectorAll?.(fontSelector)||[])))];
    const unmarked=elements.filter(el=>!el.hasAttribute('data-jett-font')&&!el.closest('#jettSettingsDialog'));
    if(!unmarked.length)return;
    const ready=document.documentElement.getAttribute('data-jett-settings-ready');
    document.documentElement.removeAttribute('data-jett-settings-ready');
    const sizes=unmarked.map(el=>parseFloat(getComputedStyle(el).fontSize)||14);
    unmarked.forEach((el,i)=>{el.style.setProperty('--jett-base-font',sizes[i]+'px');el.setAttribute('data-jett-font','');});
    if(ready!==null)document.documentElement.setAttribute('data-jett-settings-ready',ready);
  }
  function keyLabel(code){return code?code.replace(/^Key|^Digit/,'').replace('ArrowLeft','←').replace('ArrowRight','→').replace('ArrowUp','↑').replace('ArrowDown','↓'):I.translate('未绑定');}
  function hints(){for(const d of activeDefinitions){const id=d.button||'';const el=document.getElementById(id)||document.getElementById(id.replace('leftButton','lButton').replace('rightButton','rButton'));if(el)el.setAttribute('data-letter',keyLabel(settings.bindings[d.id]));}if(document.getElementById("showTeamF"))window.JETTPickup?.syncHints();}
  function apply(value){
    settings={...defaults,...value,player:{...playerDefaults,...value.player},bindings:{...defaults.bindings,...value.bindings}};
    document.documentElement.dataset.jettTheme=settings.theme==='system'?(media.matches?'dark':'light'):settings.theme;
    document.documentElement.style.setProperty('--jett-font-scale',String(settings.font_scale));
    window.JETTVisualStyles.apply(settings);
    cacheFonts();document.documentElement.dataset.jettSettingsReady='true';
    const names=[];
    for(let index=0;index<localStorage.length;index++){
      const key=localStorage.key(index)||'';
      if(!/_players[ABCDEF]$/.test(key))continue;
      try{for(const player of JSON.parse(localStorage.getItem(key)||'[]'))if(player.name)names.push(player.name);}catch{}
    }
    I.setNames(names);
    I.applyLanguage(settings.language);hints();
    window.JETTPlayer?.applyDisplay(settings.player);
    document.dispatchEvent(new Event("jett:settings"));
    try{window.webkit?.messageHandlers?.jettPreferences?.postMessage({language:settings.language,theme:document.documentElement.dataset.jettTheme,font_scale:settings.font_scale});}catch{}
  }
  function keyCode(event){
    if(event.ctrlKey||event.metaKey||(event.altKey&&event.code!=='AltLeft'&&event.code!=='AltRight'))return -1;
    const binding=activeDefinitions.find(d=>settings.bindings[d.id]===event.code);
    if(binding && document.querySelector('.jett-player-stage[data-entry-hidden="true"]') && binding.group!=='视频操作')return -1;
    if(binding)return binding.legacy;
    if(personalMode && (/^Key[QWASDIOJKL]$/.test(event.code)||event.code==='Digit8'))return -1;
    return activeDefinitions.some(d=>d.legacy===event.keyCode)?-1:event.keyCode;
  }
  async function api(path,options={}){
    const response=await fetch(path,{...options,headers:{'Content-Type':'application/json','X-JETT-Token':token,...options.headers}});
    const result=await response.json();if(!response.ok)throw new Error(result.error||String(response.status));return result;
  }
  function message(text,error=false){const node=document.getElementById('jettSettingsMessage');node.textContent=text;node.classList.toggle('error',error);}
  function rebuildBindings(){
    const body=document.getElementById('jettBindingsBody');body.replaceChildren();let group='';
    for(const d of activeDefinitions){
      if(window.JETTRecordModel && d.id.startsWith('event') && !document.getElementById(d.button))continue;
      if(d.group!==group){group=d.group;const tr=document.createElement('tr');tr.className='group-title';const td=document.createElement('td');td.colSpan=3;td.textContent=group;tr.append(td);body.append(tr);}
      const tr=document.createElement('tr'),name=document.createElement('td'),key=document.createElement('td'),clear=document.createElement('td');
      const target=document.getElementById(d.button||'');
      const original=target?Array.from(target.childNodes).filter(n=>n.nodeType===3).map(n=>I.sourceText?.(n)||n.nodeValue).join('').trim():'';
      name.textContent=original && !/^(pickup_)?(left|right)/.test(d.id)?original:d.label;
      const button=document.createElement('button');button.type='button';button.className='binding-key';button.dataset.binding=d.id;button.textContent=keyLabel(draft.bindings[d.id]);button.onclick=()=>{capturing=d.id;message('正在等待按键…');button.textContent='正在等待按键…';};
      const remove=document.createElement('button');remove.type='button';remove.textContent='清除';remove.onclick=()=>{draft.bindings[d.id]='';capturing=null;rebuildBindings();message('');};
      key.append(button);clear.append(remove);tr.append(name,key,clear);body.append(tr);
    }
    I.applyLanguage(settings.language);
  }
  function playerControls(){for(const key of Object.keys(playerDefaults)){const el=document.getElementById('jettPlayer_'+key);el.setCustomValidity('');el.value=draft.player[key];}document.getElementById('jettPlayerCustom').hidden=draft.player.aspect!=='custom';}
  function controls(){window.JETTVisualStyles.controls(draft);document.getElementById('jettLanguage').value=draft.language;document.getElementById('jettTheme').value=draft.theme;document.getElementById('jettFontSize').value=draft.font_scale*100;document.getElementById('jettFontSizeValue').textContent=Math.round(draft.font_scale*100)+'%';rebuildBindings();playerControls();}
  const categories=[
    ['Appearance','外观','<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor"/>'],
    ['Charts','数据图片','<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M7.5 16v-3m4.5 3V8m4.5 8v-6"/>'],
    ['Player','播放器设置','<rect x="2" y="4" width="20" height="16" rx="4"/><path d="m10 9 5 3-5 3Z"/>'],
    ['Controls','操作设置','<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.3M10 9h.3M14 9h.3M18 9h.3M6 12h.3M10 12h.3M14 12h.3M18 12h.3M9 15h6"/>']
  ];
  function showPanel(name){
    if(capturing){capturing=null;rebuildBindings();message('');}
    for(const tab of dialog.querySelectorAll('[role=tab]')){
      const selected=tab.dataset.panel===name;
      tab.setAttribute('aria-selected',String(selected));
      tab.tabIndex=selected?0:-1;
      document.getElementById(tab.getAttribute('aria-controls')).hidden=!selected;
    }
  }
  function open(){draft=structuredClone(saved);draft.player={...playerDefaults,...draft.player};capturing=null;controls();message('');showPanel('Appearance');dialog.showModal();}
  function cancel(){capturing=null;apply(saved);dialog.close();}
  async function save(){
    const button=document.getElementById('jettSaveSettings');
    for(const key of Object.keys(playerDefaults)){
      const el=document.getElementById('jettPlayer_'+key);
      if(el.closest('#jettPlayerCustom[hidden]'))continue;
      if(!el.checkValidity()){
        showPanel('Player');
        el.reportValidity();
        return;
      }
    }
    button.disabled=true;
    try{const result=await api('/api/settings',{method:'POST',body:JSON.stringify(draft)});saved=structuredClone(result);localStorage.setItem('jett.settings.v1',JSON.stringify(saved));apply(saved);capturing=null;dialog.close();}
    catch(error){message('设置保存失败：'+error.message,true);}finally{button.disabled=false;}
  }
  function ready(){
    const link=document.createElement('link');link.rel='stylesheet';link.href='/assets/settings.css';document.head.append(link);
    const button=document.createElement('button');button.id='jettSettingsButton';button.type='button';button.textContent='⚙ 设置';button.setAttribute('aria-label','设置');button.onclick=open;
    const actions=document.getElementById('jettDesktopActions'),home=document.getElementById('jettHomeHeader');
    if(actions){button.title='设置';actions.append(button);}
    else if(home)home.append(button);
    else document.body.prepend(button);
    dialog=document.createElement('dialog');
    dialog.id='jettSettingsDialog';
    dialog.setAttribute('aria-labelledby','jettSettingsTitle');
    dialog.innerHTML=`
      <div class="settings-sidebar">
        <h2 id="jettSettingsTitle">设置</h2>
        <div role="tablist" aria-labelledby="jettSettingsTitle" aria-orientation="vertical">
          ${categories.map(([name,label,icon])=>`
            <button type="button" role="tab" data-panel="${name}" id="tab${name}" aria-controls="settings${name}" ${name==='Appearance'?'autofocus':''}>
              <svg viewBox="0 0 24 24" aria-hidden="true">${icon}</svg><span>${label}</span>
            </button>`).join('')}
        </div>
      </div>
      <div id="settingsAppearance" role="tabpanel" aria-labelledby="tabAppearance">
        <div class="settings-grid">
            <div><label for="jettLanguage" title="语言同时用于界面、事件文件、表格、图片和集锦名称。球员和球队的实际名称保持原文。">选择语言</label><select id="jettLanguage">${Object.entries(window.JETT_LANGUAGE_CONFIG).map(([code,config])=>`<option value="${code}" data-preserve>${config.label}</option>`).join('')}</select></div>
          <div><label for="jettTheme">外观</label><select id="jettTheme"><option value="light">浅色模式</option><option value="dark">深色模式</option><option value="system">跟随系统</option></select></div>
          <div class="font-control">
            <label for="jettFontSize">页面字体大小 <output id="jettFontSizeValue" for="jettFontSize">100%</output></label>
            <input id="jettFontSize" type="range" min="85" max="130" step="5" value="100">
          </div>
        </div>
      </div>
      <div id="settingsCharts" role="tabpanel" aria-labelledby="tabCharts" hidden></div>
      <div id="settingsPlayer" role="tabpanel" aria-labelledby="tabPlayer" hidden>
        <div class="settings-heading">
          <h3>播放器设置</h3>
          <button type="button" id="jettResetPlayer" class="settings-reset">恢复默认播放器</button>
        </div>
        <div class="settings-grid">
            <div><label for="jettPlayer_rotation">画面方向</label><select id="jettPlayer_rotation"><option value="0">原始方向</option><option value="90">顺时针 90°</option><option value="180">旋转 180°</option><option value="270">逆时针 90°</option></select></div>
          <div><label for="jettPlayer_aspect">画面比例</label><select id="jettPlayer_aspect"><option value="auto">适应原始比例</option><option value="16:9">16:9</option><option value="4:3">4:3</option><option value="2.35:1">2.35:1</option><option value="2:1">2:1</option><option value="1.85:1">1.85:1</option><option value="9:16">9:16</option><option value="3:4">3:4</option><option value="1:1">1:1</option><option value="custom">自定义比例</option></select></div>
          <div><label for="jettPlayer_width">播放器宽度（%）</label><input id="jettPlayer_width" type="number" min="40" max="100" step="5"></div>
          <div><label for="jettPlayer_max_height">播放器最大高度（像素）</label><input id="jettPlayer_max_height" type="number" min="240" max="1200" step="20"></div>
          <div id="jettPlayerCustom" class="settings-grid"><div><label for="jettPlayer_custom_width">自定义比例宽</label><input id="jettPlayer_custom_width" type="number" min="0.1" max="100" step="0.1"></div><div><label for="jettPlayer_custom_height">自定义比例高</label><input id="jettPlayer_custom_height" type="number" min="0.1" max="100" step="0.1"></div></div>
          <div><label for="jettPlayer_fit">显示方式</label><select id="jettPlayer_fit"><option value="contain">完整显示</option><option value="cover">填满裁切</option><option value="fill">拉伸填满</option></select></div>
        </div>
        <p class="settings-help">仅调整播放器显示，不修改原视频或导出数据。混拍视频可随时切换方向和比例。</p>
      </div>
      <div id="settingsControls" role="tabpanel" aria-labelledby="tabControls" hidden>
        <div class="settings-layout"><label for="jettPlayer_roster_layout" title="布局即时预览，保存后下次打开沿用。">球员按钮布局</label><select id="jettPlayer_roster_layout"><option value="inside">播放器内（原来排列）</option><option value="outside">播放器外左右两侧（竖排）</option></select></div>
        <div class="settings-heading">
          <h3 title="快捷键设置在个人、友谊赛和球局记录页面共用。输入文字时不触发记录快捷键。">快捷键</h3>
          <button type="button" id="jettResetBindings" class="settings-reset">恢复默认快捷键</button>
        </div>
        <p class="settings-help">点击按键后按下新键，Esc 取消。</p>
        <div class="binding-list"><table id="jettBindings"><thead><tr><th>操作</th><th>当前按键</th><th>修改</th></tr></thead><tbody id="jettBindingsBody"></tbody></table></div>
      </div>
      <div class="settings-actions">
        <div id="jettSettingsMessage" role="status"></div>
        <button type="button" id="jettCancelSettings">取消</button>
        <button type="button" class="primary" id="jettSaveSettings">保存设置</button>
      </div>`;
    const tabs=Array.from(dialog.querySelectorAll('[role=tab]'));
    dialog.addEventListener('click',event=>{
      if(capturing&&event.target.id==='jettSettingsTeamLogo'){capturing=null;rebuildBindings();message('');}
    });
    for(const tab of tabs)tab.onclick=()=>showPanel(tab.dataset.panel);
    const mobile=matchMedia('(max-width:680px)');
    const orientTabs=()=>dialog.querySelector('[role=tablist]').setAttribute('aria-orientation',mobile.matches?'horizontal':'vertical');
    orientTabs();mobile.addEventListener('change',orientTabs);
    document.body.append(dialog);window.JETTVisualStyles.mount(dialog,()=>draft,()=>apply(draft));cacheFonts();apply(saved);
    document.getElementById('jettCancelSettings').onclick=cancel;document.getElementById('jettSaveSettings').onclick=save;
    document.getElementById('jettResetPlayer').onclick=()=>{draft.player={...playerDefaults};playerControls();apply(draft);};
    for(const key of Object.keys(playerDefaults)){const el=document.getElementById('jettPlayer_'+key);el.oninput=()=>{if(!el.checkValidity())return;draft.player[key]=['aspect','fit','roster_layout'].includes(key)?el.value:Number(el.value);document.getElementById('jettPlayerCustom').hidden=draft.player.aspect!=='custom';apply(draft);};}
    document.getElementById('jettResetBindings').onclick=()=>{for(const d of activeDefinitions)draft.bindings[d.id]=defaults.bindings[d.id];capturing=null;rebuildBindings();};
    for(const [id,prop] of [['jettLanguage','language'],['jettTheme','theme']])document.getElementById(id).onchange=function(){draft[prop]=this.value;apply(draft);rebuildBindings();};
    document.getElementById('jettFontSize').oninput=function(){draft.font_scale=Number(this.value)/100;document.getElementById('jettFontSizeValue').textContent=this.value+'%';apply(draft);};
    dialog.addEventListener('cancel',event=>{event.preventDefault();cancel();});
    document.addEventListener('keydown',event=>{
      if(!dialog.open){
        const target=event.target;
        // The library uses native button and table navigation, not recorder bindings.
        if(target?.closest('#jettHome'))return;
        if(target?.closest('dialog[open]')||target?.isContentEditable||target?.matches('input,select,textarea')||event.isComposing||event.ctrlKey||event.metaKey||event.altKey)return;
        const menuKey=target?.closest('.jett-speed-control')&&['Escape','Space','Enter','ArrowUp','ArrowDown','Home','End'].includes(event.code);
        if(!menuKey&&(activeDefinitions.some(binding=>binding.code===event.code||settings.bindings[binding.id]===event.code)||(personalMode&&(/^Key[QWASDIOJKL]$/.test(event.code)||event.code==='Digit8'))))event.preventDefault();
        return;
      }
      event.stopImmediatePropagation();
      if(!capturing){
        const current=tabs.indexOf(event.target);
        if(current===-1)return;
        const delta={ArrowUp:-1,ArrowDown:1,ArrowLeft:-1,ArrowRight:1}[event.key];
        const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:delta?(current+delta+tabs.length)%tabs.length:null;
        if(next===null)return;
        event.preventDefault();
        showPanel(tabs[next].dataset.panel);tabs[next].focus();
        return;
      }
      event.preventDefault();
      if(event.code==='Escape'){capturing=null;rebuildBindings();message('');return;}
      if(event.ctrlKey||event.altKey||event.metaKey||event.shiftKey||!/^Key[A-Z]$|^Digit[0-9]$|^Arrow(Left|Right|Up|Down)$|^(Space|Tab|Enter|Backspace|Delete|Minus|Equal|BracketLeft|BracketRight|Semicolon|Quote|Comma|Period|Slash)$/.test(event.code)){message('请使用字母、数字、方向键或空格等单个按键。',true);return;}
      if(activeDefinitions.some(d=>d.id!==capturing&&draft.bindings[d.id]===event.code)){message('按键已被其他操作使用，请先修改或清除原绑定。',true);return;}
      draft.bindings[capturing]=event.code;capturing=null;rebuildBindings();message('');
    },true);
    document.addEventListener('keyup',event=>{if(dialog.open)event.stopImmediatePropagation();},true);
    document.addEventListener('invalid',event=>{const input=event.target;if(input.validity.valueMissing)input.setCustomValidity(I.translate('请填写此项。'));else input.setCustomValidity(I.translate('请检查输入格式。'));},true);
    document.addEventListener('input',event=>{if(typeof event.target.setCustomValidity==='function')event.target.setCustomValidity('');},true);
    let fontQueued=false;const fontRoots=new Set();
    const fontObserver=new MutationObserver(changes=>{for(const change of changes)for(const node of change.addedNodes)if(node.nodeType===1)fontRoots.add(node);if(fontRoots.size&&!fontQueued){fontQueued=true;requestAnimationFrame(()=>{fontQueued=false;const roots=[...fontRoots].filter(n=>n.isConnected);fontRoots.clear();cacheFonts(roots);hints();});}});fontObserver.observe(document.body,{childList:true,subtree:true});
    const settingsOwner=window.JETTSettings;
    fetch('/api/bootstrap',{cache:'no-store'}).then(r=>r.json()).then(body=>{if(window.JETTSettings!==settingsOwner)return;token=body.token||'';if(body.current_project?.name)I.setNames([body.current_project.name]);if(body.settings){saved=structuredClone(body.settings);localStorage.setItem('jett.settings.v1',JSON.stringify(saved));apply(saved);}window.JETTLoading?.ready('settings');}).catch(error=>{console.error('JETT settings load:',error);if(window.JETTSettings===settingsOwner)window.JETTLoading?.fail(error.message);});
  }
  media.addEventListener('change',()=>{if(settings.theme==='system')apply(settings);});
  window.JETTSettings={keyCode,definitions,get language(){return settings.language;},get preferences(){return structuredClone(settings);},open};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
