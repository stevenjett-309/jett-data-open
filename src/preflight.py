from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from src.minutes_override import config_has_player_minutes
from src.time_fields import (
    normalize_event_time_columns,
    row_game_clock,
    row_has_explicit_game_clock,
    row_period,
    row_video_time,
)
from src.time_mapping import (
    apply_standardized_time_mapping,
    row_has_mapped_time,
    validate_time_config,
)
from src.utils import clean_text, is_run_mode
from src.video_generator import (
    DEFAULT_CONTINUOUS_WINDOW,
    DEFAULT_POST_ROLL,
    DEFAULT_PRE_ROLL,
    _assign_group_times,
    _build_clip_groups,
    _clip_events,
    _event_category,
    _find_binary,
    _probe_duration,
    _source_video_for_row,
    _uses_elapsed_clock,
)


@dataclass
class PreflightReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def run_preflight(
    match_dir: Path,
    events: pd.DataFrame,
    config: dict[str, Any],
    *,
    check_video: bool = False,
) -> PreflightReport:
    events = normalize_event_time_columns(events)
    report = PreflightReport()
    run_mode = is_run_mode(config)
    if not run_mode:
        time_config_errors = validate_time_config(config)
        if time_config_errors:
            report.errors.extend(time_config_errors)
            return report

    if not run_mode:
        events = apply_standardized_time_mapping(events, config)
    _check_basic_events(match_dir, events, config, report)
    if check_video:
        _check_video_timing(match_dir, events, config, report)
    return report


def format_preflight_report(report: PreflightReport) -> str:
    lines: list[str] = []
    if report.errors:
        lines.append("出数据前检查发现问题：")
        lines.extend(f"- {item}" for item in report.errors)
    if report.warnings:
        if lines:
            lines.append("")
        lines.append("出数据前检查提醒：")
        lines.extend(f"- {item}" for item in report.warnings)
    return "\n".join(lines)


def _check_basic_events(
    match_dir: Path, events: pd.DataFrame, config: dict[str, Any], report: PreflightReport
) -> None:
    if events.empty:
        report.errors.append("events.csv 没有任何事件。")
        return
    control_events = {"计时开始", "计时结束", "highlight"}
    missing_team = int(
        sum(
            1
            for _, row in events.iterrows()
            if clean_text(row.get("Team", "")) == ""
            and clean_text(row.get("Event", "")) not in control_events
        )
    )
    if missing_team:
        report.warnings.append(f"有 {missing_team} 行没有球队名，数据会尽量跳过或按上下文处理。")

    if is_run_mode(config):
        return

    from src.game_clock import enabled, verified_intervals
    if enabled(config):
        report.warnings.extend(p['message'] for p in verified_intervals(events,config)['issues'])
        return

    missing_game_clock = int(
        sum(
            1
            for _, row in events.iterrows()
            if (
                not row_has_mapped_time(row)
                and (not row_game_clock(row) or not row_has_explicit_game_clock(row))
            )
        )
    )
    if missing_game_clock:
        report.warnings.append(
            f"有 {missing_game_clock} 行没有显式 game_clock 且未生成映射时间；这些行不会用于计算上场时间。"
        )

    validation = config.get("validation", {}) or {}
    validate_player_minutes = bool(validation.get("validate_player_minutes", True))
    has_minutes_override = config_has_player_minutes(config) or (match_dir / "player_minutes.csv").exists()
    bad_subs = [
        _row_label(row)
        for _, row in events.iterrows()
        if clean_text(row.get("Event", "")) == "换人"
        and validate_player_minutes
        and (
            row_period(row) is None
            or (
                not row_has_mapped_time(row)
                and (not row_game_clock(row) or not row_has_explicit_game_clock(row))
            )
        )
    ]
    if bad_subs:
        message = "换人事件必须填写 period + game_clock，例如: " + "；".join(bad_subs[:5])
        if has_minutes_override:
            report.warnings.append(
                message + "。已检测到官方上场时间覆盖，本场将使用它覆盖上场时间。"
            )
        else:
            report.errors.append(message)

    if validate_player_minutes:
        sub_count = int((events["Event"].map(clean_text) == "换人").sum())
        if sub_count == 0:
            report.warnings.append(
                "validation.validate_player_minutes 已开启，但没有换人事件，上场时间将为空。"
            )


def _check_video_timing(
    match_dir: Path,
    events: pd.DataFrame,
    config: dict[str, Any],
    report: PreflightReport,
) -> None:
    clip_rows = [row for _, row in events.iterrows() if _event_category(row)]
    if not clip_rows:
        report.errors.append("没有可剪辑事件。集锦只剪 2分/3分命中、罚球命中、助攻、盖帽、抢断、失误、犯规。")
        return

    missing_video_rows: list[str] = []
    for row in clip_rows:
        if _source_video_for_row(match_dir, row, config) is None:
            missing_video_rows.append(_row_label(row))
            if len(missing_video_rows) >= 5:
                break
    if missing_video_rows:
        report.errors.append(
            "有可剪辑事件找不到对应视频，例如: " + "；".join(missing_video_rows)
        )
        return

    if _uses_elapsed_clock(events, config):
        report.warnings.append(
            "match_config.json 写的是 countdown，但 events.csv 时间超过单节配置时长；系统会按本节累计时间剪辑，建议改成 countup。"
        )

    ffprobe = _find_binary("ffprobe")
    clip_events = _clip_events(match_dir, events, config)
    if not clip_events:
        report.errors.append("事件存在，但没有任何事件能匹配到视频。")
        return

    durations = {
        event.source_video: _probe_duration(ffprobe, event.source_video)
        for event in clip_events
    }
    over_video = [
        event
        for event in clip_events
        if event.computed_second is not None
        and event.computed_second > durations[event.source_video] + 1.0
    ]
    if over_video:
        examples = []
        for event in over_video[:5]:
            examples.append(
                f"{_row_label(event.row)} -> {event.computed_second:.0f}s / 视频 {durations[event.source_video]:.0f}s"
            )
        report.errors.append(
            "有事件时间超过对应视频长度，剪出来一定会错位，例如: " + "；".join(examples)
        )
        return

    video_config = config.get("video", {}) or {}
    pre_roll = float(video_config.get("pre_roll_seconds", DEFAULT_PRE_ROLL))
    post_roll = float(video_config.get("post_roll_seconds", DEFAULT_POST_ROLL))
    continuous_window = float(
        video_config.get("continuous_window_seconds", DEFAULT_CONTINUOUS_WINDOW)
    )
    solo_score_pre_roll_extra = float(
        video_config.get(
            "solo_score_pre_roll_extra_seconds",
            video_config.get("isolation_score_pre_roll_extra_seconds", 3.0),
        )
    )
    highlight_events = [event for event in clip_events if event.category == "highlight"]
    turnover_foul_events = [
        event for event in clip_events if event.category == "turnover_foul"
    ]
    groups = _build_clip_groups(
        highlight_events,
        continuous_window,
        pre_roll,
        post_roll,
        solo_score_pre_roll_extra=solo_score_pre_roll_extra,
    ) + _build_clip_groups(
        turnover_foul_events, continuous_window, pre_roll, post_roll
    )
    if groups:
        group_durations = {
            group.source_video: durations[group.source_video] for group in groups
        }
        _assign_group_times(groups, group_durations, pre_roll, post_roll)
        fallback = [group for group in groups if group.mapping_mode.startswith("fallback")]
        if fallback:
            examples = "；".join(_row_label(group.events[0].row) for group in fallback[:5])
            report.errors.append(
                "部分片段无法按事件时间精确剪辑，会退回随机位置，例如: " + examples
            )


def _row_label(row: pd.Series) -> str:
    row_index = clean_text(row.get("source_row_index", ""))
    game_clock = row_game_clock(row)
    video_time = row_video_time(row)
    if game_clock and row_has_explicit_game_clock(row):
        time = f"game_clock={game_clock}"
    elif game_clock:
        time = f"Time={game_clock}"
    else:
        time = ""
    if video_time and video_time != game_clock:
        time = f"{time} video_time={video_time}".strip()
    team = clean_text(row.get("Team", ""))
    player = clean_text(row.get("Player", "")) or clean_text(row.get("Object", ""))
    event = clean_text(row.get("Event", ""))
    info = clean_text(row.get("Info", ""))
    parts = [f"第{row_index}行" if row_index else "", time, team, player, event + info]
    return " ".join(part for part in parts if part)
