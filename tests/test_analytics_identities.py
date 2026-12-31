"""Identity editing must not overwrite measurements, names or manual corrections."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class IdentityTests(unittest.TestCase):
    def js(self, script):
        prelude = """
        const assert=require('node:assert/strict');
        const {merge,swap}=require('./assets/analytics-identities.js');
        const point=(trackId,t,source='tracking',visible=true)=>({
          trackId,t,videoTime:20+t,x:visible?40:null,y:visible?60:null,source,
          visibility:visible?'visible':'missing',
          confidence:!visible?'unknown':source==='manual'?'confirmed':'candidate',
          ...(source==='tracking'?{score:.78,box:[.3,.4,.5,.6]}:{})
        });
        const track=(id,points)=>({id,kind:'player',team:null,playerId:null,label:id,points});
        const a=track('V1',[point('V1',0),point('V1',.2)]);
        const b=track('V2',[point('V2',.4),point('V2',.6)]);
        const ball={...track('ball',[point('ball',.2)]),kind:'ball',review:'accepted'};
        const clip={start:20,end:22,simulated:false,tracks:[a,b,ball]};
        """
        run = subprocess.run(["node", "-e", prelude + script], cwd=ROOT,
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_merge_keeps_binding_provenance_order_and_independent_objects(self):
        self.js("""
        Object.assign(a,{team:'蓝',playerId:'p3',label:'03',review:'accepted'});
        b.review='accepted';
        const before=structuredClone(clip);
        const result=merge(clip,'V2','V1');
        assert.equal(result.length,2);
        const [merged,other]=result;
        assert.equal(merged.id,'V2');
        assert.equal(merged.team,'蓝');
        assert.equal(merged.playerId,'p3');
        assert.equal(merged.label,'03');
        assert.equal(merged.review,'pending');
        assert.deepEqual(merged.points.map(p=>p.trackId),['V1','V1','V2','V2']);
        assert.deepEqual(merged.points.map(p=>p.t),[0,.2,.4,.6]);
        assert(merged.points[2].breakBefore);
        assert.deepEqual(other,ball);
        merged.points[0].box[0]=.9;
        other.points[0].x=3;
        assert.deepEqual(clip,before);
        """)

    def test_missing_detections_yield_but_explicit_absence_is_not_overwritten(self):
        self.js("""
        const missing=(id,t)=>point(id,t,'tracking',false);
        a.points=[point('V1',0),missing('V1',.2),point('V1',.4),missing('V1',.6)];
        b.points=[missing('V2',0),point('V2',.2),missing('V2',.4),point('V2',.6,'manual',false)];
        const points=merge(clip,'V1','V2')[0].points;
        assert.deepEqual(points.map(p=>p.trackId),['V1','V2','V1','V2']);
        assert(points[1].breakBefore && points[2].breakBefore);
        assert.equal(points[3].source,'manual');assert.equal(points[3].x,null);
        a.points[1]=point('V1',.2,'manual',false);
        const before=structuredClone(clip);
        assert.throws(()=>merge(clip,'V1','V2'),/人工/);
        assert.deepEqual(clip,before);
        """)

    def test_overlap_team_and_binding_conflicts_fail_without_mutation(self):
        self.js("""
        Object.assign(a,{team:'蓝',playerId:'p3'});
        Object.assign(b,{team:'蓝',playerId:'p5'});
        assert.throws(()=>merge(clip,'V1','V2'),/不同球员/);
        Object.assign(b,{team:'红',playerId:null});
        assert.throws(()=>merge(clip,'V1','V2'),/队伍/);
        b.team='蓝';
        for(const t of [.1,.2]){
          b.points=[point('V2',t,'manual'),point('V2',.5)];
          const before=structuredClone(clip);
          assert.throws(()=>merge(clip,'V1','V2'),/重叠/);
          assert.deepEqual(clip,before);
        }
        """)

    def test_swap_keeps_identities_and_manual_points_at_inclusive_cut(self):
        self.js("""
        Object.assign(a,{team:'蓝',playerId:'p3',label:'03',review:'accepted'});
        Object.assign(b,{team:'红',playerId:'p5',label:'05',review:'accepted'});
        a.points.push(point('V1',.4,'manual'));
        b.points.unshift(point('V2',.1));b.points.push(point('V2',.8,'manual',false));
        const before=structuredClone(clip);
        const result=swap(clip,'V1','V2',.4);
        const [left,right,other]=result;
        for (const field of ['team','playerId','label','id']){
          assert.equal(left[field],a[field]);assert.equal(right[field],b[field]);
        }
        assert.deepEqual(left.points.map(p=>p.t),[0,.2,.4,.6,.8]);
        assert.deepEqual(right.points.map(p=>p.t),[.1,.4]);
        assert.equal(left.points[2].trackId,'V2');assert(left.points[2].breakBefore);
        assert.equal(right.points[1].trackId,'V1');assert(right.points[1].breakBefore);
        assert.equal(right.points[1].source,'manual');
        assert.equal(right.points[1].videoTime,20.4);
        assert.equal(left.points[4].visibility,'missing');
        assert.equal(left.review,'pending');assert.equal(right.review,'pending');
        assert.deepEqual(other,ball);
        assert.deepEqual(clip,before);
        """)

    def test_rejects_invalid_pairs_times_and_simulation(self):
        self.js("""
        for(const fn of [merge,swap]){
          for (const id of ['V1','ball','absent']) assert.throws(()=>fn(clip,'V1',id,0),/球员/);
          assert.throws(()=>fn({...clip,simulated:true},'V1','V2',0),/模拟/);
        }
        for(const t of [-1,NaN,Infinity,2.5,1.8]) assert.throws(()=>swap(clip,'V1','V2',t),/时间|时刻/);
        b.points[0].source='simulation';
        assert.throws(()=>merge(clip,'V1','V2'),/模拟/);
        """)

    def test_manual_only_corrections_do_not_claim_detector_review(self):
        self.js("""
        a.points=[point('V1',.1,'manual')];b.points=[point('V2',.2,'manual')];
        const merged=merge(clip,'V1','V2')[0];
        assert.equal(merged.review,undefined);assert.equal(merged.points.length,2);
        const [left,right]=swap(clip,'V1','V2',0);
        assert.deepEqual(left.points,b.points);assert.deepEqual(right.points,a.points);
        assert.equal(left.review,undefined);assert.equal(right.review,undefined);
        """)
