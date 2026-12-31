"""A recorded play must agree across the recorder, preview, reports and clips."""
import json
import re
import subprocess
import unittest
from pathlib import Path

import pandas as pd

from src.event_schema import EVENT_COLUMNS
from src.game_clock import video_coordinate
from src.image_generator import (
    _player_shots, _quarter_scores, _score_timeline, _team_context, _team_shots,
)
from src.match_preview import build_preview
from src.stats_engine import compute_stats
from src.video_generator import _event_second_for_row
from test_automatic_minutes import automatic_fixture


def frame_for(rows):
    frame = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    frame.insert(0, 'source_row_index', range(1, len(rows) + 1))
    return frame


class RecordingConsistencyTests(unittest.TestCase):
    scores = [
        ['A', 'p', '1 - 0:01', '2分球出手', '命中', '', '投篮点:1,75'],
        ['A', 'p', '1 - 0:02', '罚球', '命中', '', ''],
        ['A', 'p', '1 - 0:03', '罚球出手', '进球', '', ''],
        ['B', 'q', '1 - 0:04', '助攻', '3分', 'r', '投篮点:60,40'],
        ['B', 'q', '1 - 0:05', '助攻', '2分', '', '投篮点:90,20'],
        ['B', 'q', '1 - 0:06', '3分球出手', '未命中', '', ''],
        ['A', '', '1 - 0:07', '3分球出手', '进球', '', ''],
    ]

    def test_all_recording_modes_recompute_scores_from_saved_rows(self):
        source = (Path(__file__).resolve().parents[1] / 'JETT篮球数据系统.html').read_text()
        # Exercise all three templates, including the independent pickup scoreboard.
        funcs = re.findall(r'(?ms)^([ ]*)function (calculateAndDisplay(?:Pickup)?Scores)\(\) \{(.*?)^\1\}', source)
        self.assertEqual(len(funcs), 3)
        for _, name, body in funcs:
            with self.subTest(name=name):
                script = """
                const events=JSON.parse(process.argv[1]);
                const teamAName='A',teamBName='B';
                const pickupTeams=()=>['A','B','C','D','E','F'].map(name=>({name}));
                function syncPickupScoreboardVisibility(){}
                const fields={};
                const document={getElementById(id){return fields[id]??={}}};
                (function(){
                """ + body + """
                })();
                console.log(JSON.stringify(Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.textContent]))));
                """
                result = subprocess.run(['node', '-e', script, json.dumps(self.scores)],
                                        check=True, capture_output=True, text=True)
                fields = json.loads(result.stdout)
                prefix = 'pickupTeam' if 'Pickup' in name else 'team'
                self.assertEqual(fields[prefix+'AScore'], 4)
                if prefix+'BScore' in fields:
                    self.assertEqual(fields[prefix+'BScore'], 3)

    def test_preview_stats_and_report_points_agree(self):
        config = {'match_mode': 'run', 'game': {'recording_scope': 'personal'}}
        result = compute_stats(frame_for(self.scores), config)
        preview = build_preview(self.scores, config, {})
        expected = {'A': 4, 'B': 3}
        self.assertEqual(result.team_stats.set_index('球队名')['得分'].to_dict(), expected)
        self.assertEqual(preview['totals'], expected)
        self.assertEqual(_score_timeline(result, config)['points'][-1]['scores'], expected)
        self.assertEqual({r['team']: r['total'] for r in _quarter_scores(result, config)}, expected)
        self.assertEqual([s['player'] for s in _team_shots('B', result.raw_events)], ['r'])
        self.assertTrue(_team_shots('A', result.raw_events)[0]['made'])
        self.assertTrue(_player_shots({'球队名': 'A', '球员名': 'p'}, result.raw_events)[0]['made'])

    def test_assist_rule_affects_attempts_but_preserves_score_and_plus_minus(self):
        frame, cfg = automatic_fixture()
        cfg['rules'] = {'assist_counts_field_goal': False}
        frame.iloc[10] = ['A', 'A2', '1 - 4 : 0', '助攻', '2分', 'A1', '投篮点:22,47']
        cfg['game']['clock_timeline']['events'][10]['row'] = frame.iloc[10].tolist()
        result = compute_stats(frame, cfg)
        self.assertEqual(result.player_stats.set_index('球员名').loc['A1', '正负值'], 2)
        self.assertEqual(_team_context('A', result, cfg)['team_shots'], [])
        self.assertEqual(_score_timeline(result, cfg)['points'][-1]['scores']['A'], 5)

    def test_bad_coordinates_do_not_block_preview_or_put_shots_on_court(self):
        rows = [['A', 'p', '1 - 0:01', '2分球出手', '进球', '', '投篮点:'+xy]
                for xy in ['1,75', '0.5,30', '10,1.2.3', '.,20', '200,3', '66,-20']]
        preview = build_preview(rows, {'match_mode': 'run'}, {})
        self.assertEqual(preview['totals'], {'A': 12})
        self.assertEqual([s['x'] for s in preview['shots']], [1, 0.5, None, None, None, None])
        self.assertEqual([s['x'] for s in _team_shots('A', frame_for(rows))], [1, 0.5])
        self.assertEqual(len([i for i in preview['audit']['issues'] if i['code']=='shot_position']), 4)

    def test_unfinished_period_keeps_video_order_and_period_when_reviewing(self):
        frame, cfg = automatic_fixture('parts', 2)
        clock = cfg['game']['clock_timeline']
        del clock['periods']['2']['end_video']
        # A scorer was entered on replay after a later play had already been tagged.
        frame.iloc[[24, 26]] = frame.iloc[[26, 24]].values
        entries = clock['events']
        entries[24], entries[26] = entries[26], entries[24]
        coordinates = [video_coordinate(row, cfg) for _, row in frame.iterrows()]
        preview = build_preview(frame.values.tolist(), cfg, {})
        self.assertTrue(preview['sequence_axis'])
        self.assertEqual([s['period'] for s in preview['shots']], [1, 1, 2, 2])
        self.assertEqual([s['event_index'] for s in preview['shots']], [10, 12, 26, 24])
        report = _score_timeline(compute_stats(frame, cfg), cfg)
        self.assertTrue(report['sequence_axis'])
        self.assertEqual([p['event_points'] for p in report['points'][1:]], [2, 3, 2, 3])
        self.assertEqual(report['lead_durations'], {})
        self.assertEqual(coordinates, [video_coordinate(row, cfg) for _, row in frame.iterrows()])

    def test_non_default_legacy_period_lengths_work_for_charts_and_clips(self):
        rows = [['A', 'p', '2 - 0:05', '2分球出手', '进球', '', '']]
        for game in [{'quarters': 2, 'period_duration_seconds': 720},
                     {'period_duration_seconds': [720, 480]},
                     {'quarters': 2, 'total_time': 24}]:
            with self.subTest(game=game):
                cfg = {'match_mode': 'run', 'game': game}
                result = compute_stats(frame_for(rows), cfg)
                self.assertEqual(_event_second_for_row(result.raw_events.iloc[0], cfg), 725)
                self.assertEqual(_quarter_scores(result, cfg)[0]['periods'],
                                 [{'period': '1', 'score': 0}, {'period': '2', 'score': 2}])
                result.raw_events.loc[0, '_video_time_is_explicit'] = '1'
                self.assertEqual(_event_second_for_row(result.raw_events.iloc[0], cfg), 725)
                game['period_video_start_seconds'] = {'2': 813}
                self.assertEqual(_event_second_for_row(result.raw_events.iloc[0], cfg), 818)
