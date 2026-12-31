// Only the recent-match thumbnail is interactive. Its SVG stays the idle
// rendering and its measured points are the sole source for releases.
(() => {
  'use strict';
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  class LibraryCourt extends HTMLElement {
    connectedCallback() {
      if (!this.spots?.length || this.dispose) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('aria-label', window.JETTI18n?.translate('投篮点位') || '投篮点位');
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('2d');
      if (!context) return;
      button.append(canvas);
      this.append(button);
      this.dispose = attach(this, button, canvas, context);
    }
    disconnectedCallback() {
      this.dispose?.();
      this.dispose = null;
    }
  }

  function attach(root, button, canvas, c) {
    const spots = root.spots.map(spot => ({...spot, heat:0}));
    const events = new AbortController();
    const options = {signal:events.signal};
    const palette = {};
    function readColors() {
      const style = getComputedStyle(root);
      const dark = document.documentElement.matches('[data-jett-theme=dark],[data-ui-contrast=light]');
      palette.teams = Array.from('abcdef', key => style.getPropertyValue('--jh-team-'+key).trim());
      palette.bg = style.getPropertyValue('--jh-paper').trim();
      palette.ink = style.color;
      palette.steel = dark ? '#c7d1dd' : '#495467';
      palette.glass = dark ? '#39404c' : '#f1f5fa';
      palette.rim = dark ? '#ff934f' : '#ed7134';
      palette.mist = dark ? '#2d3138' : '#edf1f6';
    }
    const teamColor = spot => palette.teams[spot.team];
    const pointer = {x:180, y:90};
    let keyboardSpot = null, pickSpot = false;
    const tau = 2 * Math.PI;
    const mix = (a,b,t) => a+(b-a)*t;
    const limit = v => Math.max(0, Math.min(1,v));
    const smooth = (a,b,v) => {
      const f = limit((v-a)/(b-a));
      return f*f*(3-2*f);
    };
    let active = false, pinned = false, hover = false, timed = 0;
    let frame = 0, last = null, now = 0, candidate = null, changedAt = 0, fired = null;
    let flights = [];
    const axis = () => ({p:0, v:0});
    const lift = axis(), yaw = axis(), pitch = axis();
    // A critically damped spring keeps its velocity on a quick reversal.
    const relax = (slot, end, speed, dt) => {
      const offset = slot.p-end;
      const k = slot.v + speed*offset;
      const damp = Math.exp(-speed*dt);
      slot.p = end + (offset+k*dt)*damp;
      slot.v = (slot.v-speed*k*dt)*damp;
      if (Math.abs(slot.p-end)<.00035 && Math.abs(slot.v)<.005) {
        slot.p=end; slot.v=0;
      }
    };
    // Leave space for markers at the two nearest corners when tilting.
    const inset=spots.some(s=>s.y>148 && Math.abs(s.x-180)>163) ? .067 : .024;
    // Orthogonal court coordinates, projected around the same fixed rim.
    function camera(){
      const l = lift.p;
      const tilt = (43 + 3*pitch.p) * Math.PI/180 * l;
      const cos = Math.cos(tilt), sin = Math.sin(tilt);
      const turn = yaw.p*.037*l;
      return (x,y,z=0) => {
        const a = x-180, b = y-90;
        const side = a*Math.cos(turn)-b*Math.sin(turn);
        const forward = b*Math.cos(turn)+a*Math.sin(turn);
        const scale = (1-inset*l)/(1-(forward*sin+z*(1-cos))/910);
        return {x:180+side*scale, y:90+4*l+(forward*cos-z*sin)*scale, scale};
      };
    }
    function shape(pts, color, width, opacity=1, fill=null) {
      if(opacity<=0) return;
      c.globalAlpha=limit(opacity);
      c.beginPath();
      c.moveTo(pts[0].x,pts[0].y);
      for(let i=1;i<pts.length;i++) c.lineTo(pts[i].x,pts[i].y);
      if(fill){ c.fillStyle=fill; c.fill() }
      if(color && width){ c.lineWidth=width; c.strokeStyle=color; c.stroke() }
    }
    function oval(x,y,rx,ry,fill,alpha,stroke,width){
      if(alpha<=0 || rx<=0 || ry<=0) return;
      c.globalAlpha=limit(alpha);
      c.beginPath(); c.ellipse(x,y,rx,ry,0,0,tau);
      if(fill){c.fillStyle=fill;c.fill()}
      if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}
    }
    const sequence = (n, f) => Array.from({length:n+1},(_,i)=>f(i/n));
    function floor(project,l){
      const p=palette;
      const line = pts => shape(pts,p.ink,1.08,.27+.11*l);
      const key=[project(118,6),project(118,101),project(242,101),project(242,6)];
      shape(key,null,0,.64*l,p.mist);
      c.beginPath();
      for(let y=4.5;y<180;y+=9) {
        for(let x=13.5;x<355;x+=9){
          const q=project(x,y), r=q.scale*1.24;
          c.moveTo(q.x+r,q.y);
          c.ellipse(q.x,q.y,r,r*(1-.25*l),0,0,tau);
        }
      }
      c.fillStyle=p.ink; c.globalAlpha=.16-.07*l; c.fill();
      line([project(15,171),project(15,6),project(345,6),project(345,171)]);
      const arc=sequence(72,t=>{
        const u=1-t;
        return project(42*u*u*u+168*u*u*t+912*u*t*t+318*t*t*t,78+315*u*t);
      });
      line([project(42,6),...arc,project(318,6)]);
      line(key);
      line([project(153,6),project(153,56),project(207,56),project(207,6)]);
      for(const dir of [-1,1]){
        if(dir<0) c.setLineDash([4,4]);
        line(sequence(48,t=>project(180-34*Math.cos(t*Math.PI),101+dir*26*Math.sin(t*Math.PI))));
        c.setLineDash([]);
        for(const y of [34,51,68,85]) line([project(180+dir*62,y),project(180+dir*67,y)]);
      }
    }
    function marks(project,l){
      const p=palette;
      const paint = s => {
        const q=project(s.x,s.y);
        const f=s.heat, col=teamColor(s);
        const r=(3.6+1.13*f)*q.scale;
        const opacity=1-l*(.32- .32*f);
        if(f>.001){
          oval(q.x,q.y,11.4,11.4,col,.115*f);
          oval(q.x,q.y,8.1,8.1,null,.58*f,col,1);
        }
        oval(q.x,q.y,r,r,col,opacity,p.bg,1);
      };
      for(const s of spots) if(s.heat<.35) paint(s);
      for(const s of spots) if(s.heat>=.35) paint(s);
    }
    function basket(project,l,hit,front){
      const p=palette, q=project(180,38,28);
      const rx=5+3.15*l, ry=5-1.9*l, net=13*l+hit*3;
      if(!front){
        const top=project(180,28,45);
        const base=project(180,28,21);
        const mid=project(180,28,28);
        const shadow=project(180,38);
        oval(shadow.x,shadow.y,9,3,p.steel,.08*l);
        shape([base,project(180,28)],p.ink,2,.32*l);
        const glass=project(180,28,43);
        const w=18+3*l;
        const h=base.y-glass.y;
        if(h>.02){
          c.beginPath();
          c.roundRect(glass.x-w,glass.y,w*2,h,Math.min(2,h/2));
          c.fillStyle=p.glass;c.globalAlpha=.93*l;c.fill();
          c.strokeStyle=p.steel;c.lineWidth=1.05;c.globalAlpha=.69*l;c.stroke();
          shape([{x:mid.x-7,y:mid.y},{x:mid.x-7,y:top.y+5*l},{x:mid.x+7,y:top.y+5*l},{x:mid.x+7,y:mid.y}],p.steel,.98,.52*l);
        }
        shape([{x:mid.x-w,y:base.y},{x:mid.x+w,y:base.y}],p.ink,1.65,.55);
        shape([mid,{x:q.x,y:q.y-ry}],p.ink,1.4,.56);
        oval(q.x,q.y,rx,ry,p.bg,.93);
        oval(q.x,q.y,rx,ry,null,.54,p.ink,1.6);
        oval(q.x,q.y,rx,ry,null,l,p.rim,1.75);
      } else {
        for(const d of [-1,1]){
          for(let i=0;i<=4;i++){
            const a=(i/2-1)*7.55;
            const b=Math.min(4.8,Math.max(-4.8,a*.61+d*3.5));
            shape([{x:q.x+a,y:q.y+1.1},{x:q.x+b,y:q.y+net}],p.steel,.77,.46*l);
          }
        }
        oval(q.x,q.y+net,4.8,1.15,null,.45*l,p.steel,.75);
        shape(sequence(24,t=>({x:q.x+rx*Math.cos(Math.PI*t),y:q.y+ry*Math.sin(Math.PI*t)})),p.rim,1.95,l);
        if(hit>0) oval(q.x,q.y,rx+5*(1-hit),ry+2.5*(1-hit),null,.36*hit,p.rim,1);
      }
    }
    function basketball(q,r,angle,col,alpha){
      const p=palette;
      c.save(); c.translate(q.x,q.y); c.rotate(angle);
      oval(0,0,r,r,col,alpha,p.bg,1.1);
      c.clip();
      c.lineWidth=.68; c.strokeStyle=p.bg; c.globalAlpha=alpha*.73;
      c.beginPath(); c.moveTo(-r,0); c.lineTo(r,0);
      c.moveTo(-.2*r,-r); c.quadraticCurveTo(.38*r,0,-.2*r,r);
      for(const sign of [-1,1]){
        c.moveTo(sign*r,-r); c.quadraticCurveTo(sign*.05*r,0,sign*r,r);
      }
      c.stroke();
      c.restore();
    }
    // The screen-space parabola meets the projected rim even as the court tilts.
    function throwBall(f,project,l){
      const col=teamColor(f.spot), t=(now-f.start)/f.duration;
      const s=f.spot;
      const from=project(s.x,s.y,0), rim=project(180,38,28);
      const distance=Math.hypot(s.x-180,s.y-38);
      const peak= Math.max(8,Math.min(from.y,rim.y)-12-21*limit(distance/144));
      const arc=(Math.sqrt(Math.max(0,from.y-peak))+Math.sqrt(Math.max(0,rim.y-peak)))**2;
      const at=u=>({x:mix(from.x,rim.x,u),y:mix(from.y,rim.y,u)-arc*u*(1-u)*l});
      const alpha=l*(1-smooth(1.03,1.49,t));
      if(alpha<=0) return;
      const end=Math.min(t,1);
      const start=smooth(.66,1.42,t)*.94;
      const path=sequence(50,k=>at(mix(start,end,k)));
      const q=at(end);
      if(t<1) {
        const shadow=project(mix(s.x,180,t),mix(s.y,38,t));
        oval(shadow.x,shadow.y,5.8,2.65,palette.steel,.135*alpha);
      }
      shape(path,col,1.35,.47*alpha);
      const tail=sequence(25,k=>at(mix(Math.max(start,end-.24),end,k)));
      for(let j=1;j<tail.length;j++){
        const a=j/(tail.length-1);
        shape([tail[j-1],tail[j]],col,1.4+a*2.1,a*.57*alpha*(1-smooth(1,1.15,t)));
      }
      const fall=Math.max(0,t-1);
      const opacity=alpha*(1-smooth(.07,.225,fall));
      if(opacity>.001){
        q.y+=(fall*95+fall*fall*117)*l;
        const size=4.2+smooth(0,.12,t)*1.25+Math.sin(Math.PI*end)*.85;
        basketball(q,size*mix(from.scale,rim.scale,end),t*-5.2,col,opacity);
      }
    }
    function draw(){
      c.setTransform(canvas.width/360,0,0,canvas.height/180,0,0);
      c.clearRect(0,0,360,180);
      c.lineCap='round'; c.lineJoin='round';
      const project=camera(), l=lift.p;
      floor(project,l);
      marks(project,l);
      const hit=flights.reduce((a,f)=>{
        const t=(now-f.start)/f.duration;
        return Math.max(a,smooth(.97,1.09,t)*(1-smooth(1.09,1.34,t)));
      },0)*l;
      basket(project,l,hit,false);
      for(const f of flights)throwBall(f,project,l);
      basket(project,l,hit,true);
      c.globalAlpha=1;
    }
    function nearest(){
      const project=camera();
      let winner = null, best = Infinity;
      for(const s of spots){
        const q=project(s.x,s.y);
        const d=Math.hypot(q.x-pointer.x,q.y-pointer.y)-(s===candidate ? 3.1:0);
        if(d<best){best=d;winner=s}
      }
      return winner;
    }
    function tick(time){
      frame=0;
      const dt=last===null?1/90:Math.max(0,Math.min(.052,(time-last)/1000));
      now+=dt; last=time;
      const moving=active && !reduce.matches;
      const tx=moving ? (pointer.x-180)/180:0, ty=moving ? (pointer.y-90)/90:0;
      // Pick against the last visible frame. Tilting the floor under a still
      // pointer must not select another shot in a crowded paint area.
      if(active && (pickSpot || keyboardSpot || !candidate)){
        const spot=keyboardSpot || nearest();
        pickSpot=false;
        if(spot!==candidate){candidate=spot;changedAt=now}
      }
      relax(lift,moving?1:0,active?17:16,dt);
      relax(yaw,tx,14,dt); relax(pitch,ty,14,dt);
      let settling=false;
      for(const s of spots){
        const next=active && candidate===s ? 1:0;
        s.heat=mix(next,s.heat,Math.exp(-dt*(next?23:14)));
        if(Math.abs(next-s.heat)<.003) s.heat=next;
        else settling=true;
      }
      // Commit only a settled target. Never queue every point swept by the cursor.
      const previous=flights[flights.length-1];
      if(moving && candidate && fired!==candidate && now-changedAt>.095 && lift.p>.73 &&
        (!previous || now-previous.start>previous.duration*1.06)){
        fired=candidate;
        const dist=Math.hypot(fired.x-180,fired.y-38);
        flights.push({spot:fired,start:now,duration:0.76*(.7+.3*limit(dist/142))});
      }
      flights=flights.filter(f=>now-f.start<f.duration*1.5 && lift.p>.002);
      if(!active && lift.p===0){candidate=null;fired=null}
      if(active || lift.p || settling){
        draw();
        root.classList.add('is-playing');
      }else root.classList.remove('is-playing');
      if(settling || flights.length || (moving && fired!==candidate) ||
         lift.p!==Number(moving) || yaw.p!==tx || pitch.p!==ty) schedule();
      else last=null;
    }
    function schedule(){ if(!frame) frame=requestAnimationFrame(tick) }
    function setActive(on){
      if(on && !active && (!flights.length || lift.p<.15))fired=null;
      if(on && !active)resize();
      active=on;
      if(!on){clearTimeout(timed); pinned=false; keyboardSpot=null}
      schedule();
    }
    function point(e){
      const rect=canvas.getBoundingClientRect();
      if(!rect.width || !rect.height)return;
      keyboardSpot=null;
      const x=360*limit((e.clientX-rect.left)/rect.width);
      const y=180*limit((e.clientY-rect.top)/rect.height);
      if(!hover || x!==pointer.x || y!==pointer.y)pickSpot=true;
      pointer.x=x;
      pointer.y=y;
    }
    function playOnce(){
      clearTimeout(timed);
      pinned=true; fired=null; setActive(true);
      timed=setTimeout(()=>{pinned=false;if(!hover)setActive(false)},1920);
    }
    function follow(e){
      if(e.pointerType==='touch' || e.sourceCapabilities?.firesTouchEvents)return;
      point(e);
      if(!hover){hover=true;setActive(true)}
      else schedule();
    }
    function leave(e){
      if(e.pointerType==='touch' || e.sourceCapabilities?.firesTouchEvents)return;
      hover=false; if(!pinned)setActive(false);
    }
    button.addEventListener('pointerenter',follow);
    button.addEventListener('pointermove',follow);
    button.addEventListener('pointerleave',leave);
    button.addEventListener('pointercancel',leave);
    button.addEventListener('pointerdown',point);
    function choose(spot) {
      keyboardSpot=spot;
      pointer.x=spot.x;
      pointer.y=spot.y;
    }
    button.addEventListener('click',e=>{
      if(!e.detail)choose(spots[(spots.indexOf(fired)+1)%spots.length]);
      if(hover){fired=null;setActive(true)}
      else playOnce();
    });
    button.addEventListener('focus',()=>{
      if(button.matches(':focus-visible') && !hover){
        choose(spots[0]);
        setActive(true);
      }
    });
    const close=()=>{hover=false;setActive(false)};
    button.addEventListener('blur',()=>{if(!hover)close()});
    window.addEventListener('keydown',e=>{if(active && e.key==='Escape')close()},options);
    window.addEventListener('blur',close,options);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)close()},options);
    reduce.addEventListener('change',()=>{
      flights=[];fired=null;schedule();
    },options);
    function resize(){
      const size=Math.max(360,Math.round(canvas.clientWidth*Math.max(2,window.devicePixelRatio)/2)*2);
      if(size!==canvas.width){canvas.width=size;canvas.height=size/2}
      readColors();
      if(active || lift.p) schedule();
    }
    const observer=new ResizeObserver(()=>{
      if(!canvas.clientWidth)close();
      else if(active || lift.p)resize();
    });
    observer.observe(canvas);
    return ()=>{
      events.abort();
      observer.disconnect();
      cancelAnimationFrame(frame);
      clearTimeout(timed);
      root.classList.remove('is-playing');
      button.remove();
    };
  }
  customElements.define('jett-library-court',LibraryCourt);
})();
