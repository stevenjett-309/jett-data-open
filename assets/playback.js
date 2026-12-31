(() => {
  'use strict';
  window.JETTPlayback = {
    attach(video, report) {
      const native = Object.fromEntries(['src','currentSrc','currentTime','duration','playbackRate','defaultPlaybackRate'].map(key => [key,Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,key)]));
      let basis=1, original='', duration=NaN, pending=null, resume=false, desired=1, generation=0, polling=null, request=null, ready=null, rejected=false;
      const read=key=>native[key].get.call(video), write=(key,value)=>native[key].set.call(video,value);
      const t=text=>window.JETTI18n?.translate(text)||text;
      const status=(text,progress)=>report(t(text)+(progress===undefined?'':' '+progress+'%'));
      function sourceInfo(){try{const url=new URL(original,location.href);if(url.pathname!=='/api/project/video-content')return null;return {url,name:url.searchParams.get('name'),project:url.searchParams.get('project'),token:url.searchParams.get('token')};}catch(_){return null;}}
      function cancel(){generation++;if(polling)clearTimeout(polling);polling=null;request=null;ready=null;rejected=false;}
      function switchView(factor,data){
        if(basis===factor||!original)return;
        pending=video.currentTime;resume=!video.paused;video.pause();
        basis=factor;if(data)duration=data.duration;
        const url=new URL(original,location.href);if(factor===1)url.searchParams.delete('view');else url.searchParams.set('view','smooth');
        write('src',url.href);write('defaultPlaybackRate',desired/basis);write('playbackRate',desired/basis);video.load();
      }
      async function ensure(start=true){
        if(desired<=2){if(basis!==1)switchView(1);status('');return;}
        if(rejected){status('流畅播放副本无法读取，已切回原视频。');return;}
        if(ready){switchView(ready.basis,ready);status('流畅倍速播放已启用');return;}
        if(request)return;
        const info=sourceInfo();if(!info)return;
        const stamp=generation;
        request=(async()=>{
          const query=new URLSearchParams({name:info.name,project:info.project});
          const response=await fetch('/api/project/playback'+(start?'':'?'+query),{
            method:start?'POST':'GET',headers:{'X-JETT-Token':info.token,'Content-Type':'application/json'},
            ...(start?{body:JSON.stringify({name:info.name,project:info.project})}:{})
          });
          const data=await response.json();if(!response.ok)throw Error(data.error||'无法准备流畅倍速播放。');
          if(stamp!==generation)return;
          if(data.status==='ready'){ready=data;if(desired>2){switchView(data.basis,data);status('流畅倍速播放已启用');}}
          else if(data.status==='failed')status('流畅倍速准备失败，可重新选择倍速重试。');
          else {status('正在准备流畅倍速播放…',data.progress||0);polling=setTimeout(()=>{polling=null;ensure(false);},1200);}
        })();
        try{await request;}catch(_){if(stamp===generation)status('流畅倍速准备失败，可重新选择倍速重试。');}
        finally{if(stamp===generation)request=null;}
      }
      Object.defineProperty(video,'src',{configurable:true,get:()=>original||read('src'),set(value){
        cancel();original=new URL(String(value),location.href).href;duration=NaN;basis=1;pending=null;resume=false;
        write('src',original);write('defaultPlaybackRate',desired);write('playbackRate',desired);status('');
      }});
      Object.defineProperty(video,'currentSrc',{configurable:true,get:()=>read('currentSrc')?(original||read('currentSrc')):''});
      Object.defineProperty(video,'duration',{configurable:true,get:()=>video.dataset.live==='true'?read('duration'):Number.isFinite(duration)?duration:read('duration')*basis});
      Object.defineProperty(video,'currentTime',{configurable:true,get:()=>pending===null?Math.min(Number.isFinite(duration)?duration:Infinity,read('currentTime')*basis):pending,set(value){
        const time=Math.max(0,Number(value));if(pending!==null)pending=time;write('currentTime',time/basis);
      }});
      for(const key of ['playbackRate','defaultPlaybackRate'])Object.defineProperty(video,key,{configurable:true,get:()=>read(key)*basis,set(value){
        desired=Number(value);write(key,desired/basis);queueMicrotask(()=>ensure());
      }});
      function finishSeek(){
        if(pending===null||video.readyState<1)return;
        if(Math.abs(read('currentTime')*basis-pending)>.15)return;
        pending=null;const play=resume;resume=false;if(play)video.play().catch(()=>{});
      }
      video.addEventListener('loadedmetadata',()=>{
        if(basis===1 && video.dataset.live!=='true')duration=read('duration');
        write('defaultPlaybackRate',desired/basis);write('playbackRate',desired/basis);
        if(pending!==null){write('currentTime',Math.min(pending,Math.max(0,video.duration-.02))/basis);if(!video.seeking)finishSeek();}
        ensure();
      });
      video.addEventListener('seeked',finishSeek);
      video.addEventListener('error',()=>{if(basis!==1){rejected=true;ready=null;switchView(1);status('流畅播放副本无法读取，已切回原视频。');}});
      return { get basis(){return basis;}, get original(){return original;}, get nativeTime(){return read('currentTime');}, get nativeRate(){return read('playbackRate');}, prepare:()=>ensure(), cancel };
    }
  };
})();
