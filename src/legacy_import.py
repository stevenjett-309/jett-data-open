"""Recognize exported matches by content, without changing their source folder."""
from __future__ import annotations
import copy,csv,hashlib,io,json
from pathlib import Path
from src.event_schema import EVENT_COLUMNS,normalize_event_columns
from src.load_events import load_events
from src.legacy_config import legacy_json_to_match_config


def discover(folder: Path):
    stamps={p:(p.stat().st_size,p.stat().st_mtime_ns) for p in folder.iterdir() if p.is_file() and p.suffix.lower() in {'.csv','.json'}}
    csvs=[];errors=[]
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.suffix.lower()!='.csv' or p.name.startswith('.'):continue
        try:
            frame=load_events(p)
            if 'Time' not in frame:raise ValueError('缺少旧版 Time 字段')
            csvs.append((p,frame))
        except (ValueError,UnicodeError,csv.Error,OSError) as e:
            if p.name=='events.csv':raise ValueError('events.csv 无法读取：'+str(e)) from e
            errors.append(p.name+'：'+str(e))
    configs=[]
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.suffix.lower()!='.json' or p.name.startswith('.'):continue
        try:
            value=json.loads(p.read_text(encoding='utf-8-sig'))
            if not isinstance(value,dict):continue
            game=value.get('game')
            if isinstance(game,dict) and any(k in game for k in ['match_name','team_a_name','quarters','period_to_video']):configs.append((p,value))
            elif 'match_name' in value and any(k in value for k in ['quarters','match_type','video_format']):configs.append((p,legacy_json_to_match_config(value)))
            elif p.name=='match_config.json':raise ValueError('缺少 game 比赛配置')
        except (ValueError,UnicodeError,OSError) as e:
            if p.name=='match_config.json':raise ValueError('match_config.json 无法读取：'+str(e)) from e
    for candidates,preferred,label in [(csvs,'events.csv','事件 CSV'),(configs,'match_config.json','比赛 JSON')]:
        canonical=[v for v in candidates if v[0].name==preferred]
        if canonical:candidates[:]=canonical
        if len(candidates)>1:raise ValueError('找到多个'+label+'，无法确定本场使用哪一个：'+'、'.join(v[0].name for v in candidates)+'。请只保留本场文件，或将所需文件命名为 '+preferred+'。')
    if not csvs or not configs:
        missing=('事件 CSV' if not csvs else '比赛 JSON')
        detail=('；'+errors[0]) if errors and not csvs else ''
        raise ValueError('未找到可读取的'+missing+'。支持自定义文件名，CSV 需包含球队、球员、时间、事件等字段，JSON 需包含比赛配置。'+detail)
    csv_path,frame=csvs[0];config_path,config=configs[0]
    csv_raw,config_raw=csv_path.read_bytes(),config_path.read_bytes()
    for p in [csv_path,config_path]:
        if (p.stat().st_size,p.stat().st_mtime_ns)!=stamps[p]:raise ValueError('导入期间 CSV 或 JSON 发生变化，请完成编辑后重试。')
    if len(frame)>100000:raise ValueError('事件超过 100000 条，请检查是否选择了整批数据。')
    rows=frame[EVENT_COLUMNS].values.tolist();out=io.StringIO();writer=csv.writer(out);writer.writerow(EVENT_COLUMNS);writer.writerows(rows)
    identity=hashlib.sha256(csv_raw+b'\0'+config_raw).hexdigest()
    teams=list(dict.fromkeys(r[0] for r in rows if r[0]));game=config.get('game',{});warnings=[]
    declared=[game.get('team_a_name',''),game.get('team_b_name','')]
    for name in declared:
        if name and name not in teams:warnings.append('JSON 队名“'+name+'”与 CSV 不一致，事件及统计保留 CSV 队名。')
    # Keep declared team order where it is supported by actual event ownership.
    ordered=[name for name in declared if name in teams]
    if declared[0] not in teams and declared[1] in teams and len(teams)==2:ordered=[next(n for n in teams if n!=declared[1]),declared[1]]
    ordered+= [name for name in teams if name not in ordered]
    mode=game.get('recording_scope') or ('pickup' if config.get('match_mode')=='run' or len(teams)>2 else 'friendly' if len(teams)==2 else 'personal')
    metadata={'systemType':mode,'matchName':game.get('match_name') or folder.name,'matchQuarters':game.get('quarters') or 4,'matchDurationMinutes':game.get('total_time') or 40,'matchDate':str(game.get('date') or '').replace('.','-'),'matchLocation':game.get('venue') or '', 'matchTime':game.get('time') or '', 'teamCount':len(ordered)}
    roster={};names={}
    for key,team in zip('ABCDEF',ordered):
        metadata['team'+key+'Name']=team;names[key]=team;players=[]
        # Use incoming-only declarations first, then confirmed actor ownership.
        for row in rows:
            if row[0]==team and row[3]=='换人' and not row[1] and row[5] and row[5] not in players:players.append(row[5])
        for row in rows:
            if row[0]!=team:continue
            for player in [row[1]]+([row[5]] if row[3] in {'换人','助攻'} else []):
                if player and player not in players:players.append(player)
        roster[key]=[{'name':name,'displayName':name,'number':'','code':'','position':'','isStarting':i<5} for i,name in enumerate(players)]
    return {'csv_path':csv_path,'config_path':config_path,'csv_raw':csv_raw,'config_raw':config_raw,'csv':out.getvalue(),'rows':rows,'config':copy.deepcopy(config),'identity':identity,'metadata':metadata,'roster':roster,'names':names,'warnings':warnings}
