"""Build five explicitly synthetic report proposals; never change export presets.

Run from the repository with its configured Python/Node/Chromium runtime.
All generated match documents and images stay under ignored output/.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.sports import SPORTS, analyze, validate_config, validate_event
from src.sports_spatial import location_spec
from src.sports_store import atomic, events_csv
from src.image_generator import _write_template, _task, _render_pngs


NAMES = {
    "football": ("青锋足球队", "逐浪足球队"),
    "volleyball": ("青锋排球队", "逐浪排球队"),
    "badminton": ("林川／周野", "陈序／沈舟"),
    "tabletennis": ("林川", "陈序"),
    "tennis": ("林川", "陈序"),
}


def make_sample(sport):
    rng = random.Random(20261024 + list(SPORTS).index(sport))
    team_names = NAMES[sport]
    players = [["10号 林川", "7号 周野", "3号 程远"], ["9号 陈序", "11号 沈舟", "6号 江屿"]]
    fmt = "team" if sport in {"football", "volleyball"} else "doubles" if sport == "badminton" else "singles"
    if fmt != "team":
        players = [["林川", "周野"][:2 if fmt == "doubles" else 1], ["陈序", "沈舟"][:2 if fmt == "doubles" else 1]]
    rules = {"best_of": 3} if sport == "volleyball" else {}
    c = validate_config({"sport": sport, "name": SPORTS[sport]["name"]+"专项报告示例", "format": fmt,
                         "date": "2026-10-24", "venue": "JETT 示例赛场", "rules": rules,
                         "teams": {s: {"name": team_names[i], "players": players[i]} for i, s in enumerate("AB")}})
    from src.player_positions import catalog as position_catalog
    choices = position_catalog()[sport]['options']
    for team in c['teams'].values():
        team['positions'] = {name: choices[i % len(choices)][0] for i,name in enumerate(team['players'][:2])}
    events = []

    def add(side, code, period=1, clock=None, located=True):
        i = len(events)
        e = {"id": f"sample-{sport}-{i:04d}", "side": side, "code": code,
             "player": rng.choice(c["teams"][side]["players"]), "period": period,
             "clock": i*12 if clock is None else clock, "video": "", "video_time": 0,
             "note": "合成示例，非真实比赛", "deleted": False}
        spec = location_spec(sport, code)
        if spec and located:
            if sport == "football":
                x, y = rng.uniform(.59, .94), rng.uniform(.18, .82)
            elif code in {"error", "double_fault", "unforced_error", "forced_error"}:
                x, y = rng.choice([rng.uniform(-.12, -.03), rng.uniform(1.03, 1.12)]), rng.uniform(.12, .87)
            elif spec["kind"] == "position":
                x, y = rng.uniform(.12, .88), rng.uniform(.55, .91)
            else:
                x, y = rng.uniform(.07, .93), rng.uniform(.08, .43)
            e["location"] = {"kind": spec["kind"], "x": round(x, 4), "y": round(y, 4)}
        checked = validate_event(e, c)
        checked.update(id=e["id"], deleted=False)
        events.append(checked)

    if sport == "football":
        shots = [(5, "A", "shot_off"), (8, "B", "shot_on"), (12, "A", "goal"),
                 (18, "A", "shot_on"), (22, "B", "goal"), (25, "A", "shot_blocked"),
                 (29, "B", "shot_off"), (33, "A", "shot_off"), (36, "A", "goal"),
                 (40, "B", "shot_blocked"), (43, "B", "shot_on"), (48, "A", "shot_on"),
                 (52, "B", "goal"), (57, "A", "shot_off"), (62, "B", "shot_off"),
                 (66, "A", "shot_blocked"), (70, "A", "goal"), (74, "B", "shot_on"),
                 (79, "A", "shot_on"), (83, "B", "shot_off"), (88, "A", "shot_off")]
        for minute, side, code in shots:
            period = 1 if minute < 45 else 2
            clock = (minute % 45)*60
            add(side, code, period, clock)
            if code == "goal":
                add(side, "assist", period, clock)
            if code == "shot_on":
                add("B" if side == "A" else "A", "save", period, clock)
            if minute % 2:
                add(side, "tackle", period, clock+5)
            if minute % 3 == 0:
                add(side, "interception", period, clock+8)
        for side in "AB":
            add(side, "foul", 1, 1200)
            add(side, "yellow", 2, 1000)
    else:
        codes = {"volleyball": ["attack", "attack", "attack", "block", "ace", "point"],
                 "badminton": ["smash", "smash", "net", "point", "ace"],
                 "tabletennis": ["attack", "attack", "point", "ace"],
                 "tennis": ["winner", "winner", "point", "ace"]}[sport]

        def point_for(winner, period):
            loser = "B" if winner == "A" else "A"
            if rng.random() < .19:
                error = rng.choice(["double_fault", "unforced_error", "unforced_error", "forced_error"]) if sport == "tennis" else "error"
                add(loser, error, period, located=len(events) % 3 == 0)
            else:
                add(winner, rng.choice(codes), period, located=len(events) % 3 == 0)
            if sport == "volleyball" and len(events) % 7 == 0:
                add(loser, "dig", period, located=False)
                add(loser, "attack_attempt", period, located=len(events) % 2 == 0)

        def sequence(x, y):
            winner = "A" if x > y else "B"
            entries = ["A"]*(x-int(winner == "A")) + ["B"]*(y-int(winner == "B"))
            rng.shuffle(entries)
            return entries + [winner]

        if sport == "tennis":
            # Keep the final two games together in a 7:5 set to avoid an earlier 6:4 finish.
            for period, (x, y) in enumerate([(6, 4), (4, 6), (7, 5)], 1):
                game_sequence = sequence(x, y) if max(x, y) <= 6 else []
                if max(x, y) == 7:
                    game_sequence = ["A"]*5+["B"]*5
                    rng.shuffle(game_sequence)
                    game_sequence += ["A", "A"]
                for winner in game_sequence:
                    # Each game is 4:2 points; the winning last point closes it.
                    for point_winner in sequence(4, 2) if winner == "A" else sequence(2, 4):
                        point_for(point_winner, period)
        else:
            sets = {"volleyball": [(25, 22), (23, 25), (15, 11)],
                    "badminton": [(21, 17), (18, 21), (21, 16)],
                    "tabletennis": [(11, 8), (8, 11), (11, 9), (11, 7)]}[sport]
            for period, (x, y) in enumerate(sets, 1):
                for winner in sequence(x, y):
                    point_for(winner, period)
    a = analyze(c, events)
    assert a["score"] == [3, 2] if sport == "football" else a["finished"], (sport, a)
    return c, events, a


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT/"output/sports-showcase")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    tasks, index = [], []
    for sport in SPORTS:
        c, events, report = make_sample(sport)
        data = {"config": c, "events": events, "report": report, "sample": True,
                "language": "zh", "visual_styles": {"style": "classic"},
                "logo_uri": (ROOT/"assets/brand/jett-symbol.svg").as_uri(),
                "match_name": c["name"], "teams": [{"球队名": t["name"]} for t in c["teams"].values()],
                "players": [{"球员名": p, "球队名": t["name"]} for t in c["teams"].values() for p in t["players"]]}
        atomic(output/(sport+"-sample.json"), data)
        html, image = output/(sport+"-report.html"), output/(sport+"-report.png")
        _write_template("sports_showcase.html", html, data)
        task = _task(html, image, 1200, 1800, 1.5)
        task["fit_selector"] = ".showcase"
        tasks.append(task)
        index.append({"sport": sport, "name": SPORTS[sport]["name"], "image": str(image),
                      "html": str(html), "score": report["display_score"],
                      "sets": report["completed_sets"], "events": len(events),
                      "located": report["spatial"]["coverage"]["located"]})
    _render_pngs(tasks)
    atomic(output/"index.json", index)
    print(json.dumps(index, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
