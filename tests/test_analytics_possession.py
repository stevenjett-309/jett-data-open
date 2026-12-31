"""Synthetic image evidence only. No match, roster or video files required."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PossessionTests(unittest.TestCase):
    def check(self, test):
        prelude = """
        const assert=require('node:assert/strict');
        const M=require('./assets/analytics-model.js');
        const P=require('./assets/analytics-possession.js');
        const A=require('./assets/analytics-arena.js');
        const {camera}=require('./assets/analytics-scene.js');
        const cam=camera(1152,660,{mode:'top'});
        const c=M.empty('footage',73.5,74.5);
        c.analysis={ball:true,preset:'high',ballHz:30};
        function player(id,x,y){
          const tr={kind:'player',id,label:id,review:'pending',points:[]};
          for(let n=0;n<=10;n++)tr.points.push({
            t:n/10,videoTime:c.start+n/10,source:'tracking',trackId:id,visibility:'visible',
            x:50,y,box:[x-.045,.2,x+.045,.7],score:.9
          });
          c.tracks.push(tr);return tr;
        }
        const a=player('V71',.23,35),b=player('V23',.77,108);
        const ball={kind:'ball',id:'ball',review:'pending',points:[]};
        c.tracks.push(ball);
        function observe(fn){
          ball.points=[];
          for(let n=0;n<=30;n++){
            const t=M.ms(n/30),[x,y]=fn(t);
            ball.points.push({t,videoTime:c.start+t,source:'tracking',visibility:'missing',
              confidence:'unknown',x:null,y:null,trackId:'B3',method:'hybrid',score:.7,
              box:[x-.017,y-.03,x+.017,y+.03]});
          }
        }
        const build=()=>P.build(c,16/9);
        const frame=(time,opts={})=>{
          c.playhead=time;
          return M.frame(c,{selected:b.id,events:[],color:()=>'',...opts});
        };
        const bounce=t=>[.302,.4+.27*(t<.4?t/.4:(1-t)/.6)**2];
        const pass=t=>[.29+.42*Math.min(1,Math.max(0,(t-.2)/.6)),.405];
        """
        result = subprocess.run(["node", "-e", prelude+test], cwd=ROOT,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dribble_follows_measured_time_and_not_selection_or_demo(self):
        self.check("""
        observe(t=>t<=.8?bounce(t):[.302,.43]);
        const raw=JSON.stringify(c),actions=build();
        assert.equal(JSON.stringify(c),raw);
        assert.equal(actions.length,1);
        const [move]=actions;
        assert.equal(move.kind,'dribble');
        assert.equal(move.floor,.4);
        assert.equal(move.from,'V71');
        const at=t=>P.at(actions,frame(t));
        const f=frame(.4),p=A.projectAction(cam,f.players,at(.4));
        assert.equal(f.ball,null);
        assert.equal(p.handler,a.id);
        assert.equal(p.hand,1);
        assert.equal(p.impact,1);
        assert(p.y-p.handY>20);
        assert.equal(A.ballPose(at(move.start)).drop,0);
        assert.equal(A.ballPose(at(.4)).drop,1);
        assert(A.ballPose(at(.32)).drop<1);
        assert(A.ballPose(at(.48)).drop<1);
        // Same person, endpoints and time, but the original ball has
        // already descended farther. The rendered ball must move with it.
        const before=A.ballPose(at(.2)).drop;
        const saved=ball.points[6].box.slice();
        ball.points[6].box[1]+=.015;ball.points[6].box[3]+=.015;
        assert(A.ballPose(P.at(build(),frame(.2))).drop>before);
        ball.points[6].box=saved;
        const original=at(.4);
        at(.63);assert.deepEqual(at(.4),original);
        assert.equal(P.at(actions,frame(.4,{editing:true})),null);
        assert.equal(P.at(actions,frame(.4,{solo:true})),null);
        assert.deepEqual(P.build(M.simulation(),16/9),[]);
        observe(t=>[.15,.45]);
        assert.deepEqual(build(),[]);
        observe(t=>[.15,.4+.22*t]);
        assert.deepEqual(build(),[]);
        """)

    def test_pass_uses_release_flight_and_reception_without_writing_a_stat(self):
        self.check("""
        observe(pass);
        const raw=JSON.stringify(c.tracks);
        const actions=build();
        assert.equal(actions.length,1);
        const [action]=actions;
        assert.deepEqual([action.kind,action.from,action.to],['pass',a.id,b.id]);
        assert.equal(action.start,.2);
        assert.equal(action.end,.8);
        const f=frame(.5);
        assert.equal(f.ball,null);
        assert.deepEqual(f.arrows,[]);
        const mid=P.at(actions,f);
        assert(Math.abs(mid.u-.5)<.001);
        assert.equal(A.ballPose(mid).reach,0);
        assert.equal(A.ballPose(P.at(actions,frame(.2))).handler,a.id);
        assert.equal(A.ballPose(P.at(actions,frame(.8))).handler,b.id);
        assert.equal(P.at(actions,frame(.801)),null);
        assert.equal(JSON.stringify(c.tracks),raw);
        a.team='A';b.team='B';
        assert.deepEqual(build(),[]);
        b.team='A';
        observe(t=>[pass(t)[0],.405+.265*Math.max(0,1-Math.abs(t-.5)/.3)]);
        const bouncePass=build();
        assert.equal(bouncePass[0].floor,.5);
        assert(A.ballPose(P.at(bouncePass,frame(.5))).impact>.99999);
        """)

    def test_floor_jitter_is_one_dribble_not_two(self):
        self.check("""
        const height=[.35,.48,.65,.79,.91,.89,.915,.81,.66,.48,.4,.42];
        c.analysis.ballHz=20;
        observe(()=>[.28,.4]);
        ball.points=ball.points.slice(0,height.length);
        ball.points.forEach((p,i)=>{
          p.t=i/20;
          p.videoTime=c.start+p.t;
          p.box[1]=.17+.5*height[i];p.box[3]=.23+.5*height[i];
        });
        const cues=build();
        assert.equal(cues.length,1);
        assert.equal(cues[0].floor,.3);
        """)

    def test_release_and_reception_use_the_clip_clock_and_local_identity(self):
        self.check("""
        observe(pass);
        // The original frame times differ from the nominal sample clock.
        for(const p of ball.points){
          p.t=M.ms(p.t+.011*Math.sin(p.t*2*Math.PI));
          p.videoTime=M.ms(c.start+p.t);
        }
        const moves=build();
        assert.equal(moves.length,1);
        const [move]=moves;
        assert.equal(move.start,ball.points[6].t);
        assert.equal(move.end,ball.points[24].t);
        assert.equal(P.at(moves,frame(move.start-.001)),null);
        assert.equal(P.at(moves,frame(move.start)).u,0);
        assert.equal(P.at(moves,frame(move.end)).u,1);
        assert.equal(P.at(moves,frame(move.end+.001)),null);
        ball.points[15].breakBefore=true;
        assert.deepEqual(build(),[]);
        ball.points[15].breakBefore=false;
        // The same identifiers in a different clip are not evidence.
        const other={...c,videoId:'another',tracks:[a,b]};
        assert.deepEqual(P.build(other,16/9),[]);
        assert.deepEqual(P.build({...c,simulated:true},16/9),[]);
        assert.deepEqual(P.build({...c,videoId:''},16/9),[]);
        assert.deepEqual(P.build(c,0),[]);
        """)

    def test_missing_partial_manual_cut_or_identity_conflict_ends_evidence(self):
        self.check("""
        observe(bounce);
        assert.equal(build().length,1);
        for(const patch of [{box:null},{method:'partial'},{source:'manual'},
            {breakBefore:true},{trackId:'B4'}]){
          const prev=ball.points[12];
          ball.points[12]={...prev,...patch};
          assert.deepEqual(build(),[]);
          ball.points[12]=prev;
        }
        ball.points.splice(12,1); assert.deepEqual(build(),[]);
        observe(bounce);
        for(const patch of [{visibility:'missing'},{source:'manual'},{trackId:'other'},{breakBefore:true}]){
          const prev=a.points[4];
          a.points[4]={...prev,...patch};
          assert.deepEqual(build(),[]);
          a.points[4]=prev;
        }
        c.analysis.stop={t:.401};assert.deepEqual(build(),[]);
        c.analysis.stop=null;
        player('defender',.29,50);
        assert.deepEqual(build(),[]);
        """)

    def test_no_guess_from_flyby_and_foreign_sports(self):
        self.check("""
        observe(t=>[.21+.6*t,.39]);
        assert.deepEqual(build(),[]);
        observe(pass);
        c.analysis.ball=false;assert.deepEqual(build(),[]);
        c.analysis.ball=true;
        for(const sport of ['volleyball','football'])assert.deepEqual(P.build({...c,sport},16/9),[]);
        const passClip=build();assert.equal(passClip.length,1);
        ball.points[15].method='partial';
        assert.deepEqual(build(),[]);
        observe(pass);
        c.playhead=.5;M.put(c,ball,{x:20,y:30});
        assert.deepEqual(build(),[]);
        assert.equal(P.at(passClip,frame(.5)),null);
        assert.equal(frame(.5).ball.x,.2);
        """)

