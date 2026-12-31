"""Lossless configuration updates and a read-only record of the initial conditions."""
from copy import deepcopy

RUNTIME_GAME = {'clock_timeline','period_to_video','period_video_start_seconds','period_video_end_seconds',
                'video_time_mode','stats_time_basis','clock_mode','recorded_period_seconds'}

def merge_config(previous, incoming):
    result = deepcopy(previous) if isinstance(previous, dict) else {}
    for key, value in incoming.items():
        result[key] = merge_config(result.get(key), value) if isinstance(value, dict) and key not in {"period_duration_seconds","recorded_period_seconds"} else deepcopy(value)
    return result

def condition_values(config, metadata):
    # Preserve the full snapshot separately; compare only pre-match conditions.
    game = {k:v for k,v in (config.get('game') or {}).items() if k not in RUNTIME_GAME}
    return {'game':game, 'rules':config.get('rules', {}),
            'recording':{k:metadata[k] for k in ['systemType','teamCount','recordShotPoints','personalName'] if k in metadata}}

def compare_conditions(snapshot, config, metadata):
    if not snapshot:
        return {'origin':'unavailable','changes':[], 'missing':[], 'message':'这场历史比赛没有保存创建时的条件快照。当前完整 JSON 可在这里查看。'}
    old=condition_values(snapshot.get('match_config',{}),snapshot.get('metadata',{}))
    new=condition_values(config,metadata)
    changes=[];missing=[]
    def walk(a,b,path=''):
        for key,value in a.items():
            name=path+'.'+key if path else key
            if key not in b:missing.append(name);continue
            if isinstance(value,dict) and isinstance(b[key],dict):walk(value,b[key],name)
            elif value!=b[key]:changes.append({'field':name,'initial':value,'current':b[key]})
    walk(old,new)
    return {'origin':snapshot.get('origin','existing'),'saved_at':snapshot.get('saved_at'),
            'changes':changes,'missing':missing,
            'message':('发现条件缺项。' if missing else '条件有调整，可对照下方查看。' if changes else '已核对，条件完整。')}
