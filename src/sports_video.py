"""Source-sized sports clips: encode selected ranges once, never the whole match."""
from __future__ import annotations
import json,math,subprocess
from fractions import Fraction
from pathlib import Path
from src.video_generator import _find_binary


def probe_video(source):
    probe=_find_binary('ffprobe')
    result=subprocess.run([str(probe),'-v','error','-show_streams','-show_format','-of','json',str(source)],capture_output=True,text=True,check=True,timeout=30)
    doc=json.loads(result.stdout);video=next(s for s in doc['streams'] if s['codec_type']=='video')
    duration=float(doc['format']['duration'])
    if not math.isfinite(duration) or duration<=0:raise ValueError('无法读取集锦原视频，请核对文件。')
    fps=None
    for field in ['avg_frame_rate','r_frame_rate']:
        try:candidate=Fraction(video.get(field,'0'))
        except (ValueError,ZeroDivisionError,TypeError):continue
        if candidate>0:fps=candidate;break
    if fps is None:raise ValueError('无法读取视频帧率，请核对原视频。')
    if video.get('codec_name')=='prores_raw':raise ValueError('当前 FFmpeg 尚不支持这段 ProRes RAW 原视频。')
    sides=video.get('side_data_list',[])
    if any('DOVI' in s.get('side_data_type','').upper() for s in sides):
        raise ValueError('这段视频包含杜比视界动态信息，当前还不能原样保留；本次未生成降质副本。')
    rotation=next((int(s.get('rotation',0))%360 for s in sides if 'rotation' in s),int(video.get('tags',{}).get('rotate',0))%360)
    width,height=int(video['width']),int(video['height'])
    if rotation%180:width,height=height,width
    audio=next((s for s in doc['streams'] if s['codec_type']=='audio'),{})
    pix=video.get('pix_fmt','yuv420p')
    prores=video.get('codec_name')=='prores'
    high=any(n in pix for n in ['10','12','16']) or int(video.get('bits_per_raw_sample') or 8)>8
    colors=tuple(video.get(k,'unknown') for k in ['color_primaries','color_transfer','color_space','color_range'])
    # Distinct source formats stay in distinct files instead of silently reducing
    # a 4K/60/HDR clip to match a lower-quality clip from another camera.
    signature=(width,height,str(fps),pix,colors,prores,video.get('profile') if prores else '',rotation if prores else 0,
               (audio.get('codec_name'),audio.get('sample_rate'),audio.get('channels')) if prores else ())
    timescale=math.lcm(90000,fps.numerator)
    if timescale>2147483647:timescale=90000
    return {'duration':duration,'audio':bool(audio),'width':width,'height':height,'fps':str(fps),'pix_fmt':pix,
            'colors':colors,'prores':prores,'high':high,'signature':signature,'timescale':timescale}


def render_segment(ffmpeg,source,target,start,duration,spec):
    command=[str(ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-y']
    if spec['prores']:
        # ProRes frames are intra-coded: copy original compressed frames and
        # metadata at frame boundaries, retaining alpha and source bit depth.
        command+=['-i',str(source),'-ss',str(start),'-t',str(duration),'-map','0:v:0','-map','0:a:0?','-c','copy']
    else:
        command+=['-ss',str(start),'-i',str(source)]
        if not spec['audio']:command+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
        command+=['-t',str(duration),'-map','0:v:0','-map','0:a:0' if spec['audio'] else '1:a:0','-af','apad',
                  '-c:v','libx265' if spec['high'] else 'libx264','-preset','veryfast','-crf','18','-fps_mode','passthrough']
        if spec['high']:
            pix=spec['pix_fmt']
            if pix=='p010le':pix='yuv420p10le'
            command+=['-pix_fmt',pix,'-x265-params','pools=2:frame-threads=1:log-level=error','-tag:v','hvc1']
        else:command+=['-pix_fmt',spec['pix_fmt']]
        for option,value in zip(['-color_primaries','-color_trc','-colorspace','-color_range'],spec['colors']):
            if value not in {'unknown','unspecified','reserved',''}:command += [option,value]
        command+=['-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-shortest']
    command+=['-video_track_timescale',str(spec['timescale']),'-movflags','+faststart',str(target)]
    subprocess.run(command,check=True,capture_output=True,timeout=900)


def concatenate(ffmpeg,pieces,manifest,target,spec):
    manifest.write_text(''.join("file '"+p.name+"'\n" for p in pieces))
    subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-nostdin','-y','-f','concat','-safe','0','-i',str(manifest),
                    '-c','copy','-video_track_timescale',str(spec['timescale']),'-movflags','+faststart',str(target)],
                   check=True,capture_output=True,timeout=300)
