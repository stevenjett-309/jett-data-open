from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.stats_engine import MADE_INFOS, StatsResult
from src.time_mapping import configured_period_lengths
from src.time_fields import (
    normalize_event_time_columns,
    parse_period_clock,
    parse_video_timecode,
    row_game_clock,
    row_has_explicit_video_time,
    row_period,
    row_video_time,
)
from src.utils import clean_text, ensure_dir, safe_filename
from src.media_paths import resolve_media


VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv"}
DEFAULT_PRE_ROLL = 5.0
DEFAULT_POST_ROLL = 2.5
DEFAULT_CONTINUOUS_WINDOW = 6.0
DEFAULT_POSSESSION_CONTEXT_WINDOW = 12.0
DEFAULT_SOLO_SCORE_PRE_ROLL_EXTRA = 3.0
PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class ClipEvent:
    row: pd.Series
    source_video: Path
    computed_second: float | None
    category: str
    merge_target_row_index: int | None = None


@dataclass
class ClipGroup:
    events: list[ClipEvent]
    source_video: Path
    category: str
    computed_start: float | None
    computed_end: float | None
    clip_start: float = 0.0
    clip_end: float = 0.0
    mapping_mode: str = ""

    @property
    def duration(self) -> float:
        return max(0.1, self.clip_end - self.clip_start)


@dataclass(frozen=True)
class VideoSpec:
    width: int
    height: int
    fps: str


def generate_highlights(
    match_dir: Path, result: StatsResult, config: dict[str, Any]
) -> Path:
    videos_dir = ensure_dir(match_dir / "output" / "videos")
    ffmpeg = _find_binary("ffmpeg")
    ffprobe = _find_binary("ffprobe")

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
    max_clips = int(video_config.get("max_clips", 0))

    clip_events = _clip_events(match_dir, result.raw_events, config)
    highlight_events = [event for event in clip_events if event.category == "highlight"]
    turnover_foul_events = [
        event for event in clip_events if event.category == "turnover_foul"
    ]
    if not highlight_events and not turnover_foul_events:
        raise ValueError("没有可剪辑的事件，无法生成集锦。")

    highlight_groups = _build_clip_groups(
        highlight_events,
        continuous_window,
        pre_roll,
        post_roll,
        solo_score_pre_roll_extra=solo_score_pre_roll_extra,
    )
    turnover_foul_groups = _build_clip_groups(
        turnover_foul_events, continuous_window, pre_roll, post_roll
    )
    if max_clips > 0:
        highlight_groups = highlight_groups[:max_clips]
        turnover_foul_groups = turnover_foul_groups[:max_clips]

    all_groups = highlight_groups + turnover_foul_groups
    durations = {
        group.source_video: _probe_duration(ffprobe, group.source_video)
        for group in all_groups
    }
    _assign_group_times(highlight_groups, durations, pre_roll, post_roll)
    _assign_group_times(turnover_foul_groups, durations, pre_roll, post_roll)
    video_spec = _probe_video_spec(ffprobe, all_groups[0].source_video)
    cached_clips = _render_clip_cache(
        ffmpeg=ffmpeg,
        groups=all_groups,
        cache_dir=_reset_dir(videos_dir / "_clip_cache"),
        video_spec=video_spec,
    )

    if highlight_groups:
        intro_image = _highlight_intro_image(match_dir, result)
        _render_group_collection(
            ffmpeg=ffmpeg,
            videos_dir=videos_dir,
            groups=highlight_groups,
            durations=durations,
            cached_clips=cached_clips,
            video_spec=video_spec,
            output_name="全场精彩集锦.mp4",
            manifest_name="highlight_manifest",
            collection_label="JETT HIGHLIGHT",
            subfolder=None,
            intro_image=intro_image,
        )
        _render_team_player_highlights(
            ffmpeg=ffmpeg,
            match_dir=match_dir,
            videos_dir=videos_dir,
            groups=highlight_groups,
            durations=durations,
            cached_clips=cached_clips,
            video_spec=video_spec,
            result=result,
        )
    if turnover_foul_groups:
        _render_group_collection(
            ffmpeg=ffmpeg,
            videos_dir=videos_dir,
            groups=turnover_foul_groups,
            durations=durations,
            cached_clips=cached_clips,
            video_spec=video_spec,
            output_name="失误犯规合集.mp4",
            manifest_name="turnover_foul_manifest",
            collection_label="JETT REVIEW",
            subfolder="失误犯规",
            intro_image=None,
        )
    return videos_dir


def _render_team_player_highlights(
    *,
    ffmpeg: Path,
    match_dir: Path,
    videos_dir: Path,
    groups: list[ClipGroup],
    durations: dict[Path, float],
    cached_clips: dict[tuple[str, str, str, str], Path],
    video_spec: VideoSpec,
    result: StatsResult,
) -> None:
    for team in result.team_stats["球队名"].tolist():
        team_name = str(team)
        team_groups = [group for group in groups if _group_has_team(group, team_name)]
        if not team_groups:
            continue
        safe_team = safe_filename(team_name)
        _render_group_collection(
            ffmpeg=ffmpeg,
            videos_dir=videos_dir,
            groups=team_groups,
            durations=durations,
            cached_clips=cached_clips,
            video_spec=video_spec,
            output_name=f"{safe_team}_全队集锦.mp4",
            manifest_name="team_highlight_manifest",
            collection_label="JETT TEAM HIGHLIGHT",
            subfolder=f"team_highlights/{safe_team}",
            intro_image=_team_intro_image(match_dir, team_name),
        )

    for _, row in result.player_stats.iterrows():
        team_name = str(row["球队名"])
        player_name = str(row["球员名"])
        player_groups = [
            group for group in groups if _group_has_player(group, team_name, player_name)
        ]
        if not player_groups:
            continue
        safe_team = safe_filename(team_name)
        safe_player = safe_filename(player_name)
        _render_group_collection(
            ffmpeg=ffmpeg,
            videos_dir=videos_dir,
            groups=player_groups,
            durations=durations,
            cached_clips=cached_clips,
            video_spec=video_spec,
            output_name=f"{safe_player}_个人集锦.mp4",
            manifest_name="player_highlight_manifest",
            collection_label="JETT PLAYER HIGHLIGHT",
            subfolder=f"player_highlights/{safe_team}/{safe_player}",
            intro_image=_player_intro_image(match_dir, team_name, player_name),
        )


def _clip_events(
    match_dir: Path, events: pd.DataFrame, config: dict[str, Any]
) -> list[ClipEvent]:
    from src.game_clock import apply_bindings
    events = apply_bindings(events, config)
    selected: list[ClipEvent] = []
    all_timed_events: list[ClipEvent] = []
    force_elapsed_clock = _uses_elapsed_clock(events, config)
    for _, row in events.iterrows():
        category = _event_category(row)
        source_video = _source_video_for_row(match_dir, row, config)
        if not source_video:
            continue
        uses_absolute_time = _uses_absolute_video_time(match_dir, row, source_video, config)
        clip_event = ClipEvent(
            row=row,
            source_video=source_video,
            computed_second=_event_second_for_row(
                row,
                config,
                absolute=uses_absolute_time,
                force_elapsed_clock=force_elapsed_clock,
            ),
            category=category,
        )
        all_timed_events.append(clip_event)
        if category:
            selected.append(clip_event)
    selected.extend(_possession_context_events(all_timed_events, config))
    return selected


def _event_category(row: pd.Series) -> str:
    event_name = clean_text(row.get("Event", ""))
    info = clean_text(row.get("Info", ""))
    if "失误" in event_name or "犯规" in event_name:
        return "turnover_foul"
    if event_name.startswith(("2分", "3分", "罚球")):
        return "highlight" if info in MADE_INFOS else ""
    if event_name in {"助攻", "盖帽", "抢断"}:
        return "highlight"
    return ""


def _build_clip_groups(
    events: list[ClipEvent],
    continuous_window: float,
    pre_roll: float,
    post_roll: float,
    *,
    solo_score_pre_roll_extra: float = DEFAULT_SOLO_SCORE_PRE_ROLL_EXTRA,
) -> list[ClipGroup]:
    groups: list[ClipGroup] = []
    by_source: dict[Path, list[ClipEvent]] = {}
    for event in events:
        by_source.setdefault(event.source_video, []).append(event)

    for source_video, source_events in by_source.items():
        ordered = sorted(
            source_events,
            key=lambda event: (
                float("inf")
                if event.computed_second is None
                else event.computed_second,
                int(event.row["source_row_index"]),
            ),
        )
        current: list[ClipEvent] = []
        for event in ordered:
            if not current:
                current = [event]
                continue
            previous = current[-1]
            should_merge = (
                previous.computed_second is not None
                and event.computed_second is not None
                and event.computed_second - previous.computed_second <= continuous_window
            )
            linked_possession = (
                previous.merge_target_row_index
                == int(event.row["source_row_index"])
            )
            if should_merge or linked_possession:
                current.append(event)
            else:
                groups.append(
                    _make_group(
                        current,
                        pre_roll,
                        post_roll,
                        solo_score_pre_roll_extra=solo_score_pre_roll_extra,
                    )
                )
                current = [event]
        if current:
            groups.append(
                _make_group(
                    current,
                    pre_roll,
                    post_roll,
                    solo_score_pre_roll_extra=solo_score_pre_roll_extra,
                )
            )

    return sorted(
        groups,
        key=lambda group: (
            min((row_period(event.row) or 1) for event in group.events),
            float("inf") if group.computed_start is None else group.computed_start,
            int(group.events[0].row["source_row_index"]),
        ),
    )


def _make_group(
    events: list[ClipEvent],
    pre_roll: float,
    post_roll: float,
    *,
    solo_score_pre_roll_extra: float = DEFAULT_SOLO_SCORE_PRE_ROLL_EXTRA,
) -> ClipGroup:
    timed_events = [event for event in events if event.computed_second is not None]
    if timed_events:
        first_second = timed_events[0].computed_second
        last_second = timed_events[-1].computed_second
        group_pre_roll = _group_pre_roll(events, pre_roll, solo_score_pre_roll_extra)
        computed_start = None if first_second is None else first_second - group_pre_roll
        computed_end = None if last_second is None else last_second + post_roll
    else:
        computed_start = None
        computed_end = None
    return ClipGroup(
        events=events,
        source_video=events[0].source_video,
        category=events[0].category,
        computed_start=computed_start,
        computed_end=computed_end,
    )


def _possession_context_events(
    events: list[ClipEvent], config: dict[str, Any]
) -> list[ClipEvent]:
    video_config = config.get("video", {}) or {}
    context_window = float(
        video_config.get(
            "possession_context_window_seconds",
            DEFAULT_POSSESSION_CONTEXT_WINDOW,
        )
    )
    selected_row_indices = {
        int(event.row["source_row_index"]) for event in events if event.category
    }
    context_events: list[ClipEvent] = []
    by_source: dict[Path, list[ClipEvent]] = {}
    for event in events:
        by_source.setdefault(event.source_video, []).append(event)

    for source_events in by_source.values():
        ordered = sorted(
            source_events,
            key=lambda event: (
                float("inf")
                if event.computed_second is None
                else event.computed_second,
                int(event.row["source_row_index"]),
            ),
        )
        for index, event in enumerate(ordered[:-1]):
            if not _is_possession_start_event(event.row):
                continue
            next_event = ordered[index + 1]
            if not _is_scoring_or_assist_event(next_event.row):
                continue
            event_team = clean_text(event.row.get("Team", ""))
            next_team = clean_text(next_event.row.get("Team", ""))
            if not event_team or event_team != next_team:
                continue
            if event.computed_second is None or next_event.computed_second is None:
                continue
            elapsed = next_event.computed_second - event.computed_second
            if elapsed < 0 or elapsed > context_window:
                continue
            event.merge_target_row_index = int(next_event.row["source_row_index"])
            row_index = int(event.row["source_row_index"])
            if row_index in selected_row_indices:
                continue
            context_events.append(
                ClipEvent(
                    row=event.row,
                    source_video=event.source_video,
                    computed_second=event.computed_second,
                    category="highlight",
                    merge_target_row_index=int(
                        next_event.row["source_row_index"]
                    ),
                )
            )
    return context_events


def _group_pre_roll(
    events: list[ClipEvent], pre_roll: float, solo_score_pre_roll_extra: float
) -> float:
    if _is_solo_score_group(events):
        return pre_roll + max(0.0, solo_score_pre_roll_extra)
    return pre_roll


def _is_solo_score_group(events: list[ClipEvent]) -> bool:
    has_made_field_goal = any(_is_made_field_goal(event.row) for event in events)
    has_assist = any(clean_text(event.row.get("Event", "")) == "助攻" for event in events)
    return has_made_field_goal and not has_assist


def _is_possession_start_event(row: pd.Series) -> bool:
    return clean_text(row.get("Event", "")) in {"篮板", "抢断", "盖帽"}


def _is_scoring_or_assist_event(row: pd.Series) -> bool:
    return _is_made_scoring_event(row) or clean_text(row.get("Event", "")) == "助攻"


def _is_made_field_goal(row: pd.Series) -> bool:
    event_name = clean_text(row.get("Event", ""))
    return event_name.startswith(("2分", "3分")) and clean_text(row.get("Info", "")) in MADE_INFOS


def _is_made_scoring_event(row: pd.Series) -> bool:
    event_name = clean_text(row.get("Event", ""))
    return event_name.startswith(("2分", "3分", "罚球")) and clean_text(row.get("Info", "")) in MADE_INFOS


def _assign_group_times(
    groups: list[ClipGroup],
    durations: dict[Path, float],
    pre_roll: float,
    post_roll: float,
) -> None:
    fallback_groups: dict[Path, list[ClipGroup]] = {}
    for group in groups:
        duration = durations[group.source_video]
        exact_possible = (
            group.computed_start is not None
            and group.computed_end is not None
            and group.computed_end > 0
            and group.computed_start < duration
        )
        if exact_possible:
            group.clip_start = max(0.0, group.computed_start or 0.0)
            group.clip_end = min(duration, group.computed_end or duration)
            group.mapping_mode = (
                "exact_event_time"
                if group.computed_start >= 0 and group.computed_end <= duration
                else "exact_event_time_clamped"
            )
            if group.clip_end > group.clip_start:
                continue
        fallback_groups.setdefault(group.source_video, []).append(group)

    for source_video, source_groups in fallback_groups.items():
        duration = durations[source_video]
        for index, group in enumerate(source_groups):
            desired_duration = min(_desired_group_duration(group, pre_roll, post_roll), duration)
            available = max(0.0, duration - desired_duration)
            start = available / 2 if len(source_groups) == 1 else available * index / (
                len(source_groups) - 1
            )
            group.clip_start = start
            group.clip_end = min(duration, start + desired_duration)
            group.mapping_mode = "fallback_order_mapping_random_video"


def _render_group_collection(
    *,
    ffmpeg: Path,
    videos_dir: Path,
    groups: list[ClipGroup],
    durations: dict[Path, float],
    cached_clips: dict[tuple[str, str, str, str], Path],
    video_spec: VideoSpec,
    output_name: str,
    manifest_name: str,
    collection_label: str,
    subfolder: str | None,
    intro_image: Path | None,
) -> None:
    target_dir = ensure_dir(videos_dir / subfolder) if subfolder else videos_dir
    clips_dir = _reset_dir(target_dir / "clips")
    stale_text_dir = target_dir / "overlay_text"
    if stale_text_dir.exists():
        shutil.rmtree(stale_text_dir)

    clip_paths: list[Path] = []
    manifest: list[dict[str, Any]] = []
    if intro_image and intro_image.exists():
        intro_clip = clips_dir / "clip_00_intro.mp4"
        _render_intro_clip(ffmpeg, intro_image, intro_clip, video_spec)
        clip_paths.append(intro_clip)

    for index, group in enumerate(groups, start=1):
        clip_path = cached_clips[_group_cache_key(group)]
        clip_paths.append(clip_path)
        manifest.append(_manifest_row(index, group, durations[group.source_video], clip_path))

    final_path = target_dir / output_name
    _concat_clips(ffmpeg, clip_paths, target_dir / "concat_list.txt", final_path)
    if intro_image and intro_image.exists():
        _render_preview_frame(ffmpeg, final_path, target_dir / "intro_preview.png", 0.5)
    _write_manifest(target_dir, final_path, manifest_name, manifest)


def _render_clip_cache(
    *,
    ffmpeg: Path,
    groups: list[ClipGroup],
    cache_dir: Path,
    video_spec: VideoSpec,
) -> dict[tuple[str, str, str, str], Path]:
    ensure_dir(cache_dir)
    cached: dict[tuple[str, str, str, str], Path] = {}
    for index, group in enumerate(groups, start=1):
        key = _group_cache_key(group)
        if key in cached:
            continue
        clip_path = cache_dir / f"clip_{index:04d}_{_event_slug(group)}.mp4"
        _render_clip(
            ffmpeg=ffmpeg,
            source_video=group.source_video,
            clip_path=clip_path,
            start=group.clip_start,
            duration=group.duration,
            video_spec=video_spec,
        )
        cached[key] = clip_path
    return cached


def _group_cache_key(group: ClipGroup) -> tuple[str, str, str, str]:
    row_indices = ";".join(str(int(event.row["source_row_index"])) for event in group.events)
    return (
        str(group.source_video.resolve()),
        f"{group.clip_start:.3f}",
        f"{group.clip_end:.3f}",
        row_indices,
    )


def _highlight_intro_image(match_dir: Path, result: StatsResult) -> Path | None:
    if result.player_stats.empty:
        return None
    ordered = result.player_stats.sort_values(
        by=["综合评分", "得分", "篮板", "助攻"],
        ascending=[False, False, False, False],
    )
    top = ordered.iloc[0]
    team = safe_filename(str(top["球队名"]))
    player = safe_filename(str(top["球员名"]))
    image_path = (
        match_dir
        / "output"
        / "images"
        / "highlight_covers"
        / team
        / f"{player}_个人集锦封面.png"
    )
    return image_path if image_path.exists() else None


def _team_intro_image(match_dir: Path, team: str) -> Path | None:
    image_path = (
        match_dir
        / "output"
        / "images"
        / "highlight_covers"
        / f"{safe_filename(team)}_全队集锦封面.png"
    )
    return image_path if image_path.exists() else None


def _player_intro_image(match_dir: Path, team: str, player: str) -> Path | None:
    image_path = (
        match_dir
        / "output"
        / "images"
        / "highlight_covers"
        / safe_filename(team)
        / f"{safe_filename(player)}_个人集锦封面.png"
    )
    return image_path if image_path.exists() else None


def _group_has_team(group: ClipGroup, team: str) -> bool:
    return any(clean_text(event.row.get("Team", "")) == team for event in group.events)


def _group_has_player(group: ClipGroup, team: str, player: str) -> bool:
    return any((team, player) in _positive_player_pairs(event.row) for event in group.events)


def _positive_players(row: pd.Series) -> set[str]:
    return {player for _, player in _positive_player_pairs(row)}


def _positive_player_pairs(row: pd.Series) -> set[tuple[str, str]]:
    event_name = clean_text(row.get("Event", ""))
    team = clean_text(row.get("Team", ""))
    player = clean_text(row.get("Player", ""))
    related = clean_text(row.get("Object", ""))
    if "助攻" in event_name:
        return {(team, name) for name in [player, related] if team and name}
    if event_name.startswith(("2分", "3分", "罚球")):
        made = clean_text(row.get("Info", "")) in MADE_INFOS
        return {(team, player)} if team and player and made else set()
    if event_name in {"篮板", "盖帽", "抢断"}:
        return {(team, player)} if team and player else set()
    return set()


def _source_video_for_row(
    match_dir: Path, row: pd.Series, config: dict[str, Any]
) -> Path | None:
    from src.game_clock import enabled, video_coordinate
    if enabled(config):
        coordinate = video_coordinate(row,config)
        if coordinate is None:return None
        name=Path(coordinate[0])
        candidates=[name] if name.is_absolute() else [match_dir/name,match_dir/'videos'/name]
        return next((resolve_media(match_dir,p) for p in candidates if resolve_media(match_dir,p).is_file()),None)
    row = normalize_event_time_columns(pd.DataFrame([row])).iloc[0]
    videos_root = match_dir / "videos"
    period = row_period(row)
    period_to_video = (config.get("game", {}) or {}).get("period_to_video", {}) or {}
    if period is not None and str(period) in period_to_video:
        configured = Path(str(period_to_video[str(period)]))
        candidates = (
            [configured]
            if configured.is_absolute()
            else [videos_root / configured, match_dir / configured]
        )
        strict = bool((config.get("video", {}) or {}).get("strict_period_mapping"))
        for candidate in candidates if strict else _video_candidates_with_alt_extensions(candidates):
            if resolve_media(match_dir,candidate).is_file():
                return resolve_media(match_dir,candidate)
    if (config.get("video", {}) or {}).get("strict_period_mapping"):
        return None

    search_roots = [videos_root, match_dir]
    for root in search_roots:
        if not root.exists():
            continue
        if period is not None:
            for extension in sorted(VIDEO_EXTENSIONS):
                candidate = root / f"{period}{extension}"
                if candidate.exists():
                    return candidate
        videos = sorted(
            path
            for path in root.iterdir()
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
        )
        if videos:
            return videos[0]
    return None


def _video_candidates_with_alt_extensions(candidates: list[Path]) -> list[Path]:
    expanded: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        for path in [candidate, *[candidate.with_suffix(ext) for ext in sorted(VIDEO_EXTENSIONS)]]:
            if path not in seen:
                expanded.append(path)
                seen.add(path)
    return expanded


def _render_intro_clip(
    ffmpeg: Path, intro_image: Path, clip_path: Path, video_spec: VideoSpec
) -> None:
    duration = 3.0
    filters = [
        f"scale={video_spec.width}:{video_spec.height}:force_original_aspect_ratio=increase",
        f"crop={video_spec.width}:{video_spec.height}",
        "setsar=1",
        "format=yuv420p",
    ]
    command = [
        str(ffmpeg),
        "-y",
        "-loop",
        "1",
        "-i",
        str(intro_image),
        "-f",
        "lavfi",
        "-t",
        f"{duration:.3f}",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-t",
        f"{duration:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        ",".join(filters),
        "-r",
        video_spec.fps,
        "-c:v",
        "libx264",
        "-tune",
        "stillimage",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-g",
        "1",
        "-keyint_min",
        "1",
        "-bf",
        "0",
        "-sc_threshold",
        "0",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        "-avoid_negative_ts",
        "make_zero",
        "-movflags",
        "+faststart",
        str(clip_path),
    ]
    _run(command, f"生成集锦片头失败: {clip_path.name}")


def _render_preview_frame(
    ffmpeg: Path, video_path: Path, image_path: Path, seconds: float
) -> None:
    command = [
        str(ffmpeg),
        "-hide_banner",
        "-y",
        "-ss",
        f"{seconds:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-update",
        "1",
        str(image_path),
    ]
    _run(command, f"生成视频预览失败: {image_path.name}")


def _render_clip(
    *,
    ffmpeg: Path,
    source_video: Path,
    clip_path: Path,
    start: float,
    duration: float,
    video_spec: VideoSpec,
) -> None:
    has_audio = _has_audio_stream(source_video)
    filters = [
        f"scale={video_spec.width}:{video_spec.height}:force_original_aspect_ratio=increase",
        f"crop={video_spec.width}:{video_spec.height}",
        "setsar=1",
        "format=yuv420p",
    ]
    audio_filters = ["aresample=async=1:first_pts=0"]
    command = [
        str(ffmpeg),
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(source_video),
    ]
    if not has_audio:
        command.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{duration:.3f}",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000",
            ]
        )
    command.extend(
        [
        "-t",
        f"{duration:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0" if has_audio else "1:a:0",
        "-vf",
        ",".join(filters),
        "-af",
        ",".join(audio_filters),
        "-r",
        video_spec.fps,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        "-movflags",
        "+faststart",
        str(clip_path),
        ]
    )
    _run(command, f"剪辑片段失败: {clip_path.name}")


def _concat_clips(ffmpeg: Path, clip_paths: list[Path], concat_list: Path, output: Path) -> None:
    concat_list.write_text("".join(f"file '{path}'\n" for path in clip_paths), encoding="utf-8")
    _run(
        [
            str(ffmpeg),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-avoid_negative_ts",
            "make_zero",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output),
        ],
        "合成集锦失败",
    )


def _write_manifest(
    target_dir: Path,
    final_path: Path,
    manifest_name: str,
    manifest: list[dict[str, Any]],
) -> None:
    csv_path = target_dir / f"{manifest_name}.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest[0].keys()))
        writer.writeheader()
        writer.writerows(manifest)
    (target_dir / f"{manifest_name}.json").write_text(
        json.dumps(
            {
                "final_video": str(final_path),
                "clip_count": len(manifest),
                "note": "每段按配置前后缓冲剪辑；单打进球会额外提前；同队篮板、抢断或盖帽后的下一条得分或助攻，会并入同一完整回合。mapping_mode 为 fallback_order_mapping_random_video 时，表示测试视频时长不足，按事件顺序映射到素材内位置。",
                "clips": manifest,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _manifest_row(
    index: int, group: ClipGroup, video_duration: float, clip_path: Path
) -> dict[str, Any]:
    first = group.events[0].row
    last = group.events[-1].row
    return {
        "clip_index": index,
        "clip": clip_path.name,
        "category": group.category,
        "source_video": group.source_video.name,
        "source_row_indices": ";".join(str(int(event.row["source_row_index"])) for event in group.events),
        "event_count": len(group.events),
        "first_event_game_clock": row_game_clock(first),
        "last_event_game_clock": row_game_clock(last),
        "first_event_video_time": row_video_time(first),
        "last_event_video_time": row_video_time(last),
        "computed_start_second": _round_or_empty(group.computed_start),
        "computed_end_second": _round_or_empty(group.computed_end),
        "video_duration_second": round(video_duration, 3),
        "clip_start_second": round(group.clip_start, 3),
        "clip_end_second": round(group.clip_end, 3),
        "clip_duration_second": round(group.duration, 3),
        "mapping_mode": group.mapping_mode,
        "event_summary": " | ".join(_event_summary(event.row) for event in group.events),
    }


def _event_second_for_row(
    row: pd.Series,
    config: dict[str, Any],
    *,
    absolute: bool = True,
    force_elapsed_clock: bool = False,
) -> float | None:
    from src.game_clock import enabled, video_coordinate
    if enabled(config):
        coordinate=video_coordinate(row,config)
        return coordinate[1] if coordinate else None
    if row_has_explicit_video_time(row):
        parsed_video = parse_video_timecode(row_video_time(row))
        if not parsed_video:
            return None
        period, seconds = parsed_video
        if absolute and period is not None:
            configured_start = _period_video_start_seconds(config, period)
            if configured_start is not None:
                return configured_start + seconds
            period_lengths = configured_period_lengths(config)
            before = sum(period_lengths.get(p, 600) for p in range(1, period))
            return before + seconds
        return seconds

    return _event_second(
        row_game_clock(row),
        config,
        period=row_period(row),
        absolute=absolute,
        force_elapsed_clock=force_elapsed_clock,
    )


def _event_second(
    value: Any,
    config: dict[str, Any],
    *,
    period: int | None = None,
    absolute: bool = True,
    force_elapsed_clock: bool = False,
) -> float | None:
    parsed = _parse_time(value, period=period)
    if not parsed:
        return None
    period, minute, second = parsed
    game = config.get("game", {}) or {}
    period_lengths = configured_period_lengths(config)
    period_len = period_lengths.get(period, 600)
    configured_start = _period_video_start_seconds(config, period) if absolute else None
    before = configured_start if configured_start is not None else (
        sum(period_lengths.get(p, 600) for p in range(1, period))
        if absolute
        else 0.0
    )
    clock_seconds = minute * 60 + second
    if not force_elapsed_clock and game.get("clock_mode", "countup") == "countdown":
        return before + max(0.0, period_len - clock_seconds)
    return before + clock_seconds


def _period_video_start_seconds(
    config: dict[str, Any], period: int
) -> float | None:
    game = config.get("game", {}) or {}
    values = (
        game.get("period_video_start_seconds")
        or config.get("period_video_start_seconds")
        or {}
    )
    if not isinstance(values, dict):
        return None
    raw = values.get(str(period), values.get(period))
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _uses_elapsed_clock(events: pd.DataFrame, config: dict[str, Any]) -> bool:
    events = normalize_event_time_columns(events)
    game = config.get("game", {}) or {}
    if game.get("clock_mode", "countup") != "countdown":
        return False
    period_lengths = configured_period_lengths(config)
    for _, row in events.iterrows():
        if row_has_explicit_video_time(row):
            continue
        parsed = _parse_time(row_game_clock(row), period=row_period(row))
        if not parsed:
            continue
        period, minute, second = parsed
        period_len = period_lengths.get(period, 600)
        if minute * 60 + second > period_len:
            return True
    return False


def _uses_absolute_video_time(
    match_dir: Path, row: pd.Series, source_video: Path, config: dict[str, Any]
) -> bool:
    row = normalize_event_time_columns(pd.DataFrame([row])).iloc[0]
    mode = clean_text((config.get("video", {}) or {}).get("time_mode", "")).lower()
    if not mode:
        mode = clean_text((config.get("game", {}) or {}).get("video_time_mode", "")).lower()
    if mode in {"absolute", "full", "full_game", "single_video", "one_take"}:
        return True
    if mode in {"period", "per_period", "separate_periods"}:
        return False

    period = row_period(row)
    period_to_video = (config.get("game", {}) or {}).get("period_to_video", {}) or {}
    if period_to_video:
        resolved = _resolved_period_videos(match_dir, config)
        current = source_video.resolve()
        return sum(1 for path in resolved.values() if path == current) > 1

    if period is not None and source_video.stem == str(period):
        return False
    return True


def _resolved_period_videos(match_dir: Path, config: dict[str, Any]) -> dict[str, Path]:
    videos_root = match_dir / "videos"
    period_to_video = (config.get("game", {}) or {}).get("period_to_video", {}) or {}
    resolved: dict[str, Path] = {}
    for period, raw_path in period_to_video.items():
        configured = Path(str(raw_path))
        candidates = (
            [configured]
            if configured.is_absolute()
            else [videos_root / configured, match_dir / configured]
        )
        for candidate in _video_candidates_with_alt_extensions(candidates):
            if resolve_media(match_dir,candidate).is_file():
                resolved[str(period)] = resolve_media(match_dir,candidate).resolve()
                break
    return resolved


def _parse_time(value: Any, period: int | None = None) -> tuple[int, int, int] | None:
    return parse_period_clock(value, period)


def _display_time(value: Any, period: int | None = None) -> str:
    parsed = _parse_time(value, period=period)
    if not parsed:
        return clean_text(value)
    period, minute, second = parsed
    return f"Q{period} {minute}:{second:02d}"


def _overlay_text(index: int, group: ClipGroup) -> str:
    first = group.events[0].row
    team = clean_text(first.get("Team", "")) or "TEAM"
    player = clean_text(first.get("Player", "")) or clean_text(first.get("Object", "")) or "PLAYER"
    time_text = _display_time(row_game_clock(first), period=row_period(first))
    if len(group.events) > 1:
        last = group.events[-1].row
        time_text = f"{time_text} - {_display_time(row_game_clock(last), period=row_period(last))}"
    label = _event_cn(first)
    if len(group.events) > 1:
        label = f"{label} + {len(group.events) - 1} 个连续事件"
    suffix = " · 测试映射" if group.mapping_mode.startswith("fallback") else ""
    return f"{index:02d}  {team} · {player}\n{label} · {time_text}{suffix}"


def _event_cn(row: pd.Series) -> str:
    event_name = clean_text(row.get("Event", ""))
    info = clean_text(row.get("Info", ""))
    made = info in {"进球", "命中"}
    missed = info in {"未进", "不进", "不中"}
    if "3分" in event_name:
        return "三分命中" if made else ("三分未进" if missed else "三分出手")
    if "2分" in event_name:
        return "两分命中" if made else ("两分未进" if missed else "两分出手")
    if "罚球" in event_name:
        return "罚球命中" if made else ("罚球未进" if missed else "罚球")
    if "助攻" in event_name:
        return f"助攻{info}" if info else "助攻"
    if "盖帽" in event_name:
        return "盖帽"
    if "抢断" in event_name:
        return "抢断"
    if "失误" in event_name:
        return "失误"
    if "犯规" in event_name:
        return "犯规"
    return event_name or "精彩回合"


def _event_summary(row: pd.Series) -> str:
    player = clean_text(row.get("Player", "")) or clean_text(row.get("Object", "")) or "PLAYER"
    return f"{_display_time(row_game_clock(row), period=row_period(row))} {player} {_event_cn(row)}"


def _event_slug(group: ClipGroup) -> str:
    event_name = clean_text(group.events[0].row.get("Event", ""))
    if group.category == "turnover_foul":
        return "turnover_foul"
    if "3分" in event_name:
        return "3pt"
    if "2分" in event_name:
        return "2pt"
    if "罚球" in event_name:
        return "ft"
    if "助攻" in event_name:
        return "assist"
    if "盖帽" in event_name:
        return "block"
    if "抢断" in event_name:
        return "steal"
    return "highlight"


def _desired_group_duration(group: ClipGroup, pre_roll: float, post_roll: float) -> float:
    if group.computed_start is not None and group.computed_end is not None:
        return max(0.1, group.computed_end - group.computed_start)
    return max(0.1, pre_roll + post_roll)


def _find_binary(name: str) -> Path:
    failed: list[str] = []
    for candidate in _binary_candidates(name):
        ok, detail = _binary_works(candidate)
        if ok:
            return candidate
        failed.append(f"{candidate}: {detail}")

    if name == "ffprobe":
        for candidate in _binary_candidates("ffmpeg"):
            ok, detail = _binary_works(candidate)
            if ok:
                return candidate
            failed.append(f"{candidate}: {detail}")

    detail_text = "；".join(failed[:4])
    if detail_text:
        raise FileNotFoundError(f"找不到可用的 {name}。已发现但无法启动：{detail_text}")
    raise FileNotFoundError(f"找不到 {name}，无法生成集锦视频。")


def _binary_candidates(name: str) -> list[Path]:
    raw_candidates: list[str | Path | None] = []
    env_key = f"JETT_{name.upper()}"
    raw_candidates.append(os.environ.get(env_key))
    raw_candidates.append(shutil.which(name))
    raw_candidates.extend(
        [
            PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / (name + (".exe" if os.name=="nt" else "")),
            PROJECT_ROOT / ".tools" / "ffmpeg" / "bin" / (name + (".exe" if os.name=="nt" else "")),
            Path.home() / ".local" / "bin" / name,
            Path("/opt/homebrew/bin") / name,
            Path("/usr/local/bin") / name,
            Path("/usr/bin") / name,
        ]
    )
    if name == "ffmpeg":
        imageio_ffmpeg = _imageio_ffmpeg_exe()
        if imageio_ffmpeg:
            raw_candidates.append(imageio_ffmpeg)

    seen: set[str] = set()
    candidates: list[Path] = []
    for raw in raw_candidates:
        if not raw:
            continue
        path = Path(raw).expanduser()
        key = str(path)
        if key in seen or not path.exists():
            continue
        seen.add(key)
        candidates.append(path)
    return candidates


def _imageio_ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg  # type: ignore

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return ""


def _binary_works(path: Path) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            [str(path), "-version"],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except Exception as exc:
        return False, str(exc)
    if result.returncode == 0:
        return True, ""
    detail = (result.stderr or result.stdout or f"exit {result.returncode}").strip()
    detail = " ".join(detail.split())
    return False, detail[:180]


def _font_path() -> Path | None:
    for path in [
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
        Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    ]:
        if path.exists():
            return path
    return None


def _probe_duration(ffprobe: Path, video_path: Path) -> float:
    if "ffprobe" not in ffprobe.name.lower():
        return _probe_duration_with_ffmpeg(ffprobe, video_path)
    output = subprocess.check_output(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nk=1:nw=1",
            str(video_path),
        ],
        text=True,
    ).strip()
    return float(output)


def _probe_duration_with_ffmpeg(ffmpeg: Path, video_path: Path) -> float:
    result = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
    )
    text_output = f"{result.stderr}\n{result.stdout}"
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text_output)
    if not match:
        raise RuntimeError(f"无法读取视频时长: {video_path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _probe_video_spec(ffprobe: Path, video_path: Path) -> VideoSpec:
    if "ffprobe" not in ffprobe.name.lower():
        return _probe_video_spec_with_ffmpeg(ffprobe, video_path)
    try:
        output = subprocess.check_output(
            [
                str(ffprobe),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,r_frame_rate,avg_frame_rate",
                "-of",
                "json",
                str(video_path),
            ],
            text=True,
        )
        streams = json.loads(output).get("streams", [])
        stream = streams[0] if streams else {}
        width = int(stream.get("width") or 1280)
        height = int(stream.get("height") or 720)
        fps = _normal_fps_text(
            clean_text(stream.get("r_frame_rate", ""))
            or clean_text(stream.get("avg_frame_rate", ""))
            or "30"
        )
        return VideoSpec(width=width, height=height, fps=fps)
    except Exception:
        return VideoSpec(width=1280, height=720, fps="30")


def _probe_video_spec_with_ffmpeg(ffmpeg: Path, video_path: Path) -> VideoSpec:
    try:
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-i", str(video_path)],
            capture_output=True,
            text=True,
        )
        text_output = f"{result.stderr}\n{result.stdout}"
        stream_line = next(
            (line for line in text_output.splitlines() if " Video: " in line),
            "",
        )
        size_match = re.search(r"(\d{2,5})x(\d{2,5})", stream_line)
        fps_match = re.search(r"(\d+(?:\.\d+)?)\s*fps", stream_line)
        width = int(size_match.group(1)) if size_match else 1280
        height = int(size_match.group(2)) if size_match else 720
        fps = _normal_fps_text(fps_match.group(1) if fps_match else "30")
        return VideoSpec(width=width, height=height, fps=fps)
    except Exception:
        return VideoSpec(width=1280, height=720, fps="30")


def _normal_fps_text(value: str) -> str:
    value = clean_text(value)
    if not value or value == "0/0":
        return "30"
    if "/" in value:
        left, right = value.split("/", 1)
        try:
            numerator = float(left)
            denominator = float(right)
        except ValueError:
            return "30"
        if denominator <= 0 or numerator <= 0:
            return "30"
        fps = numerator / denominator
    else:
        try:
            fps = float(value)
        except ValueError:
            return "30"
    common = [24, 25, 30, 50, 60, 120]
    nearest = min(common, key=lambda item: abs(item - fps))
    if abs(nearest - fps) < 0.15:
        return str(nearest)
    return f"{fps:.3f}".rstrip("0").rstrip(".")


def _has_audio_stream(video_path: Path) -> bool:
    try:
        probe_path = _find_binary("ffprobe")
    except FileNotFoundError:
        return False
    if "ffprobe" not in probe_path.name.lower():
        result = subprocess.run(
            [str(probe_path), "-hide_banner", "-i", str(video_path)],
            capture_output=True,
            text=True,
        )
        return " Audio: " in f"{result.stderr}\n{result.stdout}"
    result = subprocess.run(
        [
            str(probe_path),
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def _filter_escape(value: Path) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace(",", "\\,")
        .replace(" ", "\\ ")
    )


def _round_or_empty(value: float | None) -> float | str:
    if value is None:
        return ""
    return round(value, 3)


def _reset_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    return ensure_dir(path)


def _run(command: list[str], error_message: str) -> None:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-8:]
        raise RuntimeError(f"{error_message}\n" + "\n".join(detail))
