"""Shared chronological review. Repairs never invent a basketball result or identity."""
from __future__ import annotations
import copy, hashlib, json, math, re
from collections import defaultdict
from typing import Any
import pandas as pd
from src.event_schema import EVENT_COLUMNS
from src.localization import normalize_event_value
from src.stats_engine import MADE_INFOS, MISSED_INFOS, SHOT_VALUES, event_points
from src.time_fields import normalize_event_time_columns, parse_period_clock, row_has_explicit_game_clock, row_period, row_video_time, parse_video_timecode
from src.time_mapping import validate_time_config
from src.utils import is_run_mode

CONTROLS={'计时开始','计时结束','highlight'}
KINDS={'2分球出手','3分球出手','罚球出手','罚球','助攻','抢断','失误','盖帽','篮板','犯规','换人'}|CONTROLS
ACTIVE=KINDS-{'换人'}-CONTROLS

def version(rows, config):
    relevant={k:config.get(k) or {} for k in ('game','rules','validation')}
    relevant['match_mode']='run' if is_run_mode(config) else 'game'
    relevant['audit']={'late_sub_seconds':(config.get('audit') or {}).get('late_sub_seconds',2)}
    return hashlib.sha256(json.dumps([rows,relevant],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()

def _clock(row, config):
    period=row_period(row)
    if row_has_explicit_game_clock(row):
        p=parse_period_clock(row.get('game_clock'),period)
        if not p or p[2]>=60:return None
        sec=p[1]*60+p[2]
        if (config.get('game') or {}).get('clock_mode')=='countdown':
            from src.time_mapping import configured_period_lengths
            length=configured_period_lengths(config).get(p[0])
            if length is None or sec>length:return None
            sec=length-sec
        return p[0],float(sec)
    p=parse_video_timecode(row_video_time(row))
    return (int(period or (p[0] if p else 0)),float(p[1])) if p and (period or p[0]) else None

def timeline_order(frame,config):
    return sorted(frame.index,key=lambda i:(_clock(frame.loc[i],config) or (math.inf,math.inf),int(frame.loc[i].get('_audit_tie_rank',frame.loc[i].get('source_row_index',i+1)))))

def inspect(frame, config):
    issues=[];active=defaultdict(set);owners=defaultdict(set)
    def issue(code,i,message,impact='statistics',**extra):
        issues.append({'id':code+':'+str(i),'code':code,'event_index':int(i),'message':message,'impact':impact,'repairable':False,**extra})
    for i,r in frame.iterrows():
        if r['Player']:owners[r['Player']].add(r['Team'])
        if r['Object'] and r['Event'] in {'换人','助攻'}:owners[r['Object']].add(r['Team'])
        kind=r['Event'];team=r['Team'];player=r['Player'];obj=r['Object']
        if kind not in KINDS:issue('unknown_event',i,'无法识别的事件类型：'+kind)
        if kind not in CONTROLS and not team:issue('missing_team',i,'事件缺少球队。')
        if kind in ACTIVE and not player:issue('missing_player',i,'事件缺少主球员。')
        if kind in SHOT_VALUES and r['Info'] not in MADE_INFOS | MISSED_INFOS:issue('shot_result',i,'投篮结果不明确，不能推断命中。')
        if kind=='助攻' and ((not obj and (config.get('game') or {}).get('recording_scope')!='personal') or r['Info'] not in {'2分','3分'}):issue('assist_info',i,'助攻缺少得分球员或分值。')
        if _clock(r,config) is None:issue('invalid_time',i,'事件时间无法解析。',impact='timing')
        point=re.search(r'投篮点[:：]\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)',r['Description'])
        if point:
            try:valid=all(0<=float(v)<=100 for v in point.groups())
            except ValueError:valid=False
            if not valid:issue('shot_position',i,'投篮点位超出 0–100 范围，请在球场图上重新选择。',impact='chart')
    for msg in validate_time_config(config):issue('config',-1,msg,impact='timing')
    # Similar scoring is not proof of duplication. Preserve both until reviewed.
    scores=defaultdict(list)
    for i,r in frame.iterrows():
        if r['Event']=='助攻' and r['Object'] and r['Info'] in {'2分','3分'}:key=(r['Team'],r['Object'],_clock(r,config),r['Info'])
        elif r['Event'] in {'2分球出手','3分球出手'} and r['Info'] in {'进球','命中'}:key=(r['Team'],r['Player'],_clock(r,config),r['Event'][:2])
        else:continue
        if key in scores:issue('duplicate_score',i,'同一球员、时间和分值有疑似重复得分，请复核视频。',related_index=scores[key][0])
        scores[key].append(int(i))
    from src.game_clock import enabled, verified_intervals
    if enabled(config):
        quality=verified_intervals(frame,config)
        for problem in quality['issues']:
            issue(problem['code'],problem['event_index'],problem['message'],impact='advanced')
        return issues
    if is_run_mode(config) or len(set(frame['Team'])-{''})<2:return issues
    subs=frame[frame['Event']=='换人']
    if subs.empty:
        issue('missing_lineup',-1,'缺少首发及换人记录，上场时间和正负值暂不可确认。',impact='advanced')
        return issues
    for i in timeline_order(frame,config):
        r=frame.loc[i];team=r['Team'];player=r['Player'];obj=r['Object'];kind=r['Event']
        if not team or _clock(r,config) is None:continue
        if kind=='换人':
            if obj:
                if player and player not in active[team]:issue('inactive_out',i,'未在场的球员被换下。',impact='advanced',player=player,team=team)
                if obj in active[team]:issue('duplicate_in',i,'未下场的球员再次上场。',impact='advanced',player=obj,team=team)
                if player:active[team].discard(player)
                active[team].add(obj)
            elif player:
                if player in active[team]:issue('duplicate_in',i,'未下场的球员再次上场。',impact='advanced',player=player,team=team)
                active[team].add(player)
            else:issue('empty_sub',i,'换人记录缺少球员。',impact='advanced')
            if len(active[team])>5:issue('lineup_size',i,'场上人数超过 5 人。',impact='advanced',team=team)
            continue
        roles=[(team,player)] if kind in ACTIVE else []
        if obj and kind=='助攻':roles.append((team,obj))
        if obj and kind in {'抢断','盖帽','犯规'}:
            teams=owners[obj]-{team}
            if len(teams)==1:roles.append((next(iter(teams)),obj))
            else:issue('identity',i,'关联球员的球队身份不明确。',impact='advanced')
        for owner,who in roles:
            if who and who not in active[owner]:issue('inactive_player',i,who+' 尚未上场或已下场，却发生了数据事件。',impact='advanced',team=owner,player=who,active=sorted(active[owner]))
        if event_points(r):
            for owner in set(frame['Team'])-{''}:
                if len(active[owner])!=5:issue('lineup_size',i,'得分发生时 '+owner+' 场上人数不是 5 人。',impact='advanced',team=owner)
    return issues

def audit_frame(events, config, *, repair=True):
    original=events.copy().fillna('')
    if 'source_row_index' not in original:original.insert(0,'source_row_index',range(1,len(original)+1))
    frame=original.copy();changes=[]
    for column in EVENT_COLUMNS:
        if column not in frame:frame[column]=''
        frame[column]=frame[column].map(str)
    if 'source_row_index' not in frame:frame.insert(0,'source_row_index',range(1,len(frame)+1))
    for i,r in frame.iterrows():
        for field in ('Event','Info','Description'):
            normalized=normalize_event_value(r[field],field)
            if normalized!=r[field]:
                changes.append({'event_index':int(i),'field':field,'before':r[field],'after':normalized,'rule':'字段语言规范化','inferred':False});frame.at[i,field]=normalized
    normalized=normalize_event_time_columns(frame)
    before=inspect(normalized,config);candidates=[]
    threshold=(config.get('audit') or {}).get('late_sub_seconds',2)
    try:threshold=float(threshold)
    except (ValueError,TypeError):threshold=2
    threshold=min(10,max(0,threshold))
    from src.game_clock import enabled as official_clock
    if repair and threshold and not is_run_mode(config) and not official_clock(config):
        claimed=set()
        for problem in before:
            if problem['code']!='inactive_player':continue
            i=problem['event_index'];r=normalized.loc[i];now=_clock(r,config)
            choices=[]
            for j,sub in normalized[normalized['Event']=='换人'].iterrows():
                stamp=_clock(sub,config)
                if sub['Team']!=problem['team'] or sub['Object']!=problem['player'] or not sub['Player'] or sub['Player'] not in problem['active'] or not stamp or stamp[0]!=now[0] or not 0<stamp[1]-now[1]<=threshold:continue
                intervening=[k for k,other in normalized.iterrows() if k not in {i,j} and (t:=_clock(other,config)) and t[0]==now[0] and now[1]<=t[1]<=stamp[1] and other['Event'] not in CONTROLS]
                if not intervening:choices.append(j)
            if len(choices)==1 and choices[0] not in claimed:
                claimed.add(choices[0]);candidates.append((choices[0],i))
        trial=normalized.copy()
        for j,i in candidates:
            trial.at[j,'Time']=trial.at[i,'Time'];trial.at[j,'video_time']=trial.at[i,'video_time'];trial.at[j,'game_clock']=trial.at[i,'game_clock'];trial.at[j,'period']=trial.at[i,'period']
        # Preserve original ordering, but explicitly prioritize only approved repairs
        # at the tied timestamp. Other simultaneous events retain their order.
        trial_order=list(trial.index)
        for j,i in candidates:
            trial_order.remove(j);trial_order.insert(trial_order.index(i),j)
        trial['_audit_tie_rank']=[trial_order.index(i) for i in trial.index]
        trial=trial.loc[trial_order]
        if candidates and not inspect(trial,config):
            for j,i in candidates:
                for field in ('Time','game_clock','video_time'):
                    if field in frame.columns and str(frame.at[j,field])!=str(trial.at[j,field]):
                        changes.append({'event_index':int(j),'related_index':int(i),'field':field,'before':str(frame.at[j,field]),'after':str(trial.at[j,field]),'rule':'阈值内迟录成对换人前移','inferred':True});frame.at[j,field]=trial.at[j,field]
            # source_row_index is an audit/UI pointer; tie rank is separate.
            frame['_audit_tie_rank']=[trial_order.index(i) for i in frame.index]
    if '_audit_tie_rank' in frame:
        order=list(frame.sort_values('_audit_tie_rank',kind='stable').index)
        for change in changes:
            change['original_index']=change['event_index'];change['event_index']=order.index(change['event_index'])
        frame=frame.loc[order].drop(columns=['_audit_tie_rank']).reset_index(drop=True)
        frame['source_row_index']=range(1,len(frame)+1)
    checked=normalize_event_time_columns(frame)
    issues=inspect(checked,config)
    rows=frame[EVENT_COLUMNS].values.tolist()
    report={'version':version(rows,config),'issues':issues,'changes':changes,'time_order':[int(i) for i in timeline_order(checked,config)],
            'passed':not issues,'counts':{'pending':len(issues),'repaired':len(changes)},'threshold_seconds':threshold}
    return (frame if repair else original),report

# Reversible file transactions: a pending journal is recovered before any read.
AUDIT_FILES={'events.csv','events.json','match_config.json','project.json','.jett/project.json','.jett/draft.json'}
def _write(path,raw):
    import os
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.audit-tmp')
    with temp.open('wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    temp.replace(path)

def _restore(root,before):
    import base64
    for name,raw in before.items():
        if name not in AUDIT_FILES:raise ValueError('修复快照路径无效。')
        path=root/name
        if raw is None:path.unlink(missing_ok=True)
        else:_write(path,base64.b64decode(raw))

def recover(root):
    path=root/'.jett/audit/pending.json'
    if path.exists():
        doc=json.loads(path.read_text());_restore(root,doc['before'])
        recorded=root/'.jett/audit/history'/(doc['id']+'.json')
        if recorded.exists():
            batch=json.loads(recorded.read_text());batch['rolled_back']=True;batch['undone_by']='recovered';_write(recorded,json.dumps(batch,ensure_ascii=False).encode())
        path.unlink()

def history(root):
    recover(root);directory=root/'.jett/audit/history'
    return [json.loads(p.read_text()) for p in sorted(directory.glob('*.json'),reverse=True)] if directory.exists() else []

def commit(root,updates,changes,*,expected_version='',kind='repair', after_version=''):
    import base64,uuid,datetime
    recover(root)
    before={name:base64.b64encode((root/name).read_bytes()).decode() if (root/name).exists() else None for name in updates}
    if any(name not in AUDIT_FILES for name in updates):raise ValueError('修复文件路径无效。')
    batch={'id':uuid.uuid4().hex,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'kind':kind,'changes':changes,'before':before,'after_hashes':{},'version':expected_version,'after_version':after_version}
    pending=root/'.jett/audit/pending.json';_write(pending,json.dumps(batch,ensure_ascii=False).encode())
    try:
        for name,value in updates.items():
            raw=value.encode() if isinstance(value,str) else value
            if raw is None:(root/name).unlink(missing_ok=True)
            else:_write(root/name,raw)
            batch['after_hashes'][name]=hashlib.sha256(raw).hexdigest() if raw is not None else None
        _write(root/'.jett/audit/history'/ (batch['id']+'.json'),json.dumps(batch,ensure_ascii=False).encode())
        pending.unlink()
    except Exception:
        _restore(root,before);pending.unlink(missing_ok=True);raise
    return batch

def undo(root,batch_id):
    batches=history(root);batch=next((b for b in batches if b['id']==batch_id),None)
    if not batch or batch.get('undone_by'):raise ValueError('该批次不存在或已经撤销。')
    for name,digest in batch['after_hashes'].items():
        if (digest is None and (root/name).exists()) or (digest is not None and (not (root/name).exists() or hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest)):
            raise ValueError('修复后已有新的编辑，不能覆盖新记录。请先复核修改。')
    import base64
    updates={name:base64.b64decode(raw) if raw is not None else None for name,raw in batch['before'].items()}
    reversal=commit(root,updates,[],kind='undo');batch['undone_by']=reversal['id']
    _write(root/'.jett/audit/history'/(batch['id']+'.json'),json.dumps(batch,ensure_ascii=False).encode())
    return reversal
