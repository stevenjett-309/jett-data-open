// Pure clip-time model. Persist samples, never rendered/interpolated frames.
(function(root) {
  'use strict';
  const ms = n => Math.round(n * 1000) / 1000;
  const fraction = n => Math.round(n * 1e6) / 1e6;
  // Scene axes are short (x) and long (y). On the football field the saved
  // coordinates run along the pitch (x) and down the screen (y).
  const courts = {
    basketball: {
      space: 'basketball-half-percent-v1', width: 15, length: 28,
      normal: p => ({x:p.x / 100, y:p.y / 200}),
      position: (x,y) => ({x:ms(x * 100), y:ms(y * 200)}),
      shot: (p, side) => side === 'right' ? {x:1-p.x/100, y:1-p.y/200} : {x:p.x/100, y:p.y/200}
    },
    football: {
      space: 'actor-perspective-v1', width: 68, length: 105,
      normal: p => ({x:1-p.y, y:p.x}),
      position: (x,y) => ({x:fraction(y), y:fraction(1-x)}),
      locations: {origin:'射门起点'}
    },
    volleyball: {
      space: 'actor-perspective-v1', width: 9, length: 18,
      normal: p => ({x:p.x, y:p.y}),
      position: (x,y) => ({x:fraction(x), y:fraction(y)}),
      locations: {landing:'回合落点', position:'救球位置'}
    }
  };
  // Recorded event locations each use the acting team's view. The entire
  // manual trajectory instead shares one fixed frame for the clip.
  function eventLocation(court, event, side) {
    const p=event.location;
    if (!p || !court.locations || !Object.hasOwn(court.locations,p.kind)
        || !['A','B'].includes(event.side) || !['left','right'].includes(side)
        || ![p.x,p.y].every(v=>Number.isFinite(v) && v>=0 && v<=1)) return null;
    const same=event.side===(side==='left'?'A':'B');
    const point=court.normal(same?p:{x:1-p.x,y:1-p.y});
    return {...point,kind:p.kind,label:court.locations[p.kind]};
  }
  function empty(videoId, start, end, sport='basketball') {
    return {schemaVersion:1, sport, coordinates:courts[sport].space, videoId, start, end,
      simulated:false, playhead:0, side:'left', tracks:[]};
  }
  function sample(t, position, simulated, source='manual') {
    return {t:ms(t), x:position?.x ?? null, y:position?.y ?? null, source,
      visibility:position ? 'visible' : 'missing',
      confidence:position ? (simulated ? 'simulated' : 'confirmed') : 'unknown'};
  }
  function lower(points, t) {
    let lo=0, hi=points.length;
    while (lo < hi) {
      const mid=(lo+hi)>>1;
      if (points[mid].t < t) lo=mid+1;
      else hi=mid;
    }
    return lo;
  }
  function put(clip, track, position) {
    const p=sample(clip.playhead, position, clip.simulated);
    p.videoTime=ms(clip.start+p.t);
    const i=lower(track.points,p.t);
    if(track.points[i]?.t===p.t && track.points[i].breakBefore) p.breakBefore=true;
    track.points.splice(i,track.points[i]?.t === p.t ? 1 : 0,p);
  }
  function distance(court, a, b) {
    const u=court.normal(a), v=court.normal(b);
    return Math.hypot((v.x-u.x)*court.width,(v.y-u.y)*court.length);
  }
  // No extrapolation. An explicit gap breaks trails, interpolation and derived totals.
  function linked(court, kind, a, b) {
    if (b?.breakBefore) return false;
    if (a?.visibility !== 'visible' || b?.visibility !== 'visible') return false;
    const dt=b.t-a.t;
    if (dt<=0 || dt>.600001) return false;
    if (kind==='ball' && (a.source!=='simulation' || b.source!=='simulation')) return false;
    return distance(court,a,b) <= dt*(kind==='ball'?35:12)+.05;
  }
  // Tiny zero-phase filter for low-amplitude tracking jitter. Preserve manual
  // corrections, turn/stop points and all raw measurements in the export.
  function displayPoint(court,track,i) {
    const p=track.points[i],a=track.points[i-1],b=track.points[i+1];
    const q=court.normal(p);
    if (track.kind!=='player' || p.source!=='tracking' || a?.source!=='tracking' || b?.source!=='tracking'
      || !linked(court,track.kind,a,p) || !linked(court,track.kind,p,b)) return q;
    const u=court.normal(a),v=court.normal(b), k=(p.t-a.t)/(b.t-a.t);
    const dx=u.x+(v.x-u.x)*k-q.x,dy=u.y+(v.y-u.y)*k-q.y;
    const error=Math.hypot(dx*court.width,dy*court.length);
    const stop=Math.abs(distance(court,a,p)-distance(court,p,b))>.22;
    if(error>.16 || stop) return q;
    return {x:q.x+dx*.35,y:q.y+dy*.35};
  }
  function at(court, track, time) {
    const {points,kind}=track;
    const i=lower(points,time), a=points[i-1], b=points[i];
    if (b && b.t===time) return b.visibility==='visible' ? {...displayPoint(court,track,i),estimated:false} : null;
    if (!linked(court,kind,a,b)) return null;
    const k=(time-a.t)/(b.t-a.t);
    const left=displayPoint(court,track,i-1), right=displayPoint(court,track,i);
    return {x:left.x+(right.x-left.x)*k,y:left.y+(right.y-left.y)*k,
      estimated:a.source!=='simulation' || b.source!=='simulation' || b.t-a.t>.151};
  }
  function motion(court,track,t) {
    const p=at(court,track,t);
    if (!p) return null;
    const trail=[p];
    const points=track.points;
    let i=lower(points,t)-1;
    while (i>=0 && points[i].t>=t-1.6 && linked(court,track.kind,points[i],points[i+1])) {
      const a=points[i], b=points[i+1];
      trail.push({...displayPoint(court,track,i),estimated:a.source!=='simulation' || b.source!=='simulation' || b.t-a.t>.151});
      i--;
    }
    trail.reverse();
    const past=trail[Math.max(0,trail.length-3)];
    const heading=Math.hypot(p.x-past.x,p.y-past.y)>.003 ? {x:p.x-past.x,y:p.y-past.y} : null;
    return {...p,heading,trail};
  }
  function summary(clip,track) {
    const court=courts[clip.sport];
    let metres=0, covered=0, observed=0;
    track.points.forEach((p,i)=>{
      if(p.visibility==='visible') observed++;
      const prev=track.points[i-1];
      if(linked(court,track.kind,prev,p)){
        metres+=distance(court,prev,p);
        covered+=p.t-prev.t;
      }
    });
    return {observed,covered,metres:covered ? metres : null};
  }
  // Derive the running pose from neighbouring, linked foot positions. Seek,
  // pause and variable-speed playback all produce the same pose at a given t.
  // The vector is in screen-oriented metres/second, never saved as movement.
  function velocity(court,track,t) {
    const pts=track.points, i=lower(pts,t);
    const left=pts[i]?.t===t ? i : i-1;
    function slope(index){
      const a=pts[index],b=pts[index+1];
      if(!linked(court,'player',a,b))return null;
      const u=displayPoint(court,track,index),v=displayPoint(court,track,index+1);
      return {x:(v.y-u.y)*court.length/(b.t-a.t),y:(u.x-v.x)*court.width/(b.t-a.t)};
    }
    function joint(index){
      const a=slope(index-1),b=slope(index);
      if(!a || !b)return a || b || {x:0,y:0};
      if((!a.x && !a.y) || (!b.x && !b.y))return {x:0,y:0};
      return {x:(a.x+b.x)/2,y:(a.y+b.y)/2};
    }
    const a=joint(left);
    if(left===i)return a;
    const b=joint(i),k=(t-pts[left].t)/(pts[i].t-pts[left].t);
    return {x:a.x+(b.x-a.x)*k,y:a.y+(b.y-a.y)*k};
  }
  // Recent court marks are a history of discrete measurements. They are
  // never a current ball, an image-box projection or an inferred pass.
  function ballMarks(track,t) {
    const marks=[],pts=track.points, i=lower(pts,t);
    for(let j=pts[i]?.t===t?i:i-1;j>=0 && t-pts[j].t<.65;j--){
      const p=pts[j];
      if(p.source!=='manual' || p.visibility!=='visible' || !Number.isFinite(p.x) || !Number.isFinite(p.y))break;
      if(t>p.t)marks.push({...courts.basketball.normal(p),age:t-p.t});
      if(p.breakBefore)break;
    }
    return marks;
  }
  function frame(clip,{selected,solo,editing,events,color}) {
    const court=courts[clip.sport], t=clip.playhead;
    const f={sport:clip.sport,players:[],arrows:[],ball:null,shot:null,location:null,simulated:clip.simulated,editing};
    f.time=t;
    for (const track of clip.tracks) {
      if (solo && track.id!==selected) continue;
      if(clip.sport==='basketball' && track.review && clip.analysis?.stop && t>=clip.analysis.stop.t)continue;
      if(track.kind==='ball' && clip.sport==='basketball' && !clip.simulated && !editing)
        f.ballMarks=ballMarks(track,t);
      const point=motion(court,track,t);
      if (!point) continue;
      if (track.kind==='ball') {
        f.ball=point;
        if (clip.simulated && clip.sport==='basketball' && !editing && !solo)
          f.ballAction=demoBallAction(clip,track,t,point);
        continue;
      }
      const player={...point,id:track.id,team:track.team,label:track.label,selected:track.id===selected,
        pending:track.review==='pending',playerId:track.playerId,color:color(track.team)};
      if(clip.sport==='basketball')player.velocity=velocity(court,track,t);
      f.players.push(player);
      const from=point.trail[0];
      if (player.selected && Math.hypot(from.x-point.x,from.y-point.y)>.04) {
        f.arrows.push({type:'run',color:'#abefe4',from,to:player});
      }
    }
    const now=ms(clip.start+t);
    for (const event of events) {
      if (event.videoId!==clip.videoId || !Number.isFinite(event.videoTime)) continue;
      const age=now-event.videoTime;
      if (age < -.001 || age > .65) continue;
      if (event.shot && court.shot && !clip.simulated) f.shot=court.shot(event.shot,clip.side);
      if (court.locations && !clip.simulated) f.location=eventLocation(court,event,clip.side);
      // A directional annotation, never a guessed ball position or flight path.
      if (event.type!=='传球' || solo || clip.simulated!==!!event.demo) continue;
      // Hold just the annotation briefly, even if the video clock skips the exact
      // event millisecond. Never persist players or ball beyond observed samples.
      const find = id => {
        if (!id) return null;
        const tr=clip.tracks.find(r=>r.kind==='player' && (event.demo ? r.id===id : r.playerId===id));
        if (!tr || tr.review==='pending') return null;
        const eventTime=ms(event.videoTime-clip.start);
        const point=tr.points[lower(tr.points,eventTime)];
        if (point?.t!==eventTime || point.visibility!=='visible') return null;
        return {...court.normal(point),team:tr.team,selected:tr.id===selected};
      };
      const from=find(event.playerId), to=find(event.objectId);
      if (from && to && event.playerId!==event.objectId && from.team && from.team===to.team)
        f.arrows.push({type:'pass',from,to,color:'#ffe3a2'});
    }
    return f;
  }

  // Fictional 12-second movement exercise. No video, roster or match events are inferred.
  const routes=[
    [[47,73],[50,62],[52,54],[60,55],[70,40],[70,26],[58,22]],
    [[92,44],[88,40],[87,32],[84,26],[85,18],[82,15],[85,12]],
    [[14,49],[14,40],[18,30],[23,19],[40,12],[46,15],[37,22]],
    [[37,24],[37,26],[46,30],[49,40],[46,48],[37,44],[28,41]],
    [[65,20],[63,19],[61,24],[58,29],[51,25],[55,15],[55,10]],
    [[48,57],[49,52],[50,45],[55,46],[62,34],[61,23],[56,18]],
    [[81,38],[76,31],[77,24],[73,21],[76,16],[72,14],[75,14]],
    [[25,43],[25,37],[29,31],[33,20],[38,17],[40,13],[38,16]],
    [[30,20],[31,22],[36,26],[40,31],[40,39],[33,37],[28,33]],
    [[56,16],[54,15],[52,20],[48,23],[49,18],[50,12],[51,9]]
  ];
  const labels=['7','12','23','9','3','4','11','6','15','2'];
  // One timeline for the exercise and its animation. A pass occupies the gap
  // between two possessions. Never choose a ball handler by proximity.
  const possessions=[
    {player:0,start:0,end:3}, {player:1,start:3.7,end:7}, {player:2,start:7.6,end:12}
  ];
  const demoOffset={x:3,y:-5};
  function demoPlay(t){
    const i=possessions.findIndex(p=>t<=p.end);
    const next=possessions[i], prev=possessions[i-1];
    const passing=t<next.start;
    const start=passing?prev.end:next.start, end=passing?next.start:next.end;
    return {from:passing?prev.player:next.player,to:next.player,start,end,u:(t-start)/(end-start)};
  }
  function demoBallAction(clip,track,t,point){
    if(track.id!=='ball' || t<0 || t>12 || point.estimated)return null;
    const {from,to,start,end,u}=demoPlay(t);
    const a=clip.tracks.find(p=>p.id==='T'+(from+1) && p.kind==='player');
    const b=from===to?a:clip.tracks.find(p=>p.id==='T'+(to+1) && p.kind==='player');
    if(!a || !b)return null;
    // Saved simulations are editable. Check both ends of an interpolated
    // interval against the original cue, including hand edits at the same spot.
    const j=lower(track.points,t), aj=lower(a.points,t), bj=a===b?aj:lower(b.points,t);
    for(let i=track.points[j]?.t===t?j:j-1;i<=j;i++){
      const ball=track.points[i], p=a.points[aj+i-j], q=b.points[bj+i-j];
      if(![ball,p,q].every(s=>s?.source==='simulation' && s.visibility==='visible'
        && !s.breakBefore && s.t===ball.t && s.t>=start && s.t<=end))return null;
      const k=from===to?0:(ball.t-start)/(end-start);
      if(Math.abs(ball.x-demoOffset.x-p.x-k*(q.x-p.x))>.0011 ||
         Math.abs(ball.y-demoOffset.y-p.y-k*(q.y-p.y))>.0011)return null;
    }
    const delta=courts.basketball.normal(demoOffset);
    return {from:a.id,to:b.id,u,duration:end-start,origin:{x:point.x-delta.x,y:point.y-delta.y}};
  }
  const demoEvents = [
    {videoTime:1.2,type:'高位落位'}, {videoTime:3,type:'传球',playerId:'T1',objectId:'T2'},
    {videoTime:5.4,type:'底线切入'}, {videoTime:7,type:'传球',playerId:'T2',objectId:'T3'},
    {videoTime:9.5,type:'篮下接应'}
  ].map((e,i)=>({...e,id:'demo'+i,demo:true,videoId:'basketball-demo-v1'}));
  function simulation(videoId='basketball-demo-v1', start=0, end=12) {
    const clip=empty(videoId,start,ms(Math.min(start+12,end)));
    clip.simulated=true;
    clip.tracks=routes.map((_,i)=>({id:'T'+(i+1),kind:'player',team:i<5?'A':'B',label:labels[i],playerId:null,points:[]}));
    clip.tracks.push({id:'ball',kind:'ball',team:null,label:'球',playerId:null,points:[]});
    for(let n=0;n<=Math.round((clip.end-start)*1000);n+=100){
      const t=n/1000, step=Math.min(5,Math.floor(t/2)), k=t/2-step;
      const mix=(a,b,l)=>a.map((x,i)=>x+l*(b[i]-x));
      const positions=routes.map(route=>mix(route[step],route[step+1],k));
      const {from,to,u}=demoPlay(t);
      const ball=mix(positions[from],positions[to],u);
      positions.push([ball[0]+demoOffset.x,ball[1]+demoOffset.y]);
      positions.forEach(([x,y],i)=>{
        const missing=i===9 && t>=4.2 && t<5.5;
        const p=sample(t,missing?null:{x:ms(x),y:ms(y)},true,'simulation');
        p.videoTime=ms(start+t);
        clip.tracks[i].points.push(p);
      });
    }
    return clip;
  }
  const api={ms,courts,empty,simulation,demoEvents,lower,put,at,summary,frame};
  if (typeof module!=='undefined' && module.exports) module.exports=api;
  else root.JETTAnalyticsModel=api;
})(typeof window!=='undefined'?window:globalThis);
