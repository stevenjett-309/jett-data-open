// Manual correspondences between an unletterboxed video frame and JETT's court.
(() => {
  'use strict';
  const clamp = n => Math.min(1, Math.max(0, n));
  const round = n => Math.round(n * 1e5) / 1e5;
  const key = ({x, y}) => 'x' + round(x) + 'y' + round(y);
  // All landmarks are fixed to the same overhead view as the tactical board.
  // Changing the team used to orient events must never flip a calibration.
  function field(sport) {
    const landmarks = [];
    function add(title, x, y) {
      landmarks.push({title, x, y});
    }
    if (sport === 'basketball') {
      add('左篮 · 底线下角', 0, 0);
      add('左篮 · 底线上角', 100, 0);
      add('中线 · 下端', 0, 100);
      add('中线 · 上端', 100, 100);
      add('右篮 · 底线下角', 0, 200);
      add('右篮 · 底线上角', 100, 200);
      for (const [basket, origin, sign] of [['左篮', 0, 1], ['右篮', 200, -1]]) {
        const depth = m => origin + sign * m / .14;
        for (const [title, offset, metres] of [
          ['禁区底线', 2.45, 0], ['罚球线', 2.45, 5.8], ['三分线底角', 6.6, 0],
          ['三分直线与弧交点', 6.6, 1.575 + Math.sqrt(6.75**2 - 6.6**2)]
        ]) {
          add(basket+' · '+title+'（下）', 50-offset/.15, depth(metres));
          add(basket+' · '+title+'（上）', 50+offset/.15, depth(metres));
        }
        add(basket+' · 罚球线中点', 50, depth(5.8));
        add(basket+' · 罚球弧顶', 50, depth(7.6));
        add(basket+' · 三分弧顶', 50, depth(8.325));
      }
      add('中圈 · 圆心', 50, 100);
      add('中圈 · 中线下交点', 38, 100);
      add('中圈 · 中线上交点', 62, 100);
      return {
        landmarks, name:'篮球', limits:[100,200], viewBox:'-1 -1 30 17', unit:1,
        diagram:p=>[p.y*.14,15-p.x*.15],
        lines:`<g fill="none" stroke="currentColor" stroke-width=".095" opacity=".68">
            <rect width="28" height="15"/><path d="M14 0v15"/>
            <circle cx="14" cy="7.5" r="1.8"/>
            <g id="jacHalf"><path d="M0 5.05H5.8v4.9H0 M5.8 5.7a1.8 1.8 0 0 1 0 3.6"/>
              <path d="M0 .9H${1.575+Math.sqrt(6.75**2-6.6**2)}a6.75 6.75 0 0 1 0 13.2H0"/>
              <circle cx="1.575" cy="7.5" r=".225"/></g>
            <use href="#jacHalf" transform="translate(28 0) scale(-1 1)"/>
          </g>`
      };
    }
    if (sport !== 'football' && sport !== 'volleyball')
      throw new Error('该运动暂不支持球场校准。');
    add('场角 · 左上',0,0);
    add('场角 · 右上',1,0);
    add('场角 · 左下',0,1);
    add('场角 · 右下',1,1);
    if (sport === 'football') {
      const arc = Math.sqrt(9.15**2-5.5**2);
      add('中线 · 上端',.5,0);
      add('中线 · 下端',.5,1);
      add('中圈 · 圆心',.5,.5);
      for (const sign of [-1,1]) {
        add('中圈 · 中线交点（'+(sign<0?'上':'下')+'）',.5,(34+sign*9.15)/68);
      }
      for (const [end, sign] of [['左',1],['右',-1]]) {
        const depth=m=>sign>0?m/105:1-m/105;
        for (const [name,d] of [['大禁区',16.5],['小禁区',5.5]]) {
          for (const [side,offset] of [['上',-1],['下',1]]) {
            const y=(34+offset*(3.66+d))/68;
            add(end+name+' · 底线交点（'+side+'）',depth(0),y);
            add(end+name+' · 前角（'+side+'）',depth(d),y);
          }
        }
        add(end+'侧 · 点球点',depth(11),.5);
        add(end+'侧 · 禁区弧上交点',depth(16.5),(34-arc)/68);
        add(end+'侧 · 禁区弧下交点',depth(16.5),(34+arc)/68);
      }
      return {
        landmarks, name:'足球', limits:[1,1], viewBox:'-4 -4 113 76', unit:3.6,
        diagram:p=>[p.x*105,p.y*68],
        lines:`<g fill="none" stroke="currentColor" stroke-width=".34" opacity=".7">
          <rect width="105" height="68"/><path d="M52.5 0v68"/>
          <circle cx="52.5" cy="34" r="9.15"/>
          <g id="jacHalf">
            <path d="M0 13.84H16.5V54.16H0 M0 24.84H5.5V43.16H0
              M16.5 ${34-arc}a9.15 9.15 0 0 1 0 ${2*arc}"/>
            <path d="M0 30.34h-2v7.32h2 M0 1a1 1 0 0 0 1 -1 M0 67a1 1 0 0 1 1 1"/>
          </g>
          <use href="#jacHalf" transform="translate(105 0) scale(-1 1)"/>
        </g>`
      };
    }
    // Use the back edges of the attack lines. The raised net isn't on the ground plane.
    for (const [name,y] of [['上方三米线后缘',6],['地面中线',9],['下方三米线后缘',12]]) {
      add(name+' · 左端',0,y/18);
      add(name+' · 右端',1,y/18);
    }
    return {
      landmarks, name:'排球', limits:[1,1], viewBox:'-2 -1.2 13 20.4', unit:1,
      diagram:p=>[p.x*9,p.y*18],
      lines:`<g fill="none" stroke="currentColor" stroke-width=".085" opacity=".7">
        <rect width="9" height="18"/>
        <rect y="6" width="9" height="6" fill="currentColor" fill-opacity=".08"/>
        <path d="M0 9H9"/>
        <path d="M-1.8 6H0 M9 6h1.8 M-1.8 12H0 M9 12h1.8" stroke-dasharray=".15 .2"/>
      </g>`
    };
  }
  const copy = values => values.map(({u,v,x,y})=>({u,v,x,y}));
  const template = `
    <div class="jac-head">
      <strong id="jacTitle">校准球场</strong>
      <span>固定机位 · 片段首帧</span>
      <button id="jacClose" aria-label="关闭">×</button>
    </div>
    <div class="jac-body">
      <div class="jac-image">
        <div class="jac-tip"><strong id="jacPick"></strong><span>在画面中点选对应位置，可拖动微调</span></div>
        <div class="jac-stage"><div id="jacRatio">
          <canvas id="jacFrame" tabindex="0" aria-label="原片画面，点选地标或拖动已有标记"></canvas>
        </div></div>
        <div class="jac-tools"><span id="jacCount"></span>
          <button id="jacUndo">撤销</button><button id="jacReset">重置</button></div>
      </div>
      <div class="jac-side">
        <strong id="jacSport"></strong>
        <svg id="jacCourt" aria-label="球场地标分布图"></svg>
        <span id="jacAxes" hidden>X 向右，Y 向下 · 按示意图选择地面交点</span>
        <select id="jacLandmark" aria-label="选择球场地标"></select>
        <div id="jacCustom" hidden>
          <label>X<input id="jacX" type="number" min="0" step="any"></label>
          <label>Y<input id="jacY" type="number" min="0" step="any"></label>
        </div>
        <div id="jacList"></div>
      </div>
    </div>
    <div class="jac-footer">
      <span id="jacStatus" role="status"></span>
      <button id="jacCancel">取消</button>
      <button id="jacPreview">预览场线</button>
      <button id="jacApply" disabled>确认应用</button>
    </div>`;

  function open({video, pairs=[], preview, sport='basketball'}) {
    if (document.getElementById('jacDialog')) return Promise.resolve(null);
    if (!video?.videoWidth || !video.videoHeight || video.readyState < 2)
      return Promise.reject(new Error('原片画面尚未就绪，请稍后重新校准。'));
    const court=field(sport);
    const {landmarks, limits:[maxX,maxY]}=court;
    const byKey=new Map(landmarks.map(p=>[key(p),p]));
    const title=p=>byKey.get(key(p))?.title || 'X '+round(p.x)+' · Y '+round(p.y);
    const image=document.createElement('canvas');
    const scale=Math.min(1,2048/Math.max(video.videoWidth,video.videoHeight));
    image.width=Math.round(video.videoWidth*scale);
    image.height=Math.round(video.videoHeight*scale);
    image.getContext('2d').drawImage(video,0,0,image.width,image.height);
    const dlg=document.createElement('dialog');
    dlg.id='jacDialog';
    dlg.dataset.jettPreserve='';
    dlg.dataset.sport=sport;
    dlg.setAttribute('aria-labelledby','jacTitle');
    dlg.innerHTML=template;
    document.body.append(dlg);
    const $=id=>dlg.querySelector('#jac'+id);
    $('Sport').textContent=court.name+'场地标';
    $('Court').setAttribute('viewBox',court.viewBox);
    $('Court').innerHTML=court.lines+'<g id="jacDots"></g>';
    $('Axes').hidden=sport==='basketball';
    for(const [id,max] of [['X',maxX],['Y',maxY]]){
      $(id).max=max;
      $(id).placeholder='0–'+max;
    }
    const canvas=$('Frame'), ctx=canvas.getContext('2d'), select=$('Landmark');
    canvas.width=image.width; canvas.height=image.height;
    $('Ratio').style.maxWidth=(54 * image.width / image.height)+'vh';
    let points=copy(pairs), result=null, dragging=null, busy=false;
    const history=[];
    let revision=0;
    const index=p=>points.findIndex(q=>key(q)===key(p));
    const current=()=>byKey.get(select.value) || {x:$('X').valueAsNumber,y:$('Y').valueAsNumber};
    const valid=p=>p.x>=0 && p.x<=maxX && p.y>=0 && p.y<=maxY;
    const status=(message,error=false)=>{
      $('Status').textContent=message;
      $('Status').classList.toggle('jac-error',error);
    };
    for(const p of landmarks)select.add(new Option(p.title,key(p)));
    select.add(new Option('自定义场地坐标','custom'));
    function choose(p){
      select.value=byKey.has(key(p))?key(p):'custom';
      if(select.value==='custom'){$('X').value=round(p.x);$('Y').value=round(p.y);}
    }
    function next(){
      const first=landmarks.find(p=>index(p)<0);
      if(first) choose(first);
      else select.value='custom';
    }
    function diagram(){
      const dots=$('Dots');
      dots.replaceChildren();
      for(const p of [...landmarks,...points.filter(q=>!byKey.has(key(q)))]){
        const dot=document.createElementNS('http://www.w3.org/2000/svg','circle');
        const label=document.createElementNS(dot.namespaceURI,'title');
        label.textContent=title(p);dot.append(label);
        const [cx,cy]=court.diagram(p);
        dot.setAttribute('cx',cx);
        dot.setAttribute('cy',cy);
        const active=key(p)===key(current());
        dot.setAttribute('r',(active ? .49 : .36)*court.unit);
        dot.setAttribute('class',active?'jac-active':index(p)>=0?'jac-used':'');
        dot.onclick=()=>{choose(p);refresh();};
        dots.append(dot);
      }
    }
    function draw(cursor){
      const w=canvas.width,h=canvas.height;
      const pixel=w/Math.max(1,canvas.clientWidth);
      ctx.drawImage(image,0,0);
      if(result && !dragging){
        ctx.beginPath();
        for(const line of result.lines){
          line.forEach(({u,v},i)=>i?ctx.lineTo(u*w,v*h):ctx.moveTo(u*w,v*h));
        }
        ctx.strokeStyle='#062d42a8';ctx.lineWidth=3.6*pixel;ctx.stroke();
        ctx.strokeStyle='#52ffe3';ctx.lineWidth=1.8*pixel;ctx.stroke();
      }
      const selected=index(current());
      ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.font='bold '+(11*pixel)+'px system-ui';
      points.forEach((p,i)=>{
        const {u,v}=dragging?.i===i?dragging.to:p;
        const x=u*w, y=v*h;
        ctx.fillStyle=i===selected?'#ffce65':'#1450d2';
        ctx.strokeStyle='#fff'; ctx.lineWidth=1.7*pixel;
        ctx.beginPath();ctx.arc(x,y,10*pixel,0,2*Math.PI);ctx.fill();ctx.stroke();
        ctx.fillStyle=i===selected?'#142638':'white';
        ctx.fillText(String(i+1),x,y);
      });
      if(!cursor || canvas.clientWidth<300)return;
      // Display a local magnifier without changing the coordinates of the click.
      const x=cursor.u*w,y=cursor.v*h,r=39*pixel;
      const cx=x+(x<w/2?1:-1)*r*1.6,cy=Math.min(h-r,Math.max(r,y));
      ctx.save();
      ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.clip();
      ctx.fillStyle='#152233';ctx.fillRect(cx-r,cy-r,2*r,2*r);
      ctx.drawImage(image,cx-3*x,cy-3*y,w*3,h*3);
      ctx.beginPath();ctx.moveTo(cx-r,cy);ctx.lineTo(cx+r,cy);
      ctx.moveTo(cx,cy-r);ctx.lineTo(cx,cy+r);
      ctx.strokeStyle='#13263d';ctx.lineWidth=2*pixel;ctx.stroke();
      ctx.strokeStyle='#80ffdf';ctx.lineWidth=pixel;ctx.stroke();
      ctx.restore();
      ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);
      ctx.strokeStyle='white';ctx.lineWidth=2*pixel;ctx.stroke();
    }
    function refresh(){
      const p=current(), i=index(p);
      $('Custom').hidden=select.value!=='custom';
      $('Pick').textContent=valid(p)?(i>=0?'调整 '+(i+1)+' · ':'点选 · ')+title(p):'自定义场地坐标';
      $('Count').textContent='已标注 '+points.length+' 个地标';
      $('Undo').disabled=!history.length;
      $('Reset').disabled=!points.length;
      $('Preview').disabled=points.length<4 || busy;
      $('Apply').disabled=!result || busy;
      $('List').replaceChildren();
      points.forEach((item,n)=>{
        const row=document.createElement('div');
        const edit=document.createElement('button'),remove=document.createElement('button');
        edit.textContent=(n+1)+'　'+title(item);
        edit.classList.toggle('jac-selected',n===i);
        edit.onclick=()=>{choose(item);refresh();};
        remove.setAttribute('aria-label','移除地标 '+(n+1));
        remove.textContent='×';
        remove.onclick=()=>{record();points.splice(n,1);choose(item);refresh();};
        row.append(edit,remove);$('List').append(row);
      });
      diagram();
      draw();
    }
    function invalidate(){
      result=null;revision++;busy=false;
      status('至少选 4 个分散的地标，避免三点共线。');
    }
    function record(){
      history.push(copy(points));
      if(history.length>50)history.shift();
      invalidate();
    }
    function position(e){
      const b=canvas.getBoundingClientRect();
      return {u:clamp((e.clientX-b.left)/b.width),v:clamp((e.clientY-b.top)/b.height)};
    }
    canvas.onpointerdown=e=>{
      if(dragging || e.button!==0)return;
      const at=position(e);
      const distance=p=>Math.hypot((at.u-p.u)*canvas.clientWidth,(at.v-p.v)*canvas.clientHeight);
      const hit=points.findIndex(p=>distance(p)<=11);
      const p=hit>=0?points[hit]:current();
      if(!valid(p)){status('请输入 X 0–'+maxX+' 和 Y 0–'+maxY+' 范围内的数值。',true);return;}
      if(index(p)<0 && points.length>=24){status('最多选取 24 个地标。',true);return;}
      canvas.setPointerCapture(e.pointerId);
      dragging={id:e.pointerId,hit,i:index(p),p,to:at,start:at};
      draw(at);
    };
    canvas.onpointermove=e=>{
      const at=position(e);
      if(dragging && dragging.id===e.pointerId)dragging.to=at;
      draw(at);
    };
    canvas.onpointerup=e=>{
      if(dragging?.id!==e.pointerId)return;
      const {hit,i,p,start}=dragging;
      dragging=null;
      const at=position(e);
      if(hit>=0 && Math.hypot((at.u-start.u)*canvas.clientWidth,(at.v-start.v)*canvas.clientHeight)<2){
        choose(p);refresh();return;
      }
      record();
      const point={x:p.x,y:p.y,...at};
      if(i>=0){points[i]=point;choose(point);}
      else {points.push(point);next();}
      refresh();
    };
    canvas.onpointerleave=()=>{if(!dragging)draw();};
    canvas.onpointercancel=canvas.onlostpointercapture=()=>{if(dragging){dragging=null;draw();}};
    select.onchange=$('X').oninput=$('Y').oninput=refresh;
    $('Undo').onclick=()=>{if(history.length){invalidate();points=history.pop();next();refresh();}};
    $('Reset').onclick=()=>{record();points=[];next();refresh();};
    $('Preview').onclick=async()=>{
      const version=++revision;
      busy=true;result=null;status('正在计算场地投影…');refresh();
      try{
        const response=await preview(copy(points));
        if(version!==revision)return;
        result=response;
        status('请核对青色场线与原片是否重合。'+(points.length>4?' 拟合残差 '+result.errorM.toFixed(2)+' 米。':''));
      }catch(error){
        if(version===revision)status(error.message,true);
      }finally{
        if(version===revision){busy=false;refresh();}
      }
    };
    return new Promise(resolve=>{
      let accepted=null;
      const resize=new ResizeObserver(()=>draw());
      dlg.onkeydown=e=>e.stopPropagation();
      $('Close').onclick=$('Cancel').onclick=()=>dlg.close();
      $('Apply').onclick=()=>{if(result&&!busy&&!dragging){accepted=result;dlg.close();}};
      dlg.onclose=()=>{
        revision++;resize.disconnect();dlg.remove();
        image.width=image.height=canvas.width=canvas.height=0;
        resolve(accepted);
      };
      dlg.showModal();
      next();invalidate();refresh();
      resize.observe(canvas);
    });
  }
  window.JETTCalibration={open};
})();
