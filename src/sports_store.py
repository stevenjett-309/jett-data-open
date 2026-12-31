"""Versioned sports documents with atomic records and independent rotation fixtures."""
from __future__ import annotations
import csv, copy, io, json, os, secrets
from datetime import datetime
from pathlib import Path
from src.sports import SPORTS, validate_config, validate_event, number
from src.sport_modes import mode, active_game, summarize, fixture_report

STATE_FILE = 'sport_state.json'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + secrets.token_hex(8) + '.tmp')
    try:
        with tmp.open('w', encoding='utf-8', newline='') as f:
            f.write(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def supported(project):
    return (Path(project) / STATE_FILE).is_file()


def load(project):
    data = read(Path(project) / STATE_FILE)
    if data.get('schema_version') != 1 or data.get('config', {}).get('sport') not in SPORTS:
        raise ValueError('运动比赛文件无效。')
    return data


def events_csv(data):
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    rotation = mode(data) == 'rotation'
    spatial = any(e.get('location') for e in data['events'])
    writer.writerow(['ID', 'Sport', 'Team', 'Player', 'Period', 'MatchSeconds', 'Event', 'RelatedPlayer', 'Video', 'VideoSeconds', 'Note', 'Deleted'] + (['GameID', 'Fixture'] if rotation else []) + (['LocationX', 'LocationY', 'LocationKind'] if spatial else []))
    c = data['config']
    fixtures = {g['id']:g for g in data.get('games', [])}
    for e in data['events']:
        row = [e['id'], c['sport'], c['teams'][e['side']]['name'], e['player'], e['period'], '' if e['clock'] is None else e['clock'], e['code'], e['related'], e['video'], e['video_time'], e['note'], int(e.get('deleted', False))]
        if rotation:
            g = fixtures[e['game_id']]
            row += [g['id'], g['label'] + ': ' + ' / '.join(c['teams'][s]['name'] for s in g['sides'])]
        if spatial:
            location = e.get('location') or {}
            row += [location.get('x', ''), location.get('y', ''), location.get('kind', '')]
        writer.writerow(row)
    return out.getvalue()


def event_document(data):
    doc = {'schema_version':1, 'sport':data['config']['sport'], 'revision':data['revision'], 'events':data['events']}
    if mode(data) == 'rotation':
        doc.update(games=data['games'], active_game=data['active_game'])
    return doc


def projections(project, data):
    root = Path(project)
    atomic(root / 'events.csv', events_csv(data))
    atomic(root / 'events.json', event_document(data))
    atomic(root / 'match_config.json', data['config'])


def new_fixture(sides, index):
    return {'id':secrets.token_hex(12), 'sides':sides, 'label':f'第{index}场', 'closed':False, 'created_at':stamp()}


def create(project, config):
    root = Path(project)
    if supported(root):
        raise ValueError('已有比赛不能被覆盖。')
    config = validate_config(config)
    data = {'schema_version':1, 'revision':0, 'config':config, 'creation_config':copy.deepcopy(config), 'events':[], 'anchors':[], 'requests':[], 'closed':False, 'created_at':stamp(), 'updated_at':stamp()}
    if mode(data) == 'rotation':
        g = new_fixture(['A','B'], 1)
        data.update(games=[g], active_game=g['id'])
    atomic(root / STATE_FILE, data)
    projections(root, data)
    return data


def response(data):
    summary = summarize(data)
    game = active_game(data)
    return {'revision':data['revision'], 'data_revision':data.get('data_revision',data['revision']), 'config':data['config'], 'creation_config':data['creation_config'], 'conditions_match':data['config'] == data['creation_config'],
            'events':data['events'], 'anchors':data['anchors'], 'closed':game['closed'] if game else data['closed'], 'activity_closed':data['closed'],
            'active_game':game['id'] if game else None, **summary, 'updated_at':data['updated_at']}


def event_target(data, payload):
    event = next((e for e in data['events'] if e['id'] == payload.get('id')), None)
    if event is None:
        raise ValueError('事件不存在。')
    game = active_game(data)
    if game and event.get('game_id') != game['id']:
        raise ValueError('请先切换到事件所属对局，再修改或恢复。')
    return event


def anchors_for(data, event):
    return [a for a in data['anchors'] if a.get('game_id') == event.get('game_id') and a['video'] == event['video'] and a['period'] == event['period'] and a['video_time'] <= event['video_time']]


def align_event(data, event):
    if event['video']:
        anchors = anchors_for(data, event)
        if anchors:
            a = max(reversed(anchors), key=lambda a:a['video_time'])
            event['clock'] = round(a['clock'] + event['video_time'] - a['video_time'], 3)
        elif event['clock'] is None:
            event['clock'] = event['video_time']


def mutate(project, payload, videos=()):
    data = load(project)
    request_id = payload.get('request_id')
    if not isinstance(request_id, str) or not 8 <= len(request_id) <= 100:
        raise ValueError('记录请求编号无效。')
    if request_id in data['requests']:
        return data
    if payload.get('revision') != data['revision']:
        raise ValueError('比赛已在其他窗口更新，请刷新后重试；本次没有覆盖已有记录。')
    action, config, game = payload.get('action'), data['config'], active_game(data)
    if action == 'positions':
        from src.player_positions import validate as validate_positions
        positions = payload.get('positions')
        if not isinstance(positions, dict) or set(positions) != set(config['teams']):
            raise ValueError('请为本场所有队伍提交位置设置。')
        updated = {side:validate_positions(config['sport'],positions[side],t['players']) for side,t in config['teams'].items()}
        for side,t in config['teams'].items():t['positions']=updated[side]
    elif action in {'add','edit'}:
        if (game and game['closed']) or (not game and data['closed']):
            raise ValueError('本场已完成，请先继续编辑。')
        event = validate_event(payload.get('event'), config, videos)
        if game:
            if event['side'] not in game['sides']:
                raise ValueError('这组未参与当前对局，请先切换对阵。')
            event['game_id'] = game['id']
        align_event(data, event)
        if action == 'add':
            event.update(id=secrets.token_hex(12), created_at=stamp(), deleted=False)
            before = payload.get('before_id')
            if before:
                index = next((i for i,e in enumerate(data['events']) if e['id'] == before and e.get('game_id') == event.get('game_id')), None)
                if index is None:
                    raise ValueError('插入位置不属于当前对局，请重新选择。')
                data['events'].insert(index, event)
            else:
                data['events'].append(event)
        else:
            target = event_target(data, payload)
            raw = payload.get('event') or {}
            if 'location' in raw:
                if raw['location'] is None:
                    target.pop('location', None)
            elif target.get('location'):
                from src.sports_spatial import location_spec
                spec = location_spec(config['sport'], event['code'])
                # Editing ordinary text preserves an observation. Changing its
                # meaning never silently reinterprets the old point.
                if not spec or target['location'].get('kind') != spec['kind']:
                    target.pop('location', None)
            target.update(event)
    elif action in {'delete','restore'}:
        event_target(data, payload)['deleted'] = action == 'delete'
    elif action == 'anchor':
        a = payload.get('anchor', {})
        video = a.get('video')
        if video not in videos:
            raise ValueError('请先选择当前比赛的视频。')
        anchor = {'video':video, 'period':number(a.get('period',1), '节次',1,20,True), 'video_time':number(a.get('video_time'), '录像位置',0,604800), 'clock':number(a.get('clock'), '比赛时间',0,604800)}
        if game:
            anchor['game_id'] = game['id']
        data['anchors'].append(anchor)
        for e in data['events']:
            if anchors_for(data, e):
                align_event(data, e)
    elif action in {'close','reopen'}:
        if game:
            game['closed'] = action == 'close'
            data['closed'] = all(g['closed'] for g in data['games'])
        else:
            data['closed'] = action == 'close'
    elif action == 'select_game' and game:
        selected = next((g for g in data['games'] if g['id'] == payload.get('game_id')), None)
        if selected is None:
            raise ValueError('对局不存在。')
        data['active_game'] = selected['id']
    elif action == 'new_game' and game:
        sides = payload.get('sides')
        if not isinstance(sides, list) or len(sides) != 2 or any(not isinstance(s,str) or s not in config['teams'] for s in sides) or sides[0] == sides[1]:
            raise ValueError('请选择两组不同的参与方。')
        if len(data['games']) >= 200:
            raise ValueError('本次活动已有 200 场，请另建活动继续记录。')
        game['closed'] = True
        selected = new_fixture(sides, len(data['games'])+1)
        data['games'].append(selected)
        data.update(active_game=selected['id'], closed=False)
        a = payload.get('anchor')
        if a is not None:
            if not isinstance(a, dict) or a.get('video') not in videos:
                raise ValueError('新场录像不属于当前活动。')
            data['anchors'].append({'game_id':selected['id'], 'video':a['video'], 'video_time':number(a.get('video_time'), '录像位置',0,604800), 'period':1, 'clock':0})
    else:
        raise ValueError('不支持的运动记录操作。')
    # Every fixture is replayed independently before the atomic commit.
    summary = summarize(data)
    if config['sport'] != 'football' and mode(data) != 'personal':
        periods = {}
        if game:
            for fixture in data['games']:
                periods.update(fixture_report(data, fixture).get('event_periods', {}))
        else:
            periods = summary['analysis'].get('event_periods', {})
        for event in data['events']:
            if event['id'] in periods:
                event['period'] = periods[event['id']]
    if mode(data) == 'rotation':
        data['data_revision'] = data.get('data_revision',data['revision']) + (action != 'select_game')
    data['revision'] += 1
    data['updated_at'] = stamp()
    data['requests'] = (data['requests'] + [request_id])[-128:]
    atomic(Path(project) / STATE_FILE, data)
    projections(project, data)
    return data


def files(project, data):
    return {'events.csv':events_csv(data), 'events.json':json.dumps(event_document(data),ensure_ascii=False,indent=2), 'match_config.json':json.dumps(data['config'],ensure_ascii=False,indent=2), 'creation_config.json':json.dumps(data['creation_config'],ensure_ascii=False,indent=2)}
