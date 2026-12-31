"""Sport-specific manual event definitions and deterministic, replayable scoring.

Basketball deliberately remains on its existing recording/statistics engine.
"""
from __future__ import annotations
import copy
import math
from collections import Counter

SPORTS = {
 'football': {'name':'足球','en':'Football','icon':'soccer','family':'timed','best_of':1,'periods':2,'minutes':45,
  'events': [('goal','进球',1),('penalty_goal','点球进球',1),('own_goal','乌龙球',-1),('shot_on','射正未进',0),('shot_off','射偏',0),('shot_blocked','射门被挡',0),('assist','助攻',0),('tackle','抢断',0),('interception','拦截',0),('save','扑救',0),('foul','犯规',0),('yellow','黄牌',0),('red','红牌',0),('substitution','换人',0),('shootout_goal','决胜点球进',0),('shootout_miss','决胜点球未进',0)]},
 'volleyball': {'name':'排球','en':'Volleyball','icon':'volleyball','family':'rally','best_of':5,'target':25,'deciding_target':15,'cap':0,
  'events':[('point','回合得分',1),('attack','扣球得分',1),('block','拦网得分',1),('ace','发球得分',1),('error','本方失误',-1),('attack_attempt','扣球未得分',0),('dig','救球',0),('substitution','换人',0)]},
 'badminton': {'name':'羽毛球','en':'Badminton','icon':'badminton','family':'rally','best_of':3,'target':21,'deciding_target':21,'cap':30,
  'events':[('point','回合得分',1),('smash','杀球得分',1),('net','网前得分',1),('ace','发球得分',1),('error','本方失误',-1)]},
 'tabletennis': {'name':'乒乓球','en':'Table tennis','icon':'tabletennis','family':'rally','best_of':5,'target':11,'deciding_target':11,'cap':0,
  'events':[('point','回合得分',1),('attack','进攻得分',1),('ace','发球得分',1),('error','本方失误',-1)]},
 'tennis': {'name':'网球','en':'Tennis','icon':'tennis','family':'tennis','best_of':3,'games_target':6,'tiebreak_target':7,'match_tiebreak':False,'no_ad':False,
  'events':[('point','回合得分',1),('winner','制胜分',1),('ace','ACE',1),('double_fault','双误',-1),('unforced_error','非受迫失误',-1),('forced_error','受迫失误',-1)]},
}
METRICS = {
 'football':[('goals','进球'),('assists','助攻'),('shots','射门'),('on_target','射正'),('save','扑救'),('tackle','抢断'),('interception','拦截'),('foul','犯规'),('yellow','黄牌'),('red','红牌'),('own_goal','乌龙球')],
 'volleyball':[('points','得分'),('attack','扣球得分'),('block','拦网得分'),('ace','发球得分'),('error','失误'),('attack_attempt','扣球未得分'),('dig','救球')],
 'badminton':[('points','得分'),('smash','杀球得分'),('net','网前得分'),('ace','发球得分'),('error','失误')],
 'tabletennis':[('points','得分'),('attack','进攻得分'),('ace','发球得分'),('error','失误')],
 'tennis':[('points','得分'),('winner','制胜分'),('ace','ACE'),('double_fault','双误'),('unforced_error','非受迫失误'),('forced_error','受迫失误')],
}

def catalog():
 from src.player_positions import catalog as positions
 from src.sports_spatial import location_spec
 return [{'id':key,**copy.deepcopy(value),'metrics':METRICS[key], 'recording_modes':recording_modes(key), 'spatial':location_spec(key), 'positions':copy.deepcopy(positions()[key])} for key,value in SPORTS.items()]

def recording_modes(sport):
 modes=[{'id':'personal','label':'个人表现','description':'专注一名球员，只统计个人事件'}]
 if sport in {'football','volleyball'}:
  modes += [{'id':'match','label':'双队比赛','description':'两队对抗，完整记录本场比赛'}]
 else:
  modes += [{'id':'singles','label':'单打','description':'一对一，记录完整比分与个人表现'}, {'id':'doubles','label':'双打','description':'两组选手，分别记录每名球员'}]
 return modes+[{'id':'rotation','label':'多队轮转' if sport in {'football','volleyball'} else '轮转对局','description':'多组参与，逐场保存对阵与累计数据'}]

def number(value, name, low=0, high=1000000, integer=False):
 if isinstance(value,bool):raise ValueError(name+'无效。')
 try: result=float(value)
 except (ValueError,TypeError):raise ValueError(name+'无效。') from None
 if not math.isfinite(result) or not low<=result<=high or (integer and not result.is_integer()):raise ValueError(name+'无效。')
 return int(result) if integer else result

def text(value,name,limit=120):
 if not isinstance(value,str) or not value.strip() or len(value.strip())>limit or any(ord(c)<32 for c in value):raise ValueError(name+'无效。')
 return value.strip()

def validate_config(value):
 if not isinstance(value,dict) or value.get('sport') not in SPORTS:raise ValueError('请选择受支持的运动。')
 sport=value['sport'];profile=SPORTS[sport]
 mode=value.get('recording_mode','match')
 if mode not in {'personal','match','rotation'}:raise ValueError('记录方式无效。')
 result={'schema_version':1,'sport':sport,'name':text(value.get('name'),'比赛名称'), 'format':value.get('format','team' if sport in {'football','volleyball'} else 'singles')}
 # Old two-side documents round-trip unchanged; modes are additive for new records.
 if 'recording_mode' in value:result['recording_mode']=mode
 if result['format'] not in ({'team'} if sport in {'football','volleyball'} else {'singles','doubles'}):raise ValueError('比赛形式无效。')
 teams=value.get('teams',{});result['teams']={}
 if not isinstance(teams,dict) or (mode!='rotation' and set(teams)!={'A','B'}) or (mode=='rotation' and (not 3<=len(teams)<=6 or set(teams)!=set('ABCDEF'[:len(teams)]))):raise ValueError('双队比赛请设置双方；轮转活动请设置 3 至 6 组。')
 for side in sorted(teams):
  team=teams[side]
  if not isinstance(team,dict):raise ValueError('队伍设置无效。')
  names=team.get('players',[])
  if not isinstance(names,list) or len(names)>100:raise ValueError('名单无效。')
  names=[text(n,'球员姓名',60) for n in names]
  if len(names)!=len(set(names)):raise ValueError('同一队伍内有重复姓名，请加上号码区分。')
  if result['format'] in {'singles','doubles'} and len(names)>({'singles':1,'doubles':2}[result['format']]):raise ValueError('名单人数超过所选单打或双打形式。')
  result['teams'][side]={'name':text(team.get('name'),'队伍名称',80),'players':names}
  if 'positions' in team:
   from src.player_positions import validate as validate_positions
   result['teams'][side]['positions']=validate_positions(sport,team['positions'],names)
 if len({t['name'] for t in result['teams'].values()})!=len(teams):raise ValueError('各方名称不能相同。')
 if mode=='personal' and (len(result['teams']['A']['players'])!=1 or result['teams']['B']['players']):raise ValueError('个人表现模式请仅设置一名记录球员。')
 source=value.get('rules',{});source=source if isinstance(source,dict) else {};rules={}
 if sport=='football':
  rules={'periods':number(source.get('periods',2),'半场数量',1,6,True),'minutes':number(source.get('minutes',45),'每半场时长',1,120,True)}
 else:
  rules['best_of']=number(source.get('best_of',profile['best_of']),'总局数',1,9,True)
  if rules['best_of']%2!=1:raise ValueError('比赛须采用奇数局制。')
  if sport=='tennis':
   rules.update(games_target=6,tiebreak_target=7)
   for flag in ['match_tiebreak','no_ad']:
    v=source.get(flag,False)
    if not isinstance(v,bool):raise ValueError('网球赛制设置无效。')
    rules[flag]=v
  else:
   for key in ['target','deciding_target','cap']:
    rules[key]=number(source.get(key,profile[key]),key,0 if key=='cap' else 1,99,True)
   if rules['cap'] and rules['cap']<max(rules['target'],rules['deciding_target']):raise ValueError('封顶分不能小于目标分。')
   if sport=='badminton' and rules['target']==15 and rules['cap'] not in {0,21}:raise ValueError('15分模板可采用21分封顶或不封顶，请核对赛规。')
 result['rules']=rules
 result['venue']=str(value.get('venue') or '')[:120];result['date']=str(value.get('date') or '')[:30]
 return result

def validate_event(value,config,videos=()):
 if not isinstance(value,dict):raise ValueError('事件无效。')
 profile=SPORTS[config['sport']];definitions={e[0]:e for e in profile['events']}
 code=value.get('code');side=value.get('side')
 if code not in definitions or side not in config['teams']:raise ValueError('请选择有效的事件与队伍。')
 player=value.get('player') or '';related=value.get('related') or ''
 if player and player not in config['teams'][side]['players']:raise ValueError('球员不在所选队伍名单中。')
 if related and related not in config['teams'][side]['players']:raise ValueError('关联球员不在所选队伍名单中。')
 if config.get('recording_mode')=='personal' and (side!='A' or player!=config['teams']['A']['players'][0] or code=='substitution'):raise ValueError('个人模式仅记录选定球员的事件。')
 if code=='substitution' and (not player or not related or player==related):raise ValueError('换人请分别选择下场和上场球员。')
 video=value.get('video') or ''
 if not isinstance(video,str) or video not in {'',*videos}:raise ValueError('视频不属于当前比赛。')
 event={'code':code,'side':side,'player':player,'related':related,'video':video,'video_time':number(value.get('video_time',0),'录像位置',0,604800),'period':number(value.get('period',1),'比赛节次',1,20,True),'note':str(value.get('note') or '')[:300]}
 event['clock']=number(value['clock'],'比赛时间',0,604800) if value.get('clock') is not None else None
 if 'location' in value and value['location'] is not None:
  from src.sports_spatial import validate_location
  event['location']=validate_location(value['location'],config['sport'],code)
 return event

def _won(points,target,cap=0):
 return max(points)>=target and (abs(points[0]-points[1])>=2 or bool(cap and max(points)>=cap))

def analyze(config,events):
 """Rebuild scores from the ordered, non-deleted events; no guessed player stats."""
 sport=config['sport'];rules=config['rules'];profile=SPORTS[sport];definitions={e[0]:e for e in profile['events']}
 personal=config.get('recording_mode')=='personal'
 result={'sport':sport,'sport_name':profile['name'],'metrics':METRICS[sport],'score':[0,0],'sets':[0,0],'games':[0,0],'points':[0,0],'completed_sets':[],'finished':False,'winner':None,'timeline':[],'shootout':[0,0],'shootout_attempts':[0,0],'event_count':0}
 team=[Counter(),Counter()];players={};needed=rules.get('best_of',1)//2+1
 for e in events:
  if e.get('deleted'):continue
  result.setdefault('event_periods',{})[e['id']]=e['period'] if sport=='football' or personal else len(result['completed_sets'])+1
  side=0 if e['side']=='A' else 1;other=1-side;code=e['code'];delta=definitions[code][2]
  if result['finished'] and delta:raise ValueError('修改后的记录在比赛结束后仍有得分事件，请先调整后续记录。')
  result['event_count']+=1;team[side][code]+=1
  p=None
  if e.get('player'):
   key=(e['side'],e['player']);p=players.setdefault(key,Counter());p[code]+=1
  if sport=='football':
   if code in {'goal','penalty_goal','shot_on','shot_off','shot_blocked'}:
    team[side]['shots']+=1
    if p is not None:p['shots']+=1
   if code in {'goal','penalty_goal','shot_on'}:
    team[side]['on_target']+=1
    if p is not None:p['on_target']+=1
   if code in {'goal','penalty_goal'}:
    team[side]['goals']+=1
    if p is not None:p['goals']+=1
   if code=='assist':
    team[side]['assists']+=1
    if p is not None:p['assists']+=1
   if code in {'shootout_goal','shootout_miss'}:
    result['shootout_attempts'][side]+=1;result['shootout'][side]+=int(code=='shootout_goal')
   if delta:
    winner=side if delta>0 else other;result['score'][winner]+=1
    if code=='own_goal':team[other]['goals']+=1
   continue_point=bool(delta)
  else:
   continue_point=bool(delta)
   if not delta:continue
   winner=side if delta>0 else other;team[winner]['points']+=1
   if delta>0 and p is not None:p['points']+=1
   result['score'][winner]+=1;result['points'][winner]+=1
   if personal:
    result['timeline'].append({'index':len(result['timeline'])+1,'score':list(result['score']),'event_id':e['id'],'period':e['period']})
    continue
   if sport=='tennis':
    deciding=rules['match_tiebreak'] and result['sets']==[needed-1,needed-1]
    tiebreak=deciding or result['games']==[6,6]
    if tiebreak:
     if _won(result['points'],10 if deciding else rules['tiebreak_target']):
      set_score=list(result['points']) if deciding else [7 if i==winner else 6 for i in range(2)]
      result['completed_sets'].append({'score':set_score,'tiebreak':list(result['points'])});result['sets'][winner]+=1;result['games']=[0,0];result['points']=[0,0]
    elif max(result['points'])>=4 and (abs(result['points'][0]-result['points'][1])>=2 or rules['no_ad']):
     result['games'][winner]+=1;result['points']=[0,0]
     if _won(result['games'],6):
      result['completed_sets'].append({'score':list(result['games'])});result['sets'][winner]+=1;result['games']=[0,0]
   else:
    target=rules['deciding_target'] if sum(result['sets'])==rules['best_of']-1 else rules['target']
    if _won(result['points'],target,rules['cap']):
     result['completed_sets'].append({'score':list(result['points'])});result['sets'][winner]+=1;result['points']=[0,0]
   if max(result['sets'])>=needed:result['finished']=True;result['winner']='AB'[winner]
  if continue_point:
   result['timeline'].append({'index':len(result['timeline'])+1,'score':list(result['score']),'event_id':e['id'],'video':e.get('video',''),'video_time':e.get('video_time',0),'period':e['period'],'clock':e.get('clock')})
 result['teams']=[{'side':s,'name':config['teams'][s]['name'],'stats':dict(team[i])} for i,s in enumerate('AB')]
 result['players']=[{'side':s,'name':name,'team':config['teams'][s]['name'],'stats':dict(stats)} for (s,name),stats in players.items()]
 # Include roster members with no recorded events without inventing any totals.
 for side in 'AB':
  for name in config['teams'][side]['players']:
   if (side,name) not in players:result['players'].append({'side':side,'name':name,'team':config['teams'][side]['name'],'stats':{}})
 from src.player_positions import label as position_label
 for p in result['players']:p['position']=position_label(sport,config['teams'][p['side']].get('positions',{}).get(p['name'],''))
 result['personal']=personal
 if sport=='football' or personal:result['display_score']=list(result['score']);result['score_unit']='进球' if sport=='football' else '已记录得分'
 else:result['display_score']=list(result['sets']);result['score_unit']='盘' if sport=='tennis' else '局'
 if sport=='tennis':
  deciding=rules['match_tiebreak'] and result['sets']==[needed-1,needed-1]
  tiebreak=deciding or result['games']==[6,6]
  pts=result['points']
  if tiebreak:result['point_labels']=[str(v) for v in pts]
  elif min(pts)>=3:
   result['point_labels']=['AD' if pts[i]>pts[1-i] else '40' for i in range(2)]
  else:result['point_labels']=[str([0,15,30,40][min(v,3)]) for v in pts]
  result['tiebreak']=tiebreak
  if personal:result.update(point_labels=[str(v) for v in pts],tiebreak=False)
 from src.sports_spatial import analyze_spatial
 result['spatial']=analyze_spatial(config,events)
 return result
