"""Exercise the actual sports workspace callbacks with a simulated media element."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SportsLiveTests(unittest.TestCase):
    def run_scenario(self, body):
        source = (ROOT / 'assets/sports-workspace.js').read_text(encoding='utf-8')
        # Keep the production UI callbacks. Replace bootstrapping and disk writes.
        before, separator, after = source.rpartition(' init();')
        self.assertTrue(separator)
        harness = """
        const assert=require('node:assert/strict');
        const location={search:''}, sessionStorage={getItem(){}}, setInterval=()=>{};
        const controls={}, requests=[], messages=[];
        const control=id=>controls[id]??={id,value:'',after(){},replaceChildren(...items){
          this.options=items;this.value=items[0]?.value||'';
        }};
        const document={body:{append(){}},getElementById:control,querySelectorAll:()=>[],
          createElement:()=>({querySelector:()=>({})})};
        class Option{constructor(text,value){this.value=value;}setAttribute(){}}
        const name='videos/现场 001.mp4',old='videos/prior.mp4';
        const live={active:true,name,ready:true};
        const window={JETTLive:live};
        const video=Object.assign(control('video'),{
          src:'blob:live',currentTime:2799.125,duration:2807.6,readyState:4,paused:false,
          pause(){this.paused=true;},scrollIntoView(){},
          addEventListener(type,callback){this[type]=callback;},
          removeAttribute(){this.src='';},load(){}
        });
        """
        setup = """
        state={config:{recording_mode:'rotation',teams:{A:{players:['A1']},B:{players:['B1']}}},
          active_game:'current',project:{videos:[{relative_path:old,name:'prior.mp4',available:true}]}};
        profile={id:'football',family:'timed'};
        notice=msg=>messages.push(msg);
        mutate=async(action,data)=>{requests.push({action,...data});return true;};
        $('videoSelect').value=old;
        $('side').value='A';$('player').value='A1';$('period').value='2';
        $('clock').value='02:15';$('nextA').value='A';$('nextB').value='B';
        """
        script = harness + before + setup + '(async()=>{' + body + '})().catch(e=>{console.error(e);process.exitCode=1;});' + after
        result = subprocess.run(['node'], cwd=ROOT, text=True, input=script, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_anchor_rotation_and_goal_use_displayed_live_frame(self):
        self.run_scenario("""
          await $('anchor').onclick();
          assert.deepEqual(requests[0].anchor,{video:name,video_time:2799.125,period:2,clock:135});
          $('videoSelect').value='';
          video.currentTime=2800.625;
          await $('nextGame').onclick();
          assert.deepEqual(requests[1].anchor,{video:name,video_time:2800.625});
          video.currentTime=610.125;
          await add('goal');
          assert.equal(requests[2].event.video,name);
          assert.equal(requests[2].event.video_time,610.125);
          assert.equal(requests[2].event.clock,null);
        """)

    def test_do_not_write_during_connection_seek_or_final_file_switch(self):
        self.run_scenario("""
          live.ready=false;
          await $('anchor').onclick();await $('nextGame').onclick();await add('goal');
          assert.equal(requests.length,0);
          live.active=false;live.name='';
          video.src='http://localhost'+videoUrl(name);
          await add('goal');
          assert.equal(requests.length,0);
          $('videoSelect').value=name;
          video.seeking=true;
          await $('anchor').onclick();
          assert.equal(requests.length,0);
          video.seeking=false;
          await add('goal');
          assert.equal(requests[0].event.video,name);
          assert.equal(requests[0].event.video_time,2799.125);
          $('videoSelect').value='';videoChanged();
          await add('goal');
          assert.equal(requests[1].event.clock,135);
          assert.equal(requests[1].event.video,'');
          assert.equal(requests[1].event.video_time,0);
        """)

    def test_jump_respects_session_and_preserves_live_source(self):
        self.run_scenario("""
          const e={video:old,game_id:'earlier',side:'B',player:'B1',period:1,video_time:512.25};
          await jumpEvent(e);
          assert.equal(requests.length,0);
          assert.equal($('period').value,'2');
          assert.equal(video.currentTime,2799.125);
          e.video=name;e.game_id='current';
          await jumpEvent(e,true);
          assert.equal(video.src,'blob:live');
          assert.equal(video.currentTime,512.25);
          assert.equal(video.paused,true);
          assert.equal($('period').value,'1');
          assert.equal($('videoSelect').value,name);
          assert.equal($('player').value,'A1');
          await jumpEvent(e);
          assert.equal($('player').value,'B1');
        """)

    def test_loading_old_file_cannot_rewind_new_capture(self):
        self.run_scenario("""
          live.active=false;live.name='';
          videoChanged(123);
          live.active=true;live.name=name;video.src='blob:new';video.currentTime=2.1;
          video.loadedmetadata();
          assert.equal(video.currentTime,2.1);
        """)
