// Native analysis stays in a local worker. No roster, match or media mutation.
(() => {
  'use strict';
  const M=window.JETTAnalyticsModel;
  const controls=`
    <div id="jaVision" class="ja-row" hidden>
      <button id="jaCalibrate">校准球场</button>
      <select id="jaPreset" aria-label="识别精度">
        <option value="low">低 · 人 3 / 球 6 帧/秒</option>
        <option value="medium" selected>中 · 人 6 / 球 12 帧/秒</option>
        <option value="high">高 · 人 10 / 球 30 帧/秒</option>
      </select>
      <select id="jaDevice" aria-label="计算设备">
        <option value="auto">自动加速</option><option value="cpu">CPU</option>
      </select>
      <label title="额外采样追踪画面中的球，不推断场地坐标"><input id="jaDetectBall" type="checkbox">追踪球</label>
      <span class="ja-space"></span>
      <button class="ja-main" id="jaAnalyze">开始识别</button>
    </div>`;
  const progress=`<div id="jaJob" class="ja-row" hidden>
    <span id="jaJobText" role="status"></span>
    <progress max="1" value="0" id="jaProgress"></progress>
    <span id="jaEta"></span><button id="jaBackground">后台运行</button><button id="jaCancelJob">取消任务</button>
  </div>`;
  const review=`<div id="jaReview" class="ja-row" hidden>
    <span id="jaReviewInfo"></span>
    <button id="jaAccept">确认轨迹</button><button id="jaReject">拒绝</button>
    <span class="ja-space"></span>
    <select id="jaOther" aria-label="另一条轨迹"></select>
    <button id="jaMerge" title="合并前后拆开的轨迹">合并</button>
    <button id="jaSwap" title="交换两人从当前时刻开始的点位">从此交换</button>
  </div>`;

  function attach({$,api,ask,pause,seek,notify,select,changed,draw,state,setBusy,fork}) {
    $('Range').insertAdjacentHTML('afterend',controls);
    const lowPreset=$('Preset').options[0], standardLow=lowPreset.textContent;
    $('Work').insertAdjacentHTML('beforebegin',progress);
    $('Tools').insertAdjacentHTML('afterbegin',review);
    // This small network spends more time transferring CoreML partitions on our
    // Mac benchmark than running the CPU graph. The accelerator remains selectable.
    if(navigator.platform?.startsWith('Mac')) $('Device').value='cpu';
    $('Origin').insertAdjacentHTML('afterend',
      '<label id="jaBoxLabel" hidden><input id="jaBoxes" type="checkbox" checked>检测框</label>'+
      '<label id="jaTrailLabel" title="仅显示原片球框和近期采样。虚线框只标出可见区域，球心未知。" hidden><input id="jaBallTrail" type="checkbox" checked>球迹</label>');
    const canvas=document.createElement('canvas');
    canvas.id='jaDetections';
    const ctx=canvas.getContext('2d');
    const current=()=>state().clip.tracks.find(t=>t.id===state().selected);
    const call=(action,data)=>api('vision/'+action,data);
    const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
    let job=null, cancelled=false, hits=[], lastDraw='';
    const reset=()=>{
      lastDraw='';hits=[];canvas.remove();
      $('Place').checked=false;
      $('BoxLabel').hidden=$('TrailLabel').hidden=true;
    };

    function render(){
      const {clip,video,tab}=state();
      const active=video && !clip.simulated && !!M.courts[clip.sport];
      const info=clip.analysis;
      const tr=current();
      $('Vision').hidden=!active || tab!=='Capture';
      if(!video && tab==='Capture') $('Legend').textContent='选择有原片的篮球、足球或排球比赛，即可校准并识别。';
      const football=clip.sport==='football';
      lowPreset.textContent=football?'低 · 人 3 / 球 6，短时最高 30 帧/秒':standardLow;
      $('Preset').title='目标采样率，勾选「追踪球」后才会采样球。实际帧数受原片限制。'+
        (football?'低档追踪球每秒采样 6 帧，短时最高 30 帧。远景球员较小时，建议用高档分区检测。':'');
      $('Calibrate').textContent=clip.calibration?'调整校准 · '+clip.calibration.length+' 点':'校准球场';
      $('Analyze').textContent=info?'重新识别':'开始识别';
      $('Analyze').disabled=!clip.calibration;
      const ball=clip.tracks.find(t=>t.kind==='ball' && t.review);
      $('BoxLabel').hidden=!info || !clip.tracks.some(t=>t.kind==='player' && t.review);
      $('TrailLabel').hidden=!ball;
      if(info && video && !canvas.isConnected) $('Media').append(canvas);
      const pending=clip.tracks.filter(t=>t.review==='pending').length;
      if(info){
        const stop=info.stop?' · '+info.stop.t.toFixed(2)+' 秒已停追，需重新校准':'';
        const burst=info.ballBurstHz?'，短时最高 '+info.ballBurstHz+' 帧/秒':'';
        const replay=tab==='Replay' && clip.sport==='basketball' && info.ball;
        const note=!replay?'球迹仅限画面':!$('Actions').hidden?'推测动作不计入统计':
          (info.preset==='high'?'未识别到连续动作':'未识别到连续动作，可试高档');
        const sample=ball?' · '+note+(info.ballHz?' · '+info.ballHz+' 帧/秒'+burst:''):'';
        $('Legend').textContent=`本地追踪 · ${pending} 条待确认 · 虚线为估算 · ${info.samples} 帧${sample}${stop}`;
      }
      lastDraw='';
      $('Review').hidden=!active || !tr || (!tr.review && clip.tracks.length<2);
      if($('Review').hidden)return;
      const label=tr===ball?'画面球迹 · '+tr.points.filter(p=>p.box).length+' 个采样':tr.id;
      $('ReviewInfo').textContent=tr.review ? label+(tr.review==='pending'?' · 待确认':' · 已确认'):'人工轨迹';
      $('Accept').hidden=$('Reject').hidden=!tr.review;
      $('Accept').textContent=tr.review==='accepted'?'撤销确认':tr===ball?'确认球迹':'确认轨迹';
      const others=clip.tracks.filter(t=>t.kind==='player' && t!==tr);
      for (const key of ['Other','Merge','Swap']) $(key).hidden=tr.kind!=='player' || !others.length;
      const other=$('Other'), previous=other.value;
      other.replaceChildren(new Option('选择另一条轨迹',''));
      for(const item of others){
        const label=item.label===item.id?item.id:item.id+' · '+item.label;
        other.add(new Option(label,item.id));
      }
      if(others.some(t=>t.id===previous)) other.value=previous;
      $('Merge').disabled=$('Swap').disabled=!other.value;
    }
    $('Other').onchange=()=>{$('Merge').disabled=$('Swap').disabled=!$('Other').value;};
    $('Accept').onclick=()=>{
      pause();
      const tr=current();
      tr.review=tr.review==='accepted'?'pending':'accepted';
      changed();
    };
    $('Reject').onclick=async()=>{
      const tr=current();
      const manual=tr.kind==='ball'?tr.points.filter(p=>p.source==='manual'):[];
      if(!manual.length){$('Drop').click();return;}
      if(!await ask('移除画面中的自动球迹，保留全部人工标点？','移除球迹'))return;
      tr.points=manual;
      delete tr.review;
      changed();
    };
    async function correct(action){
      pause();
      const {clip,selected}=state();
      const other=$('Other').value;
      try{
        const tracks=window.JETTIdentities[action](clip,selected,other,clip.playhead);
        const merge=action==='merge';
        const msg=merge?`将 ${other} 合并到 ${selected}？`:`从片段 ${clip.playhead.toFixed(3)} 秒起，交换 ${selected} 和 ${other} 的点位？`;
        if(!await ask(msg,merge?'合并':'交换'))return;
        clip.tracks=tracks;
        changed();
      }catch(e){notify(e.message,true);}
    }
    $('Merge').onclick=()=>correct('merge');
    $('Swap').onclick=()=>correct('swap');

    // The ball has its own sampling clock. Keep the latest measured centre
    // only until the next sample is due. Never project it onto the court.
    const sampleHz=info=>info.ballHz || ({low:3,medium:6,high:10}[info.preset]);
    function adjacentBall(a,b,interval){
      // A 24 fps source can yield 41–42 ms gaps even at the 30 Hz setting.
      // Do not stretch the last box over a cut, an edit or a skipped interval.
      return a?.box && b?.box && a.source==='tracking' && b.source==='tracking' &&
        a.method!=='partial' && b.method!=='partial' &&
        !b.breakBefore && a.trackId && a.trackId===b.trackId && b.t-a.t<=1.5*interval+.002;
    }
    function ballPoint(tr,t,info) {
      if(!info || !tr?.review || tr.kind!=='ball' || (info.stop && t>=info.stop.t))return null;
      const idx=M.lower(tr.points,t);
      const i=tr.points[idx]?.t===t?idx:idx-1;
      const p=tr.points[i];
      if(!p?.box || p.source!=='tracking')return null;
      const next=tr.points[i+1], interval=1/sampleHz(info);
      // The next real sample (including an empty one) ends a burst frame.
      // Without a following timestamp, never hold it for a full 6 Hz interval.
      if(info.ballBurstHz){
        if(next?.source==='tracking' && !next.breakBefore && next.t-p.t<=1.5*interval+.002)return p;
      }else if(info.ballHz && adjacentBall(p,next,interval))return p;
      // Stored timestamps are milliseconds apart. At a break the next
      // 30 Hz sample can be only 33 ms away, not a full 33.333 ms.
      const limit=Math.floor(1000/(info.ballBurstHz || sampleHz(info)));
      return Math.round(1000*(t-p.t))<limit?p:null;
    }
    function paintBall(tr,point,info,w,h,unit,selected) {
      const [l,t,r,b]=point.box;
      const color=tr.review==='accepted'?'#74ffcb':'#ffcc51';
      if(point.method==='partial'){
        // Only the visible patch is measured. No centre, radius or trail.
        const box=[l*w,t*h,(r-l)*w,(b-t)*h];
        ctx.save();
        ctx.setLineDash([]);
        ctx.strokeStyle='#091829';ctx.lineWidth=3.5*unit;ctx.strokeRect(...box);
        ctx.setLineDash([3*unit,2*unit]);
        ctx.strokeStyle=color;ctx.lineWidth=(selected?2.4:1.6)*unit;ctx.strokeRect(...box);
        ctx.restore();
        const pad=6*unit;
        hits.push({id:tr.id,t:point.t,l:l-pad/w,top:t-pad/h,r:r+pad/w,b:b+pad/h});
        return {x:l*w-pad,y:t*h-pad,right:r*w+pad,bottom:b*h+pad};
      }
      const center=({box:[l,t,r,b]})=>[(l+r)*w/2,(t+b)*h/2];
      const [x,y]=center(point);
      const radius=Math.max(8*unit,Math.max((r-l)*w,(b-t)*h)*.55+3*unit);
      const interval=1/sampleHz(info);
      let current=point;
      ctx.save();
      ctx.setLineDash([]);
      ctx.lineCap='round';
      // A lack of coordinates is normal for ball boxes. A lack of a box,
      // a manual edit or a different object ID always terminates the trail.
      for(let i=M.lower(tr.points,point.t)-1;i>=0;i--){
        const prev=tr.points[i];
        if(!adjacentBall(prev,current,interval) || point.t-prev.t>.5)break;
        ctx.globalAlpha=.85-(point.t-prev.t);
        ctx.beginPath();ctx.moveTo(...center(prev));ctx.lineTo(...center(current));
        ctx.strokeStyle='#071220';ctx.lineWidth=3.5*unit;ctx.stroke();
        ctx.strokeStyle=color;ctx.lineWidth=1.5*unit;ctx.stroke();
        ctx.beginPath();ctx.arc(...center(prev),2.5*unit,0,Math.PI*2);
        ctx.fillStyle=color;ctx.fill();
        current=prev;
      }
      ctx.globalAlpha=1;
      ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);
      ctx.strokeStyle='#091829';ctx.lineWidth=4.2*unit;ctx.stroke();
      ctx.strokeStyle=color;ctx.lineWidth=2.4*unit;ctx.stroke();
      if(selected) {
        ctx.beginPath();ctx.arc(x,y,radius+4*unit,0,Math.PI*2);
        ctx.strokeStyle='#fff';ctx.lineWidth=1.2*unit;ctx.stroke();
      }
      ctx.restore();
      const reach=radius+5*unit;
      hits.push({id:tr.id,t:point.t,l:(x-reach)/w,top:(y-reach)/h,r:(x+reach)/w,b:(y+reach)/h});
      return {x:x-reach,y:y-reach,right:x+reach,bottom:y+reach};
    }

    // Display only a recent sampled detection, never an interpolated rectangle.
    // The canvas uses the video's intrinsic ratio and the same object-fit as the video.
    function paint(){
      const {clip,video,selected}=state();
      if(!video || !clip?.analysis) return;
      const {stop,preset}=clip.analysis;
      const t=clip.playhead;
      const boxes=!$('BoxLabel').hidden && $('Boxes').checked;
      const trail=!$('TrailLabel').hidden && $('BallTrail').checked;
      const off=(!boxes && !trail) || !!(stop && t>=stop.t);
      canvas.hidden=off;
      if(off){hits=[];lastDraw='';return;}
      const age=1/({low:3,medium:6,high:10}[preset]);
      const samples=[];
      let ball, observed;
      for(const tr of clip.tracks){
        if(!tr.review || ($('Solo').checked && tr.id!==selected)) continue;
        if(tr.kind==='ball'){
          if(trail){
            ball=tr;
            observed=ballPoint(tr,t,clip.analysis);
          }
          continue;
        }
        if(!boxes)continue;
        const idx=M.lower(tr.points,t);
        const p=tr.points[tr.points[idx]?.t===t?idx:idx-1];
        if(!p?.box || t-p.t>age+.016)continue;
        samples.push([tr,p]);
      }
      const key=selected+'|'+(observed?.t??'')+'|'+samples.map(([tr,p])=>tr.id+':'+tr.review+':'+p.t).join(',');
      if(key===lastDraw)return;
      lastDraw=key;
      if(canvas.width!==video.videoWidth || canvas.height!==video.videoHeight){
        canvas.width=video.videoWidth;canvas.height=video.videoHeight;
      }
      const w=canvas.width,h=canvas.height;
      ctx.clearRect(0,0,w,h);hits=[];
      const unit=Math.max(1,w/700);
      ctx.font=`600 ${11*unit}px system-ui`;
      const labels=[];
      const priority=tr=>tr.id===selected?2:tr.review==='accepted'?1:0;
      for(const [tr,p] of samples.sort(([a],[b])=>priority(a)-priority(b))){
        const [l,top,r,b]=p.box;
        const x=l*w,y=top*h;
        const picked=tr.id===selected;
        const fill=picked?'#ffe28b':tr.review==='accepted'?'#67eac3':'#aad9ff';
        const unknown=p.visibility==='missing';
        ctx.strokeStyle=fill;ctx.lineWidth=(picked?2:1)*unit;ctx.fillStyle=fill;
        ctx.setLineDash(unknown?[3*unit,3*unit]:[]);
        ctx.strokeRect(x,y,(r-l)*w,(b-top)*h);
        const label=tr.id+(unknown?' ?':'')+(picked?' '+Math.round(p.score*100)+'%':'');
        hits.push({id:tr.id,l,top,r,b,t:p.t});
        labels.push({id:tr.id,t:p.t,x,y,fill,label});
      }
      // Far-side and net-front groups often have boxes narrower than their IDs.
      // Reserve the selected label first. Keep the true box and label as separate
      // click targets, so gaps between stacked labels cannot select a player.
      const occupied=[],line=16*unit;
      if(observed)occupied.push(paintBall(ball,observed,clip.analysis,w,h,unit,ball.id===selected));
      ctx.setLineDash([]);
      for(const {id,t,x,y,fill,label} of labels.reverse()){
        const width=ctx.measureText(label).width+unit*6;
        const tx=Math.max(0,Math.min(x,w-width));
        const first=Math.max(0,y-line);
        let ty=first;
        while(ty>=0 && occupied.some(a=>tx<a.right && tx+width>a.x && ty<a.bottom && ty+line>a.y))
          ty-=line+unit;
        if(ty<0 || first-ty>3.5*line)continue;
        if(ty!==first){
          ctx.strokeStyle=fill;ctx.lineWidth=unit;
          ctx.beginPath();ctx.moveTo(x,ty+line);ctx.lineTo(x,y);ctx.stroke();
        }
        occupied.push({x:tx,y:ty,right:tx+width,bottom:ty+line});
        ctx.fillStyle=fill;ctx.fillRect(tx,ty,width,line);
        ctx.fillStyle='#102139';ctx.fillText(label,tx+unit*3,ty+12*unit);
        hits.push({id,t,l:tx/w,top:ty/h,r:(tx+width)/w,b:(ty+line)/h});
      }
    }
    $('Boxes').onchange=$('BallTrail').onchange=draw;
    $('Media').addEventListener('click',e=>{
      const v=state().video;
      if(!v || !hits.length || e.target!==v || !v.paused)return;
      const box=v.getBoundingClientRect();
      const scale=Math.min(box.width/v.videoWidth,box.height/v.videoHeight);
      const u=(e.clientX-box.left-box.width/2)/(v.videoWidth*scale)+.5;
      const y=(e.clientY-box.top-box.height/2)/(v.videoHeight*scale)+.5;
      const hit=hits.slice().reverse().find(p=>u>=p.l && u<=p.r && y>=p.top && y<=p.b);
      if(hit && e.clientY < box.bottom-48){
        // A box can have an unknown floor point. Keep this exact sample for correction.
        e.preventDefault();e.stopPropagation();seek(hit.t);select(hit.id,true);
      }
    },true);

    function checkRange(clip){
      if($('Start').valueAsNumber!==clip.start || $('End').valueAsNumber!==clip.end)
        throw Error('范围已修改，请先点击「新建片段」。');
    }
    // Previously saved detection runs are immutable when recalibrating or rerunning.
    // Copy only manual measurements and keep their original labels and bindings.
    function fresh(clip){
      const next={...clip,playhead:0};
      if(!clip.analysis) return next;
      delete next.analysis;delete next.id;delete next.revision;
      next.tracks=[];
      for(const tr of clip.tracks){
        const points=tr.points.filter(p=>p.source==='manual');
        if(!points.length && tr.review)continue;
        const item={...tr,points};
        delete item.review;
        if(tr.review){
          let n=1;
          const occupied=id=>clip.tracks.some(t=>t.id===id) || next.tracks.some(t=>t.id===id);
          while(occupied('M'+n))n++;
          item.id='M'+n;
          if(item.label===tr.id)item.label=item.id;
        }
        next.tracks.push(item);
      }
      return next;
    }
    function preserveBallEdits(next,tracks){
      const manual=next.tracks.find(tr=>tr.kind==='ball');
      const ball=tracks.find(tr=>tr.kind==='ball');
      if(!manual || !ball)return;
      // One ball track per clip. A manual position or gap wins at the
      // same timestamp and interrupts the image trail on either side.
      const rows=new Map(ball.points.map(p=>[p.t,p]));
      for(const p of manual.points)rows.set(p.t,p);
      const points=[...rows.values()].sort((a,b)=>a.t-b.t);
      if(!points.some(p=>p.box)){
        tracks.splice(tracks.indexOf(ball),1);
        return;
      }
      ball.points=points.map((p,i)=>p.source==='tracking' && points[i-1]?.source==='manual'
        ? {...p,breakBefore:true}:p);
      next.tracks=next.tracks.filter(tr=>tr!==manual);
    }
    async function canRestart(){
      const {clip,dirty}=state();
      checkRange(clip);
      if(!clip.analysis)return true;
      if(dirty)throw Error('请先保存当前追踪和修正，再另建分析。');
      return ask('将创建新片段并复制人工点。当前追踪和绑定保留在原存档中。','新建分析');
    }
    $('Calibrate').onclick=async()=>{
      const {video,clip}=state();
      try {
        if(!await canRestart())return;
        pause();seek(0);setBusy(true);
        const start=performance.now();
        while(video.seeking || video.readyState<2){
          if(performance.now()-start>8000)throw Error('无法读取片段首帧，请检查录像。');
          await frame();
        }
        const sport=clip.sport;
        const data=await window.JETTCalibration.open({video,sport,pairs:clip.calibration||[],
          preview:pairs=>call('calibrate',{sport,pairs})});
        if(data){
          const next=fresh(clip);
          next.calibration=data.pairs;
          const ball=$('DetectBall').checked;
          fork(next);
          $('DetectBall').checked=ball;
          notify('已应用 '+data.pairs.length+' 个地标。保存片段可保留校准。');
        }
      }catch(e){notify(e.message,true);}
      finally{setBusy(false);}
    };

    const home=document.getElementById('jhAnalytics'), dialog=$('Work').closest('dialog');
    $('Background').onclick=()=>{
      pause();
      home.dataset.task='识别中';
      dialog.close();
    };
    function report(s){
      $('Progress').value=s.progress;
      $('JobText').textContent=s.message;
      $('Eta').textContent=Math.floor(s.progress*100)+'%'+(s.eta!==null?' · 约 '+s.eta+' 秒':'');
      if(!dialog.open)home.dataset.task=Math.floor(s.progress*100)+'%';
    }
    $('CancelJob').onclick=async()=>{
      cancelled=true;
      if(job)try{await call('cancel',{job});}catch(e){notify(e.message,true);}
    };
    $('Analyze').onclick=async()=>{
      const {clip}=state();
      try{
        if(!clip.calibration || !await canRestart())return;
        pause();cancelled=false;
        $('Job').hidden=false;setBusy(true);notify();
        report({progress:0,eta:null,message:'正在准备本地识别…'});
        const next=fresh(clip);
        const ball=$('DetectBall').checked;
        const payload={sport:clip.sport,videoId:clip.videoId,start:clip.start,end:clip.end,pairs:clip.calibration,
          preset:$('Preset').value,device:$('Device').value,ball};
        let s=await call('start',payload);
        job=s.job;
        while(s.status==='running'){
          report(s);
          if(cancelled){await call('cancel',{job});break;}
          await new Promise(resolve=>setTimeout(resolve,240));
          s=await call('status',{job});
        }
        if(cancelled || s.status==='cancelled'){notify('任务已取消，原片段未变。');return;}
        if(s.status!=='done')throw Error(s.message);
        const {tracks,stop,provider,samples,cached,ballHz,ballBurstHz,ballSamples}=s.result;
        preserveBallEdits(next,tracks);
        if(next.tracks.length+tracks.length>256)throw Error('候选过多，请缩短片段。');
        next.analysis={preset:payload.preset,device:payload.device,ball,provider,samples,stop};
        if(ball && ballHz!=null)next.analysis.ballHz=ballHz;
        if(ball && ballBurstHz!=null && clip.sport==='football' && payload.preset==='low')
          next.analysis.ballBurstHz=ballBurstHz;
        if(ball && ballSamples!=null)next.analysis.ballSamples=ballSamples;
        tracks.sort((a,b)=>b.points.filter(p=>p.x!=null).length-a.points.filter(p=>p.x!=null).length);
        next.tracks=[...tracks,...next.tracks];
        next.playhead=clip.playhead;
        $('Boxes').checked=$('BallTrail').checked=true;
        fork(next);
        $('Place').checked=false;draw();
        const count=tracks.filter(tr=>tr.kind==='player').length;
        const source=cached?'命中缓存':provider.replace('ExecutionProvider','');
        const ballNote=ball?tracks.some(t=>t.kind==='ball')?' · 球迹待核对':' · 未找到可靠球框':'';
        notify(`${source} · ${s.seconds} 秒 · ${samples} 帧 · ${count} 条人物候选${ballNote}`+
          (stop?' · '+stop.reason:''));
      }catch(e){
        if(job)await call('cancel',{job}).catch(()=>{});
        notify(e.message,true);
      }finally{
        if(!dialog.open)home.dataset.task='查看任务';
        job=null; $('Job').hidden=true;setBusy(false);
      }
    };
    return {render,paint,ballPoint,reset,destroy:reset};
  }
  window.JETTVision={attach};
})();
