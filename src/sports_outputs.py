"""Offline sports report and video exports; never runs basketball calculations."""
from __future__ import annotations
import csv,io,json,re,secrets,subprocess,zipfile
from pathlib import Path
from src.sports import SPORTS,analyze
from src.sports_store import atomic,stamp,files

def output_stem(name,index):
 """Keep full names inside reports; bound filenames by bytes for Chinese names."""
 from src.utils import safe_filename
 return f'{index:03d}_'+safe_filename(name).encode('utf-8')[:180].decode('utf-8',errors='ignore')

def reports(project,data,settings):
 from src.image_generator import _write_template,_task,_render_pngs
 from src.team_branding import render_logos
 from src.sport_modes import summarize,fixture_report,mode
 root=Path(project);output=root/'output/sports'/secrets.token_hex(8);output.mkdir(parents=True)
 summary=summarize(data);report=summary.get('session_analysis') or summary['analysis'];config=data['config'];logos=render_logos(root,{side:t['name'] for side,t in config['teams'].items()})
 shared={'match_name':config['name'],'language':settings.get('language','zh'),'visual_styles':settings.get('charts',{}),'config':config,'report':report,'logo_uri':(Path(__file__).resolve().parents[1]/'assets/brand/jett-symbol.svg').as_uri(),'logos':logos,'teams':[{'球队名':t['name']} for t in report['teams']],'players':[{'球员名':p['name'],'球队名':p['team']} for p in report['players']]}
 jobs=[]
 if mode(data)=='personal':
  person=next(p for p in report['players'] if p['side']=='A')
  jobs.append(('个人表现报告',person,report,config,'sports_report.html'))
 else:
  jobs.append(('活动数据汇总' if mode(data)=='rotation' else '比赛数据报告',None,report,config,'sports_activity.html' if mode(data)=='rotation' else 'sports_report.html'))
  if mode(data)=='rotation':
   for g in data['games']:
    jobs.append((g['label']+'_比赛数据报告',None,fixture_report(data,g),{**config,'name':config['name']+' · '+g['label']},'sports_report.html'))
  for p in report['players']:
   jobs.append((p['team']+'_'+p['name']+'_个人报告',p,report,config,'sports_activity.html' if mode(data)=='rotation' else 'sports_report.html'))
 tasks=[];items=[]
 for index,(name,player,analysis,conditions,template) in enumerate(jobs):
  stem=output_stem(name,index+1);html=output/(stem+'.html');png=output/(stem+'.png')
  display=analysis
  display_player=player
  if config['sport']=='football':
   keys={'goals':'足球进球','tackle':'足球抢断'}
   display={**analysis,'metrics':[(key,keys.get(key,label)) for key,label in analysis['metrics']],'players':[{**p,'position':'足球中锋' if p.get('position')=='中锋' else p.get('position','')} for p in analysis['players']]}
   if player and player.get('position')=='中锋':display_player={**player,'position':'足球中锋'}
  _write_template(template,html,{**shared,'config':conditions,'report':display,'selected_player':display_player,'page_title':name})
  tasks.append(_task(html,png,1080,1550 if player else max(1900,1600+len(report['players'])*56),1.5));tasks[-1]['fit_selector']='.report'
  items.append({'id':secrets.token_hex(12),'name':png.name,'path':png.relative_to(root).as_posix(),'kind':'image'})
 _render_pngs(tasks)
 stream=io.StringIO(newline='');w=csv.writer(stream);has_positions=any(p.get('position') for p in report['players']);w.writerow(['运动','球队']+(['位置'] if has_positions else [])+['球员']+[label for _,label in report['metrics']])
 for p in report['players']:w.writerow([SPORTS[config['sport']]['name'],p['team']]+([p.get('position','')] if has_positions else [])+[p['name']]+[p['stats'].get(key,0) for key,_ in report['metrics']])
 machine={'recording_mode':'rotation','activity':report,'games':[{**g,'analysis':fixture_report(data,g)} for g in data['games']]} if mode(data)=='rotation' else report
 atomic(output/'player_stats.csv',stream.getvalue());atomic(output/'summary.json',machine)
 for name in ['player_stats.csv','summary.json']:
  items.append({'id':secrets.token_hex(12),'name':name,'path':(output/name).relative_to(root).as_posix(),'kind':'data'})
 return items

def highlights(project,data,video_path):
 import imageio_ffmpeg
 root=Path(project);out=root/'output/sports'/secrets.token_hex(8);out.mkdir(parents=True);groups={}
 labels={e[0]:e[2] for e in SPORTS[data['config']['sport']]['events']}
 if data['config']['sport']=='football':labels['shootout_goal']=1
 personal=data['config'].get('recording_mode')=='personal';rotation=data['config'].get('recording_mode')=='rotation'
 fixtures={g['id']:g for g in data.get('games',[])}
 good={'goal','penalty_goal','point','smash','net','ace','attack','block','dig','winner','assist','save','tackle','interception','shootout_goal'}
 for e in data['events']:
  if e.get('deleted') or not e['video'] or (e['code'] not in good if personal else not labels[e['code']]):continue
  source=video_path(e['video'])
  if not source.is_file():raise ValueError('集锦原视频已失联，请重新连接。')
  sides=fixtures[e['game_id']]['sides'] if rotation else ['A','B']
  winner=e['side'] if labels[e['code']]>=0 else next(s for s in sides if s!=e['side'])
  if not personal:groups.setdefault((winner,'全队'),[]).append((source,e['video_time']))
  if e['player'] and (labels[e['code']]>0 or personal):groups.setdefault((e['side'],e['player']),[]).append((source,e['video_time']))
 if not groups:raise ValueError('没有带录像定位的得分事件；只生成图表不需要录像。')
 from src.sports_video import probe_video,render_segment,concatenate
 ffmpeg=imageio_ffmpeg.get_ffmpeg_exe();items=[];metadata={};cache={};temporary=[]
 try:
  for events in groups.values():
   for source,_ in events:
    if source not in metadata:metadata[source]=probe_video(source)
  for (side,player),events in groups.items():
   formats={}
   for source,seconds in events:
    spec=metadata[source]
    if seconds<0 or seconds>=spec['duration']:raise ValueError('事件录像时间超出视频长度，请编辑事件后重试。')
    formats.setdefault(spec['signature'],[]).append((source,seconds))
   for number,compatible in enumerate(formats.values(),1):
    pieces=[];spec=metadata[compatible[0][0]];suffix='.mov' if spec['prores'] else '.mp4'
    for source,seconds in compatible:
     start=max(0,seconds-5);duration=min(seconds-start+3,metadata[source]['duration']-start);key=(source,start,duration)
     if key not in cache:
      clip=out/(f'part_{len(cache)}'+suffix)
      temporary.append(clip);render_segment(ffmpeg,source,clip,start,duration,metadata[source]);cache[key]=clip
     pieces.append(cache[key])
    manifest=out/'concat.txt';temporary.append(manifest)
    label='_集锦'+(f'_{number:02d}' if len(formats)>1 else '')
    target=out/(output_stem(data['config']['teams'][side]['name']+'_'+player,len(items)+1)+label+suffix)
    concatenate(ffmpeg,pieces,manifest,target,spec)
    items.append({'id':secrets.token_hex(12),'name':target.name,'path':target.relative_to(root).as_posix(),'kind':'video'})
  return items
 finally:
  for p in temporary:p.unlink(missing_ok=True)

def publish(project,data,items):
 atomic(Path(project)/'.jett/sports-outputs.json',{'revision':data.get('data_revision',data['revision']),'created_at':stamp(),'items':items})
def listing(project,revision):
 try:doc=json.loads((Path(project)/'.jett/sports-outputs.json').read_text())
 except (OSError,ValueError):return {'items':[],'stale':False}
 doc['stale']=doc.get('revision')!=revision
 return doc

def resolve_output(project,identity):
 root=Path(project).resolve();doc=listing(root,-1);entry=next((i for i in doc['items'] if i['id']==identity),None)
 if not entry:raise ValueError('导出文件不存在，请重新生成。')
 path=(root/entry['path']).resolve()
 if not path.is_relative_to(root/'output/sports') or not path.is_file():raise ValueError('导出文件无效。')
 return path

def save_selected(project,identities,destination):
 if not isinstance(identities,list) or not identities:raise ValueError('请先选择要保存的图表或集锦。')
 paths=[resolve_output(project,i) for i in dict.fromkeys(identities)]
 target=Path(destination)/('JETT_'+secrets.token_hex(4)+'.zip')
 with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_STORED) as archive:
  for i,p in enumerate(paths):archive.write(p,f'{i+1:02d}_'+p.name)
 return str(target)
