"""Independent fixtures for rotation activities, with stable team/player identities."""
from collections import Counter
import copy
from src.sports import analyze, SPORTS, METRICS
from src.player_positions import label as position_label


def mode(data):
    return data['config'].get('recording_mode', 'match')


def active_game(data):
    if mode(data) != 'rotation':
        return None
    game = next((g for g in data['games'] if g['id'] == data['active_game']), None)
    if game is None:
        raise ValueError('当前对局不存在。')
    return game


def fixture_report(data, game):
    """Adapt a fixture to the existing two-side engine, then restore stable IDs."""
    c = copy.deepcopy(data['config'])
    c['recording_mode'] = 'match'
    c['teams'] = {local: c['teams'][side] for local, side in zip('AB', game['sides'])}
    mapping = dict(zip(game['sides'], 'AB'))
    events = [dict(e, side=mapping[e['side']]) for e in data['events'] if e.get('game_id') == game['id']]
    report = analyze(c, events)
    for row in report['teams'] + report['players']:
        row['side'] = game['sides']['AB'.index(row['side'])]
    spatial = report.get('spatial') or {}
    for row in spatial.get('teams', []) + spatial.get('players', []) + spatial.get('locations', []) + spatial.get('zones', []):
        row['side'] = game['sides']['AB'.index(row['side'])]
    if report['winner']:
        report['winner'] = game['sides']['AB'.index(report['winner'])]
    return report


def summarize(data):
    """Return current scoring plus a separate aggregate; never combine scoreboards."""
    c = data['config']
    if mode(data) != 'rotation':
        return {'analysis': analyze(c, data['events']), 'active_sides': ['A'] if mode(data) == 'personal' else ['A', 'B'], 'games': []}
    teams = {side: Counter() for side in c['teams']}
    players = {(side, name): Counter() for side, t in c['teams'].items() for name in t['players']}
    standings = {s: {'side': s, 'name': t['name'], 'played': 0, 'wins': 0, 'draws': 0, 'losses': 0} for s, t in c['teams'].items()}
    fixtures = []
    current = None
    count = 0
    for g in data['games']:
        report = fixture_report(data, g)
        if g['id'] == data['active_game']:
            current = report
        count += report['event_count']
        for t in report['teams']:
            teams[t['side']].update(t['stats'])
        for p in report['players']:
            players[(p['side'], p['name'])].update(p['stats'])
        winner = report['winner']
        decided = g['closed'] and (c['sport'] == 'football' or report['finished'])
        if decided and c['sport'] == 'football':
            score = report['score']
            if score[0] != score[1]:
                winner = g['sides'][0 if score[0] > score[1] else 1]
            elif any(report['shootout_attempts']):
                scores = report['shootout']
                decided = scores[0] != scores[1]
                winner = g['sides'][0 if scores[0] > scores[1] else 1] if decided else None
        if decided:
            for side in g['sides']:
                row = standings[side]
                row['played'] += 1
                row['draws' if winner is None else 'wins' if side == winner else 'losses'] += 1
        fixtures.append({**g, 'names': [c['teams'][s]['name'] for s in g['sides']], 'display_score': report['display_score'], 'score_unit': report['score_unit'], 'finished': report['finished'], 'result_counted': bool(decided), 'winner': winner, 'event_count': report['event_count']})
    session = {'session': True, 'sport': c['sport'], 'sport_name': SPORTS[c['sport']]['name'], 'metrics': METRICS[c['sport']], 'event_count': count,
               'teams': [{'side': s, 'name': c['teams'][s]['name'], 'stats': dict(v)} for s, v in teams.items()],
               'players': [{'side': s, 'name': n, 'team': c['teams'][s]['name'], 'position': position_label(c['sport'],c['teams'][s].get('positions',{}).get(n,'')), 'stats': dict(v)} for (s, n), v in players.items()],
               'standings': list(standings.values()), 'fixtures': fixtures, 'timeline': []}
    from src.sports_spatial import analyze_spatial
    spatial_config = {**c, '_spatial_fixture_sides': {g['id']: g['sides'] for g in data['games']}}
    session['spatial'] = analyze_spatial(spatial_config, data['events'])
    return {'analysis': current, 'session_analysis': session, 'active_sides': active_game(data)['sides'], 'games': fixtures}
