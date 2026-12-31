"""Exercise real offline reports and media exports with synthetic inputs only."""
from __future__ import annotations
import argparse,hashlib,json,os,subprocess,sys,uuid
from pathlib import Path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--bundle',type=Path);parser.add_argument('--workdir',type=Path,required=True);args=parser.parse_args()
    root=args.workdir.resolve();root.mkdir(parents=True,exist_ok=True)
    os.environ.update(JETT_DATA_ROOT=str(root/'matches'),JETT_SUPPORT_ROOT=str(root/'support'))
    if args.bundle:
        bundle=args.bundle.resolve();runtime=bundle/'runtime'
        os.environ.update(JETT_NODE=str(runtime/'node/node.exe'),JETT_NODE_MODULES=str(runtime/'node/node_modules'),NODE_PATH=str(runtime/'node/node_modules'),PLAYWRIGHT_BROWSERS_PATH=str(runtime/'playwright-browsers'),JETT_FFMPEG=str(runtime/'ffmpeg/bin/ffmpeg.exe'),JETT_FFPROBE=str(runtime/'ffmpeg/bin/ffprobe.exe'),IMAGEIO_FFMPEG_EXE=str(runtime/'ffmpeg/bin/ffmpeg.exe'))
    else:
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    import pandas as pd
    from src.sports import validate_config
    from src.sports_store import create,mutate,load
    from src.sports_outputs import reports,highlights
    from src.sports_video import probe_video,render_segment
    from src.video_generator import _find_binary
    from src.image_generator import generate_images
    from src.stats_engine import compute_stats
    ffmpeg=str(_find_binary('ffmpeg'))
    source=root/'测试原视频.mp4'
    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','3','-c:v','libx264','-pix_fmt','yuv420p',str(source)],check=True,timeout=60)
    original=hashlib.sha256(source.read_bytes()).hexdigest();checks={'reports':{},'clips':{}}
    for sport in ['football','volleyball','badminton','tabletennis','tennis']:
        project=root/sport
        config=validate_config({'sport':sport,'name':'Windows 离线测试 '+sport,'teams':{'A':{'name':'测试甲队','players':['甲球员']},'B':{'name':'测试乙队','players':['乙球员']}}})
        create(project,config)
        data=mutate(project,{'revision':0,'request_id':uuid.uuid4().hex,'action':'add','event':{'side':'A','player':'甲球员','code':'goal' if sport=='football' else 'point','period':1,'video':'videos/测试.mp4','video_time':1,'clock':0}},['videos/测试.mp4'])
        items=reports(project,data,{'language':'zh','charts':{}})
        images=[project/item['path'] for item in items if item['kind']=='image']
        assert images and all(p.read_bytes().startswith(b'\x89PNG\r\n\x1a\n') and p.stat().st_size>2000 for p in images)
        checks['reports'][sport]=len(images)
        clips=highlights(project,data,lambda _:source)
        for item in clips:
            spec=probe_video(project/item['path'])
            assert (spec['width'],spec['height'],spec['fps'])==(320,180,'24')
        checks['clips'][sport]=len(clips)
        assert load(project)['config']==config
    project=root/'basketball';project.mkdir()
    frame=pd.DataFrame([{'source_row_index':1,'Team':'测试甲队','Player':'甲球员','Time':'1 - 0:01','Event':'2分球出手','Info':'进球','Object':'','Description':'投篮点:36,42'}])
    config={'match_mode':'friendly','game':{'match_name':'Windows 篮球离线测试','quarters':1,'quarter_time':10,'total_time':10,'team_a_name':'测试甲队','team_b_name':'测试乙队'},'output':{'language':'zh'}}
    images=generate_images(project,compute_stats(frame,config),config,include_covers=False)
    pngs=list(images.rglob('*.png'));assert pngs and all(p.read_bytes().startswith(b'\x89PNG') for p in pngs)
    checks['reports']['basketball']=len(pngs)
    # Verify actual encoders preserve 10-bit HLG and ProRes codec, size and rate.
    for codec,options in [('hevc',['-c:v','libx265','-pix_fmt','yuv420p10le','-x265-params','pools=2:frame-threads=1:log-level=error:colorprim=9:transfer=18:colormatrix=9','-tag:v','hvc1','-color_primaries','bt2020','-color_trc','arib-std-b67','-colorspace','bt2020nc']),('prores',['-c:v','prores_ks','-profile:v','3','-pix_fmt','yuv422p10le'])]:
        media=root/(codec+'.mov');target=root/(codec+'-clip.mov')
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-nostdin','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-t','2',*options,str(media)],check=True,timeout=60)
        before=probe_video(media);render_segment(ffmpeg,media,target,0.5,1,before);after=probe_video(target)
        if codec=='hevc':assert before['colors'][:2]==('bt2020','arib-std-b67')
        assert (after['width'],after['height'],after['fps'],after['pix_fmt'])==(before['width'],before['height'],before['fps'],before['pix_fmt'])
        assert after['colors']==before['colors'] and after['prores']==before['prores']
        checks['clips'][codec]={'size':[after['width'],after['height']],'fps':after['fps'],'pixel_format':after['pix_fmt'],'colors':after['colors']}
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original
    checks['source_unchanged']=True
    (root/'bundle-verification.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(checks,ensure_ascii=False))


if __name__=='__main__':main()
