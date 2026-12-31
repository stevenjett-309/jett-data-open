// Read-only, clip-local basketball replay cues from measured image boxes.
// The ball's image coordinates are never treated as a point on the floor.
(function(root){
  'use strict';
  const M=typeof module!=='undefined' && module.exports ? require('./analytics-model.js') : root.JETTAnalyticsModel;
  const {basketball}=M.courts;
  const lerp=(a,b,u)=>a+(b-a)*u;
  const clamp=x=>Math.max(0,Math.min(1,x));
  const validTrack=tr=>tr.review==='accepted'||tr.review==='pending';
  function measured(p,stop){
    const b=p.box;
    return p.source==='tracking' && p.trackId && p.t<stop && p.method!=='partial' &&
      Array.isArray(b) && b.length===4 && b.every(x=>Number.isFinite(x) && x>=0 && x<=1) &&
      b[0]<b[2] && b[1]<b[3];
  }
  // Never cross a manual correction, lost foot, identity edit, deleted
  // observation, or a discontinuity in either of the two sampling clocks.
  function runs(track,hz,stop){
    const groups=[];
    let prev,run;
    const player=track.kind==='player';
    for(const p of track.points){
      if(!measured(p,stop) || (player && (p.visibility!=='visible' ||
        !Number.isFinite(p.x) || !Number.isFinite(p.y)))){prev=null;continue}
      if(!prev || p.breakBefore || p.trackId!==prev.trackId || p.t<=prev.t ||
        p.t-prev.t>1.5/hz+.002 || (player &&
        Math.hypot((p.x-prev.x)*.15,(p.y-prev.y)*.14)>12*(p.t-prev.t)+.05)){
        run={track,points:[],start:p.t};
        groups.push(run);
      }
      run.points.push(p);
      run.end=p.t;
      prev=p;
    }
    return groups;
  }
  // Body and ball measurements use different clocks. Interpolate only a
  // person's box between two verified observations of that same person.
  function proximity(run,row,aspect){
    const {points}=run;
    const i=M.lower(points,row.t), b=points[i], a=b.t===row.t?b:points[i-1];
    const f=a===b?0:(row.t-a.t)/(b.t-a.t);
    const edge=k=>lerp(a.box[k],b.box[k],f);
    const top=edge(1),h=edge(3)-top;
    const centre=(edge(0)+edge(2))*.5*aspect;
    const x=(row.x-centre)/h,y=(row.y-top)/h,size=row.size/h;
    if(h<.04 || Math.abs(x)>.55 || y<-.12 || y>1.15 || size<.047 || size>.26)return null;
    return {run,x,y,h,hand:Math.abs(x)<=.38 && y>=.12 && y<=.67};
  }
  function observe(points,players,aspect){
    return points.map(p=>{
      const [l,t,r,b]=p.box;
      const row={t:p.t,x:(l+r)*.5*aspect,y:(t+b)*.5,size:Math.sqrt((r-l)*aspect*(b-t)),near:[]};
      for(const run of players){
        if(row.t<run.start || row.t>run.end)continue;
        const q=proximity(run,row,aspect);
        if(q)row.near.push(q);
      }
      return row;
    });
  }
  const body=(row,run)=>row.near.find(p=>p.run===run);
  const direction=x=>x<0?-1:1;

  // Map the *observed* descent and rebound onto the sprite's two strokes.
  // Pin the hand contacts and the low frame; remove tiny reversals due to
  // box jitter without moving, inserting or deleting any observation times.
  function bouncePath(samples,floor){
    const low=samples.find(p=>p.t===floor).height;
    const start=samples[0].height,end=samples.at(-1).height;
    let previous=0;
    for(const p of samples){
      const down=p.t<=floor,top=down?start:end;
      const fraction=Math.sqrt(clamp((p.height-top)/(low-top)));
      const phase=down ? .46*fraction : 1-.54*fraction;
      p.phase=Math.max(previous,phase);
      previous=p.phase;
    }
    return samples;
  }

  // Search outwards from a low point to two independent hand contacts.
  // Use both the image displacement and the height relative to the player.
  function contact(rows,i,step,low){
    const floor=rows[i];
    let best=null,last=low.y;
    for(let j=i+step;rows[j] && Math.abs(rows[j].t-floor.t)<=.52;j+=step){
      const row=rows[j], q=body(row,low.run);
      if(!q || q.y>last+.085 || Math.abs(q.x-low.x)>.4)break;
      last=Math.min(last,q.y);
      if(q.y<.23)break;
      if(q.hand && low.y-q.y>=.2 && floor.y-row.y>=.16*low.h &&
        Math.abs(row.t-floor.t)>=.085 && (!best || q.y<best.q.y))best={row,q,j};
    }
    return best;
  }
  function dribbles(rows){
    const result=[];
    for(let i=1;i+1<rows.length;i++){
      const row=rows[i];
      if(row.y<=rows[i-1].y || row.y<rows[i+1].y)continue;
      const candidates=[];
      for(const low of row.near){
        if(low.y<.77 || low.y>1.09 || Math.abs(low.x)>.49)continue;
        const a=contact(rows,i,-1,low), b=contact(rows,i,1,low);
        if(!a || !b || b.j-a.j<3 || b.row.t-a.row.t<.23 ||
          Math.abs(a.q.x-b.q.x)>.38 || Math.max(a.q.h,b.q.h)>1.45*Math.min(a.q.h,b.q.h))continue;
        // A ball crossing another body near the floor does not transfer
        // possession. Either hand contact must have a unique owner.
        if([a,b].some(c=>c.row.near.some(p=>p.hand && p.run!==low.run)))continue;
        const side=direction(a.q.x+low.x+b.q.x);
        const path=bouncePath(rows.slice(a.j,b.j+1).map(r=>({
          t:r.t,height:(body(r,low.run).y+(r.y-row.y)/low.h)*.5
        })),row.t);
        candidates.push({kind:'dribble',from:low.run.track.id,to:low.run.track.id,
          start:a.row.t,floor:row.t,end:b.row.t,side,endSide:side,depth:row.y,path});
      }
      if(candidates.length===1)result.push(candidates[0]);
    }
    // Camera noise at impact can produce two low frames separated by
    // a small upward jitter. Count one bounce per pair of hand contacts.
    const unique=[];
    for(const cue of result.sort((a,b)=>a.start-b.start)){
      const last=unique.at(-1);
      if(!last || cue.start>=last.end){unique.push(cue);continue}
      if(last.from!==cue.from){
        last.ambiguous=true;
        last.end=Math.max(last.end,cue.end);
      }else if(!last.ambiguous && cue.depth>last.depth)unique[unique.length-1]=cue;
    }
    return unique.filter(a=>!a.ambiguous);
  }
  function touches(rows){
    const groups=[];
    let group;
    for(let i=0;i<rows.length;i++){
      const hands=rows[i].near.filter(q=>q.hand).sort((a,b)=>Math.abs(a.x)-Math.abs(b.x));
      if(!hands.length || (hands[1] && Math.abs(hands[1].x)-Math.abs(hands[0].x)<.2)){
        group=null;continue;
      }
      const q=hands[0];
      if(!group || group.run!==q.run){
        group={run:q.run,first:i};
        groups.push(group);
      }
      group.last=i;
    }
    return groups.filter(g=>g.last>g.first && rows[g.last].t-rows[g.first].t>=.03);
  }
  // A flight passing in front of a defender is not a release. Require a
  // short spell of co-motion before departure, and a controlled arrival.
  function control(rows,g,release){
    const step=release?-1:1, edge=release?g.last:g.first;
    for(let j=edge;j>=g.first && j<=g.last;j+=step){
      if(Math.abs(rows[j].t-rows[edge].t)>.2)break;
      const p=body(rows[j],g.run);
      if(p.y<.18 || p.y>.61)continue;
      for(let k=j+step;k>=g.first && k<=g.last;k+=step){
        const dt=Math.abs(rows[k].t-rows[j].t);
        if(dt>.18)break;
        const q=body(rows[k],g.run);
        const movement=Math.hypot(p.x-q.x,p.y-q.y);
        if(movement>.05+dt*.52)break;
        if(dt>=(release ? .06 : .03))return j;
      }
    }
    return -1;
  }
  function passes(rows){
    const result=[],groups=touches(rows);
    for(let i=1;i<groups.length;i++){
      const a=groups[i-1],b=groups[i],from=a.run.track,to=b.run.track;
      if(from===to || (from.team && to.team && from.team!==to.team))continue;
      const first=control(rows,a,true),last=control(rows,b,false);
      if(first<0 || last<0 || last-first<2)continue;
      const left=rows[first],right=rows[last],dt=right.t-left.t;
      // After release the passer can leave the frame. Only the observed
      // endpoints anchor the flight; missing players stay off the board.
      if(dt<.095 || dt>1.15)continue;
      const p=body(left,a.run),q=body(right,b.run);
      const dx=right.x-left.x,dy=right.y-left.y,length=Math.hypot(dx,dy);
      const h=(p.h+q.h)/2;
      if(length<.43*h || length/dt<1.15*h || length/dt>14*h)continue;
      const source=M.at(basketball,from,left.t),target=M.at(basketball,to,right.t);
      if(!source || !target || Math.hypot((source.x-target.x)*15,(source.y-target.y)*28)<1.25)continue;
      // The ball must leave both players' reach, progress towards the
      // receiver and arrive within the same uninterrupted camera shot.
      const flight=[];
      let clear=false,low=left,depth=0;
      for(let j=first;j<=last;j++){
        const r=rows[j], x=r.x-left.x,y=r.y-left.y;
        const u=(x*dx+y*dy)/(length*length);
        if(u<-.04 || u>1.04 || u<(flight.at(-1)?.u||0)-.045 ||
           Math.abs(x*dy-y*dx)/length>.78*h ||
           (j>a.last && j<b.first && r.near.some(v=>v.hand && v.run!==a.run && v.run!==b.run)))break;
        if(!r.near.some(v=>v.hand))clear=true;
        const height=(r.y-lerp(left.y,right.y,u))/h;
        if(height>depth){depth=height;low=r}
        flight.push({t:r.t,u:clamp(Math.max(u,flight.at(-1)?.u||0)),height});
      }
      if(!clear || flight.length!==last-first+1)continue;
      const feet=lerp(left.y+(1-p.y)*p.h,right.y+(1-q.y)*q.h,(low.t-left.t)/dt);
      const bounce=depth>.19 && Math.abs(feet-low.y)<.23*h &&
        low.y-Math.max(left.y,right.y)>.12*h;
      if(depth>.38 && !bounce)continue;
      result.push({kind:'pass',from:from.id,to:to.id,start:left.t,end:right.t,
        path:bounce?bouncePath(flight,low.t):flight,
        source,target,side:direction(p.x),endSide:direction(q.x),floor:bounce?low.t:null});
    }
    return result;
  }
  function build(clip,aspect){
    if(clip.sport!=='basketball' || clip.simulated!==false || !clip.analysis?.ball ||
      !clip.videoId || clip.videoId==='basketball-demo-v1' || !(aspect>0 && Number.isFinite(aspect)))return [];
    const info=clip.analysis,hz={low:3,medium:6,high:10}[info.preset];
    const stop=info.stop?.t??Infinity;
    const ball=clip.tracks.find(tr=>tr.kind==='ball' && validTrack(tr));
    if(!ball || !hz)return [];
    const players=clip.tracks.filter(tr=>tr.kind==='player' && validTrack(tr))
      .flatMap(tr=>runs(tr,hz,stop)).filter(run=>run.points.length>1);
    const actions=[];
    for(const segment of runs(ball,info.ballHz || hz,stop)){
      if(segment.points.length<4)continue;
      const nearby=players.filter(p=>p.start<=segment.end && p.end>=segment.start);
      if(!nearby.length)continue;
      const rows=observe(segment.points,nearby,aspect);
      const bounces=dribbles(rows);
      actions.push(...bounces,...passes(rows).filter(p=>!bounces.some(b=>p.start<b.end && p.end>b.start)));
    }
    return actions.sort((a,b)=>a.start-b.start);
  }
  function at(actions,frame){
    if(!actions.length || frame.simulated || frame.editing || frame.ball || frame.sport!=='basketball')return null;
    const t=frame.time;
    let l=0,r=actions.length;
    while(l<r){
      const m=(l+r)>>1;
      if(actions[m].start<=t)l=m+1;
      else r=m;
    }
    const a=actions[l-1];
    if(!a || t>a.end)return null;
    const i=M.lower(a.path,t), b=a.path[i], prev=a.path[i-1];
    const value=k=>b.t===t?b[k]:lerp(prev[k],b[k],(t-prev.t)/(b.t-prev.t));
    let origin,u,arc=0;
    if(a.kind==='dribble'){
      origin=frame.players.find(p=>p.id===a.from);
      if(!origin)return null;
      u=(t-a.start)/(a.end-a.start);
    }else{
      u=value('u');
      arc=Math.max(-1,Math.min(.7,value('height')*2.5));
      origin={x:lerp(a.source.x,a.target.x,u),y:lerp(a.source.y,a.target.y,u)};
    }
    const phase=a.floor==null?0:value('phase');
    return {kind:a.kind,from:a.from,to:a.to,side:a.side,endSide:a.endSide,origin,u,phase,
      floor:a.floor,arc:a.floor==null?arc:0,elapsed:t-a.start,duration:a.end-a.start,videoCue:true};
  }
  const api={build,at};
  if(typeof module!=='undefined' && module.exports)module.exports=api;
  else root.JETTPossession=api;
})(typeof window!=='undefined'?window:globalThis);

