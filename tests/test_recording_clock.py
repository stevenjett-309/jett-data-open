"""Run the actual recorder functions in Node without a device or a desktop server."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'JETT篮球数据系统.html').read_text()


def js_function(code, name):
    # Indentation varies within each template, even on nested blocks.
    start = re.search(r'^ *function ' + name + r'\([^)]*\) *\{', code, re.M)
    depth = 1
    for pos in range(start.end(), len(code)):
        if code[pos] == '{':
            depth += 1
        elif code[pos] == '}':
            depth -= 1
            if depth == 0:
                return code[start.start():pos+1] + '\n'
    raise AssertionError(f'Incomplete function {name}')


class RecordingClockTest(unittest.TestCase):
    def execute(self, mode, script, *functions):
        template = HTML.split(f'<textarea id="{mode}SystemTemplate"', 1)[1].split('</textarea>', 1)[0]
        shared = ['recorderLiveStart', 'recorderFollowLiveTime', 'recorderCanRecord', 'recorderTarget']
        code = ''.join(js_function(HTML, name) for name in shared)
        for name in ('startTimer', 'getCurrentEventTime', 'addTimerEvent', *functions):
            code += js_function(template, name)
        code += """
        const assert = require('node:assert/strict');
        const videoPlayer = {readyState:4, currentTime:12.9, currentSrc:'blob:snapshot', focus(){}};
        let timerActive=false, rostersConfirmed=true, currentQuarter=1, currentQuarterStartTime=0;
        let pendingShot=null, feedback='', events=[], periodVideoFiles={}, periodVideoStarts={};
        const window = {JETTLive:{active:true, name:'videos/live.mp4', ready:false},
                        JETTPlayer:{recordFeedback(text){feedback=text;}}};
        const M = window.JETTRecordModel = {
          canRecord:recorderCanRecord, liveStart:recorderLiveStart, followLiveTime:recorderFollowLiveTime,
          pointsEnabled(){return true;}, clock(){return {period:currentQuarter,video:window.JETTLive.name,start:videoPlayer.currentTime};},
          followReplayPeriod(p,anchor){currentQuarter=p;currentQuarterStartTime=anchor;}
        };
        const document={dispatchEvent(){}};
        const videoFileInput={files:[{name:'old.mov'}]};
        function recordSelectedVideoFile(){ throw Error('stale file input used'); }
        function initCenteredButtons(){} function updateTime(){} function saveDataToLocalStorage(){}
        function _addEvent(...args){events.push(args.slice(0,7));}
        """
        result = subprocess.run(['node'], input=code+script, text=True, capture_output=True,
                                cwd=ROOT, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_live_replay_first_frame_and_resumed_period(self):
        for mode in ('pickup', 'personal', 'friendly'):
            with self.subTest(mode=mode):
                self.execute(mode, """
                  startTimer(); assert.equal(timerActive,false); assert.equal(events.length,0);
                  window.JETTLive.ready=true; startTimer();
                  assert.equal(timerActive,true); assert.equal(events[0][4],0);
                  assert.equal(periodVideoFiles['1'],'videos/live.mp4');
                  videoPlayer.currentTime=3.6;
                  addSwitchEvent('A','p','q');
                  assert.equal(events[1][2],'1 - 0 : 3');
                  assert.equal(recorderTarget(1).start,3);
                  timerActive=false;currentQuarter=2;videoPlayer.currentTime=730.75;startTimer();
                  assert.equal(events[2][4],730.75);
                  videoPlayer.currentTime=8.2; assert.equal(getCurrentEventTime(),'1 - 0 : 8');
                  videoPlayer.currentTime=738.9; assert.equal(getCurrentEventTime(),'2 - 0 : 8');
                  addSwitchEvent('A','q','p');
                  assert.equal(recorderTarget(3).start,738.75);
                  timerActive=false;startTimer();assert.equal(events.length,4);
                  timerActive=false;window.JETTLive.name='videos/new.mp4';startTimer();
                  assert.equal(timerActive,false);assert.match(feedback,/本节已有记录/);
                  assert.equal(periodVideoFiles['2'],'videos/live.mp4');assert.equal(periodVideoStarts['2'],730.75);
                  currentQuarter=3;startTimer();assert.equal(events[4][4],0);
                """, 'addSwitchEvent')

    def test_pickup_highlight_uses_playhead_even_before_timeupdate(self):
        self.execute('pickup', """
            window.JETTLive.ready=true;startTimer();videoPlayer.currentTime=75.5;
            addHighlight('精彩绝伦');assert.equal(events[1][2],'1 - 1 : 15');
            window.JETTLive.ready=false;addHighlight('精彩绝伦');assert.equal(events.length,2);
        """, 'addHighlight')

    def test_friendly_shot_keeps_click_frame_through_delayed_confirmation(self):
        self.execute('friendly', """
            let shotPoints=[], lastShotChartPlayer='', event_team='A',event_player='p',event_object='';
            let event_type='',event_info='',event_description='', captured;
            function detectShotEventType(){return '2分球出手';}
            function isAssistShotMode(){return false;}
            function setShotTypeButtonActive(){} function setEventInfoButtonActive(){}
            function updateShotChartState(){} function renderShotPoints(){}
            window.JETTLive.ready=true;startTimer();videoPlayer.currentTime=3.7;
            previewShotPointEvent({x:32,y:66},true);
            videoPlayer.currentTime=11.5;
            _addEvent=(...args)=>{captured=args[8];events.push(args.slice(0,7));};
            assert.ok(confirmPendingShot());
            assert.equal(events[1][2],'1 - 0 : 3');
            assert.deepEqual(captured,{period:1,video:'videos/live.mp4',start:3.7});
            assert.equal(shotPoints[0].frame,undefined);
        """, 'previewShotPointEvent','confirmPendingShot','addShotEventFromPoint')

    def test_live_segment_preserves_original_file_for_previous_events(self):
        self.execute('friendly', """
            window.JETTLive.ready=true;
            periodVideoFiles['1']='videos/old.mp4';periodVideoStarts['1']=47;
            window.JETTGameClock={enabled:()=>true,currentSegment:()=>({video_start:2})};
            startTimer();
            assert.equal(timerActive,true);
            assert.equal(currentQuarterStartTime,2);
            assert.equal(periodVideoFiles['1'],'videos/old.mp4');
            assert.equal(periodVideoStarts['1'],47);
            assert.equal(events.length,0);
        """)
