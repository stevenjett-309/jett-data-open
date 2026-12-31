"""Scene geometry independent of the browser, media library and match files."""

from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AnalyticsSceneTests(unittest.TestCase):
    def node(self, code):
        result = subprocess.run(
            ["node", "-e", """
            const assert = require('node:assert/strict');
            const {camera, visible} = require('./assets/analytics-scene.js');
            function near(a, b) { assert(Math.abs(a - b) < 1e-9, a + ' != ' + b); }
            """ + code], cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_overhead_orientation_scale_and_rim(self):
        self.node("""
            const cam = camera(480, 300, {mode:'top', yaw:1.7});
            const a = cam.point({x:0,y:0}), b = cam.point({x:1,y:1});
            assert(a.x < b.x && a.y > b.y);
            near((b.x - a.x) / (a.y - b.y), 28 / 15);
            const rim = cam.world(-14 + 1.575, 0, 3.05);
            near(rim.x - a.x, cam.scale * 1.575);
            near(rim.y, (a.y + b.y) / 2);
            const oblique = camera(480, 300);
            assert(oblique.world(0,0,3.05).y < oblique.world(0,0,0).y);
        """)

    def test_hand_placed_coordinates_round_trip_after_orbit_and_zoom(self):
        self.node("""
            for (const [w,h] of [[480,300], [1100,480], [360,500]]) {
              for (const yaw of [-3.1,-1,0,Math.PI/2,2.4]) {
                for (const elevation of [.315, .87, 1.53]) {
                  for (const mode of ['top','orbit']) {
                    for (const zoom of [.7,1,3]) {
                      const cam = camera(w,h,{mode,yaw,elevation,zoom});
                      for (const x of [0,.25,.5,.85,1]) for (const y of [0,.23,.5,.7,1]) {
                        const p = cam.point({x,y});
                        if (zoom === 1) assert(p.x>0 && p.x<w && p.y>0 && p.y<h);
                        const hit = cam.ground(p.x,p.y);
                        near(hit.x,x);
                        near(hit.y,y);
                      }
                      for (const [u,v] of [[-14.1,0],[14.1,0],[0,-7.6],[0,7.6]]) {
                        const p = cam.world(u,v);
                        assert.equal(cam.ground(p.x,p.y),null);
                      }
                    }
                  }
                }
              }
            }
        """)

    def test_other_sports_respect_original_orientation_and_dimensions(self):
        self.node("""
            const M = require('./assets/analytics-model.js');
            for(const sport of ['football','volleyball']){
                const court=M.courts[sport];
                for(const mode of ['top','orbit']){
                    const cam=camera(608,408,{sport,mode,yaw:.55,elevation:1,zoom:1.1});
                    const pt=(x,y)=>cam.point(court.normal({x,y}));
                    if(mode==='top'){
                        const a=pt(0,0), b=pt(1,1);
                        assert(a.x<b.x && a.y<b.y);
                        near((b.x-a.x)/(b.y-a.y),sport==='football'?105/68:9/18);
                    }
                    for(const [x,y] of [[0,0],[1,1],[.15,.93],[.86,.41]]){
                        const screen=pt(x,y), raw=cam.ground(screen.x,screen.y);
                        const point=court.position(raw.x,raw.y);
                        near(point.x,x);near(point.y,y);
                    }
                }
            }
        """)

    def test_zoom_at_distant_detection_keeps_the_same_ground_point_editable(self):
        self.node("""
            const {courts}=require('./assets/analytics-model.js');
            for(const sport of ['football','volleyball']){
              const focus=courts[sport].normal({x:.94,y:.82});
              for(const mode of ['top','orbit']){
                const before=camera(650,300,{sport,mode}).point(focus);
                const cam=camera(650,300,{sport,mode,focus,zoom:3});
                const after=cam.point(focus);
                near(before.x,after.x);near(before.y,after.y);
                const hit=cam.ground(after.x,after.y);
                near(hit.x,focus.x);near(hit.y,focus.y);
                const other=cam.point({x:focus.x+.03,y:focus.y-.02});
                const placed=cam.ground(other.x,other.y);
                near(placed.x,focus.x+.03);near(placed.y,focus.y-.02);
              }
            }
        """)

    def test_missing_coordinates_do_not_become_observations(self):
        self.node("""
            assert(visible({x:0,y:1}));
            assert(visible({x:.5,y:.5,estimated:true}));
            for (const p of [null,undefined,{}, {x:.1,y:null}, {x:'0',y:.3}, {x:NaN,y:0},
                {x:0,y:Infinity}, {x:-.1,y:.5}, {x:.5,y:1.2}, {x:.1,y:.1,visible:false},
                ...['hidden','missing','occluded'].map(visibility=>({x:.25,y:.5,visibility}))])
              assert.equal(visible(p),false);
        """)

    def test_dribble_contact_floor_rebound_pass_and_seek(self):
        self.node("""
            const M=require('./assets/analytics-model.js');
            const {ballPose,projectAction}=require('./assets/analytics-arena.js');
            const clip=M.simulation();
            function frame(t){
              clip.playhead=t;
              return M.frame(clip,{events:[],color:()=>''});
            }
            const pose=t=>ballPose(frame(t).ballAction);
            const top=pose(0),press=pose(.08),floor=pose(.23),up=pose(.32);
            near(top.y-top.handY,press.y-press.handY);
            assert(press.handY>top.handY && press.y>top.y);
            assert(floor.y-floor.handY>20 && floor.y>press.y && up.y<floor.y);
            near(floor.y+10*(1-.085*floor.impact),1);
            assert(up.handY<floor.handY);
            assert.deepEqual(pose(.5),top);
            for(const [start,end] of [[3,3.7],[7,7.6]]){
              assert.equal(pose((start+end)/2).reach,0);
              for(const t of [start,end]){
                near(pose(t).y,top.y);
                for(const d of [-.001,.001]){
                  assert(Math.abs(pose(t+d).y-top.y)<.1);
                  assert.equal(pose(t+d).handler,pose(t).handler);
                }
              }
            }
            assert.deepEqual(pose(.23),floor);
            for(const zoom of [.7,1,1.65,3]){
              const cam=camera(1200,680,{mode:'top',zoom});
              for(const t of [.076,3.7,5.25,7.6,11.99]){
                const f=frame(t),p=projectAction(cam,f.players,f.ballAction);
                const foot=cam.point(f.players.find(x=>x.id===p.handler));
                near(p.anchor.x,foot.x);near(p.anchor.y,foot.y);
                assert.equal(projectAction(cam,[],f.ballAction),null);
              }
            }
        """)

    def test_follow_lens_keeps_sideline_and_centre_positions_pickable(self):
        self.node("""
            for(const [w,h] of [[480,300],[1440,795],[390,320]]){
              for(const x of [0,.15,.5,.95,1])for(const y of [0,.25,.5,.8,1]){
                const focus={x,y};
                const cam=camera(w,h,{mode:'top',sport:'basketball',zoom:1.65,focus,following:true});
                const p=cam.point(focus);
                assert(p.x>0 && p.x<w && p.y>0 && p.y<h);
                const ground=cam.ground(p.x,p.y);
                near(ground.x,x);near(ground.y,y);
              }
            }
        """)
