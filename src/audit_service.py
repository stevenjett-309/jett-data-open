from __future__ import annotations
import copy, csv, io, json, uuid
from pathlib import Path
from src.media_paths import resolve_media
import pandas as pd
from src.data_audit import audit_frame, version, commit, history, recover, undo, CONTROLS
from src.event_schema import EVENT_COLUMNS
from src.localization import EVENT_FIELDS, localize_event_value


def csv_text(rows, language):
    out=io.StringIO();writer=csv.writer(out);writer.writerow(EVENT_FIELDS[language])
    for row in rows:writer.writerow([localize_event_value(str(v),EVENT_COLUMNS[i],language) for i,v in enumerate(row)])
    return out.getvalue()

def public_history(project):
    return [{k:v for k,v in b.items() if k not in {'before','after_hashes'}} for b in sorted(history(project),key=lambda b:b['created_at'],reverse=True)]

def _signature(doc):
    meta={k:v for k,v in doc.get('match_metadata',{}).items() if k!='audit'}
    state=doc.get('record_state',{})
    return version([],{'game':{'metadata':meta,'roster':doc.get('roster_snapshot'),'team_names':doc.get('team_names'),'video_maps':{k:state.get(k) for k in ('period_to_video','period_video_start_seconds')}}})

def _undo_review(state,project,payload):
    import base64
    from src.data_audit import _write
    content=state.project_content();current=version(content['events'],content['match_config'])
    batch=next((b for b in history(project) if b['id']==payload.get('batch_id')),None)
    if not batch or batch.get('undone_by') or batch.get('kind')!='repair':raise ValueError('该批次不存在或已经撤销。')
    if current!=batch.get('after_version') or _signature(content['project_json'])!=batch.get('metadata_signature'):
        raise ValueError('修复后已有新的编辑，不能覆盖新记录。请先复核修改。')
    raw=base64.b64decode(batch['before']['events.csv']).decode('utf-8-sig')
    reader=csv.reader(io.StringIO(raw));headers=next(reader)
    from src.event_schema import normalize_event_columns
    from src.localization import normalize_event_value
    headers=normalize_event_columns(headers);rows=[]
    for record in reader:
        mapped=dict(zip(headers,record));rows.append([normalize_event_value(str(mapped.get(col,'')),col) for col in EVENT_COLUMNS])
    config=json.loads(base64.b64decode(batch['before']['match_config.json']))
    language=state.settings()['language'];text=csv_text(rows,language);doc=content['project_json'];doc['audit_revision']=uuid.uuid4().hex;doc['audit_suppressed_version']=version(rows,config);doc['audit_suppressed_events']=version(rows,{});doc['results_stale']=True
    doc.setdefault('record_state',{})['shot_points']=[]
    meta='.jett/project.json' if content['project']['folder_mode'] else 'project.json'
    updates={'events.csv':'\ufeff'+text,'events.json':json.dumps([dict(zip(EVENT_FIELDS[language],[localize_event_value(str(v),EVENT_COLUMNS[i],language) for i,v in enumerate(row)])) for row in rows],ensure_ascii=False),'match_config.json':json.dumps(config,ensure_ascii=False),meta:json.dumps(doc,ensure_ascii=False)}
    draft=project/'.jett/draft.json'
    if draft.exists():
        data=json.loads(draft.read_text());data.update(events_csv=text,match_config=config,audit_revision=doc['audit_revision']);data.setdefault('record_state',{})['shot_points']=[];updates['.jett/draft.json']=json.dumps(data,ensure_ascii=False)
    reversal=commit(project,updates,[],kind='undo',expected_version=current,after_version=version(rows,config));batch['undone_by']=reversal['id']
    _write(project/'.jett/audit/history'/(batch['id']+'.json'),json.dumps(batch,ensure_ascii=False).encode())

def review(state,payload=None):
    payload=payload or {};action=payload.get('action','auto')
    with state.lock:
        project=state.current_project
        if project is None:raise ValueError('请先选择比赛。')
        if payload.get('project') and str(project)!=payload['project']:raise ValueError('当前比赛已变化，请重新打开。')
        if state.job.get('running') and action not in {'scan'}:raise ValueError('正在生成数据，请完成后再修复。')
        recover(project)
        if action=='undo':
            _undo_review(state,project,payload)
        content=state.project_content();rows=content['events'];config=copy.deepcopy(content['match_config']);doc=copy.deepcopy(content['project_json'])
        current_version=version(rows,config)
        if action != 'undo' and payload.get('version') and payload['version']!=current_version:raise ValueError('比赛数据已有新编辑，请刷新后重新审查。')
        if action=='settings':
            value=payload.get('late_sub_seconds',2)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0<=value<=10:raise ValueError('迟录阈值须在 0–10 秒之间，0 表示关闭。')
            config.setdefault('audit',{})['late_sub_seconds']=value
        can_repair=action in {'auto','repair','settings'} and (payload.get('force') or action=='settings' or doc.get('audit_suppressed_events')!=version(rows,{}))
        from src.project_roster import normalize_project_roster
        roster=normalize_project_roster(doc,config)
        identity_changes=[];identity_issues=[]
        canonical_rows=copy.deepcopy(rows)
        for i,row in enumerate(canonical_rows):
            # Timer Object is a video reference (e.g. "1"), not a player identity.
            if row[3] in CONTROLS:continue
            for col in (1,5):
                if col == 5 and row[3] not in {'换人','助攻','抢断','盖帽','犯规'}:continue
                if not row[col]:continue
                candidates=[p for p in roster if (p['team']==row[0] if col==1 or row[3] in {'换人','助攻'} else p['team']!=row[0])]
                if not roster or any(p['name']==row[col] for p in candidates):continue
                matching=[p for p in candidates if row[col] in {p['display_name'],p['number']} and row[col]]
                if len(matching)==1:
                    value=matching[0]['name'];identity_changes.append({'event_index':i,'field':EVENT_COLUMNS[col],'before':row[col],'after':value,'rule':'唯一名单身份映射','inferred':False});row[col]=value
                else:identity_issues.append({'id':'identity:'+str(i)+':'+str(col),'code':'roster_identity','event_index':i,'message':'球员身份无法从名单唯一确认：'+row[col],'impact':'statistics','repairable':False})
        frame=pd.DataFrame(canonical_rows,columns=EVENT_COLUMNS)
        fixed,report=audit_frame(frame,config,repair=can_repair)
        new_rows=fixed[EVENT_COLUMNS].values.tolist() if can_repair else rows
        changes=identity_changes+report['changes']
        report['changes']=changes
        report['auto_suppressed']=bool(not can_repair and doc.get('audit_suppressed_events')==version(rows,{}))
        if identity_changes and not can_repair:
            report['issues'].append({'id':'identity_alias','code':'identity_alias','event_index':identity_changes[0]['event_index'],'message':'存在可确定的名单身份映射，当前版本已撤销修复。','impact':'statistics','repairable':True})
        report['issues'].extend(identity_issues)
        if action=='settings':changes=changes+[{'event_index':-1,'field':'late_sub_seconds','before':content['match_config'].get('audit',{}).get('late_sub_seconds',2),'after':config['audit']['late_sub_seconds'],'rule':'审查设置','inferred':False}]
        if can_repair and (new_rows!=rows or action=='settings'):
            language=state.settings()['language'];text=csv_text(new_rows,language)
            doc['audit_revision']=uuid.uuid4().hex;doc['results_stale']=True
            # The raw shot markers are rebuilt by the recorder from canonical events.
            doc.setdefault('record_state',{})['shot_points']=[]
            path=project/('.jett/project.json' if content['project']['folder_mode'] else 'project.json')
            updates={'events.csv':'\ufeff'+text,'events.json':json.dumps([dict(zip(EVENT_FIELDS[language],[localize_event_value(str(v),EVENT_COLUMNS[i],language) for i,v in enumerate(row)])) for row in new_rows],ensure_ascii=False,indent=2),'match_config.json':json.dumps(config,ensure_ascii=False,indent=2),str(path.relative_to(project)):json.dumps(doc,ensure_ascii=False,indent=2)}
            draft=project/'.jett/draft.json'
            if draft.exists():
                data=json.loads(draft.read_text());data.update(events_csv=text,match_config=config,audit_revision=doc['audit_revision']);data.setdefault('record_state',{})['shot_points']=[]
                updates['.jett/draft.json']=json.dumps(data,ensure_ascii=False,indent=2)
            batch=commit(project,updates,changes,expected_version=current_version,after_version=report['version'])
            batch['metadata_signature']=_signature(doc)
            from src.data_audit import _write
            _write(project/'.jett/audit/history'/(batch['id']+'.json'),json.dumps(batch,ensure_ascii=False).encode())
        # Environmental checks do not invent files or timestamps.
        summary=state.project_summary(project)
        if not summary['videos']:
            report['issues'].append({'id':'no_video','code':'no_video','event_index':-1,'message':'项目中没有可用于集锦的视频。','impact':'video','repairable':False})
        for video in summary['videos']:
            if not video.get('available',True):report['issues'].append({'id':'video:'+video['relative_path'],'code':'missing_video','event_index':-1,'message':'原视频无法读取：'+video['name'],'impact':'video','repairable':False})
        if not rows:report['issues'].append({'id':'empty','code':'empty','event_index':-1,'message':'没有事件记录，无法生成数据。','impact':'statistics','repairable':False})
        import os,shutil,time
        def env_issue(code,message,impact):
            report['issues'].append({'id':code,'code':code,'event_index':-1,'message':message,'impact':impact,'repairable':False})
        if not os.access(project,os.W_OK):env_issue('write_permission','比赛文件夹不可写。','statistics')
        if shutil.disk_usage(project).free<32*1024*1024:env_issue('disk_space','磁盘剩余空间不足 32 MB，请释放空间后生成。','statistics')
        try:
            from src.preflight import run_preflight
            preflight=run_preflight(project,fixed,config,check_video=False)
            for message in preflight.errors:
                if message not in [p['message'] for p in report['issues']]:env_issue('preflight:'+str(len(report['issues'])),message,'advanced' if '换人' in message else 'timing')
            from src.video_generator import _clip_events,_find_binary,_probe_duration
            probe=_find_binary('ffprobe');cache=getattr(state,'audit_duration_cache',{})
            for event in _clip_events(project,fixed,config):
                source=event.source_video
                if not source.exists():continue
                key=(str(source),source.stat().st_mtime,source.stat().st_size)
                if probe and key not in cache:cache[key]=_probe_duration(probe,source)
                if key in cache and event.computed_second is not None and event.computed_second>cache[key]+1:
                    env_issue('video_range:'+str(event.row.get('source_row_index',0)),'事件定位时间超过对应视频长度。','video')
            state.audit_duration_cache=cache
            # A configured missing file is not necessarily listed by folder discovery.
            from src.game_clock import enabled, video_coordinate
            mapped_files=([s.get('video') for s in config['game']['clock_timeline'].get('segments',[])] if enabled(config) else (config.get('game',{}).get('period_to_video',{}) or {}).values())
            if enabled(config):
                for idx,row in fixed.iterrows():
                    if row.get('Event') not in CONTROLS|{'换人'} and video_coordinate(row,config) is None:
                        env_issue('clock_video:'+str(idx),'事件缺少独立视频定位，请核实对应片段。','video')
            for name in mapped_files:
                if name and not resolve_media(project,project/str(name)).is_file():env_issue('video_mapping:'+str(name),'节次对应视频不存在：'+str(name),'video')
        except (OSError,ValueError,RuntimeError,KeyError) as error:env_issue('video_probe',str(error),'video')
        now=time.monotonic();cached=getattr(state,'audit_dependency_cache',None)
        if not cached or now-cached[0]>30:
            cached=(now,state.dependency_status());state.audit_dependency_cache=cached
        dependencies=cached[1]
        if not dependencies['python']['ok'] or not dependencies['python_packages']['ok']:env_issue('python_dependency','统计运行环境不完整。','statistics')
        if not all(dependencies[k]['ok'] for k in ('node','playwright','chromium')):env_issue('image_dependency','图片运行环境不完整。','image_environment')
        if not all(dependencies[k]['ok'] for k in ('ffmpeg','ffprobe')):env_issue('video_dependency','视频运行环境不完整。','video')
        report['passed']=not report['issues'];report['counts']['pending']=len(report['issues']);report['counts']['repaired']=len(changes)
        report['history']=public_history(project);report['project']=summary
        report['delivery']={'statistics':not any(i['impact'] in {'statistics','timing'} for i in report['issues']), 'advanced':not any(i['impact'] in {'statistics','timing','advanced'} for i in report['issues']), 'images':not any(i['impact'] in {'statistics','timing','chart','image_environment'} for i in report['issues']), 'video':not any(i['impact'] in {'video','timing','statistics'} for i in report['issues'])}
        body={'events':new_rows,'config':config,'audit':report,'project':summary}
        if payload.get('include_preview'):
            from src.match_preview import build_preview
            current=state.project_content()
            preview=build_preview(new_rows,config,current['project_json']);preview['audit']=report;preview['review_notes']=state.review_notes()['notes'];body['preview']=preview
        return body
