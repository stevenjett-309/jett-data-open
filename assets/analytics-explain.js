// Cloud interpretation is isolated from the local timeline, roster and recorder.
(() => {
  'use strict';
  const markup=`
    <header><h3 id="jxTitle">战术解读</h3><button id="jxClose" aria-label="关闭解读">关闭</button></header>
    <div id="jxStatus" role="status">正在核对本地片段…</div>
    <div id="jxReport" hidden>
      <strong id="jxBy"></strong>
      <p>模型解读 · 仅供复核。点击时间回看原片。</p>
      <div id="jxFindings"></div>
      <footer><button id="jxDelete">删除本机解读</button><button id="jxAgain">重新解读</button></footer>
    </div>
    <div id="jxReview" hidden>
      <div class="jx-layout">
        <section>
          <strong id="jxRange"></strong>
          <video controls muted playsinline id="jxPreview" hidden></video>
          <p id="jxCount"></p>
          <p id="jxDraft" hidden>已排除草稿中的比赛事件。</p>
          <p>片段静音，摘要使用代号。画面中的人脸、球衣和记分牌仍可辨认。</p>
          <details><summary>随视频发送的记录</summary><pre id="jxSummary"></pre></details>
        </section>
        <section>
          <label for="jxService">服务商与地域</label>
          <select id="jxService"></select>
          <strong id="jxModel"></strong><p id="jxHost"></p><p id="jxRegion"></p>
          <div id="jxAuth" hidden>
            <label id="jxUseRow"><input type="checkbox" id="jxStored">使用此服务已保存的密钥</label>
            <input id="jxKey" type="password" aria-label="服务商 API Key" placeholder="API Key" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="2048">
            <label id="jxRememberRow"><input type="checkbox" id="jxRemember">成功后保存到系统凭据库</label>
          </div>
          <button id="jxForget">删除此服务的本机密钥</button>
        </section>
      </div>
      <div id="jxConsent" hidden>
        <label><input id="jxUpload" type="checkbox">我有权上传预览中的片段和记录，且所在地区与账号允许使用该服务。</label>
        <label><input id="jxBilling" type="checkbox">我同意按所选服务商的规则计费，解读将保存在本机。</label>
      </div>
      <footer>
        <button id="jxCancel" hidden>取消发送</button>
        <button class="ja-main" id="jxPrepare">本机生成预览</button>
        <button class="ja-main" id="jxSend" hidden disabled>确认上传并调用一次</button>
      </footer>
    </div>
    <details id="jxNames" hidden><summary>代号对照 · 仅本机可见</summary><p></p></details>
  `;

  async function open({dlg,clip,api,seek,time}){
    if(dlg.querySelector('#jxDialog'))return;
    const panel=document.createElement('dialog');
    panel.id='jxDialog';
    panel.setAttribute('aria-labelledby','jxTitle');
    panel.dataset.jettPreserve='';
    panel.innerHTML=markup;
    dlg.append(panel);
    const $=k=>panel.querySelector('#jx'+k);
    const call=(action,data)=>api('explain/'+action,data);
    let options, ticket='', digest, url, timer, busy=false;
    const provider=()=>$('Service').value;
    const status=(message='',bad=false)=>{
      $('Status').textContent=message;
      $('Status').hidden=!message;
      $('Status').classList.toggle('ja-error',bad);
    };
    const showService=()=>{
      const p=options.providers[provider()];
      $('Model').textContent=p.model;
      $('Host').textContent=p.host;
      $('Region').textContent=p.region;
    };
    const enable=()=>{
      $('Send').disabled=busy || !ticket || $('Preview').readyState<2 || !$('Billing').checked || !$('Upload').checked ||
        (!$('Stored').checked && !$('Key').value.trim());
      $('RememberRow').hidden=!options?.secure || $('Stored').checked;
      $('Key').hidden=$('Stored').checked;
    };
    const clear=()=>{
      clearTimeout(timer);
      if(ticket)call('discard',{provider:provider(),token:ticket}).catch(()=>{});
      ticket='';
      $('Preview').pause();$('Preview').removeAttribute('src');$('Preview').load();
      if(url)URL.revokeObjectURL(url);
      url=null;
      $('Key').value='';
      for(const field of ['Stored','Remember','Upload','Billing'])$(field).checked=false;
      for(const k of ['Auth','Consent','Send','Cancel','Preview'])$(k).hidden=true;
      $('Prepare').hidden=false;$('Service').disabled=false;
      enable();
    };
    const close=()=>{
      if(busy)return;
      clear();panel.close();panel.remove();
    };
    $('Close').onclick=close;
    panel.oncancel=e=>{e.preventDefault();close();};
    panel.onkeydown=e=>e.stopPropagation();
    panel.showModal();

    async function perform(message,work){
      if(busy)return;
      busy=true;
      $('Review').inert=$('Report').inert=true;
      $('Close').disabled=true;
      status(message);
      try{await work();}
      catch(e){status(e.message,true);}
      finally{
        busy=false;
        $('Review').inert=$('Report').inert=false;
        $('Close').disabled=false;enable();
      }
    }
    function summary(data){
      digest=data.digest;
      const {duration,events,tracks}=data.evidence;
      $('Count').textContent=events.length+' 条事件 · '+tracks.length+' 条轨迹'+
        (data.bytes?' · '+(data.bytes/1048576).toFixed(2)+' MiB':'');
      $('Range').textContent='原片 '+time(clip.start)+' – '+time(clip.start+duration)+
        (clip.analysis?.stop?'（截止至切镜）':'');
      $('Draft').hidden=!data.draft;
      $('Summary').textContent=JSON.stringify(data.evidence,null,2);
      const names=Object.entries(data.aliases).map(([k,v])=>k+'  '+v);
      $('Names').hidden=!names.length;
      $('Names').querySelector('p').textContent=names.join('　');
    }
    function display(report){
      $('Review').hidden=!!report;$('Report').hidden=!report;
      if(!report){status('仅在确认上传后调用服务商。');return;}
      status();
      $('By').textContent=[options.providers[report.provider]?.name,report.model,
        new Date(report.created*1000).toLocaleString()].join(' · ');
      const list=$('Findings');
      list.replaceChildren();
      if(!report.findings.length)list.textContent='证据不足，没有可核对的结论。';
      for(const finding of report.findings){
        const row=document.createElement('div'),link=document.createElement('button');
        link.textContent=time(finding.at);
        link.title='原片 '+time(clip.start+finding.at);
        link.onclick=()=>{close();seek(finding.at);};
        const kind=document.createElement('strong'),detail=document.createElement('span');
        kind.textContent=finding.kind;detail.textContent=finding.text;
        row.append(link,kind,detail);list.append(row);
      }
    }
    $('Service').onchange=showService;
    $('Preview').onloadeddata=$('Preview').oncanplay=enable;
    $('Preview').onerror=()=>{
      if(ticket){clear();status('当前播放器不能预览视频，未上传。',true);}
    };
    $('Stored').onchange=()=>{$('Key').value='';$('Remember').checked=false;enable();};
    $('Key').oninput=$('Upload').onchange=$('Billing').onchange=enable;
    $('Cancel').onclick=()=>{clear();status('已取消，未上传。');};
    $('Again').onclick=()=>{display(null);status('新解读成功后将替换当前本机解读。');};
    function confirmRemoval(message){
      const question=document.createElement('dialog');
      question.className='ja-question';
      const label=document.createElement('p'),stay=document.createElement('button'),remove=document.createElement('button');
      label.textContent=message;
      stay.textContent='取消';remove.textContent='确认删除';
      stay.onclick=()=>question.close('cancel');
      remove.onclick=()=>question.close('delete');
      question.append(label,stay,remove);panel.append(question);
      question.oncancel=e=>{e.preventDefault();question.close('cancel');};
      question.showModal();
      return new Promise(resolve=>{
        question.onclose=()=>{question.remove();resolve(question.returnValue==='delete');};
      });
    }
    $('Delete').onclick=async()=>{
      if(!await confirmRemoval('删除当前片段的本机解读？'))return;
      perform('正在删除…',async()=>{await call('delete',{digest,confirmed:true});display(null);});
    };
    $('Forget').onclick=async()=>{
      if(!await confirmRemoval('删除 '+options.providers[provider()].name+' 的本机密钥？'))return;
      perform('正在删除…',async()=>{
        await call('forget',{provider:provider(),confirmed:true});$('Stored').checked=false;
        status('已移除此服务的本机密钥。');
      });
    };
    $('Prepare').onclick=()=>perform('正在本机截取静音片段…',async()=>{
      const data=await call('prepare',{clip,provider:provider()});
      ticket=data.token;
      timer=setTimeout(()=>{clear();status('预览已过期，未上传。请重新生成预览。');},300000);
      try{
        const bytes=Uint8Array.from(atob(data.video),c=>c.charCodeAt(0));
        url=URL.createObjectURL(new Blob([bytes],{type:'video/mp4'}));
        $('Preview').src=url;
        summary(data);
        $('Service').disabled=true;
        $('Prepare').hidden=true;
        for(const k of ['Auth','Consent','Send','Cancel','Preview'])$(k).hidden=false;
        status('尚未上传。请核对视频与记录，预览 5 分钟内有效。');
      }catch(e){clear();throw e;}
    });
    $('Send').onclick=()=>perform('已确认调用，正在等待服务商响应…',async()=>{
      const payload={token:ticket,provider:provider(),useSaved:$('Stored').checked,
        key:$('Key').value.trim(),remember:$('Remember').checked,
        upload:$('Upload').checked,billing:$('Billing').checked,region:$('Upload').checked};
      ticket='';clear();
      try{
        const data=await call('send',payload);
        display(data.report);if(data.warning)status(data.warning,true);
      }finally{payload.key='';}
    });
    await perform('正在核对本地片段…',async()=>{
      options=await call('options',{clip});
      for(const [id,p] of Object.entries(options.providers))$('Service').add(new Option(p.name,id));
      $('UseRow').hidden=$('Forget').hidden=!options.secure;
      showService();summary(options);display(options.report);
    });
  }
  window.JETTExplain={open};
})();
