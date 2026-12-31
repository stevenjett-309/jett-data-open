from __future__ import annotations

import copy
import json
from collections import defaultdict
from typing import Any

import pandas as pd

from src.event_schema import EVENT_COLUMNS
from src.image_generator import (
    _shot_coordinates, _timeline_event_time, _timeline_period_lengths,
    _timeline_period_offsets, _timeline_sequence_axis,
)
from src.localization import normalize_event_value
from src.project_roster import normalize_project_roster
from src.stats_engine import compute_stats, event_points, SHOT_VALUES
from src.time_fields import normalize_event_time_columns, row_has_explicit_game_clock, row_period
from src.time_mapping import row_has_mapped_time
from src.utils import clean_text, is_run_mode, UNKNOWN_TEAM


def table(frame: pd.DataFrame) -> dict[str, Any]:
    data = json.loads(frame.to_json(orient='split', force_ascii=False))
    return {'columns': data['columns'], 'rows': data['data']}


def build_preview(rows: list[list[Any]], config: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(rows, list) or len(rows) > 100000 or any(not isinstance(row, list) or len(row) != 7 for row in rows):
        raise ValueError('事件列表无效。')
    if not isinstance(config, dict) or not isinstance(project, dict):
        raise ValueError('比赛配置无效。')
    canonical = [[str(value) if value is not None else '' for value in row] for row in rows]
    for row in canonical:
        for i, field in [(3, 'Event'), (4, 'Info'), (6, 'Description')]:
            row[i] = normalize_event_value(row[i], field)
    frame = pd.DataFrame(canonical, columns=EVENT_COLUMNS)
    frame.insert(0, 'source_row_index', range(1, len(frame) + 1))
    frame = normalize_event_time_columns(frame)
    roster = normalize_project_roster(project, config)
    advanced_error = ''
    try:
        result = compute_stats(frame, config, roster_players=roster)
    except ValueError as error:
        # In-progress games still expose counting stats. Invalid advanced metrics
        # remain explicitly unavailable instead of being silently approximated.
        advanced_error = str(error)
        counting_config = copy.deepcopy(config)
        counting_config['match_mode'] = 'run'
        result = compute_stats(frame, counting_config, roster_players=roster)
        for column in ['上场时间', '上场秒', '正负值', '效率值', 'EFF', 'MVP Score', 'MVP资格', '综合评分', '本场标签']:
            if column in result.player_stats:
                result.player_stats[column] = None
    from src.game_clock import enabled as official_clock, verified_intervals
    clock_review=verified_intervals(frame,config) if official_clock(config) else None
    if clock_review and not clock_review['ready']:
        advanced_error='上场时间待核实：'+clock_review['issues'][0]['message']
    if not is_run_mode(config) and not advanced_error and clock_review is None:
        missing_clock = not len(result.raw_events) or any(
            not row_has_explicit_game_clock(row) and not row_has_mapped_time(row)
            for _, row in result.raw_events.iterrows()
            if row["Event"] not in ("计时开始", "highlight")
        )
        if missing_clock:
            advanced_error = "首发与计时记录不完整，部分高级数据暂不可计算。"
            for column in ['上场时间', '上场秒', '正负值', '效率值', 'EFF', 'MVP Score', 'MVP资格', '综合评分', '本场标签']:
                if column in result.player_stats:
                    result.player_stats[column] = None
    if is_run_mode(config):
        for column in ['上场时间', '上场秒', '正负值']:
            if column in result.player_stats:
                result.player_stats[column] = None
    if advanced_error:
        result.overview.loc[result.overview["项目"].isin(["MVP", "效率王"]), "结果"] = None
    sequence_axis = _timeline_sequence_axis(result, config)
    periods = _timeline_period_lengths(result, config, sequence_axis)
    offsets = _timeline_period_offsets(periods)
    attempts = []
    scoring = []
    timeline_end = 0.0
    for _, row in result.raw_events.iterrows():
        index = int(row['source_row_index']) - 1
        kind, info, team = clean_text(row['Event']), clean_text(row['Info']), clean_text(row['Team']) or UNKNOWN_TEAM
        timing = _timeline_event_time(row, periods, offsets, config, sequence_axis) or {
            'absolute_seconds': index, 'period': row_period(row) or 1, 'time': canonical[index][2]}
        timeline_end = max(timeline_end, float(timing['absolute_seconds']))
        points = event_points(row)
        shot = kind in SHOT_VALUES
        assisted = kind == '助攻' and points > 0
        player = clean_text(row['Object'] if assisted else row['Player'])
        value = SHOT_VALUES.get(kind, points)
        made = points > 0
        if assisted and not (config.get('rules', {}) or {}).get('assist_counts_field_goal', True):
            assisted = False
        if (shot or assisted) and player:
            x, y = _shot_coordinates(row)
            attempts.append({'event_index': index, 'team': team, 'player': player,
                             'period': timing['period'], 'time': timing['time'] if clock_review else canonical[index][2], 'chart_time': timing['time'],
                             'seconds': timing['absolute_seconds'], 'made': made, 'result': info,
                             'value': value, 'free_throw': kind in ('罚球出手', '罚球'), 'x': x, 'y': y,
                             'assister': str(row['Player']) if assisted else ''})
        if points:
            scoring.append({'event_index': index, 'team': team, 'player': player, 'points': points,
                            'time': timing['time'] if clock_review else canonical[index][2], 'seconds': timing['absolute_seconds']})
    attempts.sort(key=lambda item: (item['seconds'], item['event_index']))
    ordinal: dict[tuple[str, str, bool], int] = defaultdict(int)
    for shot in attempts:
        identity = (shot['team'], shot['player'], shot['free_throw'])
        ordinal[identity] += 1
        shot['ordinal'] = ordinal[identity]
    scoring.sort(key=lambda item: (item['seconds'], item['event_index']))
    totals = {str(team): 0 for team in result.team_stats['球队名']}
    timeline = [{'event_index': None, 'seconds': 0, 'scores': totals.copy(), 'time': '', 'team': '', 'player': '', 'points': 0}]
    for item in scoring:
        totals[item['team']] = totals.get(item['team'], 0) + item['points']
        timeline.append({**item, 'scores': totals.copy()})
    if timeline_end > timeline[-1]['seconds']:
        timeline.append({'event_index': None, 'seconds': timeline_end, 'scores': totals.copy(), 'time': '', 'team': '', 'player': '', 'points': 0})
    from src.data_audit import audit_frame
    _, audit = audit_frame(frame, config, repair=False)
    return {'audit': audit, 'players': table(result.player_stats), 'teams': table(result.team_stats),
            'overview': table(result.overview), 'events': canonical,
            'raw': table(result.raw_events), 'shots': attempts, 'timeline': timeline,
            'warnings': result.warnings, 'advanced_error': advanced_error,
            'sequence_axis': sequence_axis,
            'clock_quality': {k:v for k,v in clock_review.items() if k not in {'minutes','plus_minus'}} if clock_review else None,
            'match_mode': result.match_mode, 'metadata': project.get('match_metadata', {}),
            'periods': periods, 'totals': totals, 'total_seconds': timeline_end}
