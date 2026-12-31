// Edits are local to the clip. A sample's original tracker ID and raw box
// travel with the sample, independently of the roster binding on its track.
(function(root) {
  'use strict';

  function pair(clip, firstId, otherId) {
    if (!Array.isArray(clip?.tracks) || clip.simulated) throw Error('模拟片段不支持身份修正。');
    if (!firstId || !otherId || firstId===otherId) throw Error('请选择两条不同的球员轨迹。');
    const select=id=>{
      const found=clip.tracks.filter(track=>track.id===id);
      if (found.length!==1 || found[0].kind!=='player') throw Error('只能操作已存在的球员轨迹。');
      const track=found[0];
      let previous=-1;
      for (const p of track.points) {
        if (p.source==='simulation' || p.confidence==='simulated') throw Error('不能调整模拟轨迹的身份。');
        if (!Number.isFinite(p.t) || p.t<0 || p.t<=previous ||
            !['visible','missing'].includes(p.visibility)) throw Error('请检查轨迹采样时间和可见性。');
        previous=p.t;
      }
      return track;
    };
    return [select(firstId),select(otherId)];
  }

  function edited(track, points) {
    const result={...track,points};
    if (points.some(p=>p.source==='tracking')) result.review='pending';
    else delete result.review;
    return result;
  }

  // A marked absence or a preceding identity edit splits an interval. Do not
  // interleave two measured runs even if their frame timestamps differ.
  function intervals(points) {
    const runs=[];
    let run;
    for (const p of points) {
      if (p.visibility==='missing') { run=null; continue; }
      if (!run || p.breakBefore) {
        run={first:p.t,last:p.t};
        runs.push(run);
      } else run.last=p.t;
    }
    return runs;
  }

  function merge(clip,keepId,otherId) {
    const [keep,other]=pair(clip,keepId,otherId);
    if (keep.playerId && other.playerId && keep.playerId!==other.playerId)
      throw Error('两条轨迹绑定了不同球员，请先核对名单。');
    if (keep.team && other.team && keep.team!==other.team)
      throw Error('两条轨迹的队伍不同，请先核对队伍。');
    const a=intervals(keep.points), b=intervals(other.points);
    let i=0, j=0;
    while (i<a.length && j<b.length) {
      if (a[i].last<b[j].first) i++;
      else if (b[j].last<a[i].first) j++;
      else throw Error('两条轨迹的可见区间重叠，请先核对点位或交换身份。');
    }

    const points=[];
    let previous;
    i=0; j=0;
    while (i<keep.points.length || j<other.points.length) {
      const left=keep.points[i], right=other.points[j];
      let takeLeft=!right || (left && left.t<right.t);
      if (left && right && left.t===right.t) {
        // At most one sample can be visible here. Never replace a manual
        // "missing" mark with a detection behind the user's back.
        if (left.visibility!==right.visibility) {
          takeLeft=left.visibility==='visible';
          if ((takeLeft?right:left).source==='manual')
            throw Error('可见位置与人工标记的缺失点冲突，请先核对该点。');
        } else takeLeft=left.source==='manual' || right.source!=='manual';
        i++; j++;
      } else if (takeLeft) i++;
      else j++;
      const p=takeLeft?left:right;
      const owner=takeLeft?keep:other;
      points.push(previous && previous!==owner ? {...p,breakBefore:true} : p);
      if (p.visibility==='visible') previous=owner;
    }

    const identity={...keep,team:keep.team || other.team || null};
    if (!keep.playerId && other.playerId) {
      identity.playerId=other.playerId;
      identity.label=other.label;
    }
    const merged=edited(identity,points);
    return structuredClone(clip.tracks.filter(r=>r!==other).map(r=>r===keep?merged:r));
  }

  function swap(clip,firstId,otherId,t) {
    const [first,other]=pair(clip,firstId,otherId);
    if (!Number.isFinite(t) || t<0 || t>clip.end-clip.start+1e-6)
      throw Error('交换时间必须位于当前片段内。');
    const split=track=>{
      const index=track.points.findIndex(p=>p.t>=t);
      return index<0 ? [track.points,[]] : [track.points.slice(0,index),track.points.slice(index)];
    };
    const [a,b]=split(first), [c,d]=split(other);
    if (!b.length && !d.length) throw Error('当前时刻及之后没有可交换的点位。');
    function join(track,head,tail) {
      if (head.length && tail.length) tail[0]={...tail[0],breakBefore:true};
      return edited(track,head.concat(tail));
    }
    const left=join(first,a,d), right=join(other,c,b);
    return structuredClone(clip.tracks.map(r=>r===first?left:r===other?right:r));
  }

  const api={merge,swap};
  if (typeof module!=='undefined' && module.exports) module.exports=api;
  else root.JETTIdentities=api;
})(typeof window!=='undefined'?window:globalThis);
