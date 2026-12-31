(() => {
 'use strict';
 function ready(){
  if(!window.JETTPreview||document.getElementById('jettChartGallery'))return;
  const t=s=>window.JETTI18n?.translate(s)||s,$=id=>document.getElementById(id),make=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=t(text);if(cls)e.className=cls;return e;};
  const link=make('link');link.rel='stylesheet';link.href='/assets/chart-gallery.css';document.head.append(link);
  const panel=make('div');panel.dataset.page='charts';panel.id='jettChartGallery';panel.hidden=true;
  panel.innerHTML=`<div class="jcg-heading"><h2>图表图库</h2><button id="jcgGenerate" type="button">生成图表</button></div><p id="jcgStatus" role="status" aria-live="polite"></p><label id="jcgBasicLabel" hidden><input id="jcgBasic" type="checkbox">仅生成基础数据，高级指标待复核</label><div class="jcg-tools"><label>图表分类<select id="jcgCategory"><option value="">全部图表</option></select></label><label class="jcg-search">查找图表<input id="jcgSearch" type="search" placeholder="搜索球员、球队或图表"></label><button id="jcgSelect" type="button">全选当前分类</button><button id="jcgClear" type="button">取消选择</button></div><div id="jcgGrid" class="jcg-grid"></div><div id="jcgEmpty" class="jcg-empty" hidden>图表将在本机生成，首次生成需要稍候。</div><footer class="jcg-download"><span id="jcgCount"></span><label>下载方式<select id="jcgFormat"><option value="zip">ZIP 压缩包</option><option value="png">原始 PNG 图片</option></select></label><button id="jcgDownload" type="button">下载所选</button><button id="jcgAll" type="button" class="primary">全部下载</button></footer>`;
  $('jettPreview').insertBefore(panel,$('jettPreviewTooltip'));
  const tab=make('button','图表图库');tab.type='button';tab.dataset.tab='charts';tab.setAttribute('role','tab');tab.setAttribute('aria-selected','false');$('jettPreviewTabs').append(tab);
  const top=make('button','图表图库');top.type='button';$('jettPreviewRefresh').after(top);
  const zoom=make('dialog',null,'jcg-zoom');zoom.id='jcgZoom';zoom.innerHTML='<header><strong id="jcgZoomTitle" data-jett-preserve></strong><button id="jcgZoomDownload" type="button">下载本图</button><button id="jcgZoomClose" type="button">关闭</button></header><div><button id="jcgPrev" type="button" aria-label="上一张">‹</button><img id="jcgZoomImage" alt=""><button id="jcgNext" type="button" aria-label="下一张">›</button></div>';document.body.append(zoom);zoom.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='ArrowLeft')move(-1);if(e.key==='ArrowRight')move(1);});$('jcgZoomClose').onclick=()=>zoom.close();
  let boot=null,catalog=null,project='',selected=new Set(),category='',query='',timer=null,serial=0,busy=false,zoomId='',auto=new Set(),view=[];
  const downloadBar=make('aside',null,'jcg-result'),zoomBar=make('aside',null,'jcg-result');
  for(const bar of [downloadBar,zoomBar]){bar.hidden=true;bar.setAttribute('role','status');bar.setAttribute('aria-live','polite');}
  panel.querySelector('.jcg-download').prepend(downloadBar);
  zoom.querySelector('header').after(zoomBar);
  const staleDialog=make('dialog',null,'jcg-stale');
  staleDialog.innerHTML='<form method="dialog"><p id="jcgStaleText"></p><button type="submit" value="cancel" autofocus>取消</button><button type="submit" value="download" class="primary">下载旧图</button></form>';
  staleDialog.setAttribute('aria-labelledby','jcgStaleText');
  for(const type of ['keydown','keyup'])staleDialog.addEventListener(type,e=>e.stopPropagation());
  document.body.append(staleDialog);
  function confirmOlderCharts(){
   $('jcgStaleText').textContent=t('这是上次生成的图表，可能与当前比赛数据或设置不同。')+' '+catalog.created_at.replace('T',' ');
   staleDialog.returnValue='';
   staleDialog.showModal();
   return new Promise(resolve=>staleDialog.addEventListener('close',()=>resolve(staleDialog.returnValue==='download'),{once:true}));
  }
  function alive(){return panel.isConnected&&$('jettChartGallery')===panel;}
  function status(message,error=false){if(!alive())return;$('jcgStatus').textContent=t(message);$('jcgStatus').dataset.error=String(error);}
  function downloadStatus(message='',result=null,error=false){
   if(!alive())return;
   const expected=project;
   for(const bar of [downloadBar,zoomBar]){
    bar.replaceChildren();bar.hidden=!message||(bar===zoomBar&&!zoom.open);
    if(bar.hidden)continue;
    bar.dataset.error=String(error);
    bar.append(make('strong',message));
    if(!result)continue;
    const path=make('span');
    path.dataset.jettPreserve='';path.textContent=result.path;
    bar.append(path);
    if(!result.receipt)continue;
    const show=make('button','打开文件夹');show.type='button';
    show.onclick=async()=>{
     show.disabled=true;
     try{await api('/api/project/charts/show',{project:expected,receipt:result.receipt});}
     catch(e){if(project===expected&&show.isConnected)downloadStatus(e.message,{path:result.path},true);}
     finally{show.disabled=false;}
    };
    bar.append(show);
   }
  }
  function url(item){return '/api/project/chart-file?'+new URLSearchParams({project,id:item.id,key:catalog.key,token:boot.token});}
  async function api(path,body){const r=await fetch(path,{headers:{'X-JETT-Token':boot.token,...(body?{'Content-Type':'application/json'}:{})},...(body?{method:'POST',body:JSON.stringify(body)}:{})});const data=await r.json();if(!r.ok)throw Error(data.error||t('无法读取图表，请重试。'));return data;}
  function controls(){
   if(!alive())return;
   const locked=busy||!!boot?.job?.running,total=catalog?.items.length||0;
   $('jcgGenerate').disabled=locked;$('jcgGenerate').textContent=t(total?'更新图表':'生成图表');
   $('jcgCount').textContent=t('已选择')+' '+selected.size+' / '+total;
   $('jcgDownload').disabled=locked||!selected.size;
   $('jcgAll').disabled=locked||!total;
   $('jcgAll').textContent=t(catalog?.missing?'下载可用图表':'全部下载');
   $('jcgZoomDownload').disabled=locked||!total;
   for(const b of panel.querySelectorAll('[data-download]'))b.disabled=locked;
  }
  function render(){
   const grid=$('jcgGrid');grid.replaceChildren();view=(catalog?.items||[]).filter(i=>(!category||i.category===category)&&(!query||i.name.toLocaleLowerCase().includes(query)));
   for(const item of view){const card=make('article',null,'jcg-card'),preview=make('button',null,'jcg-preview');preview.type='button';preview.setAttribute('aria-label',t('放大查看')+' '+item.name);const img=make('img');img.src=url(item);img.alt=item.name;img.loading='lazy';img.decoding='async';img.onerror=()=>{if(!img.isConnected)return;if(!img.dataset.retried){img.dataset.retried='1';img.src=url(item)+'&retry='+Date.now();return;}status('部分图表文件无法读取，请更新图表。',true);card.classList.add('jcg-missing');};preview.append(img);preview.onclick=()=>showZoom(item.id);const info=make('div',null,'jcg-card-info'),label=make('label'),check=make('input');check.type='checkbox';check.checked=selected.has(item.id);check.setAttribute('aria-label',t('选择图表')+' '+item.name);check.onchange=()=>{if(check.checked)selected.add(item.id);else selected.delete(item.id);controls();};const name=make('strong');name.textContent=item.name;name.dataset.jettPreserve='';label.append(check,name);const details=make('small');details.textContent=t(item.category)+' · '+item.width+' × '+item.height;const download=make('button','下载本图');download.type='button';download.dataset.download='';download.onclick=()=>downloadItems([item.id],false);info.append(label,details,download);card.append(preview,info);grid.append(card);}
   $('jcgEmpty').hidden=view.length>0;controls();
  }
  function showZoom(id){zoomBar.hidden=true;zoomId=id;const item=catalog?.items.find(i=>i.id===id);if(!item)return;$('jcgZoomTitle').textContent=item.name;$('jcgZoomImage').src=url(item);$('jcgZoomImage').alt=item.name;if(!zoom.open)zoom.showModal();controls();}
  function move(delta){if(!view.length)return;const index=view.findIndex(i=>i.id===zoomId);showZoom(view[(index+delta+view.length)%view.length].id);}
  $('jcgPrev').onclick=()=>move(-1);$('jcgNext').onclick=()=>move(1);$('jcgZoomDownload').onclick=()=>downloadItems([zoomId],false);
  function schedule(){clearTimeout(timer);if(!alive())return;if($('jettPreview').open&&!panel.hidden)timer=setTimeout(()=>load(false),1300);}
  async function load(allowAuto=true){
   if(!alive())return;
   const request=++serial;clearTimeout(timer);
   try{
    const response=await fetch('/api/bootstrap');const next=await response.json();if(!alive()||request!==serial)return;if(!next.current_project)throw Error('请先选择比赛。');
    const path=next.current_project.path;if(project!==path){project=path;catalog=null;selected.clear();category='';query='';$('jcgSearch').value='';if(zoom.open)zoom.close();if(staleDialog.open)staleDialog.close();downloadStatus();render();}
    boot=next;const incoming=await api('/api/project/charts?'+new URLSearchParams({project}));if(!alive()||request!==serial||incoming.project!==project)return;
    const ids=new Set(incoming.items.map(i=>i.id)),sameKey=catalog?.key===incoming.key;
    const sameImages=sameKey&&ids.size===catalog.items.length&&catalog.items.every(i=>ids.has(i.id));
    if(!sameImages){
     // A new run can have the same data fingerprint but different image IDs.
     selected=new Set([...selected].filter(id=>sameKey&&ids.has(id)));
     if(zoom.open)zoom.close();
     if(staleDialog.open)staleDialog.close();
    }
    catalog=incoming;const order={'比赛战报':0,'球队数据':1,'球员数据卡':2,'集锦封面':3};catalog.items.sort((a,b)=>(order[a.category]??9)-(order[b.category]??9)||a.name.localeCompare(b.name));
    const select=$('jcgCategory');select.replaceChildren(new Option(t('全部图表'),''));for(const name of [...new Set(catalog.items.map(i=>i.category))])select.append(new Option(t(name),name));if([...select.options].some(o=>o.value===category))select.value=category;else category='';
    const delivery=window.JETTPreview.data?.audit?.delivery;const needBasic=delivery&&delivery.advanced===false;$('jcgBasicLabel').hidden=!needBasic;
    if(sameImages)controls();else render();
    const job=boot.job;
    if(job.running){status(job.project_path===project?'正在本机生成图表，可继续浏览已有图片。':'另一场比赛正在生成，请稍候。');schedule();return;}
    if(job.status==='error'&&job.project_path===project){status('上次生成未完成，请查看处理详情后重试。',true);const line=(job.log||[]).slice(-1)[0];if(line)$('jcgStatus').textContent+=' '+line;return;}
    if(catalog.missing){status('部分图表文件无法读取，请更新图表。',true);return;}
    if(catalog.stale){status('这是上次生成的图表，可能与当前比赛数据或设置不同。',true);return;}
    if(catalog.items.length){status(t('图表已保存在本机')+' · '+catalog.created_at.replace('T',' '));return;}
    status(needBasic?'高级指标待复核，可勾选仅生成基础数据，或先处理数据审查。':'图表将在本机生成，首次生成需要稍候。');
    if(allowAuto&&!auto.has(project)&&delivery?.statistics&&delivery?.images&&!needBasic){auto.add(project);await generate();}
   }catch(error){status(error.message,true);}finally{controls();}
  }
  async function generate(){if(busy||boot?.job?.running)return;busy=true;controls();downloadStatus();try{
   // Flush current recording before the same reviewed production renderer runs.
   if(window.JETTRecordModel)await window.JETTRecordModel.audit();
   const current=await(await fetch('/api/bootstrap')).json();if(current.current_project?.path!==project)throw Error('当前比赛已变化，请重新打开图库。');boot=current;
   const job=await api('/api/generate',{project,images:true,video:false,gallery:true,basic_only:$('jcgBasic').checked});boot.job=job;status('正在本机生成图表，可继续浏览已有图片。');schedule();
  }catch(error){status(error.message,true);}finally{busy=false;controls();}}
  async function downloadItems(ids,archive){
   if(busy||!catalog||!ids.length)return;
   const expected=project,key=catalog.key,allow_stale=!!catalog.stale;
   busy=true;controls();
   try{
    if(allow_stale&&!await confirmOlderCharts())return;
    if(expected!==project||catalog?.key!==key)return;
    downloadStatus('请选择图表下载位置。');
    const result=await api('/api/project/charts/export',{project:expected,key,ids,archive,allow_stale});
    if(expected!==project)return;
    if(result.cancelled)downloadStatus('已取消下载。');
    else downloadStatus(t('图表已保存')+' · '+result.count,result);
   }catch(error){
    if(expected===project){downloadStatus(error.message,null,true);load(false);}
   }finally{busy=false;controls();}
  }
  async function open(){await window.JETTPreview.open();window.JETTPreview.showPage('charts');await load();}
  tab.onclick=()=>{window.JETTPreview.showPage('charts');load();};top.onclick=open;$('jcgGenerate').onclick=generate;
  $('jcgCategory').onchange=e=>{category=e.target.value;render();};$('jcgSearch').oninput=e=>{query=e.target.value.trim().toLocaleLowerCase();render();};$('jcgSelect').onclick=()=>{view.forEach(i=>selected.add(i.id));render();};$('jcgClear').onclick=()=>{selected.clear();render();};$('jcgDownload').onclick=()=>downloadItems([...selected],$('jcgFormat').value==='zip');$('jcgAll').onclick=()=>downloadItems(catalog.items.map(i=>i.id),$('jcgFormat').value==='zip');
  $('jettPreview').addEventListener('close',()=>{clearTimeout(timer);if(zoom.open)zoom.close();});new MutationObserver(()=>{const filters=$('jettPreview').querySelector('.jett-preview-filters');if(filters)filters.hidden=!panel.hidden;if(panel.hidden)clearTimeout(timer);}).observe(panel,{attributes:true,attributeFilter:['hidden']});
  document.addEventListener('jett:preview-refreshed',()=>{if(!panel.hidden)load(false);});
  document.addEventListener('jett:settings',()=>{if(!panel.hidden)load(false);});
  const finish=$('jettFinishDialog');if(finish){const button=make('button','查看图表与下载');button.id='jettFinishCharts';button.type='button';button.hidden=true;finish.querySelector('.jett-finish-actions').append(button);button.onclick=()=>{finish.close();open();};document.addEventListener('jett:finish-stage',e=>{button.hidden=!['choose','success','error'].includes(e.detail);});}
  window.JETTChartGallery={open,refresh:load};
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
