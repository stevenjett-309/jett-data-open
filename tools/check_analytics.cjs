// Local end-to-end check. Only synthetic media, a temporary data root and a private browser.
const {chromium}=require(process.env.JETT_NODE_MODULES
  ? require('path').join(process.env.JETT_NODE_MODULES,'playwright') : 'playwright');
const {spawn}=require('node:child_process');
const readline=require('node:readline');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const os=require('node:os');
const python=process.env.JETT_PYTHON || (process.platform==='win32'?'python':'python3');
// --vision opts into exercising installed native libraries. Never installs or
// downloads anything. Only synthetic images are sent to the detector.
const vision=process.argv.includes('--vision');
const high=process.argv.includes('--high');
const tactics=process.argv.includes('--tactics');
const fixture=`
import os, subprocess, json, imageio_ffmpeg
from pathlib import Path
import desktop_app as app
if os.environ.get("JETT_TEST_APP"):
    assert Path(app.__file__).resolve().parent == Path(os.environ["JETT_TEST_APP"]).resolve()

root = app.STATE.data_root / "synthetic"
videos = root / "videos"
videos.mkdir(parents=True,exist_ok=True)
# Two seconds of known ball motion, followed by the original timing fixture.
# This exercises the real codec and local detector without a test model.
frames = bytearray()
for i in range(48):
    frame = bytearray((48,100,85)) * (480*270)
    # A brief highlight triggers the low football burst. Leave the end empty
    # so the final observed box has an explicit disappearance timestamp.
    if i >= 44:
        frames.extend(frame)
        continue
    for y in range(-6,7):
        radius=int((36-y*y)**.5)
        offset=3*((130+y)*480+45+8*i-radius)
        pixels=bytes((255,239,221) if 16<=i<30 else (255,134,34))*(2*radius+1)
        frame[offset:offset+len(pixels)]=pixels
    frames.extend(frame)
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-f","rawvideo",
                "-pix_fmt","rgb24","-s","480x270","-r","24","-i","pipe:0","-f","lavfi",
                "-i","testsrc2=size=480x270:rate=24:duration=22",
                "-filter_complex","[0:v]format=yuv420p,setsar=1[v];[v][1:v]concat=n=2:v=1:a=0",
                "-c:v","libx264","-preset","ultrafast","-pix_fmt","yuv420p",str(videos/"clip.mp4")],
               input=frames,check=True)
del frames
(root/"project.json").write_text(json.dumps({"name":"测试录像","sport":"basketball"}), encoding="utf8")
(root/"events.csv").write_text(
    "Team,Player,Time,Event,Info,Object,Description,VideoTime,ShotX,ShotY\\n"
    "A,林,1 - 0:02,2分球出手,进球,,,4.5,25,30\\n"
    "A,林,1 - 0:10,传球,,叶,,18.25,,\\n",encoding="utf8")
(root/"match_config.json").write_text(json.dumps({"game":{"period_to_video":{"1":"videos/clip.mp4"}}}))
if os.environ.get("TEST_TACTICS")=="1":
    from src import analytics_explain as review, sports_store
    from unittest.mock import Mock
    import shutil, http.client
    def offline(*args, **kwargs):
        raise AssertionError("Network disabled in fixture")
    http.client.HTTPSConnection=offline
    review.keys=Mock(available=Mock(return_value=True))
    def fake(provider,key,video,evidence):
        assert provider=="qwen-cn" and key=="LOCAL-FIXTURE-ONLY"
        assert len(video)>2000 and len(evidence["events"])==1 and len(evidence["tracks"])==1
        return [{"kind":"战术","at":1.5,"text":"本机测试结果，请核对原片。"}]
    review.explain=fake
    for sport,label,code in [("football","足球样例","goal"),("volleyball","排球样例","attack")]:
        fixture=root.parent/sport
        (fixture/"videos").mkdir(parents=True)
        shutil.copyfile(videos/"clip.mp4",fixture/"videos/clip.mp4")
        (fixture/"project.json").write_text(json.dumps({"name":label,"sport":sport}),encoding="utf8")
        sports_store.create(fixture,dict(sport=sport,name=label,teams={
            "A":dict(name="白队",players=["球员甲"]),"B":dict(name="蓝队",players=["球员乙"])}))
        event=dict(code=code,side="A",player="球员甲",video="videos/clip.mp4",video_time=17.25,
                   location=dict(x=.7,y=.35))
        sports_store.mutate(fixture,dict(action="add",request_id="fixture-analytics-01",event=event,revision=0),["videos/clip.mp4"])
out = Path(os.environ["JETT_SUPPORT_ROOT"])
choices = iter([out, out, None])
app._choose_chart_destination = lambda prompt: next(choices)
with app.JettHTTPServer(("127.0.0.1",0),app.JettHandler) as server:
    print(server.server_port,flush=True)
    server.serve_forever()
`;
async function check(){
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'jett-sync-'));
  const support=path.join(root,'support'), games=path.join(root,'games');
  const server=spawn(python,['-X','utf8','-B','-u','-c',fixture],{cwd:process.env.JETT_TEST_APP||path.join(__dirname,'..'),
    env:{...process.env,JETT_DATA_ROOT:games,JETT_SUPPORT_ROOT:support,PYTHONUTF8:'1',TEST_TACTICS:tactics?'1':'0'},
    stdio:['ignore','pipe','inherit']});
  let browser;
  try{
    const reader=readline.createInterface({input:server.stdout});
    const port=(await reader[Symbol.asyncIterator]().next()).value;
    assert(Number(port)>0,'Unable to start fixture server');
    const origin='http://127.0.0.1:'+port;
    const match=path.join(games,'synthetic');
    const digest=()=>['project.json','events.csv','match_config.json','videos/clip.mp4'].map(name=>{
      const file=path.join(match,name);
      return [fs.statSync(file).mtimeMs,require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex')];
    });
    const before=digest(), errors=[];
    browser=await chromium.launch({channel:process.env.JETT_BROWSER_CHANNEL||'chrome'});
    const page=await browser.newPage({viewport:{width:1280,height:800}});
    page.setDefaultTimeout(12000);
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',route=>{
      if (new URL(route.request().url()).origin===origin) return route.continue();
      errors.push('Unexpected remote request'); return route.abort();
    });
    const ui=name=>page.locator('#ja'+name);
    const click=name=>ui(name).click();
    async function selectProject(folder){
      // Node and Python can report different spellings for Windows short paths.
      // Select the actual option only when it points at the same fixture directory.
      const options=await ui('Project').locator('option').evaluateAll(nodes=>nodes.map(o=>o.value));
      const canonical=p=>process.platform==='win32'?fs.realpathSync.native(p).toLowerCase():fs.realpathSync(p);
      const selected=options.filter(value=>path.isAbsolute(value)&&fs.existsSync(value)&&canonical(value)===canonical(folder));
      assert.equal(selected.length,1,JSON.stringify({folder,options}));
      await ui('Project').selectOption(selected[0]);
    }
    const open=async()=>{
      await page.goto(origin);
      // The picker snapshots the library at open time. Wait for the application
      // to render every fixture instead of assuming page navigation loaded it.
      await page.waitForFunction(n=>document.querySelectorAll('#jettHome [data-project-path]').length>=n,
        tactics?3:1,{timeout:30000});
      await page.locator('#jhAnalytics').click();
      await ui('Canvas').waitFor();
      await selectProject(match);
      await page.locator('#jaMedia video').waitFor();
    };
    const sync=(source,clip)=>page.waitForFunction(([source,clip])=>{
      const video=document.querySelector('#jaMedia video');
      return video && !document.querySelector('#jaWork').inert && !video.seeking && Math.abs(video.currentTime-source)<.002 &&
        Math.abs(Number(document.querySelector('#jaSeek').value)-clip)<.002;
    },[source,clip]);
    const seek=t=>ui('Seek').evaluate((el,t)=>{el.value=t;el.dispatchEvent(new Event('input'))},t);
    const action=async(name,fn)=>{
      const [res]=await Promise.all([page.waitForResponse(r=>r.url()===origin+'/api/analytics/'+name),fn()]);
      const value=await res.json();
      assert(res.ok(),value.error); return value;
    };
    async function checkTracking(sport,project){
      assert(process.env.JETT_VISION_ROOT,'Point JETT_VISION_ROOT at the isolated model and wheel directory');
      await click('Capture');
      await ui('Start').fill('0');await ui('End').fill('2');
      await click('Apply');await sync(0,0);
      await click('Calibrate');await ui('cFrame').waitFor();
      const corners=sport==='basketball' ? [[.1,.85],[.1,.15],[.9,.85],[.9,.15]]
        : [[.12,.16],[.88,.16],[.12,.84],[.88,.84]];
      for(const [x,y] of corners){
        const rect=await ui('cFrame').boundingBox();
        await page.mouse.click(rect.x+x*rect.width,rect.y+y*rect.height);
      }
      await click('cPreview');
      await page.waitForFunction(()=>!document.getElementById('jacApply').disabled,null,{timeout:50000});
      await click('cApply');
      await ui('Device').selectOption('cpu');await ui('Preset').selectOption(high?'high':'low');
      const lowLabel=await ui('Preset').locator('option[value="low"]').textContent();
      assert.equal(lowLabel.includes('短时最高 30'),sport==='football');
      async function waitForAnalysis(){
        await page.waitForFunction(()=>{
          const el=document.getElementById('jaNotice');
          return el.textContent.includes('帧') || el.classList.contains('ja-error');
        },null,{timeout:60000});
        assert.match(await ui('Notice').innerText(),/帧/);
      }
      await ui('DetectBall').check();
      await click('Analyze');await waitForAnalysis();
      const ball=page.locator('#jaTracks button[data-kind="ball"]');
      await ball.click();
      assert.match(await ui('Coords').innerText(),/画面采样/);
      const initial=Number(await ui('Seek').inputValue());
      await click('Next');
      assert(Number(await ui('Seek').inputValue())>initial);
      await click('Accept');
      const detected=await action('save',()=>click('Save'));
      await click('Close');await open();
      if(project)await selectProject(project);
      const stored=await action('load',()=>ui('Saved').selectOption(detected.id));
      assert.equal(stored.sport,sport);
      assert(stored.analysis.samples>0 && stored.calibration.length===4);
      assert(stored.analysis.ball && stored.analysis.ballHz===(high?30:6));
      // Two seconds at 24 fps cap even the highest requested rate at 48.
      const burst=sport==='football' && !high;
      if(burst){
        assert.equal(stored.analysis.ballBurstHz,30);
        const n=stored.analysis.ballSamples;
        assert(Number.isInteger(n) && n>12 && n<=48);
      }else{
        assert(!('ballBurstHz' in stored.analysis));
        assert.equal(stored.analysis.ballSamples,high?48:12);
      }
      const track=stored.tracks.find(tr=>tr.kind==='ball');
      assert.equal(track.review,'accepted');
      const hits=track.points.filter(p=>p.box);
      assert(hits.length>=4 && hits.every(p=>p.x===null && p.y===null &&
        Math.abs(p.imageU*480-(45+192*p.t))<3 && Math.abs(p.imageV*270-130)<3));
      if(project)assert.equal(stored.coordinates,'actor-perspective-v1');
      await page.waitForFunction(()=>document.getElementById('jaState').textContent.includes('已保存'));
      if(sport==='basketball'){
        await ball.click();
        await seek(hits[0].t);await sync(hits[0].t,hits[0].t);
        await click('Follow');
        await page.waitForFunction(()=>document.getElementById('jaMedia').style.transform.includes('scale'));
        await click('Expand');
        assert(await ui('Original').isVisible());
        await click('Inset');
        assert(await ui('Original').isHidden());
        assert.equal(await ui('Media').evaluate(e=>e.style.transform),'');
        await click('Inset');
        await page.keyboard.press('Escape');
        await ui('Close').waitFor();
        assert.equal(await ui('Saved').inputValue(),detected.id);
        assert.equal(await ui('Follow').getAttribute('aria-pressed'),'false');
      }
      await click('Capture');assert.match(await ui('Calibrate').innerText(),/4 点/);
      assert.equal((await ui('Legend').textContent()).includes('6 帧/秒，短时最高 30 帧/秒'),burst);
      async function rerun(){
        await click('Analyze');await page.locator('.ja-question .ja-main').click();
        await waitForAnalysis();
        assert.match(await ui('Notice').innerText(),/命中缓存/);
        await ball.click();
      }
      await rerun();
      const gap=Number(await ui('Seek').inputValue());
      await click('Gap');
      assert.match(await ui('Coords').innerText(),/已标为缺失/);
      if(burst){
        await click('Next');
        const corrected=Number(await ui('Seek').inputValue());
        await ui('Place').check();await ui('Canvas').click();
        const position=await ui('Coords').innerText();
        assert.match(position,/X .* Y /);
        const edited=await action('save',()=>click('Save'));
        assert.notEqual(edited.id,detected.id);
        await click('Close');await open();await selectProject(project);
        const reopened=await action('load',()=>ui('Saved').selectOption(edited.id));
        const points=reopened.tracks.find(t=>t.kind==='ball').points;
        assert.deepEqual(points.filter(p=>p.source==='manual').map(p=>p.t),[gap,corrected]);
        await click('Capture');await ball.click();await sync(corrected,corrected);
        assert.equal(await ui('Coords').innerText(),position);
        await click('Previous');await sync(gap,gap);
        await rerun();await sync(gap,gap);
        assert.match(await ui('Coords').innerText(),/已标为缺失/);
        await click('Next');await sync(corrected,corrected);
        assert.equal(await ui('Coords').innerText(),position);
        const tail=points.at(-1), last=hits.at(-1).t;
        assert(tail.source==='tracking' && !tail.box && tail.t>last);
        await seek(tail.t);await sync(tail.t,tail.t);
        assert.equal(await ui('Coords').innerText(),'未检测到球');
        assert(await ui('Remove').isDisabled());
        await click('Previous');await sync(last,last);
        await click('Remove');
        assert.doesNotMatch(await ui('Coords').innerText(),/画面采样/);
        // A 30 Hz frame can begin just 33 ms after its predecessor.
        const boundary=Math.round((hits.at(-2).t+.033)*1000)/1000;
        await seek(boundary);await sync(boundary,boundary);
        assert.doesNotMatch(await ui('Coords').innerText(),/画面采样/);
      }
      if(project)await action('save',()=>click('Save'));
      console.log('PASS  '+sport+' offline calibration, inference, save/reopen and cache');
    }
    await open();
    assert.equal(await ui('Top').getAttribute('aria-pressed'),'true');
    assert.equal(await ui('Tracks').locator('button').count(),0);
    assert(await ui('Follow').isDisabled());
    await ui('Events').selectOption('0'); await sync(4.5,4.5);
    assert.match(await ui('Shot').innerText(),/投篮点/);
    await ui('Events').selectOption('1'); await sync(18.25,5);
    await seek(2.5); await sync(15.75,2.5);
    await page.locator('#jaMedia video').evaluate(v=>{v.currentTime=16.25}); await sync(16.25,3);
    await click('Capture'); await click('Add'); await ui('Bind').selectOption({index:1});
    const box=await ui('Canvas').boundingBox();
    await page.mouse.click(box.x+box.width*.45,box.y+box.height*.5);
    await click('Step'); await click('Gap');
    await click('Close');
    await page.locator('.ja-question button').first().click();
    const saved=await action('save',()=>click('Save'));
    await click('Close');
    await open();
    await sync(16.75,3.5);
    assert.equal(await ui('Saved').inputValue(),saved.id);
    await ui('Saved').selectOption(saved.id); await sync(16.75,3.5);
    assert.match(await ui('Tracks').innerText(),/林/);
    const exportAs=format=>action('export',()=>ui('Export').selectOption(format));
    const data=JSON.parse(fs.readFileSync((await exportAs('json')).path,'utf8'));
    assert.equal(data.simulated,false);
    const [point,gap]=data.tracks[0].points;
    assert.equal(point.source,'manual');assert.equal(point.videoTime,16.25);assert.equal(point.t,3);
    assert.equal(gap.x,null);assert.equal(gap.y,null);assert.equal(gap.visibility,'missing');
    assert.match(fs.readFileSync((await exportAs('csv')).path,'utf8'),/16.75,3.5,,,missing,unknown,manual/);
    assert.equal((await exportAs('csv')).cancelled,true);
    await ui('Rate').selectOption('0.5×');await click('Play');
    await page.waitForFunction(()=>Number(document.querySelector('#jaSeek').value)>3.8);
    // Inspect the same task as the click, before the async pause event.
    const stopped=await ui('Play').evaluate(el=>{
      el.click();
      const video=document.querySelector('#jaMedia video');
      return {paused:video.paused,source:video.currentTime,t:Number(document.querySelector('#jaSeek').value)};
    });
    assert(stopped.paused && Math.abs(stopped.source-data.start-stopped.t)<.001);
    await click('Capture'); await click('Simulate');
    assert.equal(await ui('Tracks').locator('button').count(),11);
    await click('Follow');
    assert.equal(await ui('Follow').getAttribute('aria-pressed'),'true');
    await click('Expand');
    await page.keyboard.press('Escape');
    await ui('Close').waitFor();
    await click('Orbit');
    assert.equal(await ui('Follow').getAttribute('aria-pressed'),'false');
    await click('Reset');
    assert.equal(await ui('Top').getAttribute('aria-pressed'),'true');
    await ui('Events').selectOption('1');await sync(18.25,5);
    assert.equal(await ui('Saved').inputValue(),saved.id);
    await click('Capture');
    await ui('Start').fill('0');await ui('End').fill('12');await click('Apply');await sync(0,0);
    await ui('Events').selectOption('0');await sync(4.5,4.5);
    await click('Add');await ui('Bind').selectOption({index:1});
    await ui('Canvas').click();
    const early=await action('save',()=>click('Save'));
    await click('Close');await open();
    await ui('Events').selectOption('0');await sync(4.5,4.5);
    assert.equal(await ui('Saved').inputValue(),early.id);
    if(tactics){
      const x=name=>page.locator('#jx'+name);
      const pressed=name=>x(name).click();
      const shots=async name=>{
        if(process.env.JETT_TEST_SHOTS)await page.screenshot({path:path.join(process.env.JETT_TEST_SHOTS,name+'.png')});
      };
      let sent=0;
      page.on('request',req=>{if(req.url().endsWith('/explain/send'))sent++;});
      await action('explain/options',()=>click('Explain'));
      await action('explain/prepare',()=>pressed('Prepare'));
      await page.waitForFunction(()=>document.querySelector('#jxPreview').readyState>=2);
      assert(await x('Send').isDisabled());
      assert.equal(await x('Preview').evaluate(v=>v.duration),12);
      assert.doesNotMatch(await x('Summary').textContent(),/林|clip.mp4|videos/);
      await shots('preview');
      await action('explain/discard',()=>pressed('Cancel'));
      assert.equal(sent,0);
      await action('explain/prepare',()=>pressed('Prepare'));
      await x('Key').fill('LOCAL-FIXTURE-ONLY');
      await x('Upload').check();
      assert(await x('Send').isDisabled());
      await x('Billing').check();
      await action('explain/send',()=>pressed('Send'));
      await x('Findings').locator('button').click();await sync(1.5,1.5);
      await click('Explain');await x('Findings').locator('button').waitFor();
      assert.equal(sent,1);
      await pressed('Delete');
      await action('explain/delete',()=>page.locator('#jxDialog .ja-question button').last().click());
      await pressed('Close');
      for(const sport of ['football','volleyball']){
        const fixture=fs.realpathSync(path.join(games,sport));
        const source=path.join(fixture,'sport_state.json'), old=fs.readFileSync(source);
        await selectProject(fixture);
        await page.waitForFunction(s=>document.querySelector('#jaCanvas').ariaLabel.startsWith(s),sport==='football'?'足球':'排球');
        await ui('Events').selectOption('0');await sync(17.25,5);
        assert.match(await ui('Shot').innerText(),sport==='football'?/射门起点/:/回合落点/);
        await click('Capture');
        assert(await ui('Vision').isVisible() && await ui('Simulate').isHidden());
        await click('Add');await ui('Bind').selectOption({index:1});
        await ui('Canvas').click();await shots(sport);
        const savedSport=await action('save',()=>click('Save'));
        await click('Close');await open();
        await selectProject(fixture);
        await ui('Saved').selectOption(savedSport.id);await sync(17.25,5);
        assert.match(await ui('Tracks').innerText(),/球员甲/);
        if(vision)await checkTracking(sport,fixture);
        assert.deepEqual(fs.readFileSync(source),old);
      }
      await click('Close');await open();
      console.log('PASS  one-time consent, silent preview, local response, evidence seek, football and volleyball');
    }
    if(vision)await checkTracking('basketball');
    assert.deepEqual(errors,[]);assert.deepEqual(digest(),before);
    console.log('PASS  timing, clips, roster, correction, save/reopen, export/cancel, slow play, isolation');
  } finally {
    if(browser)await browser.close();
    if(server.pid && server.exitCode===null){
      const closed=once(server,'exit');server.kill();await closed;
    }
    fs.rmSync(root,{recursive:true,force:true});
  }
}
check().catch(err=>{console.error(err);process.exitCode=1});
