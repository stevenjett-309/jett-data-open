"""Verified official-clock intervals, independent of video duration or playback state.

The original seven CSV columns remain intact. Versioned bindings in match_config
bind their immutable video coordinate and optional official clock to exact rows.
An edited/moved unmatched row is pending; never attach a neighbour's clock.
"""
from __future__ import annotations
from collections import defaultdict
import math
import pandas as pd
from src.event_schema import EVENT_COLUMNS
from src.time_fields import normalize_event_time_columns, parse_period_clock


def enabled(config):
    game=config.get('game') or {}
    return config.get('match_mode')!='run' and game.get('recording_scope') not in {'pickup','personal'} and isinstance(game.get('clock_timeline'),dict) and game['clock_timeline'].get('version')==1


def timeline(config):
    return (config.get('game') or {}).get('clock_timeline') or {}


def number(value):
    if isinstance(value,bool) or value is None or value=='':return None
    try:value=float(value)
    except (ValueError,TypeError):return None
    return value if math.isfinite(value) and value>=0 else None


def binding(row,config):
    try:index=int(row.get('source_row_index',int(row.name)+1))-1
    except (ValueError,TypeError,AttributeError):return None
    values=timeline(config).get('events') or []
    if not isinstance(values,list) or not 0<=index<len(values):return None
    item=values[index]
    if not isinstance(item,dict) or item.get('row')!=[str(row.get(c,'') if pd.notna(row.get(c,'')) else '') for c in EVENT_COLUMNS]:return None
    return item


def segment_map(config):
    return {str(s.get('id')):s for s in timeline(config).get('segments',[]) if isinstance(s,dict) and s.get('id')}


def video_coordinate(row,config):
    item=binding(row,config)
    if not item:return None
    s=segment_map(config).get(str(item.get('segment_id')))
    seconds=number(item.get('video_seconds'))
    if not s or not s.get('video') or seconds is None or item.get('period')!=s.get('period'):return None
    return str(s['video']),seconds


def order_key(row,config):
    item=binding(row,config)
    if not item:return None
    try:p=int(item['period'])
    except (ValueError,TypeError,KeyError):return None
    if item.get('initial') and item.get('elapsed')==0:return p,-1,0,int(row.get('source_row_index',0))
    s=segment_map(config).get(str(item.get('segment_id')))
    seconds=number(item.get('video_seconds'))
    if s and seconds is not None:return p,int(s.get('order',0)),seconds,int(row.get('source_row_index',0))
    return None


def apply_bindings(events,config):
    frame=normalize_event_time_columns(events)
    if not enabled(config):return frame
    if 'source_row_index' not in frame:frame.insert(0,'source_row_index',range(1,len(frame)+1))
    # Never allow legacy proportional fields from a previous preview to take over.
    for c in ['mapped_absolute_seconds','mapped_period_seconds','mapped_game_clock','_time_mapping_mode']:
        if c in frame:frame[c]=''
    for i,row in frame.iterrows():
        item=binding(row,config);frame.at[i,'_game_clock_is_explicit']='0';frame.at[i,'game_clock']=''
        if not item:continue
        frame.at[i,'period']=str(item.get('period',''))
        elapsed=number(item.get('elapsed'))
        if item.get('verified') is True and elapsed is not None:
            m,s=divmod(int(elapsed),60);frame.at[i,'game_clock']=f'{m}:{s:02d}';frame.at[i,'_game_clock_is_explicit']='1'
        coordinate=video_coordinate(row,config)
        if coordinate:
            frame.at[i,'video_file']=coordinate[0];frame.at[i,'video_time']=str(coordinate[1]);frame.at[i,'_video_time_is_explicit']='1'
    if automatic(config):
        plans,_=video_interval_plan(config);offsets={};cursor=0
        from src.time_mapping import configured_period_lengths
        for p,length in configured_period_lengths(config).items():offsets[p]=cursor;cursor+=length
        for i,row in frame.iterrows():
            elapsed=video_elapsed(row,config,plans)
            if elapsed is None:continue
            p=int(row['period']);seconds=int(round(elapsed));m,s=divmod(seconds,60)
            frame.at[i,'mapped_period_seconds']=str(elapsed)
            frame.at[i,'mapped_absolute_seconds']=str(offsets.get(p,0)+elapsed)
            frame.at[i,'mapped_game_clock']=f'{p} - {m}:{s:02d}'
            frame.at[i,'_time_mapping_mode']='period_video_share'
    # Keep stable event ordering as a fallback when no full period mapping exists.
    cursor=0
    all_periods=sorted({int(v) for v in frame['period'] if str(v).isdigit()})
    for p in all_periods:
        indices=[i for i,row in frame.iterrows() if str(row['period'])==str(p)]
        indices.sort(key=lambda i:order_key(frame.loc[i],config) or (p,999999,float(frame.loc[i].get('source_row_index',i+1)),int(i)))
        for rank,i in enumerate(indices,1):
            frame.at[i,'_clock_order_position']=cursor+rank
            frame.at[i,'_clock_order_period_position']=rank
        cursor+=len(indices)+1
    return frame


def verified_intervals(events,config):
    """Use the selected timing basis; retain confirmed-clock compatibility."""
    if automatic(config):return estimated_intervals(events,config)
    from src.time_mapping import configured_period_lengths
    from src.stats_engine import event_points
    frame=events.copy().fillna('')
    if 'source_row_index' not in frame:frame.insert(0,'source_row_index',range(1,len(frame)+1))
    doc=timeline(config);periods=doc.get('periods') or {};lengths=configured_period_lengths(config)
    issues=[];minutes=defaultdict(int);plus=defaultdict(int);pm_ready=True
    def issue(code,message,index=-1):issues.append({'code':code,'message':message,'event_index':index})
    if not lengths:issue('clock_rules','缺少明确的节数和每节时长。')
    for idx,row in frame.iterrows():
        parsed=parse_period_clock(row.get('Time',''))
        item=binding(row,config)
        if row.get('Event')=='换人' and (not parsed or parsed[0] not in lengths or (item and item.get('period')!=parsed[0])):
            issue('clock_period','换人事件节次与赛制或校准记录不一致。',int(idx))
    teams=None
    for p,length in lengths.items():
        boundary=periods.get(str(p),{})
        lineups=boundary.get('lineups') or {}
        end=number(boundary.get('end_elapsed'))
        if boundary.get('started') is not True or end is None or end>length or end!=int(end):
            issue('clock_boundary',f'第{p}节开始或结束比赛时钟尚未确认。');continue
        if boundary.get('gap_unresolved') or any(s.get('period')==p and s.get('order',0)>0 and s.get('gap_confirmed') is not True for s in doc.get('segments',[])):
            issue('clock_gap',f'第{p}节有未核实的录像断档或换人。');continue
        if len(lineups)!=2 or any(not isinstance(v,list) or len(v)!=5 or len(set(v))!=5 or not all(isinstance(n,str) and n for n in v) for v in lineups.values()):
            issue('clock_lineup',f'第{p}节需要确认双方各5人的开场名单。');continue
        if teams is None:teams=set(lineups)
        elif set(lineups)!=teams:issue('clock_teams',f'第{p}节球队与其他节次不一致。');continue
        period_segments=sorted((s for s in doc.get('segments',[]) if s.get('period')==p),key=lambda s:s.get('order',0))
        starts=[number(s.get('start_elapsed')) for s in period_segments]
        if any(v is None or v>end for v in starts) or any(a>b for a,b in zip(starts,starts[1:]) if a is not None and b is not None):
            issue('clock_anchor',f'第{p}节片段起点与比赛时钟不一致。')
        active={t:set(names) for t,names in lineups.items()};last={t:0 for t in lineups};subs=[];seen_initial=set();period_rows=[]
        for idx,row in frame.iterrows():
            parsed=parse_period_clock(row.get('Time',''))
            row_period=int(parsed[0]) if parsed else None
            item=binding(row,config)
            if item:row_period=item.get('period')
            if row_period!=p:continue
            period_rows.append((idx,row,item))
            if row.get('Event')!='换人':continue
            elapsed=number(item.get('elapsed')) if item else None
            if not item or item.get('verified') is not True or elapsed is None or elapsed>end or elapsed!=int(elapsed):
                issue('clock_sub',f'第{p}节换人缺少已确认的比赛时钟。',int(idx));continue
            t=str(row['Team']);out=str(row['Player']);incoming=str(row['Object'])
            if item.get('initial') and elapsed==0 and not out:
                # A confirmed period lineup is authoritative over legacy declarations.
                if (t,incoming) in seen_initial:issue('clock_duplicate',f'第{p}节首发球员重复确认。',int(idx))
                seen_initial.add((t,incoming));continue
            own_segment=segment_map(config).get(str(item.get('segment_id')))
            if own_segment:
                start=number(own_segment.get('start_elapsed'))
                following=[number(s.get('start_elapsed')) for s in period_segments if s.get('order',0)>own_segment.get('order',0)]
                if start is None or elapsed<start or any(v is not None and elapsed>v for v in following):
                    issue('clock_anchor',f'第{p}节换人比赛时钟与片段起点冲突。',int(idx))
            key=order_key(row,config)
            if key is None:issue('clock_sub_video',f'第{p}节换人缺少可靠的视频位置。',int(idx));continue
            subs.append((elapsed,key,int(idx),t,out,incoming))
        ending=boundary.get('end_video') or {};end_segment=segment_map(config).get(str(ending.get('segment_id')))
        end_position=number(ending.get('video_seconds'))
        if end_segment and end_position is not None:
            end_key=(p,int(end_segment.get('order',0)),end_position)
            for idx,row,item in period_rows:
                if row['Event'] in {'计时开始','计时结束','highlight'} or (item and item.get('initial')):continue
                key=order_key(row,config)
                if key and key[:3]>end_key:issue('clock_end_order',f'第{p}节存在本节结束画面之后的数据事件。',int(idx))
        # A clock that runs backwards along the video cannot be silently sorted away.
        chronological=sorted(subs,key=lambda s:s[1]);prior=-1
        for sub in chronological:
            if sub[0]<prior:issue('clock_reverse',f'第{p}节换人时钟与录像先后顺序冲突。',sub[2])
            prior=sub[0]
        for elapsed,key,idx,t,out,incoming in sorted(subs,key=lambda s:(s[0],s[1])):
            if t not in active or out not in active[t] or not incoming or incoming in active[t]:
                issue('clock_rotation',f'第{p}节换人名单冲突，请核实上下场球员。',idx);continue
            for name in active[t]:minutes[t,name]+=int(elapsed-last[t])
            last[t]=elapsed;active[t].remove(out);active[t].add(incoming)
        for t,names in active.items():
            for name in names:minutes[t,name]+=int(end-last[t])
        # Plus/minus uses exact video order, not an invented official clock for shots.
        pm_active={t:set(names) for t,names in lineups.items()};ordered=[]
        for idx,row,item in period_rows:
            if row['Event'] in {'计时开始','计时结束','highlight'}:continue
            if item and item.get('initial'):continue
            key=order_key(row,config)
            if key is None:pm_ready=False;continue
            ordered.append((key,idx,row))
        for key,idx,row in sorted(ordered,key=lambda v:v[0]):
            t=str(row['Team']);out=str(row['Player']);incoming=str(row['Object'])
            if row['Event']=='换人':
                if t in pm_active and out in pm_active[t] and incoming not in pm_active[t]:pm_active[t].remove(out);pm_active[t].add(incoming)
                else:pm_ready=False
                continue
            if out and t in pm_active and out not in pm_active[t]:issue('clock_inactive',f'第{p}节球员未在场却发生数据事件：{out}',int(idx));pm_ready=False
            if incoming and row['Event'] in {'助攻','抢断','盖帽','犯规'}:
                owner=t if row['Event']=='助攻' else next((team for team in pm_active if team!=t),'')
                if owner in pm_active and incoming not in pm_active[owner]:
                    issue('clock_inactive',f'第{p}节关联球员不在场：{incoming}',int(idx));pm_ready=False
            points=event_points(row)
            if points and t in pm_active:
                for owner,names in pm_active.items():
                    for name in names:plus[owner,name]+=points if owner==t else -points
    # Incomplete bindings never fall back to video-proportional minutes.
    ready=not issues
    if not pm_ready:issue('clock_plus_minus','部分事件缺少视频顺序，正负值待核实。')
    return {'ready':ready,'plus_minus_ready':ready and pm_ready,'minutes':dict(minutes) if ready else {},'plus_minus':dict(plus) if ready and pm_ready else {},'issues':issues,'actual_seconds':sum(number(v.get('end_elapsed')) or 0 for v in periods.values())}


def legacy_video_targets(project, rows, config, document):
    """Recover only original file positions from an immutable legacy export.

    This never infers a scoreboard time and never matches a different row after
    an edit/deletion. Video references come from the import manifest.
    """
    import csv,io,json
    from pathlib import Path
    from src.event_schema import normalize_event_columns
    from src.localization import normalize_event_value
    source=document.get('legacy_import') or {}
    if not source:return []
    root=Path(project)/'imported'
    csv_path=root/str(source.get('csv',''));json_path=root/str(source.get('config',''))
    if csv_path.parent!=root or json_path.parent!=root:return []
    try:
        legacy=json.loads(json_path.read_text(encoding='utf-8-sig'))
        old_game=legacy.get('game') or {}
        if old_game.get('video_time_mode')!='separate':return []
        raw=csv_path.read_bytes()
        try:text=raw.decode('utf-8-sig')
        except UnicodeDecodeError:text=raw.decode('gb18030')
        reader=csv.DictReader(io.StringIO(text));reader.fieldnames=normalize_event_columns(reader.fieldnames or [])
        original=[[normalize_event_value(str(r.get(c,'') or ''),c) for c in EVENT_COLUMNS] for r in reader if any(r.values())]
    except (OSError,ValueError,UnicodeError):return []
    imports=document.get('video_imports') or {};starts=old_game.get('period_video_start_seconds') or {};anchors={int(p):number(v) or 0 for p,v in starts.items() if str(p).isdigit()}
    result=[None]*len(rows)
    for index,row in enumerate(original):
        parsed=parse_period_clock(row[2])
        if not parsed:continue
        p,minutes,second=parsed;seconds=minutes*60+second;name=(old_game.get('period_to_video') or {}).get(str(p),'')
        candidates=['videos/'+key for key,item in imports.items() if item.get('folder_relative')==name]
        if row[3]=='计时开始' and number(row[4]) is not None:anchors[p]=number(row[4])
        if index>=len(rows) or row!=[str(v) for v in rows[index]] or len(candidates)!=1:continue
        absolute=number(row[4]) if row[3] in {'计时开始','计时结束'} else anchors.get(p,0)+seconds
        if absolute is not None:result[index]={'period':p,'video':candidates[0],'start':absolute,'anchor':anchors.get(p,0),'row':row}
    return result


def reconcile_bindings(config, rows, legacy_targets=()):
    """Repair deterministic sidecar inconsistencies, without verifying old subs."""
    import copy
    if not enabled(config):return config
    fixed=copy.deepcopy(config);doc=timeline(fixed);items=doc.get('events') or [];segments=segment_map(fixed);game=fixed['game']
    for index,item in enumerate(items):
        if index>=len(rows) or [str(v) for v in item.get('row',[])]!=[str(v) for v in rows[index]]:continue
        item['row']=[str(v) for v in rows[index]]
    for p,boundary in (doc.get('periods') or {}).items():
        end=boundary.get('end_video') or {};ending=number(end.get('video_seconds'));s=segments.get(str(end.get('segment_id')))
        # A verified start event plus the saved recorder anchor independently
        # identify the opening frame, even if a later UI action moved the segment.
        anchor=number((game.get('period_video_start_seconds') or {}).get(str(p)))
        starts=[e for i,e in enumerate(items) if i<len(rows) and e.get('row')==[str(v) for v in rows[i]] and e.get('period')==int(p) and e.get('verified') is True and e.get('elapsed')==0 and len(e.get('row',[]))==7 and e['row'][3]=='计时开始' and number(e.get('video_seconds')) is not None and anchor is not None and abs(number(e['video_seconds'])-anchor)<.01 and number(e['row'][4]) is not None and abs(number(e['row'][4])-anchor)<1]
        if s and ending is not None and number(s.get('video_start')) is not None and s['video_start']>=ending and len(starts)==1 and anchor<ending and starts[0].get('segment_id')==s.get('id'):
            s['video_start']=anchor
        for index,item in enumerate(items):
            if index>=len(rows) or item.get('row')!=[str(v) for v in rows[index]] or item.get('period')!=int(p):continue
            row=rows[index]
            if row[3]=='计时结束' and s and ending is not None and number(boundary.get('end_elapsed')) is not None and number(row[4]) is not None and abs(number(row[4])-ending)<.01:
                item.update(verified=True,elapsed=boundary['end_elapsed'],segment_id=s['id'],video_seconds=ending)
            target=legacy_targets[index] if index<len(legacy_targets) else None
            if not target or number(item.get('video_seconds')) is not None:continue
            choices=[v for v in segments.values() if v.get('period')==target['period'] and v.get('video')==target['video'] and number(v.get('video_start')) is not None and v['video_start']<=target['start']]
            if choices:
                segment=max(choices,key=lambda v:v['video_start']);item.update(segment_id=segment['id'],video_seconds=target['start'])
    return fixed


def automatic(config):
    return enabled(config) and (config.get('game') or {}).get('stats_time_basis')=='video_estimated'


ESTIMATE_NOTE='上场时间按已确认的各节起止位置、换人记录和设置节长计算。'


def video_interval_plan(config):
    """Concatenate selected footage spans; official clocks never set their scale."""
    from src.time_mapping import configured_period_lengths, uses_video_duration
    doc=timeline(config);plans={};issues=[]
    footage=uses_video_duration(config)
    if footage:
        count=number((config.get('game') or {}).get('quarters')) or 0
        periods=set(range(1,int(count)+1))|{int(p) for p in (doc.get('periods') or {}) if str(p).isdigit()}
        lengths={p:None for p in sorted(periods)}
    else: lengths=configured_period_lengths(config)
    for p,length in lengths.items():
        boundary=(doc.get('periods') or {}).get(str(p),{})
        ending=boundary.get('end_video') or {}
        segments=sorted((s for s in doc.get('segments',[]) if s.get('period')==p),key=lambda s:s.get('order',0))
        fail=lambda text:issues.append({'code':'video_boundary','message':f'第{p}节{text}','event_index':-1})
        if not boundary.get('started') or not segments or not ending.get('segment_id'):
            fail('开始或结束录像位置尚未确认。');continue
        if len({s.get('order',0) for s in segments})!=len(segments) or ending['segment_id']!=segments[-1].get('id'):
            fail('录像片段顺序与本节结束位置不一致。');continue
        spans={};cursor=0.0;valid=True
        for index,s in enumerate(segments):
            start=number(s.get('video_start'));end=None
            if index==len(segments)-1:end=number(ending.get('video_seconds'))
            elif segments[index+1].get('video')==s.get('video'):end=number(segments[index+1].get('video_start'))
            else:end=number(s.get('video_end')) if s.get('video_end') is not None else number(s.get('video_duration'))
            if start is None or end is None or end<=start or not s.get('video'):
                fail('录像片段的起止位置不完整，请重新关联该片段。');valid=False;break
            spans[str(s.get('id'))]={'start':start,'end':end,'offset':cursor,'order':s.get('order',0)}
            cursor+=end-start
        if valid:plans[p]={'length':cursor if footage else length,'span':cursor,'segments':spans}
    return plans,issues



def video_elapsed(row,config,plans=None):
    """Elapsed period time from confirmed footage spans and configured length."""
    item=binding(row,config)
    if not item:return None
    p=item.get('period');plans=video_interval_plan(config)[0] if plans is None else plans;plan=plans.get(p)
    if not plan:return None
    if item.get('initial'):return 0.0
    span=plan['segments'].get(str(item.get('segment_id')));seconds=number(item.get('video_seconds'))
    if not span or seconds is None or seconds<span['start']-.01 or seconds>span['end']+.01:return None
    return max(0,min(plan['span'],span['offset']+seconds-span['start']))/plan['span']*plan['length']


def estimated_intervals(events,config):
    """Legacy-style video-share estimate with one initial lineup and auto rotation.

    Recorded coordinates are read only. Per-event official-clock verification is
    deliberately irrelevant; incomplete footage and invalid rotations stay visible.
    """
    from src.stats_engine import event_points
    from src.time_mapping import configured_period_lengths
    frame=events.copy().fillna('')
    if 'source_row_index' not in frame:frame.insert(0,'source_row_index',range(1,len(frame)+1))
    plans,issues=video_interval_plan(config);minutes=defaultdict(float);plus=defaultdict(int)
    active={};pm_ready=True
    if not configured_period_lengths(config):issues.append({'code':'video_rules','message':'请先设置节数和每节时长。','event_index':-1})
    for idx,row in frame.iterrows():
        if row['Event']=='换人':
            parsed=parse_period_clock(row.get('Time',''));item=binding(row,config)
            if not parsed or parsed[0] not in configured_period_lengths(config) or (item and item.get('period')!=parsed[0]):issues.append({'code':'video_period','message':'换人事件节次与比赛设置不一致。','event_index':int(idx)})
    def issue(code,message,index=-1):issues.append({'code':code,'message':message,'event_index':int(index)})
    for p,length in configured_period_lengths(config).items():
        plan=plans.get(p)
        period_rows=[]
        for idx,row in frame.iterrows():
            parsed=parse_period_clock(row.get('Time',''));item=binding(row,config)
            if (item.get('period') if item else parsed[0] if parsed else None)==p:period_rows.append((idx,row,item))
        if not active:
            saved=((timeline(config).get('periods') or {}).get(str(p),{}).get('lineups') or {})
            if len(saved)==2 and all(isinstance(names,list) and len(names)==5 and len(set(names))==5 and all(names) for names in saved.values()):active={t:set(names) for t,names in saved.items()}
            else:
                for idx,row,item in period_rows:
                    parsed=parse_period_clock(row.get('Time',''))
                    if row['Event']=='换人' and parsed and parsed[1:]==(0,0) and (not row['Player'] or not row['Object']):
                        name=str(row['Object'] or row['Player'])
                        if name:active.setdefault(str(row['Team']),set()).add(name)
            if len(active)!=2 or any(len(names)!=5 for names in active.values()):
                issue('video_lineup','请先确认开场双方各5人的名单。');active={};continue
        if not plan:continue
        last={t:0.0 for t in active};ordered=[]
        for idx,row,item in period_rows:
            if row['Event'] in {'计时开始','计时结束','highlight'}:continue
            parsed=parse_period_clock(row.get('Time',''))
            initial=(item and item.get('initial')) or (row['Event']=='换人' and parsed and parsed[1:]==(0,0) and (not row['Player'] or not row['Object']))
            if initial:continue
            elapsed=video_elapsed(row,config,plans)
            if elapsed is None:
                if row['Event']=='换人':issue('video_sub',f'第{p}节换人缺少本节范围内的录像位置，请编辑事件或核对本节起止位置。',idx)
                else:pm_ready=False
                continue
            ordered.append((elapsed,int(row.get('source_row_index',idx+1)),idx,row))
        for elapsed,source,idx,row in sorted(ordered,key=lambda v:(v[0],v[1])):
            team=str(row['Team']);out=str(row['Player']);incoming=str(row['Object'])
            if row['Event']=='换人':
                if team not in active or out not in active[team] or not incoming or incoming in active[team]:
                    issue('video_rotation',f'第{p}节换人名单冲突，请在事件列表修改上下场球员。',idx);pm_ready=False;continue
                for name in active[team]:minutes[team,name]+=elapsed-last[team]
                last[team]=elapsed;active[team].remove(out);active[team].add(incoming)
                continue
            if out and team in active and out not in active[team]:
                issue('video_inactive',f'第{p}节球员未在场却发生数据事件：{out}',idx);pm_ready=False
            if incoming and row['Event'] in {'助攻','抢断','盖帽','犯规'}:
                owner=team if row['Event']=='助攻' else next((t for t in active if t!=team),'')
                if owner in active and incoming not in active[owner]:
                    issue('video_inactive',f'第{p}节关联球员不在场：{incoming}',idx);pm_ready=False
            points=event_points(row)
            if points and team in active:
                for t,names in active.items():
                    for name in names:plus[t,name]+=points if t==team else -points
        for t,names in active.items():
            for name in names:minutes[t,name]+=plan['length']-last[t]
    # Data-entry conflicts remain reviewable. A scoring identity issue affects
    # plus/minus, but does not erase otherwise valid substitution durations.
    ready=not any(v['code']!='video_inactive' for v in issues)
    if not pm_ready and not any(v['code']=='video_inactive' for v in issues):issue('video_plus_minus','部分事件缺少可靠的录像顺序，正负值待核实。')
    rounded={}
    for team in {key[0] for key in minutes}:
        keys=[key for key in minutes if key[0]==team];base={key:math.floor(minutes[key]) for key in keys};extra=round(sum(minutes[key] for key in keys))-sum(base.values())
        for key in sorted(keys,key=lambda key:(-(minutes[key]-base[key]),key))[:extra]:base[key]+=1
        rounded.update(base)
    return {'ready':ready,'plus_minus_ready':ready and pm_ready,'minutes':rounded if ready else {},'plus_minus':dict(plus) if ready and pm_ready else {},'issues':issues,'actual_seconds':sum(v['length'] for v in plans.values()),'estimated':True,'basis':'video_estimated','note':ESTIMATE_NOTE}
