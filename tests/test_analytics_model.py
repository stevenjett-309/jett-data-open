"""Exercise the same clock, interpolation and scene adapter as the workspace."""
import json
import subprocess
import unittest
from pathlib import Path

from src.analytics_store import DEMO_VIDEO, validate

ROOT = Path(__file__).resolve().parents[1]


class AnalyticsModelTests(unittest.TestCase):
    def js(self, script):
        prelude = """
        const assert=require('node:assert/strict');
        const M=require('./assets/analytics-model.js');
        const clip=M.empty('v',21.125,33.125);
        const court=M.courts.basketball;
        const player={id:'t1',playerId:'p1',team:'A',kind:'player',label:'01',points:[]};
        clip.tracks.push(player);
        const put=(t,p,subject=player)=>{clip.playhead=t; M.put(clip,subject,p)};
        function show(time,events=[],solo=false){
          clip.playhead=time;
          return M.frame(clip,{events,selected:player.id,solo,editing:false,color:()=>'blue'});
        }
        """
        run = subprocess.run(["node", "-e", prelude + script], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_seconds_order_upsert_and_render_only_interpolation(self):
        self.js("""
        put(.5,{x:30,y:40}); put(0,{x:10,y:40}); put(0,{x:20,y:40});
        assert.equal(player.points.length,2);
        assert.deepEqual(player.points.map(p=>p.videoTime),[21.125,21.625]);
        const before=JSON.stringify(player);
        const p=show(.25).players[0];
        assert.equal(p.x,.25); assert.equal(p.y,.2); assert(p.estimated);
        assert.equal(show(.5).players[0].estimated,false);
        assert.equal(JSON.stringify(player),before);
        assert.equal(M.summary(clip,player).covered,.5);
        assert(Math.abs(M.summary(clip,player).metres-1.5)<1e-6);
        assert.equal(show(.6).players.length,0);
        assert.equal(show(.5).arrows[0].type,'run');
        """)

    def test_arena_pose_seeks_reproducibly_and_respects_track_breaks(self):
        self.js("""
        put(0,{x:12,y:20});put(.2,{x:12,y:25});put(.4,{x:12,y:30});
        put(.5,null);put(.6,{x:22,y:30});put(.7,{x:22,y:31});
        player.points.at(-1).breakBefore=true;
        const original=JSON.stringify(player),totals=M.summary(clip,player);
        const frame=show(.13),v=frame.players[0].velocity;
        assert.equal(frame.time,.13);
        assert(Math.abs(v.x-3.5)<1e-8 && v.y===0);
        assert.deepEqual(show(.5).players,[]);
        assert.deepEqual(show(.6).players[0].velocity,{x:0,y:0});
        assert.deepEqual(show(.65).players,[]);
        assert.deepEqual(show(.7).players[0].velocity,{x:0,y:0});
        assert.deepEqual(show(.13),frame);
        assert.deepEqual(M.summary(clip,player),totals);
        assert.equal(JSON.stringify(player),original);
        """)

    def test_arena_keeps_ball_history_separate_from_current_position_and_video_boxes(self):
        self.js("""
        const ball={id:'b',kind:'ball',points:[],review:'pending'};clip.tracks.push(ball);
        put(.1,{x:50,y:20},ball);put(.2,{x:51,y:24},ball);put(.3,null,ball);
        put(.4,{x:40,y:26},ball);put(.5,{x:42,y:28},ball);
        ball.points.at(-1).breakBefore=true;
        ball.points.push({source:'tracking',visibility:'missing',box:[.4,.2,.5,.3],
          x:null,y:null,t:.6,trackId:'b',method:'model'});
        const original=JSON.stringify(ball);
        assert.equal(show(.1).ball.y,.1);
        assert.equal(show(.15).ball,null);
        assert.deepEqual(show(.15).ballMarks.map(m=>[m.x,m.y]),[[.5,.1]]);
        assert.deepEqual(show(.3).ballMarks,[]);
        assert.deepEqual(show(.51).ballMarks.map(m=>m.x),[.42]);
        assert.equal(show(.6).ball,null);
        assert.deepEqual(show(.6).ballMarks,[]);
        assert.equal(show(.55,[],true).ballMarks,undefined);
        clip.analysis={stop:{t:.4}};
        assert.equal(show(.4).ball,null);
        assert.equal(show(.5).ballMarks,undefined);
        assert.equal(JSON.stringify(ball),original);
        """)

    def test_occlusion_large_gap_and_unreliable_speed_break_all_motion(self):
        self.js("""
        put(0,{x:20,y:40});put(.2,null);put(.4,{x:20,y:41});put(2,{x:20,y:42});
        put(2.1,{x:80,y:130});
        for (const t of [.1,.2,.3,.9,1.95,2.05]) assert.equal(show(t).players.length,0);
        for (const t of [.4,2,2.1]){
          const f=show(t);
          assert.equal(f.players[0].trail.length,1);
          assert.equal(f.players[0].heading,null);
          assert.equal(f.arrows.length,0);
        }
        assert.equal(M.summary(clip,player).metres,null);
        """)

    def test_direction_shot_coordinates_and_original_time(self):
        self.js("""
        const shot={videoId:'v',videoTime:22.625,shot:{x:37.5,y:25}};
        assert.equal(show(.25,[shot]).shot,null);
        assert.equal(show(1.5,[{...shot,videoId:'other'}]).shot,null);
        assert.deepEqual(show(1.5,[shot]).shot,{x:.375,y:.125});
        clip.side='right';
        assert.deepEqual(show(1.5,[shot]).shot,{x:.625,y:.875});
        assert.equal(show(1.5,[shot]).players.length,0);
        assert.equal(show(1.5,[shot]).ball,null);
        """)

    def test_review_and_identity_boundaries_in_scene(self):
        self.js("""
        const other={...player,id:'t2',playerId:'p2',points:[],review:'accepted'};
        clip.tracks.push(other);
        const pass={videoId:'v',videoTime:22.125,type:'传球',playerId:'p1',objectId:'p2'};
        put(1,{x:20,y:40}); put(1,{x:45,y:80},other);
        player.review='pending';
        assert.equal(show(1,[pass]).players[0].pending,true);
        assert.equal(show(1,[pass]).arrows.length,0);
        player.review='accepted';
        assert.equal(show(1,[pass]).arrows[0].type,'pass');
        put(1.2,{x:21,y:40});
        player.points[1].breakBefore=true;
        put(1.2,{x:22,y:40});
        assert.equal(show(1.1).players.length,0);
        assert.equal(show(1.2).players[0].heading,null);
        assert.equal(M.summary(clip,player).metres,null);
        """)

    def test_smoothing_only_changes_display_for_small_tracking_jitter(self):
        self.js("""
        put(0,{x:20,y:40});put(.2,{x:21.5,y:40});put(.4,{x:22,y:40});
        for(const p of player.points) p.source='tracking';
        const raw=JSON.stringify(player);
        assert(show(.2).players[0].x<.215);
        assert.equal(JSON.stringify(player),raw);
        player.points[1].x=25;
        assert.equal(show(.2).players[0].x,.25);
        put(.2,{x:21.5,y:40});
        assert.equal(show(.2).players[0].x,.215);
        """)

    def test_pass_requires_two_confirmed_teammates_and_no_ball_is_invented(self):
        self.js("""
        const other={...player,id:'t2',playerId:'p2',points:[]};
        clip.tracks.push(other);
        const pass={videoId:'v',videoTime:22.125,type:'传球',playerId:'p1',objectId:'p2'};
        put(1,{x:20,y:40});put(.8,{x:45,y:80},other);put(1.2,{x:46,y:81},other);
        assert.equal(show(1,[pass]).arrows.length,0);
        put(1,{x:45,y:80},other);
        const f=show(1,[pass]);
        assert.equal(f.arrows.length,1);assert.equal(f.arrows[0].type,'pass');assert.equal(f.ball,null);
        const nextFrame=show(1.016,[pass]);
        assert.equal(nextFrame.arrows.length,1);
        assert.equal(nextFrame.players.some(p=>p.id===player.id),false);
        assert.equal(nextFrame.ball,null);
        assert.equal(show(1.7,[pass]).arrows.length,0);
        assert.equal(show(1,[pass],true).arrows.length,0);
        assert.equal(show(1,[{...pass,type:'助攻'}]).arrows.length,0);
        other.team='B';assert.equal(show(1,[pass]).arrows.length,0);
        const ball={id:'b',kind:'ball',points:[]};clip.tracks.push(ball);
        put(1,{x:20,y:80},ball);put(1.1,{x:21,y:80},ball);
        assert.equal(show(1.05).ball,null);
        """)

    def test_actor_perspective_events_are_not_manual_player_tracks(self):
        self.js("""
        for(const [sport,kind] of [['football','origin'],['volleyball','landing'],['volleyball','position']]){
          const c=M.empty('v',1,12,sport);
          const event={videoId:'v',videoTime:1,side:'B',location:{kind,x:.25,y:.75}};
          const display=()=>M.frame(c,{events:[event],color:()=>''});
          const normal=M.courts[sport].normal;
          const expected=normal({x:.75,y:.25}), marker=display().location;
          assert.equal(marker.x,expected.x);assert.equal(marker.y,expected.y);
          assert.equal(display().players.length,0);assert.equal(display().ball,null);
          c.side='right';
          assert.equal(display().location.x,normal(event.location).x);
          event.side=null;assert.equal(display().location,null);
          event.side='A';event.location.y=1.04;assert.equal(display().location,null);
        }
        """)

    def test_demo_possession_is_not_inferred_from_selection_or_proximity(self):
        self.js("""
        const sim=M.simulation('other-video',18,30), saved=JSON.stringify(sim.tracks);
        const at=(t,options={})=>{
          sim.playhead=t;
          return M.frame(sim,{selected:'T6',events:[],color:()=>'',...options});
        };
        for(const [t,from,to] of [[0,1,1],[2.999,1,1],[3,1,1],[3.001,1,2],[3.65,1,2],
            [3.7,2,2],[7,2,2],[7.3,2,3],[7.599,2,3],[7.6,3,3],[12,3,3]]){
          const f=at(t),a=f.ballAction;
          assert.equal(a.from,'T'+from);
          assert.equal(a.to,'T'+to);
          assert.deepEqual(f.ball,at(t,{editing:true}).ball);
          assert(!at(t,{editing:true}).ballAction);
          assert(!at(t,{solo:true,selected:'ball'}).ballAction);
        }
        assert.equal(JSON.stringify(sim.tracks),saved);
        const ball=sim.tracks.at(-1), owner=sim.tracks[0];
        // Crossing a defender never changes the scripted handler.
        sim.tracks[5].points[1]={...ball.points[1]};
        assert.equal(at(.1).ballAction.from,'T1');
        sim.simulated=false;
        assert(!at(.1).ballAction);
        sim.simulated=true;
        const original=owner.points[1];
        M.put(sim,owner,original);
        for(const t of [.05,.1,.15])assert(!at(t).ballAction);
        owner.points[1]=original;
        assert(at(.15).ballAction);
        owner.points[1].breakBefore=true;
        assert(!at(.05).ballAction);
        assert(!at(.1).ballAction);
        delete owner.points[1].breakBefore;
        at(.1); M.put(sim,ball,ball.points[1]);
        assert(at(.1).ball && !at(.1).ballAction);
        assert.equal(at(.15).ball,null);
        at(.2); M.put(sim,ball,null);
        assert(!at(.2).ballAction && !at(.2).ball);
        """)

    def test_simulation_validates_in_python_with_visible_disclaimer_and_gap(self):
        value = self.js("""
        const sim=M.simulation();
        for(const t of [0,3,4.8,9,12]){
          sim.playhead=t;
          const f=M.frame(sim,{events:M.demoEvents,selected:'T1',color:()=>''});
          assert(f.simulated);assert.equal(f.players.length,t===4.8?9:10);
          assert(f.ball);if(t===3) assert(f.arrows.some(a=>a.type==='pass'));
        }
        console.log(JSON.stringify(sim));
        """)
        context = dict(sport="basketball", videos=[dict(id=DEMO_VIDEO, name="模拟片段")], players=[])
        data = validate(json.loads(value), context)
        self.assertTrue(data["simulated"])
        self.assertTrue(all(not t["playerId"] for t in data["tracks"]))
        self.assertEqual(len(data["tracks"]), 11)
        self.assertEqual(data["tracks"][0]["points"][-1]["videoTime"], 12)

