(() => {
  'use strict';
  function ready() {
    if(document.getElementById('jettPreview'))return;
    const recording=Boolean(window.JETTRecordModel),M=window.JETTRecordModel;
    const t=text=>window.JETTI18n?.translate(text)||text;
    const node=(tag,text='',klass='')=>{const n=document.createElement(tag);n.textContent=text;if(klass)n.className=klass;return n;};
    const button=(text,fn)=>{const n=node('button',text);n.type='button';n.onclick=fn;return n;};
    const link=node('link');link.rel='stylesheet';link.href='/assets/preview.css';document.head.append(link);
    const dialog=node('dialog','','jett-preview');dialog.id='jettPreview';
    dialog.setAttribute('aria-label','比赛数据浏览');
    dialog.innerHTML=`
      <header class="jett-preview-header">
        <div class="jett-preview-title">
          <button id="jettPreviewClose">返回记录页面</button>
          <h1><span id="jettPreviewName" data-jett-preserve></span><span>比赛数据浏览</span></h1>
        </div>
        <div class="jett-preview-actions">
          <button id="jettPreviewRefresh">刷新数据</button>
          <button id="jettPreviewReview">自动审查并修复</button>
          <button id="jettPreviewGenerate" class="primary">生成数据</button>
        </div>
      </header>
      <nav id="jettPreviewTabs" aria-label="数据页面"></nav>
      <p id="jettPreviewStatus" role="status"></p>
      <div class="jett-preview-filters">
        <select id="jettPreviewTeam" aria-label="球队"></select>
        <select id="jettPreviewPlayer" aria-label="球员"></select>
        <select id="jettPreviewPeriod" aria-label="节次"></select>
        <span class="jett-filter-info" tabindex="0" role="img" aria-label="筛选投篮和明细；比分走势保留全场比分。" title="筛选投篮和明细；比分走势保留全场比分。">i</span>
        <div id="jettPreviewHealth" class="jett-preview-health"></div>
      </div>
      <div class="jett-preview-page" data-page="overview">
        <div id="jettPreviewScores" class="jett-preview-scores"></div>
        <div class="jett-preview-charts">
          <section>
            <div class="jett-chart-heading"><h2>投篮点位图</h2><div id="jettPreviewViewControls"></div></div>
            <p id="jettPreviewShotCount"></p>
            <div id="jettPreviewCourt"></div>
          </section>
          <section>
            <div class="jett-chart-heading"><h2 title="悬停查看当时比分，点位与走势联动高亮。">比赛走势图</h2><div id="jettPreviewLegend"></div></div>
            <div id="jettPreviewTimeline"></div>
          </section>
        </div>
        <div class="jett-preview-lower">
          <section><h2>球员表现</h2><div id="jettPreviewTopPlayers"></div></section>
          <section><h2>比赛信息</h2><div id="jettPreviewMetadata"></div><h2>比赛概览</h2><div id="jettPreviewOverview"></div></section>
        </div>
      </div>
      <div class="jett-preview-page" data-page="players" hidden><section><h2>球队数据</h2><div id="jettPreviewTeams"></div></section><section><h2>球员数据</h2><p>点击表头排序；横向滚动查看全部指标。</p><label>显示指标<select id="jettPreviewColumnPreset"><option value="all">全部指标</option><option value="basic">基础数据</option><option value="advanced">高级数据</option></select></label><details class="jett-preview-column-choices"><summary>自选指标</summary><div id="jettPreviewColumns"></div></details><div id="jettPreviewPlayers"></div></section></div>
      <div class="jett-preview-page" data-page="shots" hidden><section><h2>投篮分析</h2><label>投篮结果<select id="jettPreviewResult"><option value="">全部结果</option><option value="made">命中</option><option value="missed">未命中</option></select></label><label>分值<select id="jettPreviewShotValue"><option value="">全部分值</option><option value="1">罚球</option><option value="2">2分</option><option value="3">3分</option></select></label><div id="jettPreviewShotCourt"></div><div id="jettPreviewShots"></div></section></div>
      <div class="jett-preview-page" data-page="trend" hidden><section><h2>比赛走势图</h2><div id="jettPreviewFullTimeline"></div><p>比分走势保留全场比分。叉号代表未命中出手；点击定位视频。</p></section></div>
      <div class="jett-preview-page" data-page="events" hidden><section><h2>事件明细</h2><div id="jettPreviewEvents"></div></section></div>
      <div class="jett-preview-page" data-page="audit" hidden><div id="jettPreviewAuditSummary"></div><div class="jett-preview-audit-grid"><section><h2>数据审查</h2><label>迟录换人阈值（秒）<input id="jettAuditThreshold" type="number" min="0" max="10" step="0.5"></label><button id="jettAuditSaveSettings">保存审查设置</button><p>0 表示关闭迟录推断。默认 2 秒。保留原值与修复记录。</p><div id="jettPreviewWarnings"></div></section><section id="jettPreviewAuditDetail"></section></div></div>
      <div class="jett-preview-page" data-page="reviews" hidden><section><h2>漏镜头标注</h2><p>仅用于复盘，不进入事件 CSV 和统计。</p><div id="jettPreviewReviews"></div></section></div>
      <div class="jett-preview-page" data-page="history" hidden><section><h2>修复历史</h2><div id="jettPreviewHistory"></div></section></div><div id="jettPreviewTooltip" class="jett-preview-tooltip" hidden role="status"></div>`;
    document.body.append(dialog);dialog.addEventListener('keydown',e=>e.stopPropagation());dialog.addEventListener('keyup',e=>e.stopPropagation());
    async function openPreview(){document.getElementById('videoPlayer')?.pause();if(!dialog.open)dialog.showModal();await refresh();}
    const openButton=button(recording?'查看数据':'比赛数据预览',openPreview);openButton.id='jettPreviewButton';
    if(recording)document.getElementById('jettDesktopFinish').before(openButton);
    else {const host=document.getElementById('jhCurrentActions')||document.getElementById('desktopResumeProject')?.parentElement||document.querySelector('main');if(!host)return;host.append(openButton);}
    document.getElementById('jettPreviewClose').textContent=recording?'返回记录页面':'返回首页';
    document.getElementById('jettPreviewClose').onclick=()=>dialog.close();dialog.addEventListener('close',()=>leave());document.getElementById('jettPreviewRefresh').onclick=refresh;
    let data=null,serial=0,activePage='overview',selectedColumns=null,backgroundTimer=null,lastAuditedSnapshot=null;
    const tabs=[['overview','比赛总览'],['players','球队与球员'],['shots','投篮分析'],['trend','比赛走势'],['events','事件明细'],['audit','数据审查'],['reviews','漏镜头标注'],['history','修复历史']];
    function showPage(page){activePage=page;leave();document.getElementById('jettPreviewHealth').hidden=page!=='overview';for(const el of dialog.querySelectorAll('[data-page]'))el.hidden=el.dataset.page!==page;for(const el of document.querySelectorAll('#jettPreviewTabs button')){el.setAttribute('aria-selected',String(el.dataset.tab===page));el.classList.toggle('active',el.dataset.tab===page);}dialog.scrollTop=0;if(data)render();}
    for(const [id,label]of tabs){const b=button(label,()=>showPage(id));b.dataset.tab=id;b.setAttribute('role','tab');document.getElementById('jettPreviewTabs').append(b);}document.getElementById('jettPreviewTabs').setAttribute('role','tablist');
    let auditBusy=false;
    function busyAudit(value){auditBusy=value;for(const b of dialog.querySelectorAll('#jettPreviewReview,#jettAuditSaveSettings,.jett-history-actions button'))b.disabled=value;}
    async function auditAction(options={force:true}){
      if(auditBusy)return;busyAudit(true);
      try{status.textContent='正在审查比赛数据…';let body;if(recording)body=await M.audit(options);else{const b=await(await fetch('/api/bootstrap')).json();const r=await fetch('/api/project/audit',{method:'POST',headers:{'Content-Type':'application/json','X-JETT-Token':b.token},body:JSON.stringify({project:b.current_project.path,...options})});body=await r.json();if(!r.ok)throw Error(body.error);}
      await refresh();showPage(options.action==='undo'?'history':'audit');}catch(error){status.textContent=t(error.message);}finally{busyAudit(false);}
    }
    document.getElementById('jettPreviewReview').onclick=()=>auditAction();
    document.getElementById('jettAuditSaveSettings').onclick=()=>auditAction({action:'settings',version:data?.audit.version,late_sub_seconds:Number(document.getElementById('jettAuditThreshold').value)});
    document.getElementById('jettPreviewGenerate').onclick=async()=>{if(!await refresh())return;if(!data?.audit.delivery.statistics){showPage('audit');status.textContent=t('请先处理待复核问题。');return;}if(!recording){dialog.close();await resumeDesktopProject();}else dialog.close();for(let i=0;i<200&&(!window.JETTRecordModel?.isReady()||!window.JETTLoading?.status.revealed);i++)await new Promise(r=>setTimeout(r,50));if(!window.JETTRecordModel?.isReady())throw Error('记录页面尚未载入，请稍候重试。');document.getElementById('jettDesktopFinish')?.click();};
    document.getElementById('jettPreviewResult').onchange=document.getElementById('jettPreviewShotValue').onchange=()=>render();
    document.getElementById('jettPreviewColumnPreset').onchange=e=>{selectedColumns=null;render();};
    if(recording)document.addEventListener('jett:events',()=>{clearTimeout(backgroundTimer);backgroundTimer=setTimeout(async()=>{try{if(!M.isReady()||JSON.stringify(M.events())===lastAuditedSnapshot)return;if(dialog.open)await refresh();else{const body=await M.audit();openButton.dataset.pending=String(body.audit.counts.pending);lastAuditedSnapshot=JSON.stringify(M.events());}}catch(error){console.warn('JETT audit:',error.message);}},1200);});

    const status=document.getElementById('jettPreviewStatus');
    const teamFilter=document.getElementById('jettPreviewTeam'),playerFilter=document.getElementById('jettPreviewPlayer'),periodFilter=document.getElementById('jettPreviewPeriod');
    const svgElement=(tag,attrs={})=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [key,value]of Object.entries(attrs))n.setAttribute(key,String(value));return n;};
    const tooltip=document.getElementById('jettPreviewTooltip');
    const colors=['#0f766e','#3975c7','#7356b3','#2584c0','#c026d3','#64748b'];
    const color=team=>(window.JETTVisualStyles?.chartColors()||colors)[Math.max(0,Object.keys(data.totals).indexOf(team))%colors.length];
    const preserve=(text)=>{const n=node('span',String(text??''));if(!/^Team [ABCDEF]$/.test(String(text)))n.setAttribute('data-jett-preserve','');return n;};
    const selectValues=(select,values,label)=>{const previous=select.value;select.replaceChildren();const all=node('option',label);all.value='';select.append(all);for(const value of values){const opt=node('option',value);opt.value=value;if(!/^Team [ABCDEF]$/.test(value))opt.setAttribute('data-preserve','');select.append(opt);}if(values.includes(previous))select.value=previous;};
    const matches=(team,player,period)=> (!teamFilter.value||team===teamFilter.value)&&(!playerFilter.value||player===playerFilter.value)&&(!periodFilter.value||Number(period)===Number(periodFilter.value));
    function table(host,columns,rows,options={}) {
      const container=document.getElementById(host);container.replaceChildren();const scroll=node('div','','jett-preview-table');const table=node('table'),head=node('thead'),header=node('tr'),body=node('tbody');
      let sorted=rows.slice(),sortColumn=-1,descending=true;
      const render=()=>{body.replaceChildren();for(const entry of sorted){const values=entry.values;const tr=node('tr');if(entry.index!==undefined)tr.dataset.eventIndex=entry.index;
        values.forEach((value,i)=>{const td=node('td');const text=value===null||value===undefined?'—':typeof value==='boolean'?(value?'是':'否'):typeof value==='number'&&/率$/.test(columns[i])?(value*100).toFixed(1)+'%':typeof value==='number'&&!Number.isInteger(value)?value.toFixed(2):String(value);
          if(options.jumpColumn===i&&entry.index!==undefined){const b=button(text,()=>jump(entry.index));b.className='jett-preview-jump';td.append(b);}else if(options.preserve?.includes(i))td.append(preserve(text));else td.textContent=text;tr.append(td);});
        if(options.edit&&entry.index!==undefined){const action=node('td');action.append(button('编辑',()=>editEvent(entry.index)));tr.append(action);}if(entry.index!==undefined){tr.onmouseenter=()=>highlight(entry.index);tr.onmouseleave=()=>highlight(null);}body.append(tr);}};
      columns.forEach((column,i)=>{const th=node('th');const b=button(column,()=>{descending=sortColumn===i?!descending:true;sortColumn=i;sorted.sort((a,b)=>{const av=a.values[i],bv=b.values[i];const order=typeof av==='number'&&typeof bv==='number'?av-bv:String(av??'').localeCompare(String(bv??''),undefined,{numeric:true});return descending?-order:order;});render();});th.append(b);header.append(th);});if(options.edit)header.append(node('th','操作'));head.append(header);table.append(head,body);scroll.append(table);container.append(scroll);render();
    }
    const courtScenes=new Map();
    function highlight(index){for(const scene of courtScenes.values())scene.select(index);for(const el of dialog.querySelectorAll('[data-event-index]'))el.classList.toggle('is-linked',index!==null&&Number(el.dataset.eventIndex)===index);}
    function hover(event,index,entries){highlight(index);tooltip.replaceChildren();for(const [label,value,proper]of entries){const row=node('div');row.append(node('span',label+'：'));row.append(proper?preserve(value):node('strong',String(value)));tooltip.append(row);}tooltip.hidden=false;
      const bounds=dialog.getBoundingClientRect(),point=event.clientX===undefined?event.target.getBoundingClientRect():{left:event.clientX,top:event.clientY};
      tooltip.style.left=Math.max(8,Math.min(innerWidth-300,point.left+12))+'px';tooltip.style.top=Math.max(8,Math.min(innerHeight-260,point.top+12))+'px';
    }
    function leave(){tooltip.hidden=true;highlight(null);}
    function interactive(el,index,entries){el.dataset.eventIndex=index;el.setAttribute('tabindex','0');el.setAttribute('role','button');el.setAttribute('aria-label',entries.map(([k,v])=>t(k)+': '+v).join(', '));el.addEventListener('pointerenter',event=>hover(event,index,entries));el.addEventListener('pointerleave',leave);el.addEventListener('focus',event=>hover(event,index,entries));el.addEventListener('blur',leave);el.addEventListener('click',()=>jump(index));el.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();jump(index);}});}
    async function jump(index,note=null){
      try{leave();if(recording){await M.seek(note?{period:note.period,start:note.start,video:note.video}:M.target(index));dialog.close();document.getElementById('videoPlayer').focus();}
        else{dialog.close();await resumeDesktopProject();for(let i=0;i<50&&(!window.JETTRecordModel?.isReady()||window.JETTRecordModel.events().length!==data.events.length);i++)await new Promise(r=>setTimeout(r,100));if(!window.JETTRecordModel?.isReady()||window.JETTRecordModel.events().length!==data.events.length)throw Error('记录页面载入失败。');await window.JETTRecordModel.seek(note?{period:note.period,start:note.start,video:note.video}:window.JETTRecordModel.target(index));}}
      catch(error){const target=status.isConnected?status:document.getElementById('jettRecordFeedback');if(target)target.textContent=t(error.message);if(!dialog.open&&dialog.isConnected)dialog.showModal();}
    }
    function shotEntries(shot){return [['球队',shot.team,true],['球员',shot.player,true],['记录时间',shot.time,false],['投篮结果',shot.made?'命中':'未命中',false],[shot.free_throw?'罚球序号':'出手序号',shot.ordinal,false],['分值',shot.value,false],...(shot.chart_time!==shot.time?[['图表时间',shot.chart_time,false]]:[])];}
    function renderCourt(shots,hostId='jettPreviewCourt'){
      courtScenes.get(hostId)?.dispose();
      const controls=hostId==='jettPreviewCourt'?document.getElementById('jettPreviewViewControls'):null;
      const scene=window.JETTShotScene.create(document.getElementById(hostId),shots,{interactive,entries:shotEntries,translate:t,controls});courtScenes.set(hostId,scene);
      const summary=document.getElementById('jettPreviewShotCount');
      const located=shots.filter(s=>s.x!==null).length;
      const label=t('出手')+' '+shots.length+' · '+t('命中')+' '+shots.filter(s=>s.made).length;
      summary.title=label+' · '+t('有点位')+' '+located;
      summary.textContent=located===shots.length?label:summary.title;
    }
    function renderTimeline(shots,hostId='jettPreviewTimeline'){
      const host=document.getElementById(hostId);host.replaceChildren();const legend=document.getElementById('jettPreviewLegend');legend.replaceChildren();
      const teams=Object.keys(data.totals),maxTime=Math.max(1,data.total_seconds||0,...data.timeline.map(p=>p.seconds),...data.shots.map(p=>p.seconds)),maxScore=Math.max(1,...Object.values(data.totals));
      const svg=svgElement('svg',{viewBox:'0 0 720 380',class:'jett-preview-trend'}),x=second=>50+second/maxTime*630,y=score=>330-score/maxScore*280;
      for(let i=0;i<=Math.min(4,maxScore);i++){const value=Math.round(maxScore*i/Math.min(4,maxScore)),line=svgElement('line',{x1:50,x2:680,y1:y(value),y2:y(value),class:'grid'}),text=svgElement('text',{x:40,y:y(value)+4,'text-anchor':'end'});text.textContent=value;svg.append(line,text);}
      const selected=new Set(shots.map(s=>s.event_index));
      const detail=point=>[['记录时间',point.time,false],['球员',point.player,true],['本次得分',point.points,false],...teams.map(team=>[team,point.scores[team]||0,true])];
      for(const team of teams){const item=node('span','','jett-preview-legend');item.style.setProperty('--team-color',color(team));item.append(preserve(team));legend.append(item);let d='';data.timeline.forEach((point,i)=>{const px=x(point.seconds),py=y(point.scores[team]||0);d+=i?' H'+px+' V'+py:'M'+px+' '+py;});const path=svgElement('path',{d,fill:'none',stroke:color(team),'stroke-width':2.5});svg.append(path);
        for(const point of data.timeline.slice(1).filter(point=>point.event_index!==null)){const dot=svgElement('circle',{cx:x(point.seconds),cy:y(point.scores[team]||0),r:4,fill:color(team),opacity:(!playerFilter.value&&!periodFilter.value&&!teamFilter.value)||selected.has(point.event_index)?1:.25});interactive(dot,point.event_index,detail(point));svg.append(dot);}}
      for(const shot of shots.filter(s=>!s.made)){let previous=data.timeline[0];for(const point of data.timeline){if(point.seconds>shot.seconds||(point.seconds===shot.seconds&&point.event_index>shot.event_index))break;previous=point;}const dot=window.JETTShotScene.marker(x(shot.seconds),y(previous.scores[shot.team]||0),false,5);interactive(dot,shot.event_index,shotEntries(shot));svg.append(dot);}
      for(let i=0;i<=4;i++){const second=maxTime*i/4,text=svgElement('text',{x:x(second),y:354,'text-anchor':'middle'});text.textContent=data.sequence_axis?t('事件')+' '+Math.round(second):Math.floor(second/60)+':'+Math.floor(second%60).toString().padStart(2,'0');svg.append(text);}if(data.sequence_axis)legend.append(node('span',t('横轴按录像事件顺序展示，不代表比赛时长。')));host.append(svg);
    }
    function renderScores(shots){
      const board=node('div','','jett-preview-teams');
      for(const [team,score] of Object.entries(data.totals)){
        const teamScore=node('div');
        teamScore.style.setProperty('--team-color',color(team));
        teamScore.append(preserve(team),node('strong',String(score)));
        board.append(teamScore);
      }
      const metric=(label,value)=>{
        const cell=node('div','','jett-preview-metric');
        cell.append(node('span',label),node('strong',String(value)));
        return cell;
      };
      const attempts=shots.filter(s=>!s.free_throw);
      const rate=attempts.length?(100*attempts.filter(s=>s.made).length/attempts.length).toFixed(1)+'%':'—';
      const filtered=teamFilter.value||playerFilter.value||periodFilter.value;
      document.getElementById('jettPreviewScores').replaceChildren(board,
        metric('事件',data.events.length),metric(filtered?'筛选投篮命中率':'投篮命中率',rate));
    }
    function render(){
      if(!data)return;leave();const shots=data.shots.filter(s=>matches(s.team,s.player,s.period)&&(!document.getElementById('jettPreviewResult').value||(document.getElementById('jettPreviewResult').value==='made')===s.made)&&(!document.getElementById('jettPreviewShotValue').value||s.value===Number(document.getElementById('jettPreviewShotValue').value)));if(activePage==='overview'){renderCourt(shots);renderTimeline(shots);}else if(activePage==='shots')renderCourt(shots,'jettPreviewShotCourt');else if(activePage==='trend')renderTimeline(shots,'jettPreviewFullTimeline');
      if(activePage==='overview')renderScores(shots);
      if(activePage==='events'){const eventRows=data.events.map((event,index)=>({index,values:event})).filter(row=>matches(row.values[0],playerFilter.value&&row.values[5]===playerFilter.value?row.values[5]:row.values[1],String(row.values[2]).split('-')[0]));
      const mode=data.metadata.systemType || (data.match_mode==='run'?'pickup':'friendly');
      const displayEvents=eventRows.map(row=>({...row,values:row.values.map((value,i)=>i===3?(window.JETTEventLabels?.label(row.values,mode)||value):value)}));
      table('jettPreviewEvents',['球队','球员','时间','事件','事件详情','关联球员','投篮点位'],displayEvents,{preserve:[0,1,5],jumpColumn:2,edit:true});}
      if(activePage==='shots')table('jettPreviewShots',['球队','球员','时间','投篮结果','出手序号','分值','投篮位置 X','投篮位置 Y'],shots.map(s=>({index:s.event_index,values:[s.team,s.player,s.time,s.made?'命中':'未命中',s.ordinal,s.value,s.x,s.y]})),{preserve:[0,1],jumpColumn:2});
      for(const [id,key]of [['jettPreviewTeams','teams'],['jettPreviewPlayers','players'],['jettPreviewOverview','overview']]){if(!((activePage==='players'&&key!=='overview')||(activePage==='overview'&&key!=='teams')))continue;const content=data[key];let rows=content.rows;const ti=content.columns.indexOf('球队名'),pi=content.columns.indexOf('球员名');rows=rows.filter(r=>(!teamFilter.value||ti<0||r[ti]===teamFilter.value)&&(!playerFilter.value||pi<0||r[pi]===playerFilter.value));let indices=content.columns.map((_,i)=>i);if(key==='players'){
        const preset=document.getElementById('jettPreviewColumnPreset').value;
        if(selectedColumns)indices=indices.filter(i=>i<2||selectedColumns.has(content.columns[i]));
        else if(preset==='basic')indices=indices.filter(i=>['球员名','球队名','得分','篮板','助攻','抢断','盖帽','失误','犯规','投篮命中率','三分命中率','罚球命中率'].includes(content.columns[i]));
        else if(preset==='advanced')indices=indices.filter(i=>['球员名','球队名','上场时间','正负值','EFF','MVP Score','综合评分','本场标签'].includes(content.columns[i]));
        if(activePage==='overview'){const top=['球员名','球队名','得分','篮板','助攻','投篮出手'].map(c=>content.columns.indexOf(c));table('jettPreviewTopPlayers',top.map(i=>content.columns[i]),rows.slice(0,6).map(values=>({values:top.map(i=>values[i])})),{preserve:[0,1]});continue;}
        const choices=document.getElementById('jettPreviewColumns');if(choices.childElementCount)for(const check of choices.querySelectorAll('input'))check.checked=indices.some(i=>content.columns[i]===check.value);if(!choices.childElementCount)for(const col of content.columns.slice(2)){const l=node('label'),check=node('input');check.type='checkbox';check.checked=indices.some(i=>content.columns[i]===col);check.onchange=()=>{selectedColumns=new Set([...choices.querySelectorAll('input:checked')].map(e=>e.value));render();};check.value=col;l.append(check,node('span',col));choices.append(l);}}
        table(id,indices.map(i=>content.columns[i]),rows.map(values=>({values:indices.map(i=>values[i])})),{preserve:[indices.indexOf(ti),indices.indexOf(pi)]});}
      if(activePage==='overview'){const metadata=document.getElementById('jettPreviewMetadata');metadata.replaceChildren();for(const [key,label]of [['matchName','比赛名称'],['matchLocation','比赛地点'],['matchDate','比赛日期'],['matchTime','比赛时间']]){const p=node('p');p.append(node('strong',label+'：'),preserve(data.metadata[key]||'—'));metadata.append(p);}}
      if(activePage==='reviews'){const reviews=document.getElementById('jettPreviewReviews');reviews.replaceChildren();for(const note of data.review_notes){const row=node('p');row.append(button('第'+note.period+'节 · '+note.start.toFixed(1)+'–'+note.end.toFixed(1)+'s',()=>jump(null,note)),preserve(note.note));reviews.append(row);}}
      renderAudit();
      status.textContent=data.advanced_error?'部分高级数据待完善比赛记录后计算。':'';window.JETTI18n?.applyLanguage(window.JETTSettings?.language||'zh');
    }
    async function editEvent(index){
      if(recording){try{await M.seek(M.target(index));}catch(_){}dialog.close();window.JETTRecording.edit(index);return;}
      await jump(index);window.JETTRecording?.edit(index);
    }
    function renderAudit(){
      const audit=data.audit,issues=audit.issues||[],summary=document.getElementById('jettPreviewAuditSummary'),health=document.getElementById('jettPreviewHealth');
      const text=issues.length?'审查发现 '+issues.length+' 项待复核问题':'审查已通过';summary.textContent=t(text);if(audit.auto_suppressed)summary.append(node('p','已撤销，当前版本暂停自动修复；点击自动审查并修复可重新应用。'));const repairs=(audit.applied_changes||audit.changes||[]).length;if(repairs)summary.append(node('p','本次已自动修复 '+repairs+' 处，原始记录与修复原因已保存。'));health.replaceChildren(node('strong',text),button('查看数据审查',()=>showPage('audit')));health.dataset.warning=String(Boolean(issues.length));
      const state=node('p');for(const [key,label]of [['statistics','统计表'],['advanced','高级数据'],['images','数据图片'],['video','视频集锦']])state.append(node('span',label+'：'+(key==='advanced'&&data.match_mode==='run'?'不适用':audit.delivery[key]?'可生成':'待处理')+'　'));summary.append(state);if(audit.delivery.images&&!audit.delivery.video)summary.append(node('p','图表可独立生成；视频问题仅影响集锦。'));
      if(!['audit','history'].includes(activePage))return;
      document.getElementById('jettAuditThreshold').value=audit.threshold_seconds;
      const warnings=document.getElementById('jettPreviewWarnings');warnings.replaceChildren();const detail=document.getElementById('jettPreviewAuditDetail');detail.replaceChildren(node('h2',issues.length?'请选择问题查看详情':'没有待复核问题'),node('p','自动修复保留原值与修改原因。迟录推断不等同于视频核实。'));
      const issueGroups=new Map();
      for(const [key,label]of [['data','数据和图表问题'],['video','仅影响视频集锦']]){const group=node('div');if(issues.some(i=>(i.impact==='video'?'video':'data')===key)){group.append(node('h3',label));warnings.append(group);}issueGroups.set(key,group);}
      for(const issue of issues){const b=button(issue.message,()=>{detail.replaceChildren(node('h2',issue.message),node('p','影响范围：'+({advanced:'上场时间、正负值及相关评分',statistics:'比分与统计',timing:'时间映射与交付',video:'视频集锦',chart:'投篮点位图'}[issue.impact]||issue.impact)));if(issue.event_index>=0){const row=data.events[issue.event_index];table('jettPreviewAuditDetail',['字段','当前记录'],['球队','球员','时间','事件','事件详情','关联球员','投篮点位'].map((label,i)=>({values:[label,row[i]]})),{preserve:[1]});detail.prepend(node('h2',issue.message));detail.append(button('定位视频',()=>jump(issue.event_index)),button('手动编辑',()=>editEvent(issue.event_index)));}detail.append(node('p','无法确定真实情况时保留原记录，不猜测球员或得分。'));});b.className='jett-audit-issue';issueGroups.get(issue.impact==='video'?'video':'data').append(b);}
      if(data.advanced_error)warnings.append(node('pre',data.advanced_error));for(const warning of data.warnings)warnings.append(node('p',warning.message));
      const histories=document.getElementById('jettPreviewHistory');histories.replaceChildren();if(!audit.history.length)histories.append(node('p','尚无修复记录。'));
      for(const batch of audit.history){const section=node('section');section.append(node('h3',(batch.kind==='undo'?'撤销记录':'自动修复')+' · '+new Date(batch.created_at).toLocaleString()),node('p',batch.changes.some(c=>c.inferred)?'含迟录推断':'确定性修改'));const host=node('div');host.id='auditHistory'+batch.id;section.append(host);histories.append(section);table(host.id,['事件','字段','修复前','修复后','原因'],batch.changes.map(c=>({values:[c.event_index+1,({Time:'时间',game_clock:'比赛时钟',video_time:'视频时间',Player:'球员',Object:'关联球员',Info:'事件详情',Event:'事件',Description:'投篮点位',late_sub_seconds:'迟录阈值'}[c.field]||c.field),c.before,c.after,c.rule]})),{preserve:[2,3]});if(batch.kind==='repair'&&!batch.undone_by){const action=node('div','','jett-history-actions');action.append(button('撤销此批次',()=>auditAction({action:'undo',batch_id:batch.id,version:audit.version})));section.prepend(action);}}
      if(audit.project.results_stale)histories.prepend(node('p','已有生成结果需要重新生成。'));
    }
    function players(){const team=teamFilter.value;const ti=data.players.columns.indexOf('球队名'),pi=data.players.columns.indexOf('球员名');selectValues(playerFilter,[...new Set(data.players.rows.filter(row=>!team||row[ti]===team).map(row=>row[pi]))],'全部球员');}
    teamFilter.onchange=()=>{players();render();};playerFilter.onchange=periodFilter.onchange=render;
    async function refresh(){const request=++serial;document.getElementById('jettPreviewRefresh').disabled=true;status.textContent='正在读取比赛数据…';
      try{let result;if(recording)result=await M.preview();else{const b=await(await fetch('/api/bootstrap')).json();if(!b.current_project)throw Error('请先选择比赛。');const response=await fetch('/api/project/preview',{headers:{'X-JETT-Token':b.token}});result=await response.json();if(!response.ok)throw Error(result.error||'预览载入失败。');}
        if(request!==serial)return;data=result;if(recording)M.applyAudit({events:data.events,project:data.audit.project});window.JETTI18n?.setNames(data.players.rows.map(row=>row[data.players.columns.indexOf('球员名')]));document.getElementById('jettPreviewName').textContent=data.metadata.matchName||data.metadata.pickupName||data.metadata.personalName||'';
        selectValues(teamFilter,Object.keys(data.totals),'全部球队');players();selectValues(periodFilter,[...new Set(data.events.map(row=>String(row[2]).split('-')[0].trim()).filter(Boolean))],'全部节次');render();if(recording)lastAuditedSnapshot=JSON.stringify(M.events());document.dispatchEvent(new Event('jett:preview-refreshed'));return true;}
      catch(error){status.textContent=t(error.message);return false;}finally{if(request===serial)document.getElementById('jettPreviewRefresh').disabled=false;}}
    document.addEventListener('jett:settings',()=>{if(data&&dialog.open)render();});
    showPage('overview');
    window.JETTPreview={refresh,showPage,open:openPreview,get data(){return data;}};
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
