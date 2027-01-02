from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.stats_engine import MADE_INFOS, SCORING_EVENTS, StatsResult, event_points
from src.time_fields import parse_period_clock, row_game_clock, row_period
from src.time_mapping import (
    MAPPED_GAME_CLOCK,
    MAPPED_PERIOD_SECONDS,
    configured_period_lengths,
    row_mapped_absolute_seconds,
)
from src.utils import clean_text, ensure_dir, safe_filename
from src.utils import is_run_mode, match_mode
from src.localization import language, translate, LANGUAGE_CONFIG
from src.preferences import validate_charts, VISUAL_CATALOG


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = PROJECT_ROOT / "templates"
RENDER_SCRIPT = PROJECT_ROOT / "tools" / "render_images.js"
DEFAULT_TEAM_COLORS = ["#FF5A1F", "#3466D8", "#6B46C1", "#0F9F6E"]
RATE_ATTEMPT_FIELDS = {
    "投篮命中率": "投篮出手",
    "三分命中率": "3分出手",
    "罚球命中率": "罚球出手",
}


def generate_images(
    match_dir: Path,
    result: StatsResult,
    config: dict[str, Any],
    only_covers: bool = False,
    include_covers: bool = True,
) -> Path:
    from src.game_clock import enabled, apply_bindings
    if enabled(config):
        from dataclasses import replace
        result=replace(result,raw_events=apply_bindings(result.raw_events,config))
    images_dir = ensure_dir(match_dir / "output" / "images")
    html_dir = ensure_dir(images_dir / "_html")
    tasks: list[dict[str, Any]] = []

    shared = _shared_context(match_dir, result, config)
    include_covers = include_covers or only_covers
    cover_backgrounds = _highlight_cover_backgrounds(match_dir, result, config) if include_covers else {}

    if not only_covers:
        match_report_path = html_dir / "match_report.html"
        run_mode = is_run_mode(config)
        _write_template(
            "match_report.html",
            match_report_path,
            {
                **shared,
                "page_title": "球局总数据表" if run_mode else "全场战报图",
                "report_variant": "run" if run_mode else "full",
            },
        )
        tasks.append(
            _task(
                match_report_path,
                images_dir
                / ("run_report" if run_mode else "match_report")
                / ("球局总数据表.png" if run_mode else "双方球队数据表.png"),
                width=1920,
                height=_match_report_height(result) if run_mode else 1080,
                scale=2,
            )
        )

    for team in result.team_stats["球队名"].tolist():
        team_data = _team_context(team, result, config)
        _apply_player_positions(team_data["team_players"], match_dir, config)
        if not only_covers:
            team_report_path = html_dir / f"team_{safe_filename(team)}.html"
            _write_template(
                "team_report.html",
                team_report_path,
                {**shared, **team_data, "page_title": f"{team}_球队数据图"},
            )
            tasks.append(
                _task(
                    team_report_path,
                    images_dir / "team_reports" / f"{safe_filename(team)}_球队数据图.png",
                    width=1080,
                    height=1920,
                    scale=2,
                )
            )

        if include_covers:
            team_cover_path = html_dir / f"cover_team_{safe_filename(team)}.html"
            _write_template(
                "highlight_cover.html",
                team_cover_path,
                {
                    **shared,
                    **team_data,
                    "cover_type": "team",
                    "cover_kicker": "TEAM HIGHLIGHTS",
                    "cover_title": f"{team} 全队集锦",
                    "cover_subtitle": shared["scoreline"],
                    "cover_background_uri": cover_backgrounds.get(f"team::{team}", ""),
                    "page_title": f"{team}_全队集锦封面",
                },
            )
            tasks.append(
                _task(
                    team_cover_path,
                    images_dir / "highlight_covers" / f"{safe_filename(team)}_全队集锦封面.png",
                    width=1920,
                    height=1080,
                )
            )

    for _, row in result.player_stats.iterrows():
        player = str(row["球员名"])
        team = str(row["球队名"])
        player_data = _player_context(row, result, config)
        _apply_player_image_paths([player_data["player"]], match_dir, config)
        if not only_covers:
            player_card_path = html_dir / f"player_{safe_filename(team)}_{safe_filename(player)}.html"
            _write_template(
                "player_card.html",
                player_card_path,
                {**shared, **player_data, "page_title": f"{player}_个人数据卡"},
            )
            tasks.append(
                _task(
                    player_card_path,
                    images_dir
                    / "player_cards"
                    / safe_filename(team)
                    / f"{safe_filename(player)}_个人数据卡.png",
                    width=1080,
                    height=1350,
                )
            )

        if include_covers:
            player_cover_path = html_dir / f"cover_player_{safe_filename(team)}_{safe_filename(player)}.html"
            _write_template(
                "highlight_cover.html",
                player_cover_path,
                {
                    **shared,
                    **player_data,
                    "cover_type": "player",
                    "cover_kicker": "PLAYER HIGHLIGHTS",
                    "cover_title": f"{player} 个人集锦",
                    "cover_subtitle": team,
                    "cover_background_uri": cover_backgrounds.get(
                        f"player::{team}::{player}",
                        cover_backgrounds.get(f"team::{team}", ""),
                    ),
                    "page_title": f"{player}_个人集锦封面",
                },
            )
            tasks.append(
                _task(
                    player_cover_path,
                    images_dir
                    / "highlight_covers"
                    / safe_filename(team)
                    / f"{safe_filename(player)}_个人集锦封面.png",
                    width=1920,
                    height=1080,
                )
            )

    _render_pngs(tasks)
    return images_dir


def _shared_context(
    match_dir: Path, result: StatsResult, config: dict[str, Any]
) -> dict[str, Any]:
    brand = config.get("brand", {}) or {}
    overview = {
        str(row["项目"]): str(row["结果"]) for _, row in result.overview.iterrows()
    }
    teams = [
        _with_team_color_tokens(_format_team(row), config, index)
        for index, (_, row) in enumerate(result.team_stats.iterrows())
    ]
    players = _with_player_numbers(
        [_format_player(row) for _, row in result.player_stats.iterrows()],
        result.raw_events,
    )
    _apply_player_image_paths(players, match_dir, config)

    from src.player_rating import calculate, radar_for
    from src.team_branding import render_logos, read as read_branding
    document = read_branding(match_dir / "project.json", {})
    if not isinstance(document, dict): document = {}
    names = document.get("team_names", {})
    if not isinstance(names, dict): names = {}
    game_names = config.get("game", {}) or {}
    if not names:
        metadata = document.get("match_metadata", {}) or {}
        names = {k: str(game_names.get("team_"+k.lower()+"_name") or metadata.get("team"+k+"Name") or "Team "+k) for k in "ABCDEF"}
    # Match-local keys bind logos; current roster names never become an asset path.
    team_logos = render_logos(match_dir, names)
    rating_profiles = {}
    for player in players:
        key = str(player.get("球队名", "")) + "::" + str(player.get("球员名", ""))
        rating_profiles[key] = {"metrics": calculate(player, match_mode(config)),
                                "axes": radar_for(player, players, match_mode(config))}

    game = config.get("game", {}) or {}
    match_name = (
        clean_text(game.get("match_name", ""))
        or clean_text(game.get("name", ""))
        or clean_text(config.get("match_name", ""))
        or match_dir.name
    )
    logo_path = PROJECT_ROOT / "assets" / "brand" / "jett-symbol.svg"
    logo_svg_path = PROJECT_ROOT / "assets" / "brand" / "jett-symbol.svg"
    logo_glow_path = PROJECT_ROOT / "assets" / "brand" / "jett-logo-glow.png"
    return {
        "language": language(config),
        "team_branding": team_logos,
        "rating_profiles": rating_profiles,
        "visual_styles": validate_charts(json.loads(os.environ["JETT_VISUAL_STYLES"]) if os.environ.get("JETT_VISUAL_STYLES") else (config.get("output") or {}).get("visual_styles", {})),
        "brand": {
            "name": brand.get("name", "Jett"),
            "primary_color": brand.get("primary_color", "#ff7a00"),
            "theme": brand.get("theme", "dark"),
            "logo_uri": logo_path.as_uri() if logo_path.exists() else "",
            "logo_mark_uri": logo_path.as_uri() if logo_path.exists() else "",
            "logo_svg_uri": logo_svg_path.as_uri() if logo_svg_path.exists() else "",
            "logo_glow_uri": logo_glow_path.as_uri() if logo_glow_path.exists() else "",
        },
        "game_info": {
            "type": game.get("type", "FRIENDLY GAME"),
            "match_name": match_name,
            "date": game.get("date", datetime.now().strftime("%Y.%m.%d")),
            "time": game.get("time", ""),
            "duration": _game_duration_text(config),
            "duration_seconds": _game_duration_seconds(config),
            "venue": game.get("venue", "Unknown Court"),
        },
        "match_name": match_name,
        "match_mode": match_mode(config),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "overview": overview,
        "teams": teams,
        "players": players,
        "scoreline": overview.get("最终比分", ""),
        "leaders": [
            {"label": "MVP", "value": overview.get("MVP", "")},
            {"label": "得分王", "value": overview.get("得分王", "")},
            {"label": "篮板王", "value": overview.get("篮板王", "")},
            {"label": "助攻王", "value": overview.get("助攻王", "")},
            {"label": "抢断王", "value": overview.get("抢断王", "")},
            {"label": "盖帽王", "value": overview.get("盖帽王", "")},
        ],
        "team_comparison": _team_comparison(result.team_stats),
        "quarter_scores": _quarter_scores(result, config),
        "score_timeline": _score_timeline(result, config),
        "top_players": players[:8],
    }


def _game_duration_seconds(config: dict[str, Any]) -> float:
    return sum(configured_period_lengths(config).values())


def _match_report_height(result: StatsResult) -> int:
    if result.team_stats.empty:
        return 1080
    max_players = max(
        (
            len(result.player_stats[result.player_stats["球队名"] == str(team)])
            for team in result.team_stats["球队名"].tolist()
        ),
        default=0,
    )
    team_count = len(result.team_stats)
    return max(1080, 340 + team_count * (128 + max_players * 42))


def _game_duration_text(config: dict[str, Any]) -> str:
    seconds = int(round(_game_duration_seconds(config)))
    if seconds <= 0:
        return ""
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes}:{remainder:02d}"


def _team_context(team: str, result: StatsResult, config: dict[str, Any]) -> dict[str, Any]:
    team_row = result.team_stats[result.team_stats["球队名"] == team].iloc[0]
    opponent_rows = result.team_stats[result.team_stats["球队名"] != team]
    opponent_team = (
        _with_team_color_tokens(_format_team(opponent_rows.iloc[0]), config, 1)
        if not opponent_rows.empty
        else {}
    )
    players = result.player_stats[result.player_stats["球队名"] == team].copy()
    players = players.sort_values(
        by=["得分", "MVP Score", "效率值", "篮板", "助攻"],
        ascending=[False, False, False, False, False],
    )

    return {
        "team": _with_team_color_tokens(_format_team(team_row), config, 0),
        "opponent_team": opponent_team,
        "team_players": _with_player_numbers(
            [_format_player(row) for _, row in players.iterrows()],
            result.raw_events,
        ),
        "team_shots": _team_shots(team, result.raw_events, config),
        "team_leaders": [
            _leader_card(players, "得分", "得分王"),
            _leader_card(players, "篮板", "篮板王"),
            _leader_card(players, "助攻", "助攻王"),
            _leader_card(players, "MVP Score", "本队 MVP"),
        ],
    }


def _player_context(row: pd.Series, result: StatsResult | None = None,
                    config: dict[str, Any] | None = None) -> dict[str, Any]:
    player = _format_player(row)
    if result:
        player = _with_player_numbers([player], result.raw_events)[0]
    player["投篮点位"] = _player_shots(player, result.raw_events, config) if result else []
    return {
        "player": player,
        "player_metrics": [
            {"label": "得分", "value": player["得分"]},
            {"label": "篮板", "value": player["篮板"]},
            {"label": "助攻", "value": player["助攻"]},
            {"label": "抢断", "value": player["抢断"]},
            {"label": "盖帽", "value": player["盖帽"]},
            {"label": "失误", "value": player["失误"]},
            {"label": "投篮", "value": player["投篮命中率文本"]},
            {"label": "三分", "value": player["三分命中率文本"]},
            {"label": "罚球", "value": player["罚球命中率文本"]},
        ],
    }


def _highlight_cover_backgrounds(
    match_dir: Path, result: StatsResult, config: dict[str, Any]
) -> dict[str, str]:
    """Extract one real video frame per cover so intros reflect the actual match."""
    if result.raw_events.empty:
        return {}

    try:
        from src.video_generator import (
            DEFAULT_CONTINUOUS_WINDOW,
            DEFAULT_POST_ROLL,
            DEFAULT_PRE_ROLL,
            DEFAULT_SOLO_SCORE_PRE_ROLL_EXTRA,
            _assign_group_times,
            _build_clip_groups,
            _clip_events,
            _group_has_player,
            _group_has_team,
            _find_binary,
            _probe_duration,
        )
    except Exception:
        return {}

    try:
        ffmpeg = _find_binary("ffmpeg")
        ffprobe = _find_binary("ffprobe")
    except Exception:
        return {}

    video_config = config.get("video", {}) or {}
    pre_roll = float(video_config.get("pre_roll_seconds", DEFAULT_PRE_ROLL))
    post_roll = float(video_config.get("post_roll_seconds", DEFAULT_POST_ROLL))
    continuous_window = float(
        video_config.get("continuous_window_seconds", DEFAULT_CONTINUOUS_WINDOW)
    )
    solo_score_pre_roll_extra = float(
        video_config.get(
            "solo_score_pre_roll_extra_seconds",
            video_config.get(
                "isolation_score_pre_roll_extra_seconds",
                DEFAULT_SOLO_SCORE_PRE_ROLL_EXTRA,
            ),
        )
    )

    try:
        clip_events = _clip_events(match_dir, result.raw_events, config)
        highlight_events = [event for event in clip_events if event.category == "highlight"]
        if not highlight_events:
            return {}
        groups = _build_clip_groups(
            highlight_events,
            continuous_window,
            pre_roll,
            post_roll,
            solo_score_pre_roll_extra=solo_score_pre_roll_extra,
        )
        max_clips = int(video_config.get("max_clips", 0))
        if max_clips > 0:
            groups = groups[:max_clips]
    except Exception:
        return {}

    durations: dict[Path, float] = {}
    for group in groups:
        if group.source_video in durations:
            continue
        try:
            durations[group.source_video] = _probe_duration(ffprobe, group.source_video)
        except Exception:
            continue
    groups = [group for group in groups if group.source_video in durations]
    if not groups:
        return {}

    try:
        _assign_group_times(groups, durations, pre_roll, post_roll)
    except Exception:
        pass
    groups = sorted(groups, key=lambda group: (group.clip_start, group.source_video.name))

    backgrounds: dict[str, str] = {}
    for team in result.team_stats["球队名"].astype(str).tolist():
        group = next((item for item in groups if _group_has_team(item, team)), None)
        if group:
            uri = _extract_highlight_background_frame(
                ffmpeg, match_dir, group.source_video, group.clip_start, f"team_{team}"
            )
            if uri:
                backgrounds[f"team::{team}"] = uri

    for _, row in result.player_stats.iterrows():
        team = str(row["球队名"])
        player = str(row["球员名"])
        group = next(
            (item for item in groups if _group_has_player(item, team, player)),
            None,
        )
        if group:
            uri = _extract_highlight_background_frame(
                ffmpeg,
                match_dir,
                group.source_video,
                group.clip_start,
                f"player_{team}_{player}",
            )
            if uri:
                backgrounds[f"player::{team}::{player}"] = uri
    return backgrounds


def _extract_highlight_background_frame(
    ffmpeg: Path, match_dir: Path, source_video: Path, seconds: float, name: str
) -> str:
    output_dir = ensure_dir(match_dir / "output" / "images" / "_cover_frames")
    output_path = output_dir / f"{safe_filename(name)}.jpg"
    command = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{max(0.0, float(seconds)):.3f}",
        "-i",
        str(source_video),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        "-update",
        "1",
        str(output_path),
    ]
    try:
        subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception:
        return ""
    return output_path.resolve().as_uri() if output_path.exists() else ""


SHOT_X_COLUMNS = ["ShotX", "shot_x", "X", "x", "坐标X", "投篮X", "投篮点X"]
SHOT_Y_COLUMNS = ["ShotY", "shot_y", "Y", "y", "坐标Y", "投篮Y", "投篮点Y"]
NUMBER_COLUMNS = [
    "号码",
    "球衣号码",
    "Number",
    "No",
    "NO",
    "No.",
    "Jersey",
    "JerseyNo",
    "jersey_number",
    "player_number",
]


def _with_player_numbers(
    players: list[dict[str, Any]], events: pd.DataFrame
) -> list[dict[str, Any]]:
    number_map = _player_number_map(events)
    for player in players:
        if clean_text(player.get("号码", "")):
            continue
        key = (clean_text(player.get("球队名", "")), clean_text(player.get("球员名", "")))
        number = number_map.get(key)
        if number:
            player["号码"] = number
    return players


def _apply_player_positions(players, match_dir, config):
    from src.project_roster import load_project_roster
    from src.player_positions import label
    roster, _ = load_project_roster(match_dir, config)
    positions = {(p['team'], p['name']): p.get('position', '') for p in roster}
    for player in players:
        team, name = clean_text(player.get('球队名')), clean_text(player.get('球员名'))
        value = positions.get((team, name), _player_position(config, team, name))
        player['player_position'] = label('basketball', value)


def _apply_player_image_paths(
    players: list[dict[str, Any]], match_dir: Path, config: dict[str, Any]
) -> None:
    _apply_player_positions(players, match_dir, config)
    for player in players:
        team = clean_text(player.get("球队名", ""))
        name = clean_text(player.get("球员名", ""))
        player_id = _player_asset_id(team, name)
        number = clean_text(player.get("号码", ""))
        avatar_path = _configured_player_avatar(config, team, name)
        if not avatar_path:
            avatar_path = f"/assets/players/{player_id}.png"
        fallback_path = "/assets/players/default_player_silhouette.png"
        image = _player_asset_uri(match_dir, avatar_path)
        if not image:
            pooled_avatar = _default_player_avatar(match_dir, config, team, name)
            if pooled_avatar:
                avatar_path = pooled_avatar
                image = _player_asset_uri(match_dir, avatar_path)
        fallback_image = _player_asset_uri(match_dir, fallback_path)

        player["player_id"] = player_id
        player["player_avatar"] = avatar_path
        player["player_avatar_fallback"] = fallback_path
        player["player_number"] = number
        player["player_team_color"] = _player_team_color(config, team)

        if image:
            player["player_avatar_uri"] = image
            player["人物图片"] = image
        if fallback_image:
            player["player_avatar_fallback_uri"] = fallback_image


def _player_asset_id(team: str, player: str) -> str:
    return safe_filename(f"{team}_{player}") or safe_filename(player) or "player"


def _configured_player_avatar(config: dict[str, Any], team: str, player: str) -> str:
    assets = config.get("assets", {}) or {}
    avatars = (
        config.get("player_avatars", {})
        or config.get("player_images", {})
        or assets.get("player_avatars", {})
        or assets.get("player_images", {})
        or config.get("人物图片", {})
        or {}
    )
    if not isinstance(avatars, dict):
        return ""
    for key in (f"{team}:{player}", f"{team}/{player}", player):
        if avatars.get(key):
            return str(avatars[key])
    return ""


def _default_player_avatar(
    match_dir: Path, config: dict[str, Any], team: str, player: str
) -> str:
    for fixed_default in (
        "/assets/players/default_player_original.png",
        "/assets/players/default_player.png",
    ):
        if _player_asset_uri(match_dir, fixed_default):
            return fixed_default

    configured = _configured_player_avatar_pool(config)
    if configured:
        return configured[_stable_index(f"{team}:{player}", len(configured))]

    candidates: list[Path] = []
    for base in (
        match_dir / "assets" / "players" / "default_pool",
        PROJECT_ROOT / "assets" / "players" / "default_pool",
        PROJECT_ROOT.parent / "assets" / "players" / "default_pool",
    ):
        if base.exists():
            candidates.extend(
                sorted(
                    path
                    for path in base.iterdir()
                    if path.suffix.lower() in {".png", ".webp", ".jpg", ".jpeg"}
                )
            )
    if not candidates:
        return ""
    return str(candidates[_stable_index(f"{team}:{player}", len(candidates))])


def _configured_player_avatar_pool(config: dict[str, Any]) -> list[str]:
    assets = config.get("assets", {}) or {}
    raw_pool = (
        config.get("player_avatar_pool")
        or config.get("default_player_avatars")
        or assets.get("player_avatar_pool")
        or assets.get("default_player_avatars")
        or []
    )
    if isinstance(raw_pool, str):
        raw_pool = [raw_pool]
    if not isinstance(raw_pool, list):
        return []
    return [str(item) for item in raw_pool if clean_text(item)]


def _stable_index(text: str, size: int) -> int:
    if size <= 0:
        return 0
    total = sum((index + 1) * ord(char) for index, char in enumerate(text))
    return total % size


def _player_position(config: dict[str, Any], team: str, player: str) -> str:
    assets = config.get("assets", {}) or {}
    positions = config.get("player_positions", {}) or assets.get("player_positions", {}) or {}
    if not isinstance(positions, dict):
        return ""
    for key in (f"{team}:{player}", f"{team}/{player}", player):
        if positions.get(key):
            return clean_text(positions[key])
    return ""


def _player_team_color(config: dict[str, Any], team: str) -> str:
    return _team_color_tokens(config, team, 0)["color"]


def _player_asset_uri(match_dir: Path, raw_path: str) -> str:
    if not raw_path:
        return ""
    if raw_path.startswith(("http://", "https://", "file://")):
        return raw_path

    candidates: list[Path] = []
    raw = Path(raw_path).expanduser()
    if raw.is_absolute() and not str(raw_path).startswith("/assets/"):
        candidates.append(raw)
    else:
        relative = str(raw_path).lstrip("/")
        candidates.extend(
            [
                match_dir / relative,
                PROJECT_ROOT / relative,
                PROJECT_ROOT.parent / relative,
            ]
        )
        if relative.endswith(".png"):
            webp = relative[:-4] + ".webp"
            candidates.extend(
                [match_dir / webp, PROJECT_ROOT / webp, PROJECT_ROOT.parent / webp]
            )
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate.exists():
            return candidate.as_uri()
    return ""


def _player_image_uri(
    match_dir: Path, config: dict[str, Any], team: str, player: str
) -> str:
    avatar = _configured_player_avatar(config, team, player)
    return _player_asset_uri(match_dir, avatar)


def _player_number_map(events: pd.DataFrame) -> dict[tuple[str, str], str]:
    numbers: dict[tuple[str, str], str] = {}
    if events.empty:
        return numbers

    for _, row in events.iterrows():
        team = clean_text(row.get("Team", ""))
        player = clean_text(row.get("Player", ""))
        if not team or not player:
            continue
        number = _row_number(row)
        if number and (team, player) not in numbers:
            numbers[(team, player)] = number
    return numbers


def _row_number(row: pd.Series) -> str:
    for column in NUMBER_COLUMNS:
        if column not in row.index:
            continue
        number = clean_text(row.get(column, ""))
        if number:
            return number
    return ""


def _player_shots(player: dict[str, Any], events: pd.DataFrame,
                  config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    player_name = str(player.get("球员名", ""))
    team_name = str(player.get("球队名", ""))
    return [{key: value for key, value in shot.items() if key != "player"}
            for shot in _team_shots(team_name, events, config, player_name=player_name)]


def _team_shots(team: str, events: pd.DataFrame, config: dict[str, Any] | None = None,
                *, player_name: str | None = None) -> list[dict[str, Any]]:
    if events.empty:
        return []

    team_name = clean_text(team)
    count_assisted = ((config or {}).get("rules") or {}).get("assist_counts_field_goal", True)
    shots: list[dict[str, Any]] = []
    for _, row in events.iterrows():
        event = clean_text(row.get("Event", ""))
        info = clean_text(row.get("Info", ""))
        event_team = clean_text(row.get("Team", ""))
        if event_team != team_name:
            continue

        shot_type = ""
        made = False
        player = clean_text(row.get("Player", ""))
        if event in {"2分球出手", "3分球出手"}:
            shot_type = "3PT" if event == "3分球出手" else "2PT"
            made = info in MADE_INFOS
        elif event == "助攻" and count_assisted and info in {"2分", "3分"}:
            shot_type = "3PT" if info == "3分" else "2PT"
            made = True
            player = clean_text(row.get("Object", ""))
        else:
            continue
        if not player or (player_name is not None and player != player_name):
            continue

        x, y = _shot_coordinates(row)
        if x is None or y is None:
            continue

        shots.append(
            {
                "x": x,
                "y": y,
                "made": made,
                "type": shot_type,
                "player": player,
                "time": row_game_clock(row),
            }
        )
    return shots


def _shot_coordinates(row: pd.Series) -> tuple[float | None, float | None]:
    x = _shot_coordinate(row, SHOT_X_COLUMNS)
    y = _shot_coordinate(row, SHOT_Y_COLUMNS)
    if x is not None and y is not None:
        return x, y

    description = clean_text(row.get("Description", ""))
    match = re.search(
        r"(?:投篮点|投篮坐标|shot\s*(?:point|coordinate)?)\s*[:：]?\s*"
        r"[（(]?\s*(-?[\d.]+)\s*[,，]\s*(-?[\d.]+)",
        description,
        flags=re.IGNORECASE,
    )
    if not match:
        return x, y
    # The recorder writes percentages, including points within 1% of an edge.
    # Only legacy explicit ShotX/ShotY columns may store normalized fractions.
    try:
        x, y = map(float, match.groups())
    except ValueError:
        return None, None
    return (x, y) if 0 <= x <= 100 and 0 <= y <= 100 else (None, None)


def _shot_coordinate(row: pd.Series, candidates: list[str]) -> float | None:
    for column in candidates:
        if column not in row.index:
            continue
        raw = clean_text(row.get(column, ""))
        if not raw:
            continue
        value = _normalize_shot_coordinate(raw)
        if value is not None:
            return value
    return None


def _normalize_shot_coordinate(raw: Any) -> float | None:
    try:
        value = float(clean_text(raw).replace("%", ""))
    except ValueError:
        return None
    if 0 <= value <= 1 and "%" not in clean_text(raw):
        value *= 100
    return value if 0 <= value <= 100 else None


def _leader_card(players: pd.DataFrame, column: str, label: str) -> dict[str, Any]:
    if players.empty or column not in players.columns:
        return {"label": label, "name": "", "value": ""}
    tie_columns = [column]
    for candidate in ["MVP Score", "效率值", "得分"]:
        if candidate in players.columns and candidate not in tie_columns:
            tie_columns.append(candidate)
    top = players.sort_values(by=tie_columns, ascending=[False] * len(tie_columns)).iloc[0]
    value = top[column]
    if column.endswith("率"):
        value_text = _pct(value)
    elif column == "MVP Score":
        value_text = f"{float(value):.1f}"
    elif isinstance(value, float) and not value.is_integer():
        value_text = f"{value:.1f}"
    else:
        value_text = str(int(value))
    return {"label": label, "name": str(top["球员名"]), "value": value_text}


def _team_comparison(team_stats: pd.DataFrame) -> list[dict[str, Any]]:
    metrics = [
        "得分",
        "篮板",
        "助攻",
        "抢断",
        "盖帽",
        "失误",
        "犯规",
        "投篮命中率",
        "三分命中率",
        "罚球命中率",
    ]
    rows: list[dict[str, Any]] = []
    for metric in metrics:
        values = []
        for _, team in team_stats.iterrows():
            raw_value = team[metric]
            values.append(
                {
                    "team": str(team["球队名"]),
                    "raw": float(raw_value),
                    "text": _pct(raw_value) if metric.endswith("率") else str(int(raw_value)),
                }
            )
        max_value = max([item["raw"] for item in values], default=0)
        for item in values:
            item["bar"] = 0 if max_value == 0 else max(8, round(item["raw"] / max_value * 100))
        rows.append({"metric": metric, "values": values})
    return rows


def _quarter_scores(result: StatsResult, config: dict[str, Any]) -> list[dict[str, Any]]:
    periods = [str(p) for p in sorted(configured_period_lengths(config))] or ["1", "2", "3", "4"]

    teams = [str(row["球队名"]) for _, row in result.team_stats.iterrows()]
    scores: dict[str, dict[str, int]] = {
        team: {period: 0 for period in periods} for team in teams
    }

    for _, row in result.raw_events.iterrows():
        team = clean_text(row.get("Team", ""))
        if team not in scores:
            continue
        period = _event_period(row)
        if period not in scores[team]:
            scores[team][period] = 0
            if period not in periods:
                periods.append(period)
        scores[team][period] += event_points(row)

    return [
        {
            "team": team,
            "periods": [{"period": period, "score": scores[team].get(period, 0)} for period in periods],
            "total": int(sum(scores[team].values())),
        }
        for team in teams
    ]


def _score_timeline(result: StatsResult, config: dict[str, Any]) -> dict[str, Any]:
    teams = [str(row["球队名"]) for _, row in result.team_stats.iterrows()]
    sequence_axis = _timeline_sequence_axis(result, config)
    period_lengths = _timeline_period_lengths(result, config, sequence_axis)
    period_offsets = _timeline_period_offsets(period_lengths)
    scores = {team: 0 for team in teams}
    points: list[dict[str, Any]] = [
        {
            "index": 0,
            "team": "",
            "period": "1",
            "time": "",
            "period_label": _period_label(1),
            "period_elapsed_seconds": 0,
            "absolute_seconds": 0,
            "event_points": 0,
            "leader": "",
            "margin": 0,
            "label": "TIP",
            "scores": scores.copy(),
        }
    ]

    scoring_index = 0
    scoring_events: list[dict[str, Any]] = []
    for _, row in result.raw_events.iterrows():
        team = clean_text(row.get("Team", ""))
        points_scored = event_points(row)
        if team not in scores or points_scored <= 0:
            continue
        timing = _timeline_event_time(row, period_lengths, period_offsets, config, sequence_axis)
        if timing is None:
            timing = {
                "period": row_period(row) or 1,
                "period_elapsed_seconds": float(scoring_index),
                "absolute_seconds": float(scoring_index),
                "time": row_game_clock(row),
            }
        scoring_events.append(
            {
                "source_row_index": int(row.get("source_row_index", scoring_index + 1) or 0),
                "team": team,
                "event_points": points_scored,
                **timing,
            }
        )

    scoring_events.sort(
        key=lambda item: (
            float(item.get("absolute_seconds", 0)),
            int(item.get("source_row_index", 0)),
        )
    )

    lead_changes: list[dict[str, Any]] = []
    ties: list[dict[str, Any]] = []
    max_margin: dict[str, Any] | None = None
    last_non_tie_leader = _score_leader(scores)

    for event in scoring_events:
        scoring_index += 1
        previous_leader = _score_leader(scores)
        team = str(event["team"])
        points_scored = int(event["event_points"])
        scores[team] += points_scored
        current_leader = _score_leader(scores)
        current_margin = _score_margin(scores)
        period = int(event.get("period") or 1)
        point = {
            "index": scoring_index,
            "team": team,
            "period": str(period),
            "period_label": _period_label(period),
            "period_elapsed_seconds": float(event.get("period_elapsed_seconds", 0)),
            "absolute_seconds": float(event.get("absolute_seconds", scoring_index)),
            "time": _clean_clock_label(event.get("time", "")),
            "event_points": points_scored,
            "leader": current_leader,
            "margin": current_margin,
            "label": _event_time_label(period, event.get("time", "")),
            "scores": scores.copy(),
        }
        if current_leader and last_non_tie_leader and current_leader != last_non_tie_leader:
            marker = {**point, "kind": "lead_change", "title": "反超"}
            lead_changes.append(marker)
        if current_leader:
            last_non_tie_leader = current_leader
        if not current_leader and previous_leader:
            ties.append({**point, "kind": "tie", "title": "追平"})
        if current_margin > 0 and (
            max_margin is None or current_margin > int(max_margin.get("margin", 0))
        ):
            max_margin = {**point, "kind": "max_margin", "title": "最大分差"}
        points.append(point)

    total_seconds = _timeline_total_seconds(period_lengths, points)
    final_scores = {
        str(row["球队名"]): int(row["得分"]) for _, row in result.team_stats.iterrows()
    }
    if len(points) == 1:
        total_seconds = max(total_seconds, 1)
        points.append(
            {
                "index": 1,
                "team": "",
                "period": str(max(period_lengths) if period_lengths else 1),
                "period_label": "FINAL",
                "period_elapsed_seconds": 0,
                "absolute_seconds": total_seconds,
                "time": "",
                "event_points": 0,
                "leader": _score_leader(final_scores),
                "margin": _score_margin(final_scores),
                "label": "FINAL",
                "scores": final_scores.copy(),
            }
        )

    lead_durations = {} if sequence_axis else _lead_durations(points, teams, total_seconds)
    periods = _timeline_periods(period_lengths, total_seconds)

    return {
        "teams": teams,
        "points": points,
        "periods": periods,
        "total_seconds": total_seconds,
        "sequence_axis": sequence_axis,
        "final_scores": final_scores,
        "max_margin": max_margin,
        "lead_changes": lead_changes[:5],
        "ties": ties[:5],
        "lead_durations": lead_durations,
        "lead_change_count": len(lead_changes),
    }


def _timeline_sequence_axis(result: StatsResult, config: dict[str, Any]) -> bool:
    """Do not mix seconds and row indices while a period is still being recorded."""
    from src.game_clock import automatic, enabled
    if not enabled(config):
        return False
    return not automatic(config) or any(
        row.get("Event") in SCORING_EVENTS and row_mapped_absolute_seconds(row) is None
        for _, row in result.raw_events.iterrows()
    )


def _timeline_period_lengths(
    result: StatsResult, config: dict[str, Any], sequence_axis: bool
) -> dict[int, float]:
    from src.game_clock import automatic
    if sequence_axis:
        periods=set(configured_period_lengths(config))|{row_period(row) for _,row in result.raw_events.iterrows()}
        return {p:float(sum(row_period(row)==p for _,row in result.raw_events.iterrows())+1) for p in sorted(v for v in periods if v)}
    if automatic(config):return configured_period_lengths(config)
    configured = configured_period_lengths(config)
    lengths: dict[int, float] = {int(period): float(seconds) for period, seconds in configured.items()}
    clock_mode = clean_text((config.get("game", {}) or {}).get("clock_mode", "countup")).lower()
    max_elapsed: dict[int, float] = {}

    for _, row in result.raw_events.iterrows():
        period = row_period(row)
        if period is None:
            continue
        mapped_period = _float_text(row.get(MAPPED_PERIOD_SECONDS, ""))
        if mapped_period is not None:
            max_elapsed[period] = max(max_elapsed.get(period, 0.0), mapped_period)
            continue
        parsed = parse_period_clock(row_game_clock(row), period)
        if parsed is None:
            continue
        parsed_period, minute, second = parsed
        clock_seconds = minute * 60 + second
        if clock_mode == "countdown" and parsed_period in lengths:
            elapsed = max(0.0, lengths[parsed_period] - clock_seconds)
        else:
            elapsed = float(clock_seconds)
        max_elapsed[parsed_period] = max(max_elapsed.get(parsed_period, 0.0), elapsed)

    for period, elapsed in max_elapsed.items():
        lengths[period] = max(lengths.get(period, 0.0), elapsed, 1.0)

    if not lengths:
        periods = sorted({row_period(row) or 1 for _, row in result.raw_events.iterrows()})
        lengths = {period: 600.0 for period in periods or [1]}

    return dict(sorted(lengths.items()))


def _timeline_period_offsets(period_lengths: dict[int, float]) -> dict[int, float]:
    offsets: dict[int, float] = {}
    cursor = 0.0
    for period in sorted(period_lengths):
        offsets[period] = cursor
        cursor += period_lengths[period]
    return offsets


def _timeline_event_time(
    row: pd.Series,
    period_lengths: dict[int, float],
    period_offsets: dict[int, float],
    config: dict[str, Any],
    sequence_axis: bool,
) -> dict[str, Any] | None:
    period = row_period(row)
    if period is None:
        return None

    if sequence_axis:
        from src.game_clock import binding
        item=binding(row,config)
        elapsed=row.get('_clock_order_period_position')
        if pd.isna(elapsed):return None
        verified=item and item.get('verified') and item.get('elapsed') is not None
        clock=(str(int(item['elapsed'])//60)+':'+str(int(item['elapsed'])%60).zfill(2)) if verified else '未校准'
        return {'period':period,'period_elapsed_seconds':float(elapsed),'absolute_seconds':period_offsets.get(period,0)+float(elapsed),'time':f'第{period}节 已用{clock}' if verified else f'第{period}节 录像位置（比赛时钟未校准）'}
    mapped_absolute = row_mapped_absolute_seconds(row)
    mapped_period = _float_text(row.get(MAPPED_PERIOD_SECONDS, ""))
    if mapped_absolute is not None:
        period_elapsed = mapped_period
        if period_elapsed is None:
            period_elapsed = max(0.0, mapped_absolute - period_offsets.get(period, 0.0))
        return {
            "period": period,
            "period_elapsed_seconds": period_elapsed,
            "absolute_seconds": mapped_absolute,
            "time": clean_text(row.get(MAPPED_GAME_CLOCK, "")) or row_game_clock(row),
        }

    parsed = parse_period_clock(row_game_clock(row), period)
    if parsed is None:
        return None

    parsed_period, minute, second = parsed
    clock_seconds = minute * 60 + second
    clock_mode = clean_text((config.get("game", {}) or {}).get("clock_mode", "countup")).lower()
    period_length = period_lengths.get(parsed_period, max(clock_seconds, 1))
    if clock_mode == "countdown":
        period_elapsed = max(0.0, period_length - clock_seconds)
    else:
        period_elapsed = float(clock_seconds)
    return {
        "period": parsed_period,
        "period_elapsed_seconds": period_elapsed,
        "absolute_seconds": period_offsets.get(parsed_period, 0.0) + period_elapsed,
        "time": row_game_clock(row),
    }


def _timeline_total_seconds(period_lengths: dict[int, float], points: list[dict[str, Any]]) -> float:
    configured_total = sum(period_lengths.values())
    last_point = max((float(point.get("absolute_seconds", 0)) for point in points), default=0.0)
    return max(configured_total, last_point, 1.0)


def _timeline_periods(period_lengths: dict[int, float], total_seconds: float) -> list[dict[str, Any]]:
    periods: list[dict[str, Any]] = []
    cursor = 0.0
    for period, duration in sorted(period_lengths.items()):
        end_seconds = min(total_seconds, cursor + duration)
        periods.append(
            {
                "period": str(period),
                "label": _period_label(period),
                "start_seconds": cursor,
                "end_seconds": end_seconds,
                "duration_seconds": duration,
            }
        )
        cursor += duration
    return periods


def _lead_durations(
    points: list[dict[str, Any]], teams: list[str], total_seconds: float
) -> dict[str, float]:
    durations = {team: 0.0 for team in teams}
    ordered = sorted(points, key=lambda point: float(point.get("absolute_seconds", 0)))
    for current, nxt in zip(ordered, ordered[1:] + [{**ordered[-1], "absolute_seconds": total_seconds}]):
        leader = clean_text(current.get("leader", ""))
        if leader not in durations:
            continue
        start = float(current.get("absolute_seconds", 0))
        end = float(nxt.get("absolute_seconds", total_seconds))
        durations[leader] += max(0.0, end - start)
    return durations


def _score_leader(scores: dict[str, int]) -> str:
    if len(scores) < 2:
        return ""
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return ranked[0][0] if ranked[0][1] > ranked[1][1] else ""


def _score_margin(scores: dict[str, int]) -> int:
    if len(scores) < 2:
        return 0
    values = sorted(scores.values(), reverse=True)
    return int(values[0] - values[1])


def _period_label(period: int) -> str:
    if period <= 4:
        return f"Q{period}"
    return "OT" if period == 5 else f"OT{period - 4}"


def _event_time_label(period: int, time_value: Any) -> str:
    time_text = _clean_clock_label(time_value)
    return f"{_period_label(period)} {time_text}".strip()


def _clean_clock_label(value: Any) -> str:
    parsed = parse_period_clock(value)
    if parsed:
        _, minute, second = parsed
        return f"{minute:02d}:{second:02d}"
    text = clean_text(value)
    parts = [part.strip() for part in text.replace("：", ":").split(":")]
    if len(parts) >= 2 and parts[-2].isdigit() and parts[-1].isdigit():
        return f"{int(parts[-2]):02d}:{int(parts[-1]):02d}"
    return text


def _float_text(value: Any) -> float | None:
    try:
        text = clean_text(value)
        return float(text) if text else None
    except (TypeError, ValueError):
        return None


def _event_period(row: pd.Series) -> str:
    period = row_period(row)
    return str(period) if period is not None else "1"


def _format_team(row: pd.Series) -> dict[str, Any]:
    team = _series_to_dict(row)
    for field in ["投篮命中率", "三分命中率", "罚球命中率"]:
        team[f"{field}文本"] = _rate_text(team, field)
    return team


def _with_team_color_tokens(
    team: dict[str, Any], config: dict[str, Any], index: int
) -> dict[str, Any]:
    name = clean_text(team.get("球队名", ""))
    tokens = _team_color_tokens(config, name, index)
    return {**team, **tokens}


def _team_color_tokens(config: dict[str, Any], team: str, index: int) -> dict[str, str]:
    raw = _configured_team_color(config, team)
    fallback = DEFAULT_TEAM_COLORS[index % len(DEFAULT_TEAM_COLORS)]
    if isinstance(raw, dict):
        color = _normalize_hex(raw.get("color")) or fallback
        return {
            "color": color,
            "darkColor": _normalize_hex(raw.get("darkColor")) or _mix_hex(color, "#000000", 0.18),
            "softColor": _normalize_hex(raw.get("softColor")) or _mix_hex(color, "#FFFFFF", 0.90),
            "borderColor": _normalize_hex(raw.get("borderColor")) or _mix_hex(color, "#FFFFFF", 0.62),
        }
    color = _normalize_hex(raw) or fallback
    return {
        "color": color,
        "darkColor": _mix_hex(color, "#000000", 0.18),
        "softColor": _mix_hex(color, "#FFFFFF", 0.90),
        "borderColor": _mix_hex(color, "#FFFFFF", 0.62),
    }


def _configured_team_color(config: dict[str, Any], team: str) -> Any:
    assets = config.get("assets", {}) or {}
    for source in (
        config.get("team_color_tokens", {}),
        assets.get("team_color_tokens", {}),
        config.get("team_colors", {}),
        assets.get("team_colors", {}),
    ):
        if isinstance(source, dict) and source.get(team):
            return source.get(team)
    for item in config.get("teams", []) or []:
        if not isinstance(item, dict):
            continue
        item_name = clean_text(
            item.get("name")
            or item.get("team")
            or item.get("球队名")
            or item.get("球队")
        )
        if item_name == team:
            return item
    return ""


def _normalize_hex(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    if not text.startswith("#"):
        text = f"#{text}"
    if len(text) == 4:
        text = "#" + "".join(char * 2 for char in text[1:])
    if len(text) != 7:
        return ""
    try:
        int(text[1:], 16)
    except ValueError:
        return ""
    return text.upper()


def _mix_hex(color: str, target: str, amount: float) -> str:
    src = _hex_to_rgb(color)
    dst = _hex_to_rgb(target)
    ratio = max(0.0, min(1.0, amount))
    mixed = tuple(round(src[i] * (1 - ratio) + dst[i] * ratio) for i in range(3))
    return f"#{mixed[0]:02X}{mixed[1]:02X}{mixed[2]:02X}"


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    text = _normalize_hex(color) or "#000000"
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def _format_player(row: pd.Series) -> dict[str, Any]:
    player = _series_to_dict(row)
    for field in ["投篮命中率", "三分命中率", "罚球命中率"]:
        player[f"{field}文本"] = _rate_text(player, field)
    player["标签列表"] = [
        tag for tag in str(player.get("本场标签", "")).split("、") if tag
    ]
    return player


def _series_to_dict(row: pd.Series) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key, value in row.to_dict().items():
        if pd.isna(value):
            data[key] = ""
        elif hasattr(value, "item"):
            data[key] = value.item()
        else:
            data[key] = value
    return data


def _pct(value: Any) -> str:
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return "0.0%"


def _rate_text(row: dict[str, Any], field: str) -> str:
    attempt_field = RATE_ATTEMPT_FIELDS.get(field, "")
    try:
        attempts = float(row.get(attempt_field, 0)) if attempt_field else 1.0
    except (TypeError, ValueError):
        attempts = 0.0
    if attempts <= 0:
        return "/"
    return _pct(row.get(field, 0))


def _write_template(template_name: str, output_path: Path, data: dict[str, Any]) -> None:
    lang = data.get("language", "zh")
    data = {**data, "report_localization": {
        "formats": LANGUAGE_CONFIG.get(lang, LANGUAGE_CONFIG["zh"]).get("report_formats", {}),
        "labels": {key: translate(key, lang) for key in ['关键回合仍有执行亮点', '关键回合执行更坚决', '减少无谓失误', '出手选择和终结稳定性仍可提升', '前场篮板冲抢更积极', '前场篮板冲抢积极', '加强卡位与保护篮板', '可增加无球跑动和二次传导', '团队串联更清楚', '团队传导球较清楚', '增加传导球', '失误控制更成熟', '失误控制相对稳定', '提升出手选择和终结效率', '提高二次进攻争抢强度', '提高关键回合稳定性', '整体终结效率较好', '篮板保护更稳', '篮板保护有基础', '终结效率更好', '继续保持攻防稳定性', '转移球更流畅', '防守端具备压迫性', '需要减少转换和强攻回合的无谓失误']},
    }}
    template_path = TEMPLATE_DIR / template_name
    html = template_path.read_text(encoding="utf-8")
    html = html.replace("__PROJECT_ROOT_URL__", PROJECT_ROOT.as_uri())
    html = html.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False).replace('<', '\\u003c'))
    assets = PROJECT_ROOT / "assets"
    settings = validate_charts(data.get('visual_styles', {}))
    kind = Path(template_name).stem
    style = settings['overrides'].get(kind, 'inherit')
    style = settings['style'] if style == 'inherit' else style
    if style != 'classic':
        palette = next(s['palette'] for s in VISUAL_CATALOG['styles'] if s['id'] == style)
        rgb = [int(palette['accent'][i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        on_accent = '#172b3a' if sum(v * w for v, w in zip(linear, (.2126, .7152, .0722))) > .179 else '#ffffff'
        tokens = ';'.join('--visual-' + k + ':' + v for k, v in {**palette, 'on-accent': on_accent}.items())
        css = f':root{{{tokens}}}' + (assets / 'report_styles.css').read_text()
        # Covers use the approved sports treatment; generic palette overrides would
        # replace their background and hide the court/marker contrast.
        if kind != "highlight_cover":
            html = html.replace('</head>', '<style id="jett-report-style">' + css + '</style></head>')
        html = html.replace('<html ', f'<html data-report-style="{style}" data-report-kind="{kind}" ', 1)
    names = [str(row.get(field, "")) for row in data.get("players", []) + data.get("teams", []) for field in ("球队名", "球员名") if row.get(field)]
    for field in ("match_name", "title", "venue"):
        if data.get(field):
            names.append(str(data[field]))
    localization = (
        f'<script src="{(assets / "locales.js").as_uri()}"></script>'
        f'<script src="{(assets / "sports-locales.js").as_uri()}"></script>'
        f'<script src="{(assets / "i18n.js").as_uri()}"></script>'
        f'<script>window.JETTI18n.setNames({json.dumps(names, ensure_ascii=False).replace(chr(60), chr(92) + "u003c")});window.JETTI18n.applyLanguage({json.dumps(data.get("language", "zh"))});</script>'
    )
    if kind == "highlight_cover":
        html = html.replace("</head>", '<style>' + (assets / "cover_sports.css").read_text() + '</style></head>')
        localization += '<script src="' + (assets / "cover_sports.js").as_uri() + '"></script>'
    localization += '<script src="' + (assets / "report_names.js").as_uri() + '"></script>'
    if data.get("team_branding"):
        localization += '<script src="' + (assets / "report_branding.js").as_uri() + '"></script>'
    if settings['city'] and kind != 'highlight_cover':
        from src.report_city import artwork
        city_markup = '<div id="jettReportCity" data-jett-preserve data-city="' + settings['city'] + '">' + artwork(settings['city']) + '</div>'
        html = html.replace('</head>', '<link rel="stylesheet" href="' + (assets / 'report_city.css').as_uri() + '"></head>')
        localization += city_markup + '<script src="' + (assets / 'report_city.js').as_uri() + '"></script>'
    html = html.replace("</body>", localization + "</body>")
    if lang not in {"zh", "zh-TW", "ja"}:
        # Keep long translated labels inside fixed-size image canvases.
        html = html.replace("</head>", "<style>.compare-label{overflow:hidden;text-overflow:ellipsis}.summary-box .module-title{white-space:normal!important;overflow-wrap:anywhere;letter-spacing:.4px!important;font-size:11px!important}.radar-metric .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.compare-list{gap:4px!important}.summary-copy{font-size:14px!important;line-height:1.35!important;overflow-wrap:anywhere}.compare-label{font-size:10px!important;white-space:nowrap!important}</style></head>")
    ensure_dir(output_path.parent)
    output_path.write_text(html, encoding="utf-8")


def _task(
    html_path: Path,
    output_path: Path,
    width: int,
    height: int,
    scale: int = 1,
) -> dict[str, Any]:
    ensure_dir(output_path.parent)
    return {
        "html": str(html_path),
        "output": str(output_path),
        "width": width,
        "height": height,
        "scale": scale,
    }


def _render_pngs(tasks: list[dict[str, Any]]) -> None:
    if not tasks:
        return
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="jett_image_render_",
        suffix=".json",
        delete=False,
    ) as task_handle:
        json.dump(tasks, task_handle, ensure_ascii=False, indent=2)
        task_file = Path(task_handle.name)

    node_candidates = [
        os.environ.get("JETT_NODE"),
        shutil.which("node"),
    ]
    node = next(
        (
            str(Path(candidate))
            for candidate in node_candidates
            if candidate and Path(candidate).exists()
        ),
        "",
    )
    if not node:
        task_file.unlink(missing_ok=True)
        raise RuntimeError("没有找到 Node.js，无法运行 Playwright 生成图片。")

    env = os.environ.copy()
    module_paths = _node_module_paths()
    existing = env.get("NODE_PATH", "")
    if existing:
        module_paths.extend(
            Path(item)
            for item in existing.split(os.pathsep)
            if item.strip()
        )
    if module_paths:
        env["NODE_PATH"] = os.pathsep.join(
            dict.fromkeys(str(path) for path in module_paths)
        )
    chromium = _find_chromium_executable()
    if chromium:
        env["PLAYWRIGHT_CHROMIUM_EXECUTABLE"] = str(chromium)

    command = [node, str(RENDER_SCRIPT), str(task_file)]
    completed = subprocess.run(
        command,
        cwd=str(PROJECT_ROOT),
        env=env,
        text=True,
        capture_output=True,
    )
    install_output = ""
    if (completed.returncode != 0 and os.environ.get("JETT_OFFLINE_BUNDLE") != "1"
            and _missing_playwright_browser(completed)):
        install = _install_playwright_chromium(node, env)
        install_output = f"\nPlaywright Chromium 自动安装：\n{install.stdout}{install.stderr}"
        if install.returncode == 0:
            chromium = _find_chromium_executable()
            if chromium:
                env["PLAYWRIGHT_CHROMIUM_EXECUTABLE"] = str(chromium)
            completed = subprocess.run(
                command,
                cwd=str(PROJECT_ROOT),
                env=env,
                text=True,
                capture_output=True,
            )
    if completed.returncode != 0:
        task_file.unlink(missing_ok=True)
        raise RuntimeError(
            "图片生成失败。\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
            f"{install_output}"
        )
    task_file.unlink(missing_ok=True)


def _missing_playwright_browser(completed: subprocess.CompletedProcess[str]) -> bool:
    output = f"{completed.stdout}\n{completed.stderr}".lower()
    return (
        "executable doesn't exist" in output
        and "playwright" in output
    ) or "playwright install" in output


def _install_playwright_chromium(
    node: str,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    candidates = [path / "playwright" / "cli.js" for path in _node_module_paths()]
    cli = next((path for path in candidates if path.exists()), None)
    if cli is None:
        return subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout="",
            stderr="没有找到 Playwright 安装程序，无法自动补装 Chromium。\n",
        )
    return subprocess.run(
        [node, str(cli), "install", "chromium"],
        cwd=str(PROJECT_ROOT),
        env=env,
        text=True,
        capture_output=True,
    )


def _find_chromium_executable() -> Path | None:
    roots: list[Path] = []
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if configured and configured != "0":
        roots.append(Path(configured).expanduser())
    executable_names = {
        "chrome-headless-shell",
        "headless_shell",
        "chrome",
        "Chromium",
        "Google Chrome for Testing",
    }
    candidates: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        candidates.extend(
            path
            for path in root.rglob("*")
            if path.is_file() and path.name in executable_names
        )
    if not candidates:
        return None

    def revision(path: Path) -> int:
        for part in path.parts:
            if part.startswith("chromium_headless_shell-"):
                return int(part.rsplit("-", 1)[-1])
            if part.startswith("chromium-"):
                return int(part.rsplit("-", 1)[-1])
        return 0

    return sorted(candidates, key=revision, reverse=True)[0]


def _node_module_paths() -> list[Path]:
    raw_paths = [
        os.environ.get("JETT_NODE_MODULES"),
        str(PROJECT_ROOT / "node_modules"),
    ]
    paths: list[Path] = []
    seen: set[str] = set()
    for raw in raw_paths:
        if not raw:
            continue
        path = Path(raw).expanduser()
        key = str(path)
        if key in seen or not path.exists():
            continue
        seen.add(key)
        paths.append(path)
    return paths
